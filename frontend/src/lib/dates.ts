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
