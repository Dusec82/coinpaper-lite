"""Fetch one complete USD history from the first available exchange. No credentials or user data."""
from email.utils import formatdate, parsedate_to_datetime
import fcntl
from http.client import HTTPException
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import urllib.request

ASSETS = json.loads((Path(__file__).resolve().parents[1] / "assets.json").read_text())
EXCHANGES = ("Coinbase", "Kraken", "Bitstamp")
KRAKEN_PAIRS = {"BTC": ("XBTUSD", "XXBTZUSD"), "ETH": ("ETHUSD", "XETHZUSD"), "SOL": ("SOLUSD", "SOLUSD")}
URL = "https://api.exchange.coinbase.com/products/{symbol}-USD/candles?granularity={step}"
NO_TRADE_SECONDS = 5 * 60
WINDOWS = {"1H": (60, 60), "24H": (300, 288), "7D": (3600, 168), "30D": (21600, 120)}


def window(period, exchange):
    if period == "30D" and exchange == "Kraken":
        return 14400, 180
    return WINDOWS[period]


def snapshot(rows, now, period="24H", exchange="Coinbase"):
    step, count = window(period, exchange)
    if not isinstance(rows, list) or not count <= len(rows) <= 500:
        raise ValueError("incomplete candle history")
    candles = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 6 or not all(
            type(x) in (float, int) and math.isfinite(x) for x in row
        ):
            raise ValueError("invalid candle")
        start, low, high, opening, close, volume = row
        if (type(start) is not int or start % step or start > now or start in candles
                or not 0 < low <= min(opening, close) <= max(opening, close) <= high < 1e10
                or not 0 <= volume < 1e10):
            raise ValueError("invalid interval")
        candles[start] = row
    last = max(candles)
    if now - last > max(900, step):
        raise ValueError("late response")
    ordered = [candles[t] for t in range(last - (count - 1) * step, last + 1, step)]
    # A venue can keep returning fresh, flat candles during maintenance.
    # A trade may have occurred anywhere in a positive-volume candle.
    # Count silence only from the end of that interval, never from its start.
    if not any(bar[5] > 0 and bar[0] + step > now - NO_TRADE_SECONDS
               for bar in reversed(ordered)):
        raise ValueError("no recent trading volume")
    return {"end": min(now, last + step), "bars": ordered}


def read_cache(target, symbol, period="24H", now=None):
    """Ignore invalid, misfiled or future snapshots instead of pinning them."""
    try:
        data = json.loads(target.read_bytes())
        if not isinstance(data, dict) or data.get("symbol", "BTC") != symbol:
            return None
        exchange = data.get("exchange", "Coinbase")
        if exchange not in EXCHANGES or data.get("period", "24H") != period:
            return None
        end = data["end"]
        if type(end) is not int or end > (now if now is not None else time.time()) + 60:
            return None
        bars = data["bars"]
        if not isinstance(bars, list) or len(bars) != window(period, exchange)[1]:
            return None
        checked = snapshot(bars, end, period, exchange)
        if checked["bars"] != bars or checked["end"] != end:
            return None
        return data
    except (OSError, KeyError, ValueError, TypeError, OverflowError, RecursionError):
        return None


def publish(target, data):
    # A previous shell instance can still be finishing a request. Lock a
    # stable path, since replacing the cache file changes its inode.
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (target.parent / ".publish.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cached = read_cache(target, data["symbol"], data.get("period", "24H"))
        if cached and cached["end"] >= data["end"]:
            return cached
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False, mode="w") as f:
            try:
                json.dump(data, f, separators=(",", ":"), allow_nan=False)
                f.flush()
                os.replace(f.name, target)
            finally:
                Path(f.name).unlink(missing_ok=True)
        return data


CLOCK_EXIT = 3


class ClockSkewError(ValueError):
    """Independent exchange clocks suggest checking the system time."""


def clock_offset(headers):
    # Date may describe the original response served by a shared cache.
    try:
        raw = headers.get("Date", "")
        date = parsedate_to_datetime(raw)
        age = headers.get("Age", "0")
        if date.tzinfo is None or not re.fullmatch(r"[0-9]{1,10}", age):
            return None
        stamp = date.timestamp()
        if formatdate(stamp, usegmt=True) != raw:
            return None
        return stamp + int(age) - time.time()
    except (ValueError, TypeError, OverflowError, OSError, IndexError):
        return None


def request_json(url, timeout=5, offsets=None):
    request = urllib.request.Request(url, headers={"User-Agent": "Coinpaper-Core/0.1.3"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if offsets is not None:
            offset = clock_offset(getattr(response, "headers", {}))
            if offset is not None:
                offsets.append(offset)
        payload = response.read(262145)
    if len(payload) > 262144:
        raise ValueError("oversized response")
    return json.loads(payload)


def decimal(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", value):
        raise ValueError("invalid decimal")
    return float(value)


def candles(exchange, symbol, now, period="24H", cached=None, offsets=None):
    step, count = window(period, exchange)
    if exchange == "Coinbase":
        # Explicit bounds avoid cached responses missing the current candle.
        url = URL.format(symbol=symbol, step=step)
        start = now - (count + 1) * step
        # Refresh the open bucket and any new ones, keeping only closed history.
        if cached and cached.get("exchange", "Coinbase") == exchange:
            previous = cached["bars"]
            resume = previous[-1][0]
            if start < resume <= now:
                recent = request_json(url + f"&start={resume}&end={now}", offsets=offsets)
                if not isinstance(recent, list) or not recent:
                    raise ValueError("missing recent candles")
                if len(recent) >= count:
                    return recent
                # Coinbase may include buckets before the requested start.
                fresh = [row for row in recent if row[0] >= resume]
                if not fresh or min(row[0] for row in fresh) != resume:
                    raise ValueError("incomplete refresh")
                # Keep only the closed prefix needed to complete this window.
                # A long break can otherwise push the merged list past 500 rows.
                keep = count - len(fresh)
                return previous[-keep-1:-1] + fresh
        return request_json(url + f"&start={start}&end={now}", offsets=offsets)
    if exchange == "Kraken":
        pair, key = KRAKEN_PAIRS[symbol]
        url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={step // 60}"
        data = request_json(url, offsets=offsets)
        if data["error"]:
            raise ValueError("Kraken returned an error")
        rows = data["result"][key]
        if not isinstance(rows, list) or not count <= len(rows) <= 721:
            raise ValueError("invalid Kraken history")
        return [[stamp, decimal(low), decimal(high), decimal(opening), decimal(close), decimal(volume)]
                for stamp, opening, high, low, close, _, volume, _ in rows[-count:]]
    if exchange == "Bitstamp":
        pair = symbol.lower() + "usd"
        url = f"https://www.bitstamp.net/api/v2/ohlc/{pair}/?step={step}&limit={count}"
        data = request_json(url, timeout=8, offsets=offsets)["data"]
        if data["pair"] != symbol + "/USD":
            raise ValueError("unexpected Bitstamp pair")
        return [[int(row["timestamp"]), *(decimal(row[k]) for k in ("low","high","open","close","volume"))]
                for row in data["ohlc"]]
    raise ValueError("unknown exchange")


def cache_path(directory, symbol, period):
    if not re.fullmatch(r"[A-Z0-9]{2,10}", symbol) or symbol not in ASSETS:
        raise ValueError("unsupported symbol")
    if period not in WINDOWS:
        raise ValueError("unsupported period")
    suffix = "" if period == "24H" else "-" + period.lower()
    return Path(directory) / (symbol.lower() + suffix + ".json")


def refresh(directory, symbol="BTC", period="24H"):
    """Share in-flight work across callers using the same cache directory."""
    target = cache_path(directory, symbol, period)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with target.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fcntl.flock(lock, fcntl.LOCK_EX)
            # A failed leader must not turn a stale cache into a success.
            if os.fstat(lock.fileno()).st_size:
                cached = read_cache(target, symbol, period)
                if cached:
                    return cached
            raise ValueError("concurrent refresh failed")
        lock.truncate(0)
        data = _fetch(target, symbol, period)
        lock.write("1")
        lock.flush()
        return data


def _fetch(target, symbol, period):
    # Never splice candles from different venues. Keep the last good cache
    # untouched until one venue supplies the entire validated window.
    offsets = []
    for exchange in EXCHANGES:
        now = int(time.time())
        try:
            cached = read_cache(target, symbol, period, now) if exchange == "Coinbase" else None
            rows = candles(exchange, symbol, now, period, cached, offsets)
            data = snapshot(rows, now, period, exchange)
        except (OSError, HTTPException, ValueError, IndexError, KeyError, TypeError, OverflowError, RecursionError):
            continue
        data.update(symbol=symbol, exchange=exchange, period=period)
        break
    else:
        # At most one sample per venue. A valid snapshot always wins.
        if (len(offsets) >= 2 and max(offsets) - min(offsets) <= 60
                and all(abs(delta) >= 300 for delta in offsets)):
            raise ClockSkewError("Check the system date and time")
        raise ValueError("all exchanges unavailable")
    return publish(target, data)


def main(directory, symbol="BTC", period="24H"):
    print(json.dumps(refresh(directory, symbol, period), separators=(",", ":")))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", required=True, type=Path)
    parser.add_argument("symbol", choices=ASSETS)
    parser.add_argument("period", choices=WINDOWS)
    args = parser.parse_args()
    try:
        main(args.cache_dir, args.symbol, args.period)
    except ClockSkewError as error:
        print(f"Coinpaper: {error}", file=sys.stderr)
        sys.exit(CLOCK_EXIT)
    except (OSError, ValueError, KeyError, OverflowError) as error:
        sys.exit("Coinpaper feed unavailable: " + type(error).__name__)
