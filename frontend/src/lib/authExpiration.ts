export function expireCurrentSession(
  requestToken: string | null,
  currentToken: string | null,
  expire: () => void,
): boolean {
  if (!requestToken || requestToken !== currentToken) return false;
  expire();
  return true;
}
