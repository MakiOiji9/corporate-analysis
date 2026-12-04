import datetime as dt
import sys
from pathlib import Path

REPORT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPORT)]

import cr_patterns as P  # noqa: E402
import cr_tech_views as V  # noqa: E402


def _rows(closes: list[float]) -> list[dict]:
    day = dt.date(2023, 1, 2)
    return [{"date": (day + dt.timedelta(days=i)).isoformat(), "close": c, "high": c * 1.01, "low": c * 0.99,
             "volume": 100.0 + (i % 5)} for i, c in enumerate(closes)]


UP = [100 + i * 0.5 for i in range(400)]
DOWN = [400 - i * 0.5 for i in range(400)]


def test_view_has_every_aspect_and_overall():
    v = V.view(_rows(UP), P.DAILY)
    assert v["ok"] and v["timeframe"] == P.DAILY and v["current"] == UP[-1]
    assert set(V.KEYS) <= set(v["aspects"])
    for a in v["aspects"].values():
        assert a["confidence"] in ("高", "中", "低") and a["direction"] in (P.UP, P.DOWN, P.FLAT, None)
    assert v["overall"]["scenarios"]["base"] and set(v["chart"]) >= {"close", "mas", "zigzag"}


def test_uptrend_and_downtrend_directions():
    assert V.view(_rows(UP), P.DAILY)["aspects"]["trend"]["direction"] == P.UP
    assert V.view(_rows(DOWN), P.DAILY)["aspects"]["trend"]["direction"] == P.DOWN


def test_weekly_view_works_from_daily_rows():
    v = V.view(_rows(UP), P.WEEKLY)
    assert v["ok"] and v["label"]


def test_short_history_is_not_judged():
    v = V.view(_rows([10.0, 11.0, 12.0]), P.DAILY)
    assert not v["ok"] or v["aspects"]["trend"]["direction"] is None


def test_evidence_carries_style_and_vote():
    for a in V.view(_rows(UP), P.DAILY)["aspects"].values():
        for e in a["evidence"]:
            assert e["style"] in ("順張り", "逆張り", None, "") or isinstance(e["style"], str)
            assert e["vote"] in (-1, 0, 1)


def test_atr_unit_follows_the_timeframe():
    rows = _rows([100 + (i % 7) for i in range(400)])
    texts = {tf: " ".join(e["text"] for e in V.volatility(rows, tf)["evidence"]) for tf in (P.DAILY, P.WEEKLY)}
    assert "ATR（1日あたり" in texts[P.DAILY]
    assert "ATR（1週あたり" in texts[P.WEEKLY] and "日あたり" not in texts[P.WEEKLY]


def test_a_trend_with_a_line_that_does_not_line_up_is_not_high():
    import math
    # a straight fall: the averages, the slope and the price all point down, but Dow's highs and lows do not line up
    v = V.view(_rows(DOWN), P.DAILY)["aspects"]["trend"]
    assert [e["vote"] for e in v["evidence"]] == [-1, -1, -1, 0] and v["confidence"] == "中"
    wave = V.view(_rows([300 - i * 0.4 + 8 * math.sin(i / 6) for i in range(400)]), P.DAILY)["aspects"]["trend"]
    assert 0 not in [e["vote"] for e in wave["evidence"]] and wave["confidence"] == "高"


def _hourly(closes: list[float]) -> list[dict]:
    """7 bars a day stamped "YYYY-MM-DD HH:MM" (09:00 ... 15:00), as prices_1h.csv."""
    day, out = dt.date(2026, 1, 5), []
    for i, c in enumerate(closes):
        d = day + dt.timedelta(days=i // 7)
        out.append({"date": f"{d.isoformat()} {9 + i % 7:02d}:00", "close": c, "high": c * 1.003, "low": c * 0.997,
                    "volume": 100.0 + (i % 7)})
    return out


def test_hourly_view_counts_bars_and_labels_them():
    v = V.view(_hourly(UP), P.HOURLY)
    assert v["ok"] and v["label"] == "1時間足" and v["date"] == "2026-03-03 09:00"
    trend = v["aspects"]["trend"]
    assert trend["direction"] == P.UP and "25本線" in trend["evidence"][0]["text"]
    assert "日線" not in trend["evidence"][0]["text"] and "週線" not in trend["evidence"][0]["text"]
    assert any("1本あたり" in e["text"] for e in v["aspects"]["volatility"]["evidence"])
    assert len(v["chart"]["close"]) == V.CHART[P.HOURLY] and " " in v["chart"]["close"][-1][0]
    assert V.view(_hourly(DOWN), P.HOURLY)["aspects"]["trend"]["direction"] == P.DOWN


def test_every_timeframe_has_its_settings():
    for table in (V.MA, V.SLOPE, V.CHART, V.YEAR, V.UNIT, V.RECENT, V.SHORT_VOL, V.CROSS, P.CONFIG, P.LABEL):
        assert set(table) >= {P.DAILY, P.WEEKLY, P.HOURLY}
