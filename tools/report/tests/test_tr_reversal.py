import datetime as dt
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cr_patterns as P  # noqa: E402
import tr_reversal as R  # noqa: E402


def _rows(n_down: int = 420, n_up: int = 0, up: float = 0.012) -> list[dict]:
    """A long fall (with a wave) and then n_up days of rise with volume spikes."""
    d, out, p = dt.date(2024, 1, 1), [], 2000.0
    while len(out) < n_down + n_up:
        if d.weekday() < 5:
            k = len(out)
            p *= 1 + (-0.0016 if k < n_down else up) + 0.01 * math.sin(k / 3)
            out.append({"date": d.isoformat(), "close": round(p, 2), "high": round(p * 1.01, 2), "low": round(p * 0.99, 2),
                        "volume": 1000 + (2500 if k >= n_down and k % 7 == 0 else 0)})
        d += dt.timedelta(days=1)
    return out


def test_a_falling_stock_without_a_rebound_has_no_sign():
    r = R.evaluate(_rows())
    assert r["ok"] and r["base"] == P.DOWN and r["toward"] == P.UP
    assert r["stage"] == R.NONE and r["points"] < R.EARLY_POINTS


def test_a_rebound_against_the_fall_raises_the_stage_and_gives_the_lines():
    r = R.evaluate(_rows(n_up=10))
    assert r["base"] == P.DOWN and r["level"] >= R.STAGES.index(R.EARLY)
    assert r["signs"] and all(x["timeframe"] in ("日足", "週足") for x in r["signs"])
    close = _rows(n_up=10)[-1]["close"]
    assert r["confirm"]["price"] > close and r["negate"]["price"] < close
    conds = R.condition_lines(r)
    assert any("上抜ける" in c and "転換の確認" in c for c in conds) and any("割り込む" in c for c in conds)


def test_too_few_rows():
    r = R.evaluate(_rows()[:30])
    assert not r["ok"] and r["stage"] is None


def test_a_stage_goes_up_at_once_and_down_only_after_three_days(monkeypatch):
    seq = iter([])

    def fake_raw(rows, patterns=None):
        level = next(seq)
        return {"ok": True, "base": P.DOWN, "toward": P.UP, "stage": R.STAGES[level], "level": level, "points": level,
                "signs": [], "confirm": None, "negate": None, "text": R.STAGES[level]}

    monkeypatch.setattr(R, "raw", fake_raw)
    monkeypatch.setattr(R, "lines", lambda rows, base, stage: (None, None))
    rows = _rows()[:R.V.MIN_ROWS + 5]
    days = len(rows) - R.V.MIN_ROWS  # the replayed days before today

    def run(history: list[int], today: int) -> dict:
        nonlocal seq
        levels = [0] * (days - len(history)) + history
        seq = iter([today] + levels)  # evaluate asks for today first, then replays the window
        return R.evaluate(rows)

    up = run([0, 0], 2)
    assert up["stage"] == R.LIKELY and not up["held"]
    held = run([0, 2, 1], 1)  # two days below (with today): kept
    assert held["stage"] == R.LIKELY and held["held"] and held["raw_stage"] == R.EARLY and held["hold_left"] == 1
    down = run([0, 2, 1, 1], 1)  # the third day below: down to the highest of those days
    assert down["stage"] == R.EARLY and not down["held"]


def test_change_marks_a_raised_stage():
    a = {"ok": True, "base": P.DOWN, "stage": R.EARLY, "level": 1}
    b = {"ok": True, "base": P.DOWN, "stage": R.LIKELY, "level": 2}
    assert R.change(a, b)["raised"] and R.change(a, b)["kind"] == "上がった"
    assert not R.change(b, a)["raised"] and R.change(b, a)["kind"] == "下がった"
    assert R.change(None, b)["kind"] is None


def test_shifts_and_retarget():
    r = {"ok": True, "base": P.DOWN, "toward": P.UP, "stage": R.LIKELY, "level": 2,
         "confirm": {"label": "26週線", "price": 1100.0}, "negate": {"label": "直近の安値", "price": 900.0}}
    assert R.shifts(r) == {"bull": 1, "bear": -1}
    assert R.shifts({**r, "stage": R.EARLY, "level": 1}) == {}
    bull = {"key": "bull", "trigger": 1050.0, "target": 1080.0, "invalidation": 950.0, "text": "強気。"}
    levels = [{"label": "26週線", "price": 1150.0}, {"label": "直近の高値", "price": 1200.0}]
    out = R.retarget(bull, {**r, "stage": R.EARLY, "level": 1}, levels)
    assert out["trigger"] == 1100.0 and out["invalidation"] == 900.0 and out["retargeted"]
    assert out["target"] == 1200.0  # the target is beyond the 確認ライン, and not the same-named line
    assert "転換の確認" in out["text"]
    bear = {"key": "bear", "trigger": 950.0, "target": 900.0, "invalidation": 1050.0, "text": "弱気。"}
    assert R.retarget(bear, r, levels) == bear
    assert R.retarget(bull, {**r, "stage": R.NONE, "level": 0}, levels) == bull
