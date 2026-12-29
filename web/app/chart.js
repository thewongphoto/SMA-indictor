"use client";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import {sameHistory,historyLabel} from "../lib/history-window";
import CompanyLogo from "./company-logo";
import { PLOT, finite, ranges, presetBounds, plottedLines, limits, visibleChange, nearestSession, pinchBounds, dateTicks, fullDate } from "../lib/chart-math";
const format = (value, digits = 2) => finite(value) ? value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits }) : "—";
const PLUS = "M-3-10H3V-3H10V3H3V10H-3V3H-10V-3H-3Z";
function Arrow({ direction }) {
  return <svg className="change-arrow" viewBox="0 0 12 12" aria-hidden="true"><path d={direction < 0 ? "M0 1H12L6 11Z" : direction > 0 ? "M0 11H12L6 1Z" : "M0 5H12V7H0Z"} fill="currentColor" /></svg>;
}
export default function Chart({ chart, quoteStatus }) {
  const count = chart.prices.length;
  const calendarDates = chart.preview ? [] : chart.dates;
  const [range, setRange] = useState("1Y"), [bounds, setBounds] = useState(() => presetBounds(count, calendarDates, "1Y")), [inspect, setInspect] = useState(null);
  const svg = useRef(null), pointers = useRef(new Map()), pinch = useRef(null), pinched = useRef(false);
  const baseRange = useRef("1Y");
  const clip = useId();
  const currentBounds = useRef(bounds); currentBounds.current = bounds;
  const active = chart.result;
  const lines = useMemo(() => plottedLines(chart), [chart]);
  const extrema = useMemo(() => limits(chart.prices, lines, bounds), [chart.prices, lines, bounds]);
  const [start, end] = bounds, lo = Math.max(0, Math.ceil(start)), hi = Math.min(count - 1, Math.floor(end));
  const [low, high] = extrema || [0, 1];
  const x = (index) => PLOT.left + (index - start) / Math.max(1, end - start) * PLOT.width;
  const y = (value) => PLOT.bottom - (value - low) / (high - low) * PLOT.height;
  function preset(value) {
    pointers.current.clear(); pinch.current = null; pinched.current = false;
    baseRange.current = value;
    setRange(value); setInspect(null); setBounds(presetBounds(count, calendarDates, value));
  }
  useEffect(() => { preset("1Y"); }, [chart.security.key, count]);
  const paths = useMemo(() => {
    function path(values) {
      const parts = []; let open = false;
      for (let i = Math.max(0, Math.floor(start)); i <= Math.min(values.length - 1, Math.ceil(end)); i++) {
        if (!finite(values[i])) { open = false; continue; }
        parts.push(`${open ? "L" : "M"}${x(i).toFixed(2)},${y(values[i]).toFixed(2)}`); open = true;
      }
      return parts.join(" ");
    }
    return [{ key: "price", name: "Adj. close", sma: chart.prices, color: "var(--price)" }, ...lines].map((line) => ({ ...line, path: path(line.sma) }));
  }, [chart.prices, lines, start, end, low, high]);
  const ticks = useMemo(() => dateTicks(chart.dates, bounds, PLOT.width), [chart.dates, bounds]);
  const change = visibleChange(chart.prices, bounds), direction = Math.sign(change?.delta || 0);
  const latest = useMemo(() => {
    for (let i = chart.prices.length - 1; i >= 0; i--) if (finite(chart.prices[i])) return chart.prices[i];
    return null;
  }, [chart.prices]);
  function point(clientX, clientY) {
    const matrix = svg.current?.getScreenCTM();
    if (!matrix) return null;
    const p = svg.current.createSVGPoint(); p.x = clientX; p.y = clientY;
    return p.matrixTransform(matrix.inverse());
  }
  function pointer(event) {
    pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    const fingers = [...pointers.current.values()];
    if (fingers.length >= 2) {
      pinched.current = true; setInspect(null);
      const [a, b] = fingers, distance = Math.hypot(a.x - b.x, a.y - b.y), mid = point((a.x + b.x) / 2, (a.y + b.y) / 2);
      if (!mid) return;
      const fraction = Math.max(0, Math.min(1, (mid.x - PLOT.left) / PLOT.width));
      if (!pinch.current) {
        if (distance < 12) return;
        const initial = currentBounds.current;
        pinch.current = { distance, initial, anchor: initial[0] + fraction * (initial[1] - initial[0]) };
      } else {
        const before = pinch.current;
        const next = pinchBounds(count, before.initial, before.anchor, fraction, distance / before.distance);
        const base = presetBounds(count, calendarDates, baseRange.current);
        setBounds(next);
        setRange(next.every((value, index) => Math.abs(value - base[index]) < 1e-8) ? baseRange.current : "Custom");
      }
    } else if (!pinched.current) {
      const position = point(event.clientX, event.clientY);
      if (position) setInspect(nearestSession(chart.prices, currentBounds.current, (position.x - PLOT.left) / PLOT.width));
    }
  }
  function finish(event) {
    pointers.current.delete(event.pointerId);
    if (!pointers.current.size) { pinch.current = null; pinched.current = false; }
  }
  const crossingDate = active?.events?.length ? chart.dates[active.events.at(-1).index] : null;
  const inspectX = inspect === null ? 0 : x(inspect), inspectY = inspect === null ? 0 : y(chart.prices[inspect]);
  const readings = inspect === null ? [] : lines.map(({ key, name, color, sma }) => ({ key, name, color, value: sma[inspect] }));
  // The readout below the chart always has room for every visible line.
  const tipRows = 72 + 24 * readings.length <= PLOT.height ? readings : [];
  const tipHeight = 72 + 24 * tipRows.length, tipWidth = 300;
  const tipX = Math.max(PLOT.left, Math.min(PLOT.left + PLOT.width - tipWidth, inspectX + 16));
  const tipY = Math.max(PLOT.top, Math.min(PLOT.bottom - tipHeight, inspectY + 12));
  return <section className="chart-section">
    <div className="chart-identity"><CompanyLogo security={chart.security} /><strong>{chart.security.name}</strong></div>
    <div className="price">{finite(latest) ? `$${format(latest)}` : "—"}</div>
    {quoteStatus}
    <div className={`chart-change ${direction < 0 ? "negative" : direction > 0 ? "positive" : "muted"}`}>
      {change ? <><span><Arrow direction={direction} />${format(Math.abs(change.delta))}</span><span className="change-percent"><Arrow direction={direction} />{format(Math.abs(change.percent))}%</span></> : <span>No comparable closes</span>}
      <small className="change-period">{range === "Custom" ? `${fullDate(chart.dates[lo])} – ${fullDate(chart.dates[hi])}` : range === "Max" ? "ALL HISTORY" : `PAST ${range}`}</small>
    </div>
    {active && <div className="card status">
      <strong>{active.state === "Unknown" ? "Line status unavailable" :
        `Price is ${active.state === "On line" ? "on" : active.state.toLowerCase()} its ${active.period}-day line`}</strong>
      {crossingDate && <p>It crossed above on {fullDate(crossingDate)}.</p>}
      <FrequencyMatch result={active} saved={chart.lines.some(line =>
        line.period === active.period && line.target_frequency === active.target && sameHistory(line, active))} />
    </div>}
    <div className="card chart-panel">
      <p className="chart-caption">{chart.preview ? "Example daily prices" : `${chart.currency || ""} adjusted daily close`}<br />{chart.preview ? "Simulated data" : "Dividends and splits included"}</p>
      <svg className="chart-plot" ref={svg} viewBox="0 0 640 430" role="img" aria-label="Adjusted daily closing prices and saved SMA lines"
        onPointerDown={(event) => {
          if (event.pointerType === "mouse" && event.button !== 0) return;
          const p = point(event.clientX, event.clientY);
          if (!extrema || count < 2 || !p || p.x < PLOT.left || p.x > PLOT.left + PLOT.width || p.y < PLOT.top || p.y > PLOT.bottom) return;
          if (!pointers.current.size) pinched.current = false;
          event.currentTarget.setPointerCapture(event.pointerId); pointer(event);
        }}
        onPointerMove={(event) => { if (pointers.current.has(event.pointerId)) pointer(event); }}
        onPointerUp={finish} onPointerCancel={finish} onLostPointerCapture={finish}
        onDoubleClick={() => preset(baseRange.current)}>
        <defs><clipPath id={clip}><rect x={PLOT.left} y={PLOT.top} width={PLOT.width} height={PLOT.height} /></clipPath></defs>
        {extrema && <g className="chart-axes" aria-hidden="true">
          {[0, 1, 2, 3, 4].map((i) => {
            const value = low + (high - low) * i / 4, position = y(value);
            return <g key={i}><line x1={PLOT.left} x2={PLOT.left + PLOT.width} y1={position} y2={position} stroke="var(--divider)" /><text x="52" y={position + 6} textAnchor="end">{high - low < 5 ? value.toFixed(2) : value.toFixed(0)}</text></g>;
          })}
          {ticks.map((tick) => <g key={tick.index}><line x1={x(tick.index)} x2={x(tick.index)} y1={PLOT.top} y2={PLOT.bottom} stroke="var(--divider)" /><text x={PLOT.left + tick.center} y="382" textAnchor="middle">{tick.label}</text></g>)}
          <path d={`M${PLOT.left} ${PLOT.top}V${PLOT.bottom}H${PLOT.left + PLOT.width}`} fill="none" stroke="var(--text-muted)" />
          <text x="343" y="416" textAnchor="middle">Date</text><text transform="translate(17 185) rotate(-90)" textAnchor="middle">Price</text>
        </g>}
        {extrema ? <g clipPath={`url(#${clip})`}>
          {paths.map((line) => <path key={line.key} data-series={line.key} d={line.path} fill="none" stroke={line.color} strokeDasharray={line.preview ? "12 8" : undefined} strokeWidth={line.key === "price" ? 2.4 : line.period === active?.period && sameHistory(line,active) ? 3.2 : 2} />)}
          {lines.flatMap((line) => (line.events || []).map((event, index) => {
            const at = event.position ?? event.index;
            return at >= start && at <= end && finite(event.price) ? <path data-crossing={line.key} data-position={at} key={`${line.key}-${index}`} d={PLUS} transform={`translate(${x(at)} ${y(event.price)})`} fill={line.color} stroke="#000" strokeWidth=".9" /> : null;
          }))}
          {active?.history_start && (()=>{
            const a=chart.dates.findIndex(d=>d>=active.history_start);let b=chart.dates.length-1;while(b>=0 && chart.dates[b]>active.history_end)b--;
            const left=Math.max(PLOT.left,Math.min(PLOT.left+PLOT.width,x(a))),right=Math.max(PLOT.left,Math.min(PLOT.left+PLOT.width,x(b)));
            return <g className="history-dimming" aria-label="Calculation window"><rect x={PLOT.left} y={PLOT.top} width={left-PLOT.left} height={PLOT.height} fill="var(--bg)" opacity=".75"/><rect x={right} y={PLOT.top} width={PLOT.left+PLOT.width-right} height={PLOT.height} fill="var(--bg)" opacity=".75"/><path d={`M${left} ${PLOT.top+10}v-6H${right}v6`} fill="none" stroke="var(--text-muted)"/><text x={(left+right)/2} y={PLOT.top+28} textAnchor="middle">{historyLabel(active,true)}</text></g>;
          })()}
          {inspect !== null && <g className="inspection-points"><line x1={inspectX} x2={inspectX} y1={PLOT.top} y2={PLOT.bottom} stroke="var(--text-muted)" />{readings.map(({key, color, value}) => finite(value) && <circle key={key} cx={inspectX} cy={y(value)} r="5" fill={color} />)}<circle cx={inspectX} cy={inspectY} r="5" fill="var(--price)" /></g>}
        </g> : <text x="343" y="185" textAnchor="middle" className="chart-empty">No prices loaded. Choose a security to begin.</text>}
        {inspect !== null && <g className="chart-tooltip" aria-hidden="true" transform={`translate(${tipX} ${tipY})`}>
          <clipPath id={`${clip}-tooltip`}><rect x="12" width={tipWidth - 136} height={tipHeight} /></clipPath>
          <rect width={tipWidth} height={tipHeight} rx="8" fill="var(--control)" stroke="var(--border)" />
          <text x="12" y="26">Date: {fullDate(chart.dates[inspect])}</text><text x="12" y="50">Adj. close: ${format(chart.prices[inspect], 4)}</text>
          {tipRows.map(({key, name, value}, index) => <g key={key}>
            <text x="12" y={74 + index * 24} clipPath={`url(#${clip}-tooltip)`}>{name}</text>
            <text x={tipWidth - 12} y={74 + index * 24} textAnchor="end">{finite(value) ? `$${format(value, 4)}` : "Unavailable"}</text>
          </g>)}
        </g>}
        <rect className="plot-interaction" x={PLOT.left} y={PLOT.top} width={PLOT.width} height={PLOT.height} fill="transparent" />
      </svg>
      <div className="chart-legend"><span><i style={{ background: "var(--price)" }} />Adj. close{chart.currency ? ` (${chart.currency})` : ""}</span><span><svg viewBox="-12 -12 24 24" className="legend-plus" aria-hidden="true"><path d={PLUS} fill="var(--text-muted)" stroke="#000" strokeWidth=".9" /></svg>upward crossings</span>{lines.map((line) => <span key={line.key}><i style={{ background: line.preview ? `repeating-linear-gradient(90deg, ${line.color} 0 6px, transparent 6px 9px)` : line.color }} />{line.name}{line.preview ? " · Preview" : " · Saved"}</span>)}</div>
      {inspect !== null && <div className="chart-inspection" role="status" aria-live="polite"><strong>{fullDate(chart.dates[inspect])}</strong><span>Adj. close: ${format(chart.prices[inspect], 4)}</span>{readings.map(({key, name, value}) => <span key={key}>{name}: {finite(value) ? `$${format(value, 4)}` : "Unavailable (warm-up/gap)"}</span>)}</div>}
      <p className="small chart-touch-hint">Drag one finger to inspect closing and SMA values. Pinch with two fingers to zoom.</p>
    </div>
    {active?.history_start && <p className="history-caption">Calculated from {historyLabel(active)} · dimmed prices were not used</p>}
    <div className="segments ranges">{ranges(count, calendarDates).map((value) => <button key={value} aria-pressed={range === value} disabled={!count} onClick={() => preset(value)}>{value}</button>)}</div>
    {range === "Custom" && <button className="text chart-zoom-reset" onClick={() => preset(baseRange.current)}>Zoom out</button>}
  </section>;
}

function FrequencyMatch({ result, saved }) {
  const actual = result.frequency.toFixed(1);
  const gap = Math.round(result.target * 10 - Number(actual) * 10) / 10;
  return <div className="frequency-match">
    <div>{saved ? "Saved line" : "Closest match"} · Upward crossings per year</div>
    <div className="frequency-values">
      <span>Target<b>{result.target}</b></span>
      <span>Historical average<b>{actual}</b></span>
    </div>
    <strong>{gap ? `${Math.abs(gap).toFixed(1)} ${gap > 0 ? "fewer" : "more"} per year` : "Matches to one decimal"}</strong>
    <span> · Counts vary by year.{result.history_start ? ` Based on ${historyLabel(result)}.` : ""}</span>
  </div>;
}
