import json
import sys
from pathlib import Path

REPORT = Path(__file__).resolve().parents[1]
REPO = REPORT.parents[1]
sys.path[:0] = [str(REPORT), str(REPO / "tools" / "analysis"), str(REPO / "tools" / "collect" / "market"),
                str(REPO / "tools" / "collect")]

import cr_changes as CH  # noqa: E402


def _now(long="投資検討", score=0.6, step3="割安", price=500.0, roe=18.0):
    return {"horizons": {"long": {"verdict": long, "score": score}, "mid": {"verdict": "ウォッチ", "score": 0.1},
                         "short": {"verdict": "ウォッチ", "score": 0.0}},
            "step1": {"grade": "A"}, "step2": {"grade": "A"}, "step3": {"verdict": step3},
            "analyses": {"moat": {"label": "強みの持続性", "verdict": "狭い"}},
            "technical": {"state": "上昇"}, "legends": {"buffett": "好む"},
            "figures": {"price": price, "roe": roe, "margin": None, "equity": 60.0, "sales_cagr": 5.0, "per": None}}


def _prev(date="2026-11-01", **kw):
    snap = _now(**kw)
    return {"date": date, "result": snap, "figures": snap["figures"]}


def test_no_previous_report():
    out = CH.evaluate(_now(), None)
    assert not out["ok"] and out["rows"] == [] and "初回" in out["reason"]


def test_nothing_changed_keeps_the_fixed_order():
    out = CH.evaluate(_now(), _prev())
    assert out["ok"] and out["changed"] == [] and out["prev_date"] == "2026-11-01"
    items = [r["item"] for r in out["rows"]]
    assert items[:3] == ["長期の判定", "中期の判定", "短期の判定"]
    assert all(r["change"] == "変わらない" for r in out["rows"] if r["group"] == "判定")
    # figures last; a figure missing on both sides is left out
    assert [r["item"] for r in out["rows"] if r["group"] == "数値"] == ["株価", "ROE（平均）", "自己資本比率", "売上の伸び（年率）"]


def test_changed_verdicts_come_first_and_scores_are_shown():
    out = CH.evaluate(_now(long="ウォッチ", score=0.2, step3="妥当"), _prev())
    assert out["changed"] == ["長期の判定", "STEP 3（株価の妥当性）"]
    first = out["rows"][0]
    assert first["item"] == "長期の判定" and first["change"] == "投資検討 → ウォッチ"
    assert first["before"] == "投資検討（+0.60）" and first["after"] == "ウォッチ（+0.20）"
    assert out["rows"][1]["item"] == "STEP 3（株価の妥当性）"


def test_figure_differences_never_count_as_changes():
    out = CH.evaluate(_now(price=550.0, roe=16.5), _prev())
    figs = {r["item"]: r for r in out["rows"] if r["group"] == "数値"}
    assert figs["株価"]["change"] == "+10.0%" and figs["ROE（平均）"]["change"] == "-1.5ポイント"
    assert out["changed"] == []


def test_a_missing_side_is_not_a_change():
    prev = _prev()
    prev["result"]["step3"] = {}
    out = CH.evaluate(_now(), prev)
    row = next(r for r in out["rows"] if r["item"].startswith("STEP 3"))
    assert row["change"] == "—" and not row["changed"] and row["before"] == "—"


def test_previous_reads_the_newest_report_before_today(tmp_path):
    for date, figs in (("2026-10-01", {"price": 400.0}), ("2026-11-01", {"price": 450.0}), ("2026-12-01", None)):
        (tmp_path / f"{date}_company-report.md").write_text("# r\n", encoding="utf-8")
        body = {"horizons": {}, **({"figures": figs} if figs else {}), "price": {"value": 999.0}}
        (tmp_path / f"{date}_company-report.json").write_text(json.dumps(body), encoding="utf-8")
    args = ("_company-report.md", "_company-report.json", "_company-report_facts.json")
    got = CH.previous(tmp_path, "2026-12-01", *args)
    assert got["date"] == "2026-11-01" and got["figures"] == {"price": 450.0}
    # a report built before the json carried figures: only its price
    got = CH.previous(tmp_path, "2026-12-02", *args)
    assert got["date"] == "2026-12-01" and got["figures"] == {"price": 999.0}
    assert CH.previous(tmp_path, "2026-10-01", *args) is None
