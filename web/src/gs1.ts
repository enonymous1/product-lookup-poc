/**
 * GS1 identity layer — TypeScript mirror of `src/product_lookup/gs1.py`.
 * Keep the two in sync: same check-digit math, same GTIN-14 rule,
 * same Digital Link grammar. Tests in gs1.test.ts mirror test_gs1.py.
 */

export type GtinFormat = "EAN-8" | "UPC-A" | "EAN-13" | "GTIN-14" | "";

export function digitsOnly(value: string): string {
  return value.replace(/[^0-9]/g, "");
}

export function gs1CheckDigit(payload: string): string {
  if (!payload || !/^[0-9]+$/.test(payload)) {
    throw new Error(`check-digit payload must be digits: ${payload}`);
  }
  let total = 0;
  const reversed = [...payload].reverse();
  reversed.forEach((ch, i) => {
    total += Number(ch) * (i % 2 === 0 ? 3 : 1);
  });
  return String((10 - (total % 10)) % 10);
}

export function isValidGtin(code: string): boolean {
  const digits = digitsOnly(code);
  if (![8, 12, 13, 14].includes(digits.length)) return false;
  return gs1CheckDigit(digits.slice(0, -1)) === digits.slice(-1);
}

export function gtinFormat(code: string): GtinFormat {
  const digits = digitsOnly(code);
  if (!isValidGtin(digits)) return "";
  const map: Record<number, GtinFormat> = {
    8: "EAN-8",
    12: "UPC-A",
    13: "EAN-13",
    14: "GTIN-14",
  };
  return map[digits.length] ?? "";
}

export function toGtin14(code: string): string {
  let digits = digitsOnly(code);
  if (!digits) return "";
  if (digits.length === 11) {
    // Check digit stripped upstream — reconstruct it first.
    digits = digits + gs1CheckDigit(digits);
  }
  if (!isValidGtin(digits)) return "";
  return digits.padStart(14, "0");
}

export function yymmddToIso(value: string): string {
  if (value.length !== 6 || !/^[0-9]{6}$/.test(value)) return value;
  const year = 2000 + Number(value.slice(0, 2));
  const month = Number(value.slice(2, 4));
  const day = Number(value.slice(4, 6));
  if (month < 1 || month > 12) return value;
  if (day === 0) return `${year}-${String(month).padStart(2, "0")} (end of month)`;
  // JS Date rolls Feb 30 over to Mar 2 instead of rejecting it, so
  // verify the round-trip: a day that cannot exist stays raw.
  const parsed = new Date(year, month - 1, day);
  if (
    parsed.getFullYear() !== year ||
    parsed.getMonth() !== month - 1 ||
    parsed.getDate() !== day
  ) {
    return value;
  }
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

export interface DigitalLink {
  domain: string;
  gtin14: string;
  batchLot: string;
  serial: string;
  expiry: string;
  bestBefore: string;
  production: string;
  linkType: string;
  extraAis: Record<string, string>;
}

export function parseDigitalLink(uri: string): DigitalLink {
  const text = uri.trim();
  let parsed: URL;
  try {
    parsed = new URL(text);
  } catch {
    throw new Error(`not an http(s) Digital Link URI: ${uri}`);
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error(`not an http(s) Digital Link URI: ${uri}`);
  }
  const segments = parsed.pathname.split("/").filter(Boolean);
  if (segments.length % 2 !== 0) {
    throw new Error(`Digital Link path has an unpaired segment: ${uri}`);
  }
  const pathAis: Record<string, string> = {};
  for (let i = 0; i < segments.length; i += 2) {
    const ai = segments[i] as string;
    pathAis[ai] = decodeURIComponent(segments[i + 1] as string);
  }
  const queryAis: Record<string, string> = {};
  // Repeated query keys keep the FIRST value — the Python side does
  // the same (parse_qs takes v[0]); the conformance fixture pins it.
  parsed.searchParams.forEach((value, key) => {
    if (!(key in queryAis)) queryAis[key] = value;
  });
  const linkType = queryAis["linkType"] ?? "";
  delete queryAis["linkType"];

  const ais: Record<string, string> = { ...queryAis, ...pathAis };
  const gtinRaw = ais["01"] ?? "";
  delete ais["01"];
  const gtin14 = toGtin14(gtinRaw);
  if (!gtin14) {
    throw new Error(`Digital Link has no valid GTIN (AI 01): ${uri}`);
  }
  const take = (ai: string): string => {
    const value = ais[ai] ?? "";
    delete ais[ai];
    return value;
  };
  return {
    domain: parsed.host,
    gtin14,
    batchLot: take("10"),
    serial: take("21"),
    expiry: take("17"),
    bestBefore: take("15"),
    production: take("11"),
    linkType,
    extraAis: { ...ais },
  };
}

export interface BuildLinkOptions {
  batchLot?: string;
  serial?: string;
  expiry?: string;
  bestBefore?: string;
  production?: string;
  extraAis?: Record<string, string>;
  linkType?: string;
}

/** encodeURIComponent leaves !'()* bare; Python's quote(safe='') /
 * urlencode percent-encodes them, so encode them here too — the
 * conformance fixture pins the exact bytes. */
function encodeStrict(value: string): string {
  return encodeURIComponent(value).replace(/[!'()*]/g, (ch) =>
    `%${ch.charCodeAt(0).toString(16).toUpperCase()}`,
  );
}

export function buildDigitalLink(
  domain: string,
  gtin14: string,
  options: BuildLinkOptions = {},
): string {
  const cleanDomain = domain.trim().replace(/\/+$/, "");
  if (!cleanDomain) throw new Error("Digital Link needs a resolver domain");
  const canonical = toGtin14(gtin14);
  if (!canonical) {
    throw new Error(`cannot build a Digital Link from invalid GTIN: ${gtin14}`);
  }
  let uri = `https://${cleanDomain}/01/${canonical}`;
  for (const [ai, value] of [
    ["10", options.batchLot ?? ""],
    ["21", options.serial ?? ""],
  ] as const) {
    if (value) uri += `/${ai}/${encodeStrict(value)}`;
  }
  const query = new URLSearchParams();
  for (const [ai, value] of [
    ["17", options.expiry ?? ""],
    ["15", options.bestBefore ?? ""],
    ["11", options.production ?? ""],
  ] as const) {
    if (value) query.set(ai, value);
  }
  for (const [ai, value] of Object.entries(options.extraAis ?? {})) {
    if (value) query.set(ai, value);
  }
  if (options.linkType) query.set("linkType", options.linkType);
  // URLSearchParams leaves !'()* bare in the query too.
  const qs = query.toString().replace(/[!'()*]/g, (ch) =>
    `%${ch.charCodeAt(0).toString(16).toUpperCase()}`,
  );
  return qs ? `${uri}?${qs}` : uri;
}
