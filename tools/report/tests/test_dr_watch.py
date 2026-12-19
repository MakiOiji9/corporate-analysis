import datetime as dt
import sys
from pathlib import Path

REPORT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPORT)]

import dr_watch as W  # noqa: E402


def _rows(closes: list[float], volume: float = 1000.0, spread: float = 1.0) -> list[dict]:
    start = dt.date(2025, 1, 1)
    return [{"date": (start + dt.timedelta(days=i)).isoformat(), "close": c, "high": c + spread, "low": c - spread,
             "volume": volume} for i, c in enumerate(closes)]


def _levels(supports: list[float], resistances: list[float]) -> dict:
    return {"supports": [{"price": p, "labels": ["直近の底"]} for p in supports],
            "resistances": [{"price": p, "labels": ["75日線", "直近の天井"]} for p in resistances]}


def test_level_points_near_resistance_and_the_range():
    pts = {p["key"]: p for p in W.level_points(100.0, 2.0, _levels([90.0], [102.0, 110.0]))}
    assert "level_resistance" in pts and "level_support" not in pts  # the support is 5 ATRs away
    r = pts["level_resistance"]
    assert r["title"] == "抵抗線 102 を上抜けるか" and r["bias"] == W.UP and r["score"] > W.MIN_SCORE
    assert "次の抵抗線 110" in r["conditions"][0] and "支持線 90" in r["conditions"][1]
    assert pts["level_range"]["score"] == W.RANGE_SCORE


def test_closer_level_scores_higher():
    near = W.level_points(100.0, 2.0, _levels([], [100.5]))[0]["score"]
    far = W.level_points(100.0, 2.0, _levels([], [102.9]))[0]["score"]
    assert near > far


def test_hourly_levels_score_lower_and_skip_a_repeated_daily_level():
    daily = _levels([96.0], [102.0])
    hourly = {p["key"]: p for p in W.level_points(100.0, 2.0, _levels([98.0], [102.2]), "1時間足", W.HOURLY_PENALTY, daily)}
    assert "level_hourly_resistance" not in hourly  # 102.2 is within SAME_LEVEL_ATR × ATR of the daily 102
    sup = hourly["level_hourly_support"]
    assert sup["timeframe"] == "1時間足" and sup["title"] == "1時間足の支持線 98.00 を守れるか"
    assert "level_range" not in hourly and "level_hourly_range" not in hourly  # the range is the daily one only
    plain = {p["key"]: p for p in W.level_points(100.0, 2.0, _levels([98.0], []))}
    assert sup["score"] == plain["level_support"]["score"] - W.HOURLY_PENALTY


def test_evaluate_takes_the_hourly_view():
    closes = [100.0 + (i % 10) for i in range(300)]
    hourly = {"ok": True, "label": "1時間足", "aspects": {"levels": _levels([closes[-1] - 0.5], [])},
              "patterns": {"patterns": [_pattern("形成中", W.DOWN, closes[-1] - 1, 90.0, 120.0)]}}
    out = W.evaluate(_rows(closes), {"hourly": hourly}, [])
    keys = {p["key"] for p in out["points"]} | {o["key"] for o in out["others"]}
    assert "level_hourly_support" in keys and "pattern_hourly_hs_top" in keys


def test_ma_cross_today():
    closes = [100.0] * 80 + [95.0] + [101.0]  # below the 25-day line yesterday, above it today
    keys = {p["key"] for p in W.ma_points(closes, [str(i) for i in range(len(closes))])}
    assert "ma25_up" in keys and "ma75_up" in keys


def test_golden_cross_near_and_made():
    # a long fall then a steady rise: the 25-day line climbs toward the 75-day line
    closes = [200 - i for i in range(100)] + [100 + i * 0.8 for i in range(40)]
    found = None
    for n in range(100, 140):
        pts = {p["key"]: p for p in W.ma_points(closes[:n], [str(i) for i in range(n)])}
        if "ma_cross_near" in pts and found is None:
            found = ("near", pts["ma_cross_near"])
        if "ma_cross" in pts:
            assert pts["ma_cross"]["bias"] == W.UP and "ゴールデンクロス" in pts["ma_cross"]["title"]
            assert found and found[0] == "near" and found[1]["bias"] == W.UP
            return
    raise AssertionError("ゴールデンクロスが見つからない")


def test_new_highs():
    closes = [100.0 + (i % 5) for i in range(300)] + [120.0]
    assert [p["key"] for p in W.high_low_points(closes, 2.0)] == ["high_52w"]
    closes = [100.0 + (i % 5) for i in range(300)] + [103.5]
    assert [p["key"] for p in W.high_low_points(closes, 2.0)] == ["near_high_52w"]


def test_rsi_band_volume_and_big_move():
    closes = [100.0 + (i % 3) * 0.1 for i in range(120)] + [100 + i * 2 for i in range(1, 14)] + [140.0]
    rows = _rows(closes)
    rows[-1]["volume"] = 5000.0
    ind = W.indicators(rows)
    keys = {p["key"] for p in W.momentum_points(closes, ind) + W.move_points(rows, ind)}
    assert {"rsi_high", "band_upper", "volume_spike"} <= keys
    assert ind["volume_ratio"] == 5.0 and ind["change"] == 14.0
    assert "big_move" in keys


def test_squeeze():
    closes = [100.0 + (5 if i % 2 else -5) for i in range(200)] + [100.0 + (0.1 if i % 2 else -0.1) for i in range(40)]
    ind = W.indicators(_rows(closes))
    assert "squeeze" in {p["key"] for p in W.momentum_points(closes, ind)}


def _tech(patterns: list[dict], timeframe: str = "daily") -> dict:
    return {timeframe: {"ok": True, "label": {"daily": "日足", "weekly": "週足", "hourly": "1時間足"}[timeframe],
                        "patterns": {"patterns": patterns}}}


def _pattern(status: str, bias: str, trigger: float, target: float | None, inv: float | None) -> dict:
    return {"key": "hs_top", "name": "ヘッドアンドショルダー（三尊天井）", "status": status, "bias": bias,
            "trigger": trigger, "target": target, "invalidation": inv, "sentence": "説明。",
            "history": {"n": 3, "after": 20, "unit": "日", "hit_rate": 0.5, "ref": True}}


def test_forming_pattern_near_its_trigger():
    near = W.pattern_points(1000.0, 20.0, _tech([_pattern("形成中", W.DOWN, 980.0, 900.0, 1060.0)]))[0]
    assert "三尊天井）が成立するか" in near["title"] and "980 を割り込むと成立" in near["title"]
    assert near["bias"] == W.DOWN and near["score"] >= 60
    assert any("1,060 を上抜ける" in c for c in near["conditions"])
    far = W.pattern_points(1000.0, 20.0, _tech([_pattern("形成中", W.DOWN, 800.0, 700.0, 1060.0)]))[0]
    assert far["score"] == 45
    weekly = W.pattern_points(1000.0, 20.0, _tech([_pattern("形成中", W.DOWN, 980.0, 900.0, 1060.0)], "weekly"))[0]
    assert weekly["score"] == near["score"] - W.WEEKLY_PENALTY and "週足" in weekly["title"]
    hourly = W.pattern_points(1000.0, 20.0, _tech([_pattern("形成中", W.DOWN, 980.0, 900.0, 1060.0)], "hourly"))[0]
    assert hourly["score"] == near["score"] - W.HOURLY_PENALTY and hourly["timeframe"] == "1時間足"
    assert hourly["key"] == "pattern_hourly_hs_top"


def test_done_pattern_near_its_failure_line_and_failed():
    done = W.pattern_points(1000.0, 20.0, _tech([_pattern("完成", W.DOWN, 1040.0, 900.0, 1010.0)]))[0]
    assert "失敗の線 1,010 に近い" in done["title"] and done["score"] == 75
    failed = W.pattern_points(1000.0, 20.0, _tech([_pattern("失敗", W.DOWN, 1040.0, 900.0, 1010.0)]))[0]
    assert failed["bias"] == W.UP and failed["score"] < W.MIN_SCORE


def test_news_points_recent_and_ranked():
    news = [{"date": "2025-03-01", "title": "古い", "summary": "", "kind": "決算"},
            {"date": "2025-03-09", "title": "提携", "summary": "", "kind": "M&A・提携"},
            {"date": "2025-03-10", "title": "上方修正", "summary": "要旨", "kind": "業績修正"},
            {"date": "2025-03-10", "title": "その他", "summary": "", "kind": "その他"}]
    pts = W.news_points(news, "2025-03-10")
    assert [p["title"] for p in pts] == ["開示: 上方修正", "開示: 提携"] and pts[0]["score"] == 85
    assert "要旨" in pts[0]["facts"]


def test_select_floor_limit_and_fallback():
    mk = lambda k, s: {"key": k, "score": s}  # noqa: E731
    chosen = W.select([mk("a", 40), mk("b", 90), mk("c", 70), mk("d", 70), mk("e", 60), mk("f", 55), mk("g", 51)])
    assert [c["key"] for c in chosen] == ["b", "c", "d", "e", "f"] and [c["no"] for c in chosen] == [1, 2, 3, 4, 5]
    assert [c["key"] for c in W.select([mk("level_range", 30), mk("x", 20)])] == ["level_range"]
    assert [c["key"] for c in W.select([mk("level_range", 60), mk("level_support", 70)])] == ["level_support"]
    assert W.select([]) == []


def test_evaluate_without_enough_rows():
    r = W.evaluate(_rows([100.0] * 5), None, [])
    assert not r["ok"] and r["points"] == []


def test_evaluate_end_to_end():
    closes = [100.0 + (i % 7) for i in range(300)]
    tech = {"daily": {"ok": True, "label": "日足", "aspects": {"levels": _levels([closes[-1] - 1], [closes[-1] + 2])},
                      "patterns": {"patterns": []}}}
    r = W.evaluate(_rows(closes), tech, [])
    assert r["ok"] and 1 <= len(r["points"]) <= W.MAX_POINTS
    assert all(p["score"] >= W.MIN_SCORE for p in r["points"]) or len(r["points"]) == 1


def test_reversal_point_scores_a_raised_stage_high():
    import tr_reversal as R
    rev = {"ok": True, "base": "down", "toward": "up", "stage": R.LIKELY, "level": 2, "since": None,
           "signs": [{"timeframe": "日足", "text": "終値が戻り高値を上抜けた"}],
           "confirm": {"label": "26週線", "price": 1100.0}, "negate": {"label": "直近の安値", "price": 900.0}}
    raised = W.reversal_points(1000.0, 20.0, rev, {"kind": "上がった", "raised": True, "text": "初期の兆し → 転換の可能性が高い"})
    assert raised[0]["score"] == W.REVERSAL_RAISED and raised[0]["kind"] == W.REVERSAL and "上がった" in raised[0]["title"]
    assert raised[0]["prices"] == {"確認ライン": 1100.0, "否定ライン": 900.0} and raised[0]["conditions"]
    kept = W.reversal_points(1000.0, 20.0, rev, {"kind": "変わらない", "raised": False, "text": "x"})
    assert kept[0]["score"] == W.REVERSAL_HIGH
    near = W.reversal_points(1080.0, 20.0, rev, None)
    assert near[0]["score"] == W.REVERSAL_HIGH + W.REVERSAL_NEAR
    assert W.reversal_points(1000.0, 20.0, {**rev, "stage": R.NONE, "level": 0}, None) == []
