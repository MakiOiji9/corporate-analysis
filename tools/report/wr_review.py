"""The past week of one stock: its moves, against the market and the sector, the big days and their news, and the
chart patterns that formed, completed or failed during the week. Pure functions; only numbers and dated facts (why
the price moved is the writer's sentence, citing these rows).

- the week: the Monday to Friday that ended most recently (week_of); a run on a weekday looks at the week before
- the week's candle: the first open, the high and the low (with their days), the last close, the change from the
  last close before the week, and the week's volume against the average of the VOLUME_WEEKS weeks before
- against the market (日経平均 / S&P500) and the company's sector series over the same days; the index has to reach the
  week's last trading day, otherwise the comparison is left out and the gap is noted
- the market's part: beta (cr_moves.beta_fit, weekly returns of the last year) × the index's week; not shown when
  the stock hardly follows the index (R² below cr_moves.R2_MIN)
- big days: a day that moved BIG_ATR × the usual daily range (cr_moves' rule without the volume condition: one week
  has only five days)
- patterns: the technical analysis as of the week before against as of this week (a pattern is the same when its
  key and its first bar are), daily and weekly
"""
from __future__ import annotations

import datetime as dt

import cr_moves as MV

VERSION = "1"
VOLUME_WEEKS = 13          # the week's volume against the average of this many weeks before it
BIG_ATR = MV.BIG_ATR       # a big day: |change| >= BIG_ATR × the 14-day average true range (as % of the close)
NEWS_AFTER_DAYS = 2        # news over the weekend after the week still belongs to it
BIAS_WORD = {"up": "上昇につながる形", "down": "下落につながる形"}
TF_LABEL = {"daily": "日足", "weekly": "週足"}


def with_opens(rows: list[dict], path) -> list[dict]:
    """rows (cr_prices.load: no open) with the open of each day from prices.csv, where it has one."""
    import csv

    opens = {}
    if path.exists():
        with path.open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                try:
                    opens[r["date"]] = float(r["open"])
                except (KeyError, TypeError, ValueError):
                    continue
    return [{**r, "open": opens.get(r["date"])} for r in rows]


def week_of(today: str) -> tuple[str, str]:
    """(Monday, Friday) of the Monday-Friday week that ended most recently: on a weekend the week just ended, on a
    weekday the week before (the current one is not over)."""
    d = dt.date.fromisoformat(today)
    monday = d - dt.timedelta(days=d.weekday() + (0 if d.weekday() >= 5 else 7))
    return monday.isoformat(), (monday + dt.timedelta(days=4)).isoformat()


def monday_of(date: str) -> str:
    d = dt.date.fromisoformat(date)
    return (d - dt.timedelta(days=d.weekday())).isoformat()


def _pct(a: float | None, b: float | None) -> float | None:
    return round((a / b - 1) * 100, 1) if a is not None and b else None


def _at(points: list[tuple[str, float]], date: str) -> tuple[str, float] | None:
    hits = [p for p in points if p[0] <= date]
    return hits[-1] if hits else None


def _before(points: list[tuple[str, float]], date: str) -> tuple[str, float] | None:
    hits = [p for p in points if p[0] < date]
    return hits[-1] if hits else None


def _series_week(points: list[tuple[str, float]] | None, start: str, last_day: str, name: str | None) -> dict | None:
    """The series' change over the week, when it reaches the stock's last trading day of the week."""
    if not points or not name:
        return None
    now, base = _at(points, last_day), _before(points, start)
    if not now or not base:
        return {"name": name, "change": None, "asof": points[-1][0], "complete": False}
    complete = now[0] >= last_day
    return {"name": name, "change": _pct(now[1], base[1]) if complete else None, "asof": now[0], "complete": complete}


def _weekly_volumes(rows: list[dict], start: str) -> list[float]:
    """The total volume of each Monday-Friday week before start (newest last)."""
    weeks: dict[str, float] = {}
    for r in rows:
        if r["date"] < start and r.get("volume"):
            key = monday_of(r["date"])
            weeks[key] = weeks.get(key, 0.0) + r["volume"]
    return [weeks[k] for k in sorted(weeks)]


def _days(rows: list[dict], first: int, last: int, index: list[tuple[str, float]], news: list[dict]) -> list[dict]:
    idx = dict(index)
    out = []
    for i in range(first, last + 1):
        r, prev = rows[i], rows[i - 1] if i > 0 else None
        change = _pct(r["close"], prev["close"]) if prev else None
        atr = MV._atr_pct(rows, i)
        index_change = (_pct(idx[r["date"]], idx[prev["date"]]) if prev and r["date"] in idx and prev["date"] in idx
                        else None)
        out.append({"date": r["date"], "open": r.get("open"), "high": r["high"], "low": r["low"], "close": r["close"],
                    "change_pct": change, "volume": r.get("volume"), "volume_ratio": MV._volume_ratio(rows, i),
                    "index_change": index_change,
                    "big": bool(change is not None and atr and abs(change) >= BIG_ATR * atr),
                    "news": [n["title"] for n in news if n["date"] == r["date"]]})
    return out


def _patterns(tech: dict, tf: str) -> dict[tuple, dict]:
    v = (tech or {}).get(tf) or {}
    return {(p["key"], p.get("start_i")): p for p in ((v.get("patterns") or {}).get("patterns") or [])}


def pattern_events(tech_now: dict, tech_prev: dict) -> list[dict]:
    """Patterns that appeared, completed or failed between the two analyses, daily first."""
    out = []
    for tf in ("daily", "weekly"):
        before = _patterns(tech_prev, tf)
        for pid, p in _patterns(tech_now, tf).items():
            old = before.get(pid)
            if old and old.get("status") == p.get("status"):
                continue
            if p.get("status") == "形成中":
                event = "の形成が始まった" if not old else "が形成中に戻った"
            else:
                event = f"が{p.get('status')}した" if p.get("status") in ("完成", "失敗") else f"が{p.get('status')}になった"
            out.append({"timeframe": TF_LABEL[tf], "name": p["name"], "status": p.get("status"), "event": event,
                        "bias": p.get("bias"), "trigger": p.get("trigger"), "target": p.get("target"),
                        "invalidation": p.get("invalidation"), "sentence": p.get("sentence") or "",
                        "title": f"{TF_LABEL[tf]}の{p['name']}（{BIAS_WORD.get(p.get('bias'), '向きは中立')}）{event}"})
    return out


def evaluate(rows: list[dict], index: list[tuple[str, float]], sector: list[tuple[str, float]] | None,
             start: str, end: str, news: list[dict], tech_now: dict, tech_prev: dict,
             index_name: str, sector_name: str | None) -> dict:
    """{ok, start, end, last_day, week, days, compare, split, patterns, news, notes}."""
    picks = [i for i, r in enumerate(rows) if start <= r["date"] <= end]
    if not picks:
        return {"ok": False, "start": start, "end": end,
                "reason": f"{start}〜{end} の株価が無い（休場の週か、株価が取れていない）", "notes": []}
    first, last = picks[0], picks[-1]
    week_rows = rows[first:last + 1]
    prev_close = rows[first - 1]["close"] if first > 0 else None
    high = max(week_rows, key=lambda r: r["high"])
    low = min(week_rows, key=lambda r: r["low"])
    volume = sum(r.get("volume") or 0 for r in week_rows)
    past = _weekly_volumes(rows, start)[-VOLUME_WEEKS:]
    close = week_rows[-1]["close"]
    week = {"open": week_rows[0].get("open"), "high": high["high"], "high_date": high["date"], "low": low["low"],
            "low_date": low["date"], "close": close, "prev_close": prev_close,
            "change": round(close - prev_close, 2) if prev_close else None, "change_pct": _pct(close, prev_close),
            "range_pct": _pct(high["high"], low["low"]), "volume": volume, "trading_days": len(week_rows),
            "volume_ratio": round(volume / (sum(past) / len(past)), 2) if past and sum(past) else None}
    notes = []
    last_day = week_rows[-1]["date"]
    idx = _series_week(index, start, last_day, index_name)
    sec = _series_week(sector, start, last_day, sector_name)
    for s in (idx, sec):
        if s and not s["complete"]:
            notes.append(f"{s['name']}の系列は {s['asof']} までしか無いため、週の比較に使っていない")
    if not index:
        notes.append(f"{index_name}の系列が無いため、市場との比較をしていない")
    compare = {"index": idx, "sector": sec,
               "vs_index": round(week["change_pct"] - idx["change"], 1)
               if idx and idx["change"] is not None and week["change_pct"] is not None else None,
               "vs_sector": round(week["change_pct"] - sec["change"], 1)
               if sec and sec["change"] is not None and week["change_pct"] is not None else None}
    split = None
    fit = MV.beta_fit(rows[:last + 1], index) if index else None
    if fit and idx and idx["change"] is not None and week["change_pct"] is not None:
        if fit["r2"] < MV.R2_MIN:
            notes.append(f"株価は{index_name}との連動がほとんどない（過去1年の週ごとの値動きで決定係数 R² {fit['r2']:.2f}）。"
                         "市場の動きで説明できる分は求めない")
        else:
            market = round(fit["beta"] * idx["change"], 1)
            split = {"beta": fit["beta"], "r2": fit["r2"], "stock": week["change_pct"], "market": market,
                     "own": round(week["change_pct"] - market, 1)}
    news_end = (dt.date.fromisoformat(end) + dt.timedelta(days=NEWS_AFTER_DAYS)).isoformat()
    week_news = [n for n in news if start <= n["date"] <= news_end]
    return {"ok": True, "version": VERSION, "start": start, "end": end, "last_day": last_day, "week": week,
            "days": _days(rows, first, last, index or [], news), "compare": compare, "split": split,
            "patterns": pattern_events(tech_now, tech_prev), "news": week_news, "notes": notes}
