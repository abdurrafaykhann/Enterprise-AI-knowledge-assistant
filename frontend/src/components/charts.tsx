import { ReactNode, useId, useState } from "react";

/* Chart building blocks. Specs (see dataviz skill): thin marks, 4px rounded data ends anchored to the
   baseline, 2px surface gap between stacked fills, hairline grid, muted axis text, a legend for
   2+ series, a hover tooltip per column, keyboard focus, and a table view for every chart. */

export type Series = { key: string; label: string; color: string; glyph?: string };

const niceMax = (v: number) => {
  if (v <= 4) return 4;
  const pow = 10 ** Math.floor(Math.log10(v));
  const n = v / pow;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * pow;
};

export function ChartCard({
  title,
  subtitle,
  table,
  children,
  legend,
}: {
  title: string;
  subtitle?: string;
  table: { head: string[]; rows: (string | number)[][] };
  children: ReactNode;
  legend?: Series[];
}) {
  const [asTable, setAsTable] = useState(false);
  return (
    <section className="viz">
      <header>
        <div>
          <h3>{title}</h3>
          {subtitle && <p>{subtitle}</p>}
        </div>
        <button className="ghost small" aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
          {asTable ? "Show chart" : "View as table"}
        </button>
      </header>
      {legend && legend.length > 1 && (
        <ul className="legend" aria-label="Legend">
          {legend.map((s) => (
            <li key={s.key}>
              <i style={{ background: s.color }} aria-hidden />
              {s.glyph && <span aria-hidden>{s.glyph}</span>}
              {s.label}
            </li>
          ))}
        </ul>
      )}
      {asTable ? (
        <div className="viz-table">
          <table>
            <thead>
              <tr>{table.head.map((h) => <th key={h}>{h}</th>)}</tr>
            </thead>
            <tbody>
              {table.rows.map((r, i) => (
                <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        children
      )}
    </section>
  );
}

/** Vertical stacked bars over time (one column per day). */
export function StackedBars({
  data,
  series,
  label,
  height = 190,
}: {
  data: { day: string; [k: string]: number | string }[];
  series: Series[];
  label: string;
  height?: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const id = useId();
  const W = 640;
  const pad = { l: 34, r: 8, t: 10, b: 24 };
  const totals = data.map((d) => series.reduce((a, s) => a + Number(d[s.key] ?? 0), 0));
  const max = niceMax(Math.max(0, ...totals));
  const innerW = W - pad.l - pad.r;
  const innerH = height - pad.t - pad.b;
  const slot = innerW / Math.max(data.length, 1);
  const barW = Math.min(18, slot * 0.6);
  const y = (v: number) => pad.t + innerH - (v / max) * innerH;
  const ticks = [0, max / 2, max];
  const every = Math.ceil(data.length / 7);
  const empty = totals.every((t) => t === 0);

  return (
    <div className="viz-plot">
      <svg viewBox={`0 0 ${W} ${height}`} role="img" aria-labelledby={`${id}-t`} onMouseLeave={() => setHover(null)}>
        <title id={`${id}-t`}>{label}</title>
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid" x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} />
            <text className="axis" x={pad.l - 6} y={y(t) + 4} textAnchor="end">{Math.round(t)}</text>
          </g>
        ))}
        {data.map((d, i) => {
          const cx = pad.l + slot * i + slot / 2;
          let acc = 0;
          const segs = series.filter((s) => Number(d[s.key] ?? 0) > 0);
          return (
            <g key={d.day}>
              {hover === i && <rect className="cross" x={cx - slot / 2} y={pad.t} width={slot} height={innerH} />}
              {segs.map((s, k) => {
                const v = Number(d[s.key]);
                const top = y(acc + v);
                const h = y(acc) - top;
                acc += v;
                const isTop = k === segs.length - 1;
                const gap = k === 0 ? 0 : 2; // 2px surface gap between stacked fills
                const r = isTop ? Math.min(4, barW / 2, h) : 0;
                const x0 = cx - barW / 2, x1 = cx + barW / 2;
                const yb = top + h - gap;
                const yt = top;
                if (yb - yt <= 0) return null;
                const path = r
                  ? `M${x0},${yb} V${yt + r} Q${x0},${yt} ${x0 + r},${yt} H${x1 - r} Q${x1},${yt} ${x1},${yt + r} V${yb} Z`
                  : `M${x0},${yb} V${yt} H${x1} V${yb} Z`;
                return <path key={s.key} d={path} fill={s.color} />;
              })}
              <rect
                x={cx - slot / 2} y={pad.t} width={slot} height={innerH + 18} fill="transparent" tabIndex={0}
                aria-label={`${d.day}: ${series.map((s) => `${s.label} ${d[s.key] ?? 0}`).join(", ")}`}
                onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
              />
              {i % every === 0 && (
                <text className="axis" x={cx} y={height - 6} textAnchor="middle">{String(d.day).slice(5)}</text>
              )}
            </g>
          );
        })}
        <line className="base" x1={pad.l} x2={W - pad.r} y1={y(0)} y2={y(0)} />
        {empty && <text className="axis" x={W / 2} y={height / 2} textAnchor="middle">No activity in this period</text>}
      </svg>
      {hover !== null && (
        <div className="tip" style={{ left: `${((pad.l + slot * hover + slot / 2) / W) * 100}%` }} role="status">
          <strong>{data[hover].day}</strong>
          {series.map((s) => (
            <div key={s.key}><i style={{ background: s.color }} />{s.label}<b>{Number(data[hover][s.key] ?? 0)}</b></div>
          ))}
        </div>
      )}
    </div>
  );
}

/** Horizontal bars for ranked categories. Direct value labels (few bars, so every one is labeled). */
export function HBars({ items, color, unit = "" }: { items: { label: string; value: number }[]; color: string; unit?: string }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  if (items.length === 0) return <p className="muted small pad">Nothing to show yet.</p>;
  return (
    <ul className="hbars">
      {items.map((i) => (
        <li key={i.label} title={`${i.label}: ${i.value}${unit}`}>
          <span className="lab">{i.label}</span>
          <span className="track"><span style={{ width: `${(i.value / max) * 100}%`, background: color }} /></span>
          <b>{i.value}{unit}</b>
        </li>
      ))}
    </ul>
  );
}

/** One horizontal stacked bar split into labeled segments (e.g. documents by processing state). */
export function SegmentBar({ segments }: { segments: (Series & { value: number })[] }) {
  const total = segments.reduce((a, s) => a + s.value, 0);
  if (total === 0) return <p className="muted small pad">No documents yet.</p>;
  return (
    <div>
      <div className="segbar" role="img" aria-label={segments.map((s) => `${s.label} ${s.value}`).join(", ")}>
        {segments.filter((s) => s.value > 0).map((s) => (
          <span key={s.key} style={{ flex: s.value, background: s.color }} title={`${s.label}: ${s.value}`} />
        ))}
      </div>
      <ul className="segkey">
        {segments.map((s) => (
          <li key={s.key} className={s.value === 0 ? "zero" : ""}>
            <i style={{ background: s.color }} aria-hidden />{s.glyph && <span aria-hidden>{s.glyph}</span>}{s.label} <b>{s.value}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Meter({ label, used, limit, unit }: { label: string; used: number; limit: number; unit: string }) {
  const pct = limit ? Math.min(100, (used / limit) * 100) : 0;
  const hot = pct >= 90;
  return (
    <div className="meter">
      <div><span>{label}</span><b>{used}{unit} of {limit}{unit}{hot ? " · nearly full" : ""}</b></div>
      <div className="track"><span style={{ width: `${pct}%` }} className={hot ? "hot" : ""} /></div>
    </div>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="stat">
      <span>{label}</span>
      <strong>{value}</strong>
      {hint && <small>{hint}</small>}
    </div>
  );
}
