import { describe, expect, it } from "vitest";

import { errorMessage } from "../src/api/client";
import { type ArraySpec, decodeFrame } from "../src/api/frame";

/** Build a frame the way api/src/fluxlab_api/encoding.py does. */
function encode(
  header: Record<string, unknown>,
  arrays: { name: string; data: Float32Array | Uint8Array | Uint32Array }[],
) {
  const pad = (n: number) => (8 - (n % 8)) % 8;
  const specs: ArraySpec[] = [];
  let offset = 0;
  for (const { name, data } of arrays) {
    specs.push({
      name,
      dtype: data instanceof Float32Array ? "float32" : data instanceof Uint32Array ? "uint32" : "uint8",
      shape: [data.length],
      offset,
      nbytes: data.byteLength,
    });
    offset += data.byteLength + pad(data.byteLength);
  }
  let head = new TextEncoder().encode(JSON.stringify({ ...header, arrays: specs }));
  const padded = new Uint8Array(head.length + pad(8 + head.length)).fill(0x20);
  padded.set(head);
  head = padded;
  const out = new Uint8Array(8 + head.length + offset);
  out.set([0x46, 0x4c, 0x58, 0x42]);
  new DataView(out.buffer).setUint32(4, head.length, true);
  out.set(head, 8);
  arrays.forEach(({ data }, k) => {
    out.set(new Uint8Array(data.buffer, data.byteOffset, data.byteLength), 8 + head.length + specs[k]!.offset);
  });
  return out.buffer;
}

describe("decodeFrame", () => {
  const b = new Float32Array([1.5, -2.25, 3.125, 0, 1e-3]);
  const mask = new Uint8Array([0, 1, 2, 3, 0]);

  it("returns the header and typed views of each array", () => {
    const { header, arrays } = decodeFrame<{ kind: string; note: string; arrays: ArraySpec[] }>(
      encode({ kind: "slice", note: "µT" }, [
        { name: "mask", data: mask },
        { name: "B_mag_T", data: b },
      ]),
    );
    expect(header.kind).toBe("slice");
    expect(header.note).toBe("µT");
    expect(arrays["B_mag_T"]).toBeInstanceOf(Float32Array);
    expect(Array.from(arrays["B_mag_T"]!)).toEqual(Array.from(b));
    expect(arrays["mask"]).toBeInstanceOf(Uint8Array);
    expect(Array.from(arrays["mask"]!)).toEqual([0, 1, 2, 3, 0]);
  });

  it("reads uint32 arrays, which carry the offsets of field lines", () => {
    const offsets = new Uint32Array([0, 70, 4_000_000_000]);
    const { arrays } = decodeFrame(
      encode({}, [
        { name: "mask", data: mask },
        { name: "line_offsets", data: offsets },
      ]),
    );
    expect(arrays["line_offsets"]).toBeInstanceOf(Uint32Array);
    expect(Array.from(arrays["line_offsets"]!)).toEqual([0, 70, 4_000_000_000]);
  });

  it("does not copy: arrays are views on the received buffer", () => {
    const buffer = encode({}, [{ name: "B_mag_T", data: b }]);
    expect(decodeFrame(buffer).arrays["B_mag_T"]!.buffer).toBe(buffer);
  });

  it("rejects anything that is not a complete frame", () => {
    expect(() => decodeFrame(new ArrayBuffer(4))).toThrow(/Not a FluxLab frame/);
    expect(() => decodeFrame(new TextEncoder().encode("<!doctype html>").buffer as ArrayBuffer)).toThrow();
    const whole = encode({}, [{ name: "B_mag_T", data: b }]);
    expect(() => decodeFrame(whole.slice(0, whole.byteLength - 8))).toThrow(/Truncated/);
  });
});

describe("errorMessage", () => {
  it("passes through the server's sentence", () => {
    expect(errorMessage({ detail: "Coil 1: need 0 < inner_radius <= outer_radius" }, 422)).toBe(
      "Coil 1: need 0 < inner_radius <= outer_radius",
    );
  });

  it("flattens schema validation errors to field: reason", () => {
    const body = {
      detail: [
        { loc: ["body", "scene", "coils", 0, "geometry", "turns"], msg: "Input should be greater than or equal to 1" },
        { loc: ["body", "points_m"], msg: "Field required" },
      ],
    };
    expect(errorMessage(body, 422)).toBe(
      "scene.coils.0.geometry.turns: Input should be greater than or equal to 1; points_m: Field required",
    );
  });

  it("falls back to the status code", () => {
    expect(errorMessage(null, 500)).toBe("Request failed (HTTP 500)");
  });
});
