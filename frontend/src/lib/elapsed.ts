// Time limits for a parse, shown while it runs. No relative imports, so
// `node --test` can load this file directly.

/** Every parser stops at this limit (backend PARSE_TIME_LIMIT_SECONDS = 600). */
export const PARSE_TIME_LIMIT_MINUTES = 10

/** After this long a running parse shows SLOW_PARSE_NOTE. */
export const SLOW_PARSE_SECONDS = 120

export const SLOW_PARSE_NOTE =
  'Still parsing after 2 minutes. Scanned pages need OCR, which is slow on a CPU. '
  + `Every parser stops at ${PARSE_TIME_LIMIT_MINUTES} minutes; Docling keeps the pages it finished.`

/** e.g. 42 → "0:42", 725 → "12:05". */
export function formatElapsed(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds))
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}
