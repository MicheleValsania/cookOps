/** CSV for spreadsheets set to French: ";" separator, every cell quoted. */
export function csvText(headers: string[], rows: string[][]): string {
  const cell = (value: string) => `"${String(value ?? "").replace(/"/g, '""')}"`;
  return [headers.map(cell).join(";"), ...rows.map((row) => row.map(cell).join(";"))].join("\n");
}

/** Downloads a CSV file built from a table. */
export function downloadCsv(filename: string, headers: string[], rows: string[][]) {
  const blob = new Blob([csvText(headers, rows)], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
