import { describe, expect, it } from "vitest";
import {
  buildDigitalLink,
  gs1CheckDigit,
  gtinFormat,
  isValidGtin,
  parseDigitalLink,
  toGtin14,
  yymmddToIso,
} from "./gs1";

// Mirrors tests/test_gs1.py — the two implementations must agree.
const NUTELLA = "3017620422003";
const NUTELLA_GTIN14 = "03017620422003";

describe("GS1 check digits", () => {
  it("computes the Mod-10 check digit", () => {
    expect(gs1CheckDigit("301762042200")).toBe("3");
  });

  it("validates GTINs and rejects a bad check digit", () => {
    expect(isValidGtin(NUTELLA)).toBe(true);
    expect(isValidGtin("3017620422004")).toBe(false);
    expect(gtinFormat(NUTELLA)).toBe("EAN-13");
    expect(gtinFormat("049000050103")).toBe("UPC-A");
    expect(gtinFormat("123")).toBe("");
  });

  it("pads to GTIN-14 and reconstructs a stripped check digit", () => {
    expect(toGtin14(NUTELLA)).toBe(NUTELLA_GTIN14);
    expect(toGtin14("049000050103")).toBe("00049000050103");
    expect(toGtin14("04900005010")).toBe("00049000050103");
    expect(toGtin14("not-a-code")).toBe("");
    expect(toGtin14("3017620422004")).toBe("");
  });

  it("keeps impossible dates raw instead of rolling them over", () => {
    expect(yymmddToIso("260230")).toBe("260230");
    expect(yymmddToIso("260431")).toBe("260431");
    expect(yymmddToIso("260228")).toBe("2026-02-28");
    expect(yymmddToIso("271200")).toBe("2027-12 (end of month)");
  });
});

describe("GS1 Digital Link", () => {
  it("builds and parses a link, round-tripping", () => {
    const uri = buildDigitalLink("id.brand.com", NUTELLA, {
      batchLot: "LOT42",
      expiry: "271231",
    });
    expect(uri).toBe(`https://id.brand.com/01/${NUTELLA_GTIN14}/10/LOT42?17=271231`);
    const link = parseDigitalLink(uri);
    expect(link.domain).toBe("id.brand.com");
    expect(link.gtin14).toBe(NUTELLA_GTIN14);
    expect(link.batchLot).toBe("LOT42");
    expect(link.expiry).toBe("271231");
    expect(link.extraAis).toEqual({});
  });

  it("rejects a link with a bad GTIN", () => {
    expect(() => parseDigitalLink("https://id.brand.com/01/03017620422004")).toThrow();
    expect(() => parseDigitalLink("https://id.brand.com/10/LOT42")).toThrow();
    expect(() => parseDigitalLink("not-a-uri")).toThrow();
  });
});
