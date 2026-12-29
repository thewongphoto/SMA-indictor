import { fullDate } from "../lib/chart-math";

export default function QuoteStatus({ quote, offline, busy, onRetry }) {
  if (quote.preview) return null;
  const index = quote.prices?.findLastIndex(Number.isFinite);
  const date = quote.dates ? quote.dates[index] : quote.date;
  const available = quote.prices ? index >= 0 : Number.isFinite(quote.price);
  const cached = quote.stale || offline || quote.refresh_failed ||
    (quote.fetched_at && Date.now() / 1000 - quote.fetched_at > 86400);
  const ticker = quote.security.ticker;
  return (
    <div className="quote-status" role="status">
      <span>{quote.currency || quote.security.currency} · {available
        ? `Adjusted close · ${date ? fullDate(date) : "Date unavailable"}`
        : "Close unavailable"}</span>
      {(cached || !available) && <div className="quote-warning">
        <span>{!available ? "No usable price" : quote.refresh_failed
          ? "Refresh failed · Showing the cached close" : "Cached close · Check for updates"}</span>
        {!offline && <button className="text" disabled={busy}
          onClick={() => onRetry(quote.security)}>{busy ? "Checking…" : `Retry ${ticker} prices`}</button>}
      </div>}
    </div>
  );
}
