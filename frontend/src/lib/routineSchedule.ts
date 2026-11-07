/** Require explicit timezone rather than interpreting a user's local clock silently. */
export function validRunOnceTime(value: string, now = Date.now()): boolean {
  if (!value.trim()) return true;
  const time = value.trim();
  return /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/i.test(time)
    && Number.isFinite(Date.parse(time)) && Date.parse(time) > now;
}
