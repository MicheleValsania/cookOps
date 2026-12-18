import { escapeHtml } from "./text";

/** Base style of printed tables (A4 portrait unless `css` says otherwise). */
const TABLE_CSS = `
  body { font-family: Arial, sans-serif; padding: 16px; color: #111827; }
  h1 { font-size: 20px; margin: 0 0 6px; }
  p { margin: 0 0 10px; color: #475569; font-size: 13px; }
  table { width: 100%; border-collapse: collapse; margin-top: 8px; }
  th, td { border: 1px solid #cbd5e1; padding: 8px; font-size: 12px; text-align: left; }
  th { background: #eef5df; }
`;

export type PrintTable = {
  title: string;
  /** Line under the title, e.g. "Jardin des Pins | 2026-12-18". */
  subtitle: string;
  headers: string[];
  rows: string[][];
  /** Replaces the base style. */
  css?: string;
};

export function tableHtml({ title, subtitle, headers, rows, css = TABLE_CSS }: PrintTable): string {
  const head = headers.map((h) => `<th>${escapeHtml(h)}</th>`).join("");
  const body = rows.map((cells) => `<tr>${cells.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("");
  return `<!doctype html><html><head><meta charset="utf-8"/><title>${escapeHtml(title)}</title>
    <style>${css}</style></head><body>
    <h1>${escapeHtml(title)}</h1>
    <p>${escapeHtml(subtitle)}</p>
    <table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></body></html>`;
}

/**
 * Prints an HTML document through a hidden frame (the browser's print dialog, where "Save as PDF" is offered).
 * Returns false when the browser does not give access to the frame.
 */
export function printHtml(html: string): boolean {
  const iframe = document.createElement("iframe");
  iframe.style.position = "fixed";
  iframe.style.right = "0";
  iframe.style.bottom = "0";
  iframe.style.width = "0";
  iframe.style.height = "0";
  iframe.style.border = "0";
  document.body.appendChild(iframe);

  const doc = iframe.contentDocument || iframe.contentWindow?.document;
  if (!doc || !iframe.contentWindow) {
    document.body.removeChild(iframe);
    return false;
  }
  doc.open();
  doc.write(html);
  doc.close();
  iframe.contentWindow.focus();
  iframe.contentWindow.print();
  window.setTimeout(() => {
    if (iframe.parentNode) iframe.parentNode.removeChild(iframe);
  }, 1000);
  return true;
}
