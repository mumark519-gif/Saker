/** Pictures, charts and big numbers on a slide. The server draws the same in app/services/slide_parts.py. */
export type Chart = { type: "bar" | "line" | "pie"; data: string };
export const PALETTE = ["#20b486", "#5b8def", "#e8a33d", "#d9677b", "#9b7fe0", "#4fbfbf"];

function splitCsv(line: string): string[] {
  const out: string[] = [];
  let cur = "", quoted = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') { if (quoted && line[i + 1] === '"') { cur += '"'; i++; } else quoted = !quoted; }
    else if (ch === "," && !quoted) { out.push(cur); cur = ""; }
    else cur += ch;
  }
  out.push(cur);
  return out;
}

export function parseChart(chart: Chart): { labels: string[]; series: { name: string; values: number[] }[] } {
  const rows = chart.data.split(/\r?\n/).map(splitCsv).filter(r => r.some(c => c.trim()));
  if (!rows.length) return { labels: [], series: [] };
  const [header, ...body] = rows;
  const data = body.slice(0, 12);
  const names = header.slice(1, 5).map((h, n) => h.trim() || `Series ${n + 1}`);
  const num = (cell?: string) => { const v = parseFloat((cell ?? "").replace(/[^0-9.-]/g, "")); return Number.isFinite(v) ? v : 0; };
  return {
    labels: data.map(r => (r[0] ?? "").trim()),
    series: (names.length ? names : ["Value"]).map((name, n) => ({ name, values: data.map(r => num(r[n + 1])) })),
  };
}

export function stats(body: string): { value: string; label: string }[] {
  return body.split(/\r?\n/).map(l => l.trim().replace(/^[-*•]\s*/, "")).filter(Boolean).slice(0, 4).map(l => {
    const at = l.indexOf("|");
    return at < 0 ? { value: l, label: "" } : { value: l.slice(0, at).trim(), label: l.slice(at + 1).trim() };
  });
}

function short(v: number): string {
  for (const [size, s] of [[1e9, "B"], [1e6, "M"], [1e3, "K"]] as const) if (Math.abs(v) >= size) return `${+(v / size).toFixed(1)}${s}`;
  return Number.isInteger(v) ? String(v) : v.toFixed(1);
}

export function ChartView({ chart, dark }: { chart: Chart; dark: boolean }) {
  const { labels, series } = parseChart(chart);
  if (!labels.length) return null;
  const ink = dark ? "#f2f0ea" : "#1f1e1d", muted = dark ? "#b9b6ae" : "#6b6963", grid = dark ? "#3a3936" : "#e3e1da";
  const W = 640, H = 340, padL = 46, padB = 40, padT = 16;
  if (chart.type === "pie") {
    const values = series[0].values.map(v => Math.max(0, v));
    const total = values.reduce((a, b) => a + b, 0) || 1;
    let angle = -Math.PI / 2;
    const cx = 170, cy = H / 2, r = 140;
    return (
      <svg viewBox={`0 0 ${W} ${H}`} className="sk-chart" role="img" aria-label="Pie chart">
        {values.map((v, n) => {
          const sweep = (v / total) * Math.PI * 2;
          const a0 = angle; angle += sweep;
          const color = PALETTE[n % PALETTE.length];
          if (sweep >= Math.PI * 2 - 1e-6) return <circle key={n} cx={cx} cy={cy} r={r} fill={color} />;
          const [x1, y1, x2, y2] = [cx + r * Math.cos(a0), cy + r * Math.sin(a0), cx + r * Math.cos(angle), cy + r * Math.sin(angle)];
          return <path key={n} d={`M${cx},${cy} L${x1},${y1} A${r},${r} 0 ${sweep > Math.PI ? 1 : 0} 1 ${x2},${y2} Z`} fill={color} />;
        })}
        {values.map((v, n) => (
          <g key={`l${n}`}>
            <rect x={350} y={40 + n * 26} width={14} height={14} rx={3} fill={PALETTE[n % PALETTE.length]} />
            <text x={372} y={52 + n * 26} fill={ink} fontSize={13}>{labels[n]} <tspan fill={muted}>{Math.round((v / total) * 100)}%</tspan></text>
          </g>
        ))}
      </svg>
    );
  }
  const top = Math.max(0, ...series.flatMap(s => s.values)) || 1;
  const plotW = W - padL - 10, plotH = H - padB - padT - (series.length > 1 ? 22 : 0), y0 = padT + plotH;
  const group = plotW / labels.length;
  const y = (v: number) => y0 - (plotH * Math.max(v, 0)) / top;
  let legendX = padL;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="sk-chart" role="img" aria-label={`${chart.type === "line" ? "Line" : "Bar"} chart`} fontSize={13}>
      {[0, 1, 2, 3, 4].map(s => (
        <g key={s}>
          <line x1={padL} x2={W - 10} y1={y0 - (plotH * s) / 4} y2={y0 - (plotH * s) / 4} stroke={grid} />
          <text x={padL - 8} y={y0 - (plotH * s) / 4 + 4} fill={muted} textAnchor="end">{short((top * s) / 4)}</text>
        </g>
      ))}
      {labels.map((l, n) => <text key={n} x={padL + group * (n + 0.5)} y={y0 + 22} fill={muted} textAnchor="middle">{l.slice(0, 14)}</text>)}
      {series.map((s, si) => {
        const color = PALETTE[si % PALETTE.length];
        if (chart.type === "line") {
          return (
            <g key={si}>
              <polyline points={s.values.map((v, n) => `${padL + group * (n + 0.5)},${y(v)}`).join(" ")} fill="none" stroke={color} strokeWidth={3} strokeLinejoin="round" />
              {s.values.map((v, n) => <circle key={n} cx={padL + group * (n + 0.5)} cy={y(v)} r={4} fill={color} />)}
            </g>
          );
        }
        const bar = (group * 0.7) / series.length;
        return <g key={si}>{s.values.map((v, n) => <rect key={n} x={padL + group * n + group * 0.15 + bar * si} y={y(v)} width={Math.max(bar - 2, 1)} height={y0 - y(v)} rx={3} fill={color} />)}</g>;
      })}
      {series.length > 1 && series.map((s, si) => {
        const x = legendX; legendX += 30 + 8 * s.name.length;
        return <g key={`k${si}`}><rect x={x} y={H - 16} width={12} height={12} rx={3} fill={PALETTE[si % PALETTE.length]} /><text x={x + 18} y={H - 6} fill={ink}>{s.name}</text></g>;
      })}
    </svg>
  );
}
