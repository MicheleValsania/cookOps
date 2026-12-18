/** Date as YYYY-MM-DD in the browser's time zone (toISOString would give the UTC day, wrong after midnight). */
export function localIsoDate(date: Date = new Date()): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}
