import { describe, expect, it } from "vitest";

import {
  fieldFromSI,
  fieldToSI,
  formatField,
  formatLength,
  formatSignificant,
  lengthFromSI,
  lengthToSI,
  trimNumber,
} from "../src/units/units";

describe("length conversion", () => {
  it("uses exact definitions", () => {
    expect(lengthFromSI(0.0254, "in")).toBeCloseTo(1, 15);
    expect(lengthFromSI(0.1016, "in")).toBeCloseTo(4, 12);
    expect(lengthFromSI(0.1016, "mm")).toBeCloseTo(101.6, 12);
    expect(lengthToSI(4, "in")).toBe(0.1016);
  });

  it("keeps round millimetre entries exact in SI", () => {
    expect(lengthToSI(70.8, "mm")).toBe(0.0708);
    expect(lengthToSI(55.8, "mm")).toBe(0.0558);
    expect(lengthToSI(101.6, "mm")).toBe(0.1016);
    expect(lengthToSI(0.1, "mm")).toBe(0.0001);
    expect(lengthToSI(1.5, "in")).toBe(0.0381);
  });

  it("round-trips in both units", () => {
    for (const unit of ["mm", "in"] as const) {
      for (const metres of [0, 0.0127, -0.0508, 0.0708, 1.2345678]) {
        expect(lengthToSI(lengthFromSI(metres, unit), unit)).toBeCloseTo(metres, 15);
      }
    }
  });
});

describe("field conversion", () => {
  it("1 mT = 10 G", () => {
    expect(fieldFromSI(1e-3, "mT")).toBeCloseTo(1, 15);
    expect(fieldFromSI(1e-3, "G")).toBeCloseTo(10, 12);
    expect(fieldToSI(10, "G")).toBeCloseTo(fieldToSI(1, "mT"), 18);
  });

  it("round-trips", () => {
    for (const unit of ["mT", "G"] as const) {
      expect(fieldToSI(fieldFromSI(8.9585e-3, unit), unit)).toBeCloseTo(8.9585e-3, 15);
    }
  });
});

describe("formatting", () => {
  it("shows the default coil's centre field as 8.958 mT and 89.58 G", () => {
    const b = 0.008958458682551303;
    expect(formatField(b, "mT")).toBe("8.958");
    expect(formatField(b, "G")).toBe("89.58");
    expect(formatField(-b, "mT")).toBe("-8.958");
  });

  it("keeps four significant figures across magnitudes", () => {
    expect(formatSignificant(0)).toBe("0");
    expect(formatSignificant(123.456)).toBe("123.5");
    expect(formatSignificant(12345.6)).toBe("12346");
    expect(formatSignificant(0.012345)).toBe("0.01235");
    expect(formatSignificant(2.0e-16)).toBe("2.00e-16");
    expect(formatSignificant(Number.NaN)).toBe("—");
  });

  it("formats lengths without trailing zeros", () => {
    expect(formatLength(0.1016, "mm")).toBe("101.6");
    expect(formatLength(0.1016, "in")).toBe("4");
    expect(formatLength(0.0127, "in")).toBe("0.5");
    expect(formatLength(0.03, "in")).toBe("1.1811");
    expect(formatLength(-0, "mm")).toBe("0");
    expect(trimNumber(-0.00001, 3)).toBe("0");
    expect(trimNumber(100, 0)).toBe("100");
  });
});
