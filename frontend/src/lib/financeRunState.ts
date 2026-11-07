type FinanceState = { status: string; stalled?: boolean; retry_after?: string | null };

export function financeRunIsStopped(run: FinanceState): boolean {
  return new Set(['completed', 'failed', 'cancelled', 'canceled', 'blocked', 'paused', 'needs_attention']).has(run.status);
}

export function financeRunCanRetry(run: FinanceState, now = Date.now()): boolean {
  if (!['failed', 'blocked'].includes(run.status) && !run.stalled) return false;
  if (run.retry_after) {
    const due = Date.parse(run.retry_after);
    if (!Number.isFinite(due) || due > now) return false;
  }
  return true;
}
