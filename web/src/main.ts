import { SAMPLE_CODES, SAMPLE_JSONLD, SAMPLE_PRODUCT, SCHEMA_FIELDS, TIMELINE } from "./data";
import {
  buildDigitalLink,
  gtinFormat,
  isValidGtin,
  parseDigitalLink,
  toGtin14,
  yymmddToIso,
} from "./gs1";
import "./style.css";

function el<T extends HTMLElement>(id: string): T {
  const node = document.getElementById(id);
  if (!node) throw new Error(`missing element #${id}`);
  return node as T;
}

function esc(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* --- Timeline ------------------------------------------------------- */

function renderTimeline(): void {
  el("timeline").innerHTML =
    TIMELINE.map(
      (event) => `
    <div class="time-label tag-${event.tag}"><span>${esc(event.year)}</span></div>
    <div class="timeline-entry tag-${event.tag}">
      <span class="timeline-icon" aria-hidden="true"></span>
      <article class="timeline-item">
        <h3 class="timeline-header">${esc(event.title)}</h3>
        <div class="timeline-body"><p>${esc(event.text)}</p></div>
        <div class="timeline-footer"><span class="tag">${esc(event.tag)}</span></div>
      </article>
    </div>`,
    ).join("") +
    `<div class="timeline-entry timeline-end"><span class="timeline-icon timeline-icon-end" aria-hidden="true"></span></div>`;
}

/* --- Schema table ---------------------------------------------------- */

function renderSchema(): void {
  el("schema-body").innerHTML = SCHEMA_FIELDS.map(
    (f) => `
    <tr>
      <td><code>${esc(f.field)}</code></td>
      <td><span class="layer layer-${f.layer}">${esc(f.layer)}</span></td>
      <td><code>${esc(f.type)}</code></td>
      <td>${esc(f.text)}</td>
    </tr>`,
  ).join("");
  el("sample-product").textContent = JSON.stringify(SAMPLE_PRODUCT, null, 2);
  el("sample-jsonld").textContent = JSON.stringify(SAMPLE_JSONLD, null, 2);
}

/* --- Live Digital Link demo ------------------------------------------ */

interface DemoRow {
  label: string;
  value: string;
}

function demoRowsForBarcode(code: string): DemoRow[] {
  const gtin14 = toGtin14(code);
  const rows: DemoRow[] = [
    { label: "Valid GTIN", value: isValidGtin(code) ? "yes" : "no" },
    { label: "Format", value: gtinFormat(code) || "—" },
    { label: "GTIN-14 (canonical key)", value: gtin14 || "—" },
  ];
  if (gtin14) {
    rows.push({
      label: "Digital Link (id.example.com)",
      value: buildDigitalLink("id.example.com", gtin14),
    });
    rows.push({
      label: "Digital Link (with batch + expiry)",
      value: buildDigitalLink("id.example.com", gtin14, {
        batchLot: "LOT42",
        expiry: "271231",
      }),
    });
  }
  return rows;
}

function demoRowsForLink(uri: string): DemoRow[] {
  const link = parseDigitalLink(uri);
  const rows: DemoRow[] = [
    { label: "Resolver domain", value: link.domain },
    { label: "GTIN-14 (canonical key)", value: link.gtin14 },
    { label: "Batch / lot (AI 10)", value: link.batchLot || "—" },
    { label: "Serial (AI 21)", value: link.serial || "—" },
    {
      label: "Expiry (AI 17)",
      value: link.expiry ? `${link.expiry} → ${yymmddToIso(link.expiry)}` : "—",
    },
    { label: "Best-before (AI 15)", value: link.bestBefore || "—" },
    { label: "Production (AI 11)", value: link.production || "—" },
    { label: "Link type", value: link.linkType || "—" },
  ];
  for (const [ai, value] of Object.entries(link.extraAis)) {
    rows.push({ label: `AI ${ai} (other)`, value });
  }
  rows.push({
    label: "Note",
    value: "The GTIN is the key. The domain is just where it resolves — change the domain and the link changes, the product does not.",
  });
  return rows;
}

function renderDemoRows(rows: DemoRow[]): void {
  el("demo-output").innerHTML = rows
    .map(
      (row) => `
      <div class="demo-row">
        <dt>${esc(row.label)}</dt>
        <dd><code>${esc(row.value)}</code></dd>
      </div>`,
    )
    .join("");
}

function runDemo(): void {
  const input = el<HTMLInputElement>("demo-input").value.trim();
  const output = el("demo-output");
  const error = el("demo-error");
  error.textContent = "";
  if (!input) {
    output.innerHTML = "<p class=\"muted\">Paste a barcode or a Digital Link URI above.</p>";
    return;
  }
  try {
    const rows = input.startsWith("http://") || input.startsWith("https://")
      ? demoRowsForLink(input)
      : demoRowsForBarcode(input);
    renderDemoRows(rows);
  } catch (err) {
    output.innerHTML = "";
    error.textContent = err instanceof Error ? err.message : String(err);
  }
}

function wireDemo(): void {
  el<HTMLButtonElement>("demo-run").addEventListener("click", runDemo);
  el<HTMLInputElement>("demo-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") runDemo();
  });
  const samples = el("demo-samples");
  samples.innerHTML = SAMPLE_CODES.map(
    (sample, i) => `
      <button type="button" class="chip" data-sample="${i}">${esc(sample.label)}</button>`,
  ).join("");
  samples.addEventListener("click", (event) => {
    const target = (event.target as HTMLElement).closest("[data-sample]");
    if (!target) return;
    const sample = SAMPLE_CODES[Number(target.getAttribute("data-sample"))];
    if (!sample) return;
    el<HTMLInputElement>("demo-input").value = sample.value;
    runDemo();
  });
  el<HTMLInputElement>("demo-input").value = SAMPLE_CODES[0]?.value ?? "";
  runDemo();
}

function wireCopyButtons(): void {
  document.querySelectorAll<HTMLButtonElement>("[data-copy]").forEach((button) => {
    button.addEventListener("click", () => {
      const target = document.getElementById(button.dataset.copy ?? "");
      if (!target) return;
      const text = target.textContent ?? "";
      const done = (): void => {
        const label = button.textContent;
        button.textContent = "Copied";
        window.setTimeout(() => {
          button.textContent = label;
        }, 1500);
      };
      if (navigator.clipboard?.writeText) {
        navigator.clipboard.writeText(text).then(done, () => fallbackCopy(target, done));
      } else {
        fallbackCopy(target, done);
      }
    });
  });
}

function fallbackCopy(target: HTMLElement, done: () => void): void {
  // Clipboard API unavailable (non-secure context): select + execCommand.
  const range = document.createRange();
  range.selectNodeContents(target);
  const selection = window.getSelection();
  selection?.removeAllRanges();
  selection?.addRange(range);
  document.execCommand("copy");
  selection?.removeAllRanges();
  done();
}

renderTimeline();
renderSchema();
wireDemo();
wireCopyButtons();
