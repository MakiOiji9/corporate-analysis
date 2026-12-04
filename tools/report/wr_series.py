"""The market index and the sector series for the weekly report, fresh.

market/data/{market}_series.csv is refreshed only by collect-market-info (Monday's market report), so on the weekend the
weekly report runs it ends a week early. load() fetches just the series the company is compared with (the index and its
sector ETF) with the market collector's own fetchers and catalog entries (tools/collect/market/series.py), from
REFETCH_DAYS before the newest saved point, and lays them over the saved ones. market/data is not written. A series
that cannot be fetched keeps its saved points and is reported in errors (the review then notes how far it reaches).
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import cr_moves as MV

CATALOG_DIR = Path(__file__).resolve().parents[1] / "collect" / "market" / "catalog"
REFETCH_DAYS = 21          # overlap with the saved points (a late revision of the last days is taken)
EMPTY_DAYS = 400           # nothing saved: a year and a bit (the beta needs a year of weeks)
ERROR_LIMIT = 160
QUERY = re.compile(r"\?[^\s'\")]*")    # a URL's query string (FRED's carries the API key): never in an error text
KEY = re.compile(r"(api_key|apikey|key|token)=[^&\s'\")]+", re.I)


def clean_error(exc: object) -> str:
    """The error without query strings or keys (the text goes into facts.json, which is committed)."""
    text = KEY.sub(r"\1=***", QUERY.sub("", str(exc)))
    return text.split(" (Caused by")[0][:ERROR_LIMIT]


def _entries(market_key: str) -> dict[str, dict]:
    path = CATALOG_DIR / f"{market_key}.json"
    if not path.exists():
        return {}
    return {e["id"]: e for e in json.loads(path.read_text(encoding="utf-8")).get("series", [])}


def load(root: Path, market_key: str, ids: set[str], today: str, get=None, fetch: bool = True) -> dict:
    """{series: {id: [(date, value)]}, fetched: {id: newest date fetched}, errors: [text]}."""
    saved = MV.load_series(root, market_key, ids)
    out = {"series": dict(saved), "fetched": {}, "errors": []}
    if not fetch:
        return out
    import series as SE  # tools/collect/market; imported here so the module loads without the collectors' deps
    from common import http_get

    entries = _entries(market_key)
    for sid in sorted(ids):
        entry = entries.get(sid)
        if not entry:
            out["errors"].append(f"{sid}: 地合いの系列の一覧（catalog）に無い")
            continue
        points = saved.get(sid) or []
        base = dt.date.fromisoformat(points[-1][0]) - dt.timedelta(days=REFETCH_DAYS) if points else \
            dt.date.fromisoformat(today) - dt.timedelta(days=EMPTY_DAYS)
        try:
            obs = SE.fetch(entry, base.isoformat(), get or http_get)
        except Exception as exc:  # noqa: BLE001 - a failed fetch leaves the saved points; the review notes the gap
            out["errors"].append(f"{entry.get('name') or sid}: {clean_error(exc)}")
            continue
        merged = dict(points)
        merged.update({o.date: o.value for o in obs if o.value is not None})
        out["series"][sid] = sorted(merged.items())
        if obs:
            out["fetched"][sid] = max(o.date for o in obs)
    return out
