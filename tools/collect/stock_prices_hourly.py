"""Hourly share prices of a company (1-hour bars) for the daily report's hourly chart and technical view.

Usage:
  stock_prices_hourly.py --company 3798 [--days 730]

Source: the Yahoo Finance chart API with interval=60m (the same endpoint as stock_prices.py; the source keeps about
730 days of hourly bars). A Japanese ticker is fetched as {code}.T. Writes companies/{ticker}_{name}/data/prices_1h.csv
(date,open,high,low,close,volume,retrieved): `date` is the bar's start in the exchange's local time ("YYYY-MM-DD HH:MM",
as the source labels it; Tokyo: 09:00 ... 15:00). A bar starting at the session's close (the source's 15:30 bar of Tokyo's
closing auction, given for the latest day only) is folded into the day's last bar (its close becomes the day's close,
the same as prices.csv), so every day has the same bars. The source gives
volume 0 for some bars (Tokyo: often 09:00, 11:00 and 15:00); they are kept as they are. The rows
fetched today replace the stored ones from the oldest fetched bar on, so the file keeps growing past the source's
730 days; a split after the stored rows were retrieved drops the stored rows (they are on the old basis). The bars of
a session still open are not stored (the last one is live). stdout is one JSON line. Exit 1 on failure.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "market")]

from common import REPO_ROOT, http_get, read_csv_rows, utf8_stdout, write_csv_atomic  # noqa: E402
from series import YAHOO_CHART, ProviderError  # noqa: E402
from stock_prices import _at, _live_day, _number, company_dir, merge, symbol_for  # noqa: E402

FIELDS = ["date", "open", "high", "low", "close", "volume", "retrieved"]
FILE = "prices_1h.csv"
DEFAULT_DAYS = 730  # the most the source keeps for 60-minute bars
INTERVAL = "60m"


def _stamp(ts: int, offset: int) -> str:
    return dt.datetime.fromtimestamp(int(ts) + offset, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def parse_chart(payload: dict, retrieved: str, now: int | None = None) -> tuple[list[dict], dict]:
    """(rows oldest first, info) from a 60m chart response; bars without a close and every bar of a session still
    open at `now` (epoch seconds) are dropped."""
    chart = payload.get("chart") or {}
    if chart.get("error") or not chart.get("result"):
        raise ProviderError(f"Yahoo chart API: {(chart.get('error') or {}).get('description', 'no result')}")
    result = chart["result"][0]
    meta = result.get("meta") or {}
    offset = int(meta.get("gmtoffset") or 0)
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    live = _live_day(meta, now)
    end = ((meta.get("currentTradingPeriod") or {}).get("regular") or {}).get("end")
    close_time = _stamp(end, offset)[11:] if end is not None else None  # "15:30" for Tokyo
    rows: dict[str, dict] = {}
    for i, ts in enumerate(result.get("timestamp") or []):
        stamp = _stamp(ts, offset)
        close = _at(quote.get("close"), i)
        if close is None or (live and stamp[:10] == live):
            continue
        high, low = _at(quote.get("high"), i), _at(quote.get("low"), i)
        if close_time and stamp[11:] >= close_time:  # the closing auction: into the day's last bar
            last = rows.get(max(rows)) if rows else None
            if last and last["date"][:10] == stamp[:10]:
                last.update(close=_number(close), high=_number(max(float(last["high"]), high or close)),
                            low=_number(min(float(last["low"]), low or close)),
                            volume=_number(float(last["volume"] or 0) + float(_at(quote.get("volume"), i) or 0)))
            continue
        rows[stamp] = {"date": stamp, "open": _number(_at(quote.get("open"), i)), "high": _number(high or close),
                       "low": _number(low or close), "close": _number(close),
                       "volume": _number(_at(quote.get("volume"), i)), "retrieved": retrieved}
    splits = sorted(((result.get("events") or {}).get("splits") or {}).values(), key=lambda s: s.get("date", 0))
    info = {"currency": meta.get("currency"), "exchange": meta.get("exchangeName"),
            "splits": [{"date": _stamp(s["date"], offset)[:10], "ratio": s.get("splitRatio")} for s in splits
                       if s.get("date")]}
    return [rows[d] for d in sorted(rows)], info


def fetch(symbol: str, days: int, today: str, get=http_get, now: int | None = None) -> tuple[list[dict], dict]:
    resp = get(YAHOO_CHART.format(symbol=symbol), params={"interval": INTERVAL, "range": f"{days}d", "events": "splits"})
    return parse_chart(resp.json(), today, now)


def run(root: Path, company_arg: str, days: int, today: str, get=http_get, now: int | None = None) -> dict:
    company = company_dir(root, company_arg)
    if company is None:
        return {"ok": False, "error": f"companies/ に「{company_arg}」の企業が無い"}
    path = company / "data" / FILE
    rel = path.relative_to(root).as_posix()
    symbol = symbol_for(company.name.split("_", 1)[0])
    try:
        fetched, info = fetch(symbol, days, today, get, int(time.time()) if now is None else now)
    except (ProviderError, OSError, ValueError, RuntimeError) as exc:  # requests errors subclass OSError
        return {"ok": False, "symbol": symbol, "path": rel, "error": f"1時間足を取得できなかった: {exc}"}
    if not fetched:
        return {"ok": False, "symbol": symbol, "path": rel, "error": "1時間足の行が無い（銘柄コード・上場区分を確認）"}
    rows = merge(read_csv_rows(path), fetched, info["splits"])
    path.parent.mkdir(parents=True, exist_ok=True)
    write_csv_atomic(path, FIELDS, rows)
    return {"ok": True, "symbol": symbol, "path": rel, "rows": len(rows), "first": rows[0]["date"],
            "last": rows[-1]["date"], "last_close": rows[-1]["close"], **info}


def main(argv: list[str] | None = None, root: Path = REPO_ROOT, get=http_get) -> int:
    utf8_stdout()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--company", required=True, help="銘柄コード・企業ディレクトリ名")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help=f"取得する日数（既定 {DEFAULT_DAYS}。取得元の上限）")
    parser.add_argument("--date", help="YYYY-MM-DD（今日の代わり。テスト用）")
    args = parser.parse_args(argv)
    days = min(max(1, args.days), DEFAULT_DAYS)
    result = run(root, args.company, days, args.date or dt.date.today().isoformat(), get)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
