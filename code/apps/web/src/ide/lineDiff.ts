/** Lines [aStart, aEnd) of the old text became lines [bStart, bEnd) of the new one (0-based). */
export type LineHunk = { aStart: number; aEnd: number; bStart: number; bEnd: number };

/** Myers' diff on whole lines. Past `limit` edits it reports the middle as one change rather than taking long. */
export function lineDiff(before: string, after: string, limit = 1500): LineHunk[] {
  const a = before.split(/\r?\n/), b = after.split(/\r?\n/);
  let lead = 0;
  while (lead < a.length && lead < b.length && a[lead] === b[lead]) lead++;
  let tail = 0;
  while (tail < a.length - lead && tail < b.length - lead && a[a.length - 1 - tail] === b[b.length - 1 - tail]) tail++;
  const n = a.length - lead - tail, m = b.length - lead - tail;
  if (!n && !m) return [];
  const whole = [{ aStart: lead, aEnd: lead + n, bStart: lead, bEnd: lead + m }];
  if (!n || !m) return whole;
  const max = Math.min(n + m, limit), off = max + 1;
  const v = new Int32Array(2 * max + 3);
  const trace: Int32Array[] = [];
  let found = -1;
  for (let d = 0; d <= max && found < 0; d++) {
    trace.push(v.slice());
    for (let k = -d; k <= d; k += 2) {
      let x = k === -d || (k !== d && v[off + k - 1] < v[off + k + 1]) ? v[off + k + 1] : v[off + k - 1] + 1;
      let y = x - k;
      while (x < n && y < m && a[lead + x] === b[lead + y]) { x++; y++; }
      v[off + k] = x;
      if (x >= n && y >= m) { found = d; break; }
    }
  }
  if (found < 0) return whole;
  const out: LineHunk[] = [];
  let x = n, y = m;
  for (let d = found; d > 0; d--) {
    const t = trace[d], k = x - y;
    const pk = k === -d || (k !== d && t[off + k - 1] < t[off + k + 1]) ? k + 1 : k - 1;
    const px = t[off + pk], py = px - pk;
    const down = pk === k + 1;
    const h = { aStart: lead + px, aEnd: lead + px + (down ? 0 : 1), bStart: lead + py, bEnd: lead + py + (down ? 1 : 0) };
    const last = out[0];
    if (last && last.aStart === h.aEnd && last.bStart === h.bEnd) { last.aStart = h.aStart; last.bStart = h.bStart; } else out.unshift(h);
    x = px; y = py;
  }
  return out;
}

export type Conflict = { start: number; middle: number; end: number; base?: number; ours: string; theirs: string };
/** Merge conflicts in a file (1-based line numbers of the <<<<<<<, ======= and >>>>>>> lines). */
export function findConflicts(text: string): Conflict[] {
  const out: Conflict[] = [];
  let cur: Partial<Conflict> | null = null;
  text.split(/\r?\n/).forEach((l, i) => {
    if (l.startsWith("<<<<<<< ")) cur = { start: i + 1, ours: l.slice(8) };
    else if (cur && l.startsWith("||||||| ")) cur.base = i + 1;
    else if (cur && !cur.middle && l === "=======") cur.middle = i + 1;
    else if (cur?.middle && l.startsWith(">>>>>>> ")) { out.push({ ...cur, end: i + 1, theirs: l.slice(8) } as Conflict); cur = null; }
  });
  return out;
}
export function resolveConflict(text: string, c: Conflict, keep: "ours" | "theirs" | "both"): string {
  const lines = text.split("\n");
  const ours = lines.slice(c.start, (c.base || c.middle) - 1), theirs = lines.slice(c.middle, c.end - 1);
  lines.splice(c.start - 1, c.end - c.start + 1, ...(keep === "ours" ? ours : keep === "theirs" ? theirs : [...ours, ...theirs]));
  return lines.join("\n");
}
