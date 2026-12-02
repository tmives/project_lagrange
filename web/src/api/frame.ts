// Decoder for the API's binary frames (see api/src/fluxlab_api/encoding.py):
// "FLXB", uint32 header length, UTF-8 JSON header, then arrays aligned to
// 8 bytes. Arrays are returned as views on the received buffer (no copy).

export type FrameArray = Float32Array | Uint8Array | Uint32Array;

export interface ArraySpec {
  name: string;
  dtype: "float32" | "uint8" | "uint32";
  shape: number[];
  offset: number;
  nbytes: number;
}

export interface Frame<H> {
  header: H;
  arrays: Record<string, FrameArray>;
}

const MAGIC = "FLXB";

export function decodeFrame<H extends { arrays: ArraySpec[] }>(buffer: ArrayBuffer): Frame<H> {
  const bytes = new Uint8Array(buffer);
  if (bytes.length < 8 || String.fromCharCode(...bytes.subarray(0, 4)) !== MAGIC) {
    throw new Error("Not a FluxLab frame");
  }
  const headerLength = new DataView(buffer).getUint32(4, true);
  const payloadStart = 8 + headerLength;
  if (payloadStart > bytes.length) throw new Error("Truncated FluxLab frame");
  const header = JSON.parse(new TextDecoder().decode(bytes.subarray(8, payloadStart))) as H;

  const arrays: Record<string, FrameArray> = {};
  for (const spec of header.arrays) {
    const start = payloadStart + spec.offset;
    if (start + spec.nbytes > bytes.length) throw new Error(`Truncated array ${spec.name}`);
    const count = spec.shape.reduce((a, b) => a * b, 1);
    if (spec.dtype === "float32") {
      if (spec.nbytes !== count * 4) throw new Error(`Array ${spec.name}: size does not match shape`);
      arrays[spec.name] = new Float32Array(buffer, start, count);
    } else if (spec.dtype === "uint8") {
      if (spec.nbytes !== count) throw new Error(`Array ${spec.name}: size does not match shape`);
      arrays[spec.name] = new Uint8Array(buffer, start, count);
    } else if (spec.dtype === "uint32") {
      if (spec.nbytes !== count * 4) throw new Error(`Array ${spec.name}: size does not match shape`);
      arrays[spec.name] = new Uint32Array(buffer, start, count);
    } else {
      throw new Error(`Array ${spec.name}: unsupported dtype`);
    }
  }
  return { header, arrays };
}
