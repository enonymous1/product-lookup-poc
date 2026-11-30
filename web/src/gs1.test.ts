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
// Shared conformance fixture — the same file tests/test_gs1.py reads.
// A change here that breaks agreement with gs1.py fails both suites.
import fixture from "../../tests/fixtures/gs1_conformance.json";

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

describe("GS1 conformance fixture (shared with Python)", () => {
  it("agrees with gs1.py on every case", () => {
    for (const c of fixture.check_digit) {
      expect(gs1CheckDigit(c.payload)).toBe(c.expected);
    }
    for (const c of fixture.gtin) {
      expect(isValidGtin(c.code)).toBe(c.valid);
      expect(gtinFormat(c.code)).toBe(c.format);
      expect(toGtin14(c.code)).toBe(c.gtin14);
    }
    for (const c of fixture.yymmdd) {
      expect(yymmddToIso(c.value)).toBe(c.expected);
    }
    // The fixture's build entries are heterogeneous (some omit
    // batch_lot / expiry / extra_ais), so the inferred JSON union
    // has no single shape — cast to the loose case type.
    type BuildCase = {
      domain: string;
      gtin: string;
      batch_lot?: string;
      serial?: string;
      expiry?: string;
      extra_ais?: Record<string, string>;
      link_type?: string;
      expected: string;
    };
    for (const c of fixture.build as unknown as BuildCase[]) {
      expect(
        buildDigitalLink(c.domain, c.gtin, {
          batchLot: c.batch_lot ?? "",
          serial: c.serial ?? "",
          expiry: c.expiry ?? "",
          extraAis: c.extra_ais,
          linkType: c.link_type ?? "",
        }),
      ).toBe(c.expected);
    }
    for (const c of fixture.parse) {
      const link = parseDigitalLink(c.uri);
      expect(link.domain).toBe(c.domain);
      expect(link.gtin14).toBe(c.gtin14);
      expect(link.batchLot).toBe(c.batch_lot);
      expect(link.serial).toBe(c.serial);
      expect(link.expiry).toBe(c.expiry);
      expect(link.linkType).toBe(c.link_type);
      expect(link.extraAis).toEqual(c.extra_ais);
    }
  });
});
