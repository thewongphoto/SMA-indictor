"""Cached-only watchlist summaries; never request data or retune a saved line."""
from collections import defaultdict
import math

from .market_data import PreviewMarketDataProvider


def line_state(prices, period):
    window = prices[-period:]
    if len(window) < period or any(price is None or not math.isfinite(price) for price in window):
        return 'Unknown'
    value = math.fsum(window) / period
    return 'Above' if window[-1] > value else 'Below' if window[-1] < value else 'On line'


def watchlist(model, library=None, snapshots=None):
    # The legacy web worker uses the same summaries without a UI snapshot.
    if library is None:
        library = model.library_lines()
    if snapshots is None:
        snapshots = {}
    by_counter = defaultdict(list)
    for line in library:
        by_counter[line.counter].append(line)
    provider = model.data_provider
    live = hasattr(provider, 'watchlist_prices')
    versions = provider.cache.history_versions() if by_counter and live else {}
    current = {}
    cards = []
    for counter, lines in by_counter.items():
        count = max(2, max(line.period for line in lines))
        scenario = lines[0].scenario
        key = (provider, counter, scenario, count, versions.get(counter))
        if key in snapshots:
            security, prices, date, currency = snapshots[key]
        else:
            security = model.security(counter)
            prices, date, currency = (), '', ''
            try:
                if live and counter in versions:
                    prices, date = provider.watchlist_prices(security, count)
                    currency = security.currency if prices else ''
                elif getattr(provider, 'is_simulated', True):
                    data = PreviewMarketDataProvider().historical_data(security, scenario)
                    prices = data.prices[-count:]
                    dates = data.dates
                    date = dates[-1] if dates else ''
                    currency = getattr(data, 'currency', '')
            except (ValueError, RuntimeError):
                pass
        current[key] = (security, prices, date, currency)
        states = {line.id: line_state(prices, line.period) for line in lines}
        last = prices[-1] if prices else None
        previous = prices[-2] if len(prices) > 1 else None
        change = (last / previous - 1) * 100 if last is not None and previous else None
        stale = live and (not prices or (hasattr(provider, "quote_stale") and
                          provider.quote_stale(security, versions[counter][0])))
        cards.append(dict(counter=counter, security=security, lines=lines, states=states,
                          below=sum(value == 'Below' for value in states.values()), price=last, change=change,
                          date=date, currency=currency, stale=stale,
                          refresh_failed=counter in getattr(provider, "failed_refreshes", ())))
    snapshots.clear()
    snapshots.update(current)
    return sorted(cards, key=lambda card: (not card['below'], card['security'].name.casefold()))
