import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cr_judge as J  # noqa: E402
import dr_strategy as DS  # noqa: E402


def _view(bull="中", base="中", bear="低", supports=(950.0,), resistances=(1050.0,)) -> dict:
    sc = {"bull": {"name": "強気", "trigger": 1050.0, "target": 1100.0, "invalidation": 950.0, "confidence": bull, "text": "強気。"},
          "base": {"name": "基本（もみ合い）", "trigger": None, "target": None, "invalidation": None, "confidence": base,
                   "text": "基本。"},
          "bear": {"name": "弱気", "trigger": 950.0, "target": 900.0, "invalidation": 1050.0, "confidence": bear, "text": "弱気。"}}
    return {"ok": True, "date": "2026-03-10 15:00", "overall": {"scenarios": sc},
            "aspects": {"levels": {"supports": [{"price": p, "labels": ["直近の底"]} for p in supports],
                                   "resistances": [{"price": p, "labels": ["直近の天井"]} for p in resistances]}}}


def _tech() -> dict:
    lines = [{"label": "直近の安値", "price": 900.0}, {"label": "26週線", "price": 960.0},
             {"label": "直近の高値", "price": 1100.0}, {"label": "52週高値", "price": 1200.0}]
    return {"ok": True, "current": 1000.0, "date": "2026-03-10", "state": "もみ合い",
            "levels": {"atr": 20.0, "lines": lines, "stop": {"label": "26週線の 1 ATR 下", "price": 940.0}}}


def test_the_short_verdict_moves_the_daily_confidence_one_step():
    out = DS.build(_view(), _view(), _tech(), {}, {}, J.CONSIDER)
    daily = {r["key"]: r for r in out["daily"]}
    assert daily["bull"]["confidence"] == "高" and daily["bull"]["technical"] == "中" and daily["bull"]["moved"]
    assert daily["bear"]["confidence"] == "低"  # already the lowest
    assert daily["base"]["confidence"] == "中" and not daily["base"]["moved"]
    assert out["daily"][0]["key"] == "bull" and out["daily_leading"] == "強気"
    hourly = {r["key"]: r for r in out["hourly"]}
    assert hourly["bull"]["confidence"] == "中"  # the hourly scenarios are not weighted
    passed = DS.build(_view(), _view(), _tech(), {}, {}, J.PASS)
    daily = {r["key"]: r for r in passed["daily"]}
    assert daily["bull"]["confidence"] == "低" and daily["bear"]["confidence"] == "中"
    assert passed["pass_note"] and passed["buys"]  # the candidates are shown with a note
    watch = DS.build(_view(), _view(), _tech(), {}, {}, J.WATCH)
    assert all(not r["moved"] for r in watch["daily"]) and not watch["pass_note"]
    assert watch["daily_leading"] is None  # 強気 and 基本 tie


def test_entries_stops_and_the_holder_levels():
    out = DS.build(_view(), _view(supports=(980.0,), resistances=(1020.0,)), _tech(), {"per_cheap": 850.0}, {}, J.WATCH)
    assert out["valuation"]
    labels = [b["label"] for b in out["buys"]]
    assert labels[0] == "今の株価" and any("PER" in x for x in labels)
    now = out["buys"][0]
    assert now["stop"]["price"] < now["price"] and now["target1"]["price"] > now["price"] and now["rr"] is not None
    h = out["holder"]
    assert h["take"] and h["exit"][0]["price"] == 940.0
    assert h["hourly"]["support"]["price"] == 980.0 and h["hourly"]["resistance"]["price"] == 1020.0


def test_no_views():
    out = DS.build({"ok": False}, {"ok": False}, {"ok": False}, None, {}, None)
    assert not out["ok"] and out["daily"] == [] and out["buys"] == []


def _turn(stage: str = "転換の可能性が高い", toward: str = "up") -> dict:
    import tr_reversal as R
    base = "down" if toward == "up" else "up"
    price = 1080.0 if toward == "up" else 930.0
    return {"ok": True, "base": base, "toward": toward, "stage": stage, "level": R.STAGES.index(stage),
            "confirm": {"label": "26週線", "price": price}, "negate": {"label": "直近の安値", "price": 920.0},
            "since": None}


def test_the_turn_moves_the_confidence_within_one_step_with_the_monthly_verdict():
    out = DS.build(_view(), _view(), _tech(), {}, {}, J.WATCH, _turn())
    daily = {r["key"]: r for r in out["daily"]}
    assert daily["bull"]["confidence"] == "高" and "転換の兆し" in out["weight"]
    both = DS.build(_view(), _view(), _tech(), {}, {}, J.CONSIDER, _turn())
    assert {r["key"]: r for r in both["daily"]}["bull"]["confidence"] == "高"  # +1 and +1 is one step
    against = DS.build(_view(), _view(), _tech(), {}, {}, J.PASS, _turn())
    assert {r["key"]: r for r in against["daily"]}["bull"]["confidence"] == "中"  # −1 and +1 cancel
    assert "合わせて1段階まで" in against["weight"]
    early = DS.build(_view(), _view(), _tech(), {}, {}, J.WATCH, _turn("初期の兆し"))
    assert {r["key"]: r for r in early["daily"]}["bull"]["confidence"] == "中"  # 初期の兆し does not move it


def test_the_turn_sets_the_trigger_adds_a_candidate_and_names_the_risk():
    out = DS.build(_view(), _view(), _tech(), {}, {}, J.WATCH, _turn("初期の兆し"))
    bull = next(r for r in out["daily"] if r["key"] == "bull")
    assert bull["trigger"] == 1080.0 and bull["invalidation"] == 920.0 and bull["retargeted"]
    assert {r["key"]: r for r in out["hourly"]}["bull"]["trigger"] == 1050.0  # the hourly ones stay
    confirm = [b for b in out["buys"] if b["kind"] == "confirm"]
    assert confirm and confirm[0]["price"] == 1080.0 and any("だまし" in x for x in confirm[0]["risks"])
    assert all(any("転換の兆し" in x for x in b["risks"]) for b in out["buys"] if b["kind"] != "confirm")
    down = DS.build(_view(), _view(), _tech(), {}, {}, J.WATCH, _turn("初期の兆し", "down"))
    assert any("転換の確認ライン" in x["label"] and x["price"] == 930.0 for x in down["holder"]["exit"])
    assert not any(b["kind"] == "confirm" for b in down["buys"])
    none = DS.build(_view(), _view(), _tech(), {}, {}, J.WATCH, _turn("兆しなし"))
    assert not any(b["kind"] == "confirm" for b in none["buys"]) and not any(r.get("retargeted") for r in none["daily"])
