import datetime as dt
import json
import sys
from pathlib import Path

import pytest

REPORT = Path(__file__).resolve().parents[1]
REPO = REPORT.parents[1]
sys.path[:0] = [str(REPORT), str(REPO / "tools" / "analysis"), str(REPO / "tools" / "collect" / "market"),
                str(REPO / "tools" / "collect")]

import cr_patterns as P  # noqa: E402
import weekly_report as WR  # noqa: E402
import wr_doc as D  # noqa: E402
import wr_review as RV  # noqa: E402
import wr_series as WS  # noqa: E402
import wr_trend as TR  # noqa: E402

TODAY = "2025-11-15"   # a Saturday: the week is 2025-11-10〜14
START, END = "2025-11-10", "2025-11-14"
DIR = "1234_test"


def _rows(n: int = 320, jump_at: str | None = None) -> list[dict]:
    start, out = dt.date(2025, 1, 1), []
    for i in range(n):
        d = (start + dt.timedelta(days=i)).isoformat()
        c = 1000 + (i % 20) * 10 + i + (150 if jump_at and d >= jump_at else 0)
        out.append({"date": d, "open": c - 5, "high": c + 15, "low": c - 15, "close": c, "volume": 10000})
    return out


def _write_prices(path: Path, rows: list[dict]) -> None:
    lines = ["date,open,high,low,close,adj_close,volume,retrieved"]
    lines += [f"{r['date']},{r['open']},{r['high']},{r['low']},{r['close']},{r['close']},{r['volume']},{TODAY}" for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _monthly(reports: Path, date: str = "2025-11-01") -> None:
    (reports / f"{date}_company-report.md").write_text("# 企業分析レポート\n", encoding="utf-8")
    (reports / f"{date}_company-report.html").write_text("<html></html>", encoding="utf-8")
    (reports / f"{date}_company-report.json").write_text(json.dumps({
        "horizons": {"short": {"verdict": "ウォッチ", "score": 0.1}, "mid": {"verdict": "投資検討", "score": 0.3},
                     "long": {"verdict": "投資検討", "score": 0.4}},
        "step1": {"grade": "A"}, "step2": {"grade": "B"}, "step3": {"verdict": "妥当"}}), encoding="utf-8")


# ---------------------------------------------------------------- the week, the review, the trend

def test_week_of_is_the_week_that_ended():
    assert RV.week_of("2025-11-15") == (START, END)          # Saturday: the week just ended
    assert RV.week_of("2025-11-16") == (START, END)          # Sunday
    assert RV.week_of("2025-11-14") == ("2025-11-03", "2025-11-07")  # Friday: the week is not over
    assert RV.monday_of("2025-11-13") == START


def test_review_against_index_and_sector_and_the_market_part():
    rows = _rows(jump_at="2025-11-12")
    index = [(r["date"], 100 + i * 0.1) for i, r in enumerate(rows)]
    sector = [(r["date"], 50.0) for r in rows]
    tech = {"daily": {"ok": True, "patterns": {"patterns": []}}}
    news = [{"date": "2025-11-12", "title": "上方修正", "summary": "", "kind": "業績", "source": "開示"},
            {"date": "2025-11-01", "title": "古い", "summary": "", "kind": "その他", "source": "開示"}]
    r = RV.evaluate(rows, index, sector, START, END, news, tech, tech, "日経平均", "機械")
    assert r["ok"] and r["week"]["trading_days"] == 5 and r["week"]["open"] == rows[313]["open"]
    assert r["week"]["change_pct"] > 10 and r["compare"]["sector"]["change"] == 0.0
    assert r["compare"]["vs_sector"] == r["week"]["change_pct"]
    big = [d for d in r["days"] if d["big"]]
    assert [d["date"] for d in big] == ["2025-11-12"] and big[0]["news"] == ["上方修正"]
    assert [n["title"] for n in r["news"]] == ["上方修正"]


def test_review_notes_an_index_that_stops_before_the_week_ends():
    rows = _rows()
    index = [(r["date"], 100.0) for r in rows if r["date"] <= "2025-11-07"]
    r = RV.evaluate(rows, index, None, START, END, [], {}, {}, "日経平均", None)
    assert r["compare"]["index"]["change"] is None and r["compare"]["vs_index"] is None and r["split"] is None
    assert any("2025-11-07 までしか無い" in n for n in r["notes"])
    assert not RV.evaluate(rows, index, None, "2026-01-05", "2026-01-09", [], {}, {}, "日経平均", None)["ok"]


def _pat(status: str) -> dict:
    return {"key": "hs_top", "name": "三尊", "start_i": 10, "status": status, "bias": "down", "trigger": 900,
            "target": 800, "invalidation": 1000, "sentence": "三尊"}


def test_pattern_events_between_the_two_weeks():
    prev = {"daily": {"patterns": {"patterns": [_pat("形成中")]}}}
    now = {"daily": {"patterns": {"patterns": [_pat("完成"), {**_pat("形成中"), "key": "double_top", "name": "ダブルトップ"}]}}}
    events = RV.pattern_events(now, prev)
    assert [e["title"] for e in events] == ["日足の三尊（下落につながる形）が完成した",
                                            "日足のダブルトップ（下落につながる形）の形成が始まった"]
    assert RV.pattern_events(prev, prev) == []


def _tech(w: str | None, wc: str, d: str | None, dc: str = "中") -> dict:
    view = lambda direction, conf, label: ({"ok": True, "label": label, "aspects": {"trend": {  # noqa: E731
        "state": "x", "direction": direction, "confidence": conf, "outlook": ""}}} if direction else {"ok": False})
    return {"weekly": view(w, wc, "週足"), "daily": view(d, dc, "日足")}


@pytest.mark.parametrize("w,wc,d,label,conf", [
    (P.UP, "中", P.UP, "上昇", "高"), (P.UP, "高", P.UP, "上昇", "高"), (P.UP, "中", P.FLAT, "上昇", "中"),
    (P.UP, "中", P.DOWN, "上昇の中の調整", "低"), (P.UP, "低", P.DOWN, "上昇の中の調整", "低"),
    (P.DOWN, "中", P.DOWN, "下降", "高"), (P.DOWN, "中", P.UP, "下降の中の戻り", "低"),
    (P.FLAT, "中", P.UP, "もみ合い（日足は上向き）", "中"), (P.FLAT, "低", P.FLAT, "もみ合い", "低"),
    (None, "中", P.DOWN, "下降", "低")])
def test_trend_rules(w, wc, d, label, conf):
    now = TR.evaluate(_tech(w, wc, d), {})["now"]
    assert (now["label"], now["confidence"]) == (label, conf)


def test_trend_change_kinds():
    up, adj, down = _tech(P.UP, "中", P.UP), _tech(P.UP, "中", P.DOWN), _tech(P.DOWN, "中", P.FLAT)
    assert TR.evaluate(up, up)["change"]["kind"] == "継続"
    assert TR.evaluate(adj, up)["change"]["kind"] == "継続（中身が変化）"
    assert TR.evaluate(down, up)["change"]["kind"] == "転換"
    assert TR.evaluate(up, {})["change"]["kind"] is None
    sign = {"stage": "初期の兆し"}
    assert TR.evaluate(up, up, sign)["change"]["kind"] == "転換の兆し"
    assert TR.evaluate(down, up, sign)["change"]["kind"] == "転換"  # a change of direction stays 転換
    assert TR.evaluate(up, up, {"stage": "兆しなし"})["change"]["kind"] == "継続"


def test_the_summary_must_name_the_stage_of_the_turn():
    facts = {"reversal": {"now": {"stage": "転換の可能性が高い"}}}
    text = "\n".join(["## 1. 今週のまとめ", "", "### 3行まとめ", "", "- 週は上げた", "- 下降が続く", "- 来週は 100 が焦点", ""])
    issues, _ = D.validate(text, "", facts, "")
    assert any("転換の兆しの段階" in i for i in issues)
    issues, _ = D.validate(text.replace("下降が続く", "下降が続くが転換の可能性が高い"), "", facts, "")
    assert not any("転換の兆しの段階" in i for i in issues)


def test_series_errors_never_carry_a_key():
    msg = WS.clean_error(RuntimeError("Max retries exceeded with url: /fred/series/observations?series_id=X&api_key=abc123"
                                      " (Caused by ProxyError('x'))"))
    assert "abc123" not in msg and "api_key" not in msg and "Caused" not in msg
    assert "abc" not in WS.clean_error("bad token=abc&x=1")


def test_series_lays_fetched_points_over_the_saved(tmp_path, monkeypatch):
    data = tmp_path / "market" / "data"
    data.mkdir(parents=True)
    (data / "japan_series.csv").write_text("series_id,date,value,retrieved\nJP_SEC_1624,2025-11-07,10,x\n", encoding="utf-8")
    import series as SE

    calls = []

    def fake(entry, start, get):
        calls.append(start)
        return [SE.Obs(entry["id"], "2025-11-14", 12.0)]
    monkeypatch.setattr(SE, "fetch", fake)
    out = WS.load(tmp_path, "japan", {"JP_SEC_1624"}, TODAY)
    assert out["series"]["JP_SEC_1624"] == [("2025-11-07", 10.0), ("2025-11-14", 12.0)]
    assert calls == ["2025-10-17"] and out["fetched"] == {"JP_SEC_1624": "2025-11-14"}
    assert WS.load(tmp_path, "japan", {"JP_SEC_1624"}, TODAY, fetch=False)["series"]["JP_SEC_1624"] == [("2025-11-07", 10.0)]


# ---------------------------------------------------------------- the script

@pytest.fixture
def root(tmp_path: Path) -> Path:
    company = tmp_path / "companies" / DIR
    (company / "data").mkdir(parents=True)
    (company / "reports").mkdir()
    (company / "raw" / "news").mkdir(parents=True)
    (company / "status.md").write_text("# status\n", encoding="utf-8")
    (company / "overview.md").write_text("# テスト株式会社（1234）\n", encoding="utf-8")
    _write_prices(company / "data" / "prices.csv", _rows(jump_at="2025-11-12"))
    (company / "raw" / "news" / "2025-11-12_press-releases.md").write_text(
        "| 日付 | 見出し | 要旨 | URL | 確度 |\n|---|---|---|---|---|\n"
        "| 2025-11-12 | 通期業績予想の上方修正 | 営業利益を 10% 上方修正 | https://example.com | 一次 |\n", encoding="utf-8")
    return tmp_path


def _run(capsys, root: Path, *argv: str) -> dict:
    code = WR.main(list(argv), root=root)
    out = json.loads(capsys.readouterr().out)
    assert (code == 0) == out.get("ok", True)
    return out


FILLS = {"summary": "- 週は大きく上がった\n- トレンドの判定を見る\n- 来週の条件を見る",
         "moves": "- 上方修正の開示があった日に大きく上がった\n- 業種の系列は無い",
         "trend": "週足と日足から判定した。",
         "outlook": "- 条件を見る\n- 決算の予定は無い"}


def test_check_prepare_fill_build(root, capsys):
    reports = root / "companies" / DIR / "reports"
    out = _run(capsys, root, "check", "--company", "1234", "--date", TODAY)
    assert out["next"] == "company-report" and out["week"] == {"start": START, "end": END}
    assert _run(capsys, root, "prepare", "--company", "1234", "--date", TODAY, "--skip-prices")["next"] == "company-report"
    _monthly(reports)
    assert _run(capsys, root, "check", "--company", "1234", "--date", TODAY)["next"] == "prepare"
    out = _run(capsys, root, "prepare", "--company", "1234", "--date", TODAY, "--skip-prices")
    assert out["ok"] and out["fill_keys"] == ["summary", "moves", "trend", "outlook"] and out["news"] == 1
    assert out["change_pct"] > 10 and out["trend"]
    assert any("取りに行っていない" in w for w in out["warnings"])
    md = reports / f"{START}_weekly-report.md"
    text = md.read_text(encoding="utf-8")
    assert "- 判定: " in text and "- 週の値動き: 始値" in text and "大きく動いた日: 11/12" in text
    assert _run(capsys, root, "check", "--company", "1234", "--date", TODAY)["next"] == "write"
    (reports / f"{START}_weekly-report_fills.json").write_text(json.dumps(FILLS, ensure_ascii=False), encoding="utf-8")
    out = _run(capsys, root, "fill", "--company", "1234", "--build")
    assert out["ok"], out
    html = (reports / f"{START}_weekly-report.html").read_text(encoding="utf-8")
    assert "トレンドの判定" in html and "上方修正" in html and "週次レポート" in html
    result = json.loads((reports / f"{START}_weekly-report.json").read_text(encoding="utf-8"))
    assert result["week"]["start"] == START and result["trend"]["label"] and result["monthly"] == "2025-11-01"
    assert _run(capsys, root, "check", "--company", "1234", "--date", "2025-11-16")["next"] == "report_existing"
    assert not _run(capsys, root, "prepare", "--company", "1234", "--date", TODAY, "--skip-prices")["ok"]
    out = _run(capsys, root, "prepare", "--company", "1234", "--date", TODAY, "--skip-prices", "--redo")
    assert out["ok"] and out["superseded"] and (reports / "2025-11-01_company-report.json").exists()


def test_build_rejects_changed_lines_and_forecasts(root, capsys):
    reports = root / "companies" / DIR / "reports"
    _monthly(reports)
    _run(capsys, root, "prepare", "--company", "1234", "--week", "2025-11-12", "--date", TODAY, "--skip-prices")
    fills = {**FILLS, "summary": "- 1行だけ", "outlook": "- 2,000円まで上がる\n- 買い時", "trend": "あ" * 200}
    (reports / f"{START}_weekly-report_fills.json").write_text(json.dumps(fills, ensure_ascii=False), encoding="utf-8")
    _run(capsys, root, "fill", "--company", "1234", "--week", START)
    md = reports / f"{START}_weekly-report.md"
    text = md.read_text(encoding="utf-8")
    md.write_text(text.replace("- 判定: ", "- はんてい: ", 1), encoding="utf-8")
    issues = "\n".join(_run(capsys, root, "build", "--company", "1234")["issues"])
    assert "スクリプトの行が変わっている" in issues and "ちょうど 3 行ではない" in issues
    assert "買い時" in issues and "株価の予想" in issues and "読み方: 200字" in issues


def test_week_news_fills_the_days_no_daily_news_covers(root, monkeypatch):
    import cr_status as S
    import news_daily as ND

    company, _ = S.resolve_company(root, "1234")
    news_dir = company.path / "raw" / "news"
    (news_dir / f"2025-11-12{ND.SUFFIX}").write_text("# 日次の開示・ニュース（2025-11-10〜2025-11-12） — テスト\n",
                                                     encoding="utf-8")
    asked = []

    def fake_tdnet(code, dates, today, *a, **k):
        asked.extend(dates)
        return [{"date": "2025-11-13", "time": "15:00", "title": "自己株式の取得", "summary": "", "url": "u"}]
    monkeypatch.setattr(ND, "tdnet", fake_tdnet)
    out = WR.week_news(company, START, "2025-11-16", TODAY, fetch=True)
    assert asked == ["2025-11-13", "2025-11-14"] and out["filled"] == asked
    assert [n["title"] for n in out["items"]] == ["自己株式の取得", "通期業績予想の上方修正"]
    assert out["items"][0]["source"] == "開示"


def test_doc_lines_without_data():
    assert D.week_lines({"ok": False, "reason": "株価が無い"}) == ["- 週の値動きを出せなかった: 株価が無い"]
    assert D.trend_lines({"now": None}) == ["- 判定: 判定保留（株価の本数が足りない）"]


def test_write_guard_rules(tmp_path):
    sys.path.insert(0, str(REPO / "tools" / "guard"))
    import write_guard as WG

    base = f"companies/{DIR}/reports"
    (tmp_path / base).mkdir(parents=True)
    for suffix in ("_weekly-report.html", "_weekly-report.json", "_weekly-report_facts.json", "_weekly-report_brief.md"):
        assert "スクリプトだけが書く" in WG.decide("Edit", f"{base}/{START}{suffix}", tmp_path, TODAY)
    md = f"{base}/{START}_weekly-report.md"
    assert "weekly_report.py prepare" in WG.decide("Edit", md, tmp_path, TODAY)
    (tmp_path / md).write_text("x", encoding="utf-8")
    assert WG.decide("Edit", md, tmp_path, TODAY) is None   # being written (no json yet), dated Monday
    assert "上書きしない" in WG.decide("Write", md, tmp_path, TODAY)
    (tmp_path / base / f"{START}_weekly-report.json").write_text("{}", encoding="utf-8")
    assert "--redo" in WG.decide("Edit", md, tmp_path, TODAY)
    assert WG.decide("Write", f"{base}/{START}_weekly-report_fills.json", tmp_path, TODAY) is None
