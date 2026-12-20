/** Date as YYYY-MM-DD in the browser's time zone (toISOString would give the UTC day, wrong after midnight). */
export function localIsoDate(date: Date = new Date()): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/**
 * Date ranges: the end follows the start. Choosing a start after the end moves the end to the start;
 * choosing an end before the start moves the start to the end. ISO dates compare as strings.
 */
export function changeRangeStart(value: string, end: string, setStart: (v: string) => void, setEnd: (v: string) => void) {
  setStart(value);
  if (value && end && end < value) setEnd(value);
}

export function changeRangeEnd(value: string, start: string, setStart: (v: string) => void, setEnd: (v: string) => void) {
  setEnd(value);
  if (value && start && value < start) setStart(value);
}

/** Every day from start to end (YYYY-MM-DD, both included); empty when the range is invalid. */
export function listIsoDatesBetween(startIso: string, endIso: string): string[] {
  if (!startIso || !endIso) return [];
  const start = new Date(`${startIso}T00:00:00`);
  const end = new Date(`${endIso}T00:00:00`);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || start > end) return [];
  const dates: string[] = [];
  const cursor = new Date(start.getTime());
  while (cursor <= end) {
    const year = cursor.getFullYear();
    const month = String(cursor.getMonth() + 1).padStart(2, "0");
    const day = String(cursor.getDate()).padStart(2, "0");
    dates.push(`${year}-${month}-${day}`);
    cursor.setDate(cursor.getDate() + 1);
  }
  return dates;
}
