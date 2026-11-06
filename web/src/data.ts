/**
 * Content for the frontend. Timeline events are drawn from the
 * research dossier supplied with the project
 * (UPC_And_GS1_History_Report). Specific figures in that dossier —
 * settlement amounts, fee tiers, API prices — are presented there
 * with its own citations and are NOT repeated here as standalone
 * facts; verify them against the cited sources before citing.
 */

export interface TimelineEvent {
  year: string;
  title: string;
  text: string;
  tag: "standard" | "legal" | "open-data" | "lock-in" | "poc";
}

export const TIMELINE: TimelineEvent[] = [
  {
    year: "1973",
    title: "UPC recommended",
    text: "The Uniform Grocery Code Council recommends the Universal Product Code, designed by IBM engineer George Laurer — a machine-readable number to speed up grocery checkout.",
    tag: "standard",
  },
  {
    year: "1974",
    title: "First UPC scan",
    text: "A pack of Wrigley's Juicy Fruit gum is scanned at a Marsh supermarket in Troy, Ohio. The barcode stops being an idea and starts being infrastructure.",
    tag: "standard",
  },
  {
    year: "1977",
    title: "EAN International",
    text: "A compatible numbering system is established for markets outside North America. The identifier is now global, and so is the body that controls it.",
    tag: "standard",
  },
  {
    year: "1984",
    title: "UPCC becomes the UCC",
    text: "The council rebrands as the Uniform Code Council, aligning with broader electronic data interchange standards between warehouses and grocers.",
    tag: "standard",
  },
  {
    year: "2002",
    title: "Renewal fees — and the lawsuit",
    text: "The UCC moves from a one-time prefix fee to recurring renewals, applied retroactively. According to the research dossier, legacy members sued in Washington State, and the settlement grandfathered pre-August-2002 prefixes — the dispute behind the secondary barcode market. Verify against the cited sources before quoting it as fact.",
    tag: "legal",
  },
  {
    year: "2005",
    title: "UCC + EAN merge into GS1",
    text: "Global identifier issuance consolidates into a single standards organisation: GS1, with 111 member organisations.",
    tag: "standard",
  },
  {
    year: "2008",
    title: "Amazon mandates UPCs",
    text: "Amazon requires valid UPCs for listings and cross-checks them against GS1's registry. A grandfathered barcode that names the wrong prefix owner can get its listing suppressed — which the research dossier frames as the registry becoming an enforcement mechanism, not just a directory.",
    tag: "lock-in",
  },
  {
    year: "2012",
    title: "Open Food Facts founded",
    text: "A focused, crowdsourced food database under the Open Database License. It succeeds where universal databases failed: a narrow use case (food labels), gamified contribution, and a licence that blocks corporate co-option.",
    tag: "open-data",
  },
  {
    year: "2014–2020",
    title: "The universal databases collapse",
    text: "Product Open Data stalls; Datakick shuts down in 2020. Server costs, data pollution, and no B2B incentive kill the 'Wikipedia for products' — the exact failure modes this POC is designed not to repeat.",
    tag: "open-data",
  },
  {
    year: "2023",
    title: "GEPIR becomes Verified by GS1",
    text: "The public prefix registry is replaced by a gated one. Bulk validation needs a paid API subscription, and its terms prohibit extracting data to build a competing registry.",
    tag: "lock-in",
  },
  {
    year: "2025",
    title: "Brocade.io archived",
    text: "The last federated open-GTIN attempt is archived by its maintainer. The universal open database, as a project shape, has now failed three times.",
    tag: "open-data",
  },
  {
    year: "2026",
    title: "GS1 Digital Link 1.7.0",
    text: "The URI syntax for web-resolvable barcodes is ratified. A GTIN becomes part of a URL: https://id.brand.com/01/… — and the question becomes who runs the resolver that URL points at.",
    tag: "standard",
  },
  {
    year: "2027",
    title: "Sunrise 2027",
    text: "Retail POS systems are expected to read 2D Digital Link QR codes. More data per scan — and a new lock-in surface: whoever owns the resolver domain owns every link printed on packaging.",
    tag: "lock-in",
  },
  {
    year: "2026",
    title: "This POC",
    text: "Barcode in, schematized product out — locally, privately, from open dumps first. The GTIN-14 is the key; the Digital Link is derived, never the key; and every ingestion is recorded so the big files can be deleted.",
    tag: "poc",
  },
];

export interface SchemaField {
  field: string;
  layer: "identity" | "metadata" | "provenance";
  type: string;
  text: string;
}

export const SCHEMA_FIELDS: SchemaField[] = [
  { field: "barcode", layer: "identity", type: "string", text: "As supplied by the caller — exactly what was scanned." },
  { field: "barcode_normalized", layer: "identity", type: "string", text: "Digits only, leading zeros stripped. The matcher joins on this." },
  { field: "gtin14", layer: "identity", type: "string", text: "Canonical key: any valid GTIN zero-padded to 14 digits, check digit validated (GS1 Mod-10)." },
  { field: "gtin_format", layer: "identity", type: "EAN-8 | UPC-A | EAN-13 | GTIN-14", text: "Which symbology the scanned code is." },
  { field: "digital_link_uri", layer: "identity", type: "URL | \"\"", text: "Derived from gtin14 + resolver_domain. Never the primary key — a resolver can move, a GTIN cannot." },
  { field: "resolver_domain", layer: "identity", type: "string", text: "Whose resolver the link points at. Recorded separately so vendor lock-in is visible." },
  { field: "batch_lot", layer: "identity", type: "string", text: "AI 10 — batch / lot, a Digital Link key qualifier." },
  { field: "serial_number", layer: "identity", type: "string", text: "AI 21 — serial number, a Digital Link key qualifier." },
  { field: "expiry_date", layer: "identity", type: "string", text: "AI 17 — expiry, YYMMDD as printed." },
  { field: "category", layer: "metadata", type: "string", text: "Product category (a GPC brick code when one is known). Free text for now — no invented taxonomy." },
  { field: "sku", layer: "metadata", type: "string", text: "Stock Keeping Unit. Seller-specific, never a key." },
  { field: "mpn", layer: "metadata", type: "string", text: "Manufacturer Part Number — manufacturer-scoped, a secondary identifier." },
  { field: "properties", layer: "metadata", type: "PropertyValue[]", text: "Dynamic layer: Schema.org additionalProperty. Names are canonicalized (aliases collapse to one name); units use UN/CEFACT codes where one exists, unitText only otherwise." },
  { field: "links", layer: "metadata", type: "Link[]", text: "External links as gs1:hasLink: a prefixed linkType (gs1:pip, gs1:instructions, …) plus an http(s) URL. Verify a new term at gs1.org/voc before adopting it." },
  { field: "name", layer: "metadata", type: "string", text: "Product name. Never invented; empty when no source has one." },
  { field: "brand", layer: "metadata", type: "string", text: "Brand name as the source reports it." },
  { field: "description", layer: "metadata", type: "string", text: "Short description, when a source provides one." },
  { field: "image_url", layer: "metadata", type: "URL | \"\"", text: "Remote image, http(s) only." },
  { field: "image_local_path", layer: "metadata", type: "path | \"\"", text: "Downloaded copy under data/images/, named by barcode + URL hash." },
  { field: "source", layer: "provenance", type: "string", text: "Which source answered: opf_dump, usda, openfoodfacts, generic_web, goupc_bulk." },
  { field: "source_url", layer: "provenance", type: "URL | \"\"", text: "Where the record came from, when that is a URL." },
  { field: "confidence", layer: "provenance", type: "0.0 – 1.0", text: "1.0 for an exact barcode hit from a dataset or API; lower for generic-web extraction." },
  { field: "degraded", layer: "provenance", type: "boolean", text: "True when collection was throttled (429 / backoff). A hit rate measured while degraded is not a measurement." },
  { field: "fetched_at", layer: "provenance", type: "ISO timestamp", text: "When the record was produced." },
  { field: "updated_at", layer: "provenance", type: "ISO timestamp", text: "Stamped when an existing row is re-written; equal to fetched_at on first insert." },
];

export const SAMPLE_JSONLD = {
  "@context": ["https://schema.org/", { gs1: "https://gs1.org/voc/" }],
  "@type": ["Product", "gs1:Product"],
  gtin14: "00888462052207",
  sku: "APL-IPH-13-128-BLK",
  name: "Apple iPhone 13 - 128GB Midnight",
  description: "6.1-inch Super Retina XDR display, A15 Bionic chip...",
  brand: { "@type": "Brand", name: "Apple" },
  image: "https://example.com/images/iphone13.jpg",
  category: "Smartphone",
  additionalProperty: [
    { "@type": "PropertyValue", name: "Storage Capacity", value: "128", unitText: "GB" },
    {
      "@type": "PropertyValue",
      name: "Screen Size",
      value: "6.1",
      unitText: "Inches",
      unitCode: "INH",
    },
    { "@type": "PropertyValue", name: "Color", value: "Midnight" },
  ],
  "gs1:hasLink": [
    {
      "@type": "gs1:Link",
      "gs1:linkType": "gs1:instructions",
      url: "https://support.apple.com/manuals/iphone",
    },
    {
      "@type": "gs1:Link",
      "gs1:linkType": "gs1:sustainabilityInfo",
      url: "https://apple.com/environment/reports",
    },
  ],
  metadata: {
    created_at: "2026-11-06T00:00:00Z",
    updated_at: "2026-11-06T00:00:00Z",
    data_source: "user_contribution",
  },
};

export const SAMPLE_PRODUCT = {
  barcode: "3017620422003",
  barcode_normalized: "3017620422003",
  gtin14: "03017620422003",
  gtin_format: "EAN-13",
  digital_link_uri: "",
  resolver_domain: "",
  batch_lot: "",
  serial_number: "",
  expiry_date: "",
  name: "Nutella",
  brand: "Nutella, Ferrero",
  description: "",
  image_url:
    "https://images.openfoodfacts.org/images/products/301/762/042/2003/front_en.879.400.jpg",
  image_local_path: "",
  source: "openfoodfacts",
  source_url: "https://world.openfoodfacts.org/product/3017620422003",
  confidence: 1.0,
  degraded: false,
  fetched_at: "2026-11-06T05:10:46Z",
};

export const SAMPLE_CODES = [
  { label: "Nutella — 3017620422003", value: "3017620422003" },
  { label: "Coca-Cola — 049000050103", value: "049000050103" },
  {
    label: "Nutella Digital Link",
    value: "https://id.brand.com/01/03017620422003/10/LOT42?17=271231",
  },
];
