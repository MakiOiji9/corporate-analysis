import datetime as dt
import json
import re
import sys
from pathlib import Path

import pytest

REPORT = Path(__file__).resolve().parents[1]
REPO = REPORT.parents[1]
sys.path[:0] = [str(REPORT), str(REPO / "tools" / "analysis"), str(REPO / "tools" / "collect" / "market"),
                str(REPO / "tools" / "collect")]

import an_common as A  # noqa: E402
import daily_report as DR  # noqa: E402
import dr_doc as D  # noqa: E402
import news_daily as ND  # noqa: E402

TODAY = "2026-03-10"
DIR = "1234_test"


def _prices(path: Path, n: int = 320) -> None:
    start = dt.date(2025, 1, 1)
    lines = ["date,open,high,low,close,adj_close,volume,retrieved"]
    for i in range(n):
        c = 1000 + (i % 20) * 10 + i
        lines.append(f"{(start + dt.timedelta(days=i)).isoformat()},{c},{c + 15},{c - 15},{c},{c},10000,{TODAY}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _hourly(path: Path, days: int = 60) -> None:
    """1-hour bars (7 a day, Tokyo's 09:00-15:00) ending on the daily file's last day."""
    end = dt.date(2025, 1, 1) + dt.timedelta(days=319)
    lines = ["date,open,high,low,close,volume,retrieved"]
    for k in range(days):
        d = end - dt.timedelta(days=days - 1 - k)
        for h in range(7):
            c = 1300 + (k % 10) * 5 + h
            lines.append(f"{d.isoformat()} {9 + h:02d}:00,{c},{c + 3},{c - 3},{c},{0 if h in (0, 2, 6) else 500},{TODAY}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _monthly(reports: Path, date: str = "2026-03-01") -> None:
    (reports / f"{date}_company-report.md").write_text("# 企業分析レポート\n", encoding="utf-8")
    (reports / f"{date}_company-report.html").write_text("<html></html>", encoding="utf-8")
    (reports / f"{date}_company-report.json").write_text(json.dumps({
        "horizons": {"short": {"verdict": "ウォッチ", "score": 0.1}, "mid": {"verdict": "投資検討", "score": 0.3},
                     "long": {"verdict": "投資検討", "score": 0.4}},
        "step1": {"grade": "A"}, "step2": {"grade": "B"}, "step3": {"verdict": "妥当"},
        "html": f"companies/{DIR}/reports/{date}_company-report.html"}), encoding="utf-8")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    company = tmp_path / "companies" / DIR
    (company / "data").mkdir(parents=True)
    (company / "reports").mkdir()
    (company / "raw" / "news").mkdir(parents=True)
    (company / "status.md").write_text("# status\n", encoding="utf-8")
    (company / "overview.md").write_text("# テスト株式会社（1234）\n", encoding="utf-8")
    _prices(company / "data" / "prices.csv")
    (company / "raw" / "news" / "2026-03-09_press-releases.md").write_text(
        "| 日付 | 見出し | 要旨 | URL | 確度 |\n|---|---|---|---|---|\n"
        "| 2026-03-08 | 通期業績予想の上方修正 | 営業利益を 10% 上方修正 | https://example.com | 一次 |\n", encoding="utf-8")
    return tmp_path


WEB_ROW = "| 2026-03-09 | テスト社が新工場を検討と報道 | 新工場の建設を検討 | https://example.com/news | 二次 |"


def _news(root: Path, earnings: str | None = "2026-03-12", fill: bool = True, errors: tuple = ()) -> Path:
    """Today's daily-news file as news_daily.run writes it, with the writer's FILL done when `fill`."""
    disclosures = [{"date": TODAY, "time": "15:00", "title": "自己株式の取得に関するお知らせ", "summary": "",
                    "url": "https://example.com/a.pdf"}]
    e = {"date": earnings, "period": "本決算", "asof": "2026-03-09"} if earnings else None
    text = ND.render("テスト株式会社", "1234", TODAY, "2026-03-03", True, disclosures, e, list(errors), 7)
    if fill:
        text = re.sub(r"<!-- FILL:queries .*?-->", "テスト株式会社 ニュース", text, flags=re.S)
        text = re.sub(r"<!-- FILL:web .*?-->", WEB_ROW, text, flags=re.S)
        text = re.sub(r"<!-- FILL:earnings .*?-->", ND.NOT_FOUND, text, flags=re.S)
    path = root / "companies" / DIR / "raw" / "news" / f"{TODAY}{ND.SUFFIX}"
    path.write_text(text, encoding="utf-8")
    return path


def _run(capsys, root: Path, *argv: str) -> dict:
    code = DR.main(list(argv) + ["--date", TODAY], root=root)
    out = json.loads(capsys.readouterr().out)
    assert (code == 0) == out.get("ok", True)
    return out


def _fills(md: Path) -> dict:
    text = md.read_text(encoding="utf-8")
    out = {"summary": "- 終値と前日比を見る\n- 注目1 を見る\n- 上方修正の開示がある",
           "news": "- 上方修正の開示があった。注目ポイントの水準を試す材料になる",
           "strategy": "先頭のシナリオのきっかけの価格を終値で抜けるかを見る。保有している場合は損切りの目安を下回るかを見る。"}
    for line in text.splitlines():
        if "FILL:point_" in line:
            key = line.split("FILL:")[1].split()[0]
            out[key] = "条件が満たされると、今の流れが変わったことになる。"
    return out


def test_check_needs_the_monthly_report_first(root, capsys):
    out = _run(capsys, root, "check", "--company", "1234")
    assert out["next"] == "company-report" and out["monthly"] is None
    out = _run(capsys, root, "prepare", "--company", "1234", "--skip-prices")
    assert not out["ok"] and out["next"] == "company-report"


def test_prepare_fill_build(root, capsys):
    reports = root / "companies" / DIR / "reports"
    _monthly(reports)
    assert _run(capsys, root, "check", "--company", "1234")["next"] == "news"
    _news(root)
    assert _run(capsys, root, "check", "--company", "1234")["next"] == "prepare"
    out = _run(capsys, root, "prepare", "--company", "1234", "--skip-prices")
    assert out["ok"] and not out["kept"] and out["points"] and out["news"] == 3 and out["earnings"] == "2026-03-12"
    assert out["fills_json"].endswith(f"{TODAY}_daily-report_fills.json")
    assert "summary" in out["fill_keys"] and "news" in out["fill_keys"]
    md = reports / f"{TODAY}_daily-report.md"
    assert (reports / f"{TODAY}_daily-report_facts.json").exists() and (reports / f"{TODAY}_daily-report_brief.md").exists()
    assert (root / "companies" / DIR / "analysis" / "technical" / "technical.json").exists()
    assert _run(capsys, root, "check", "--company", "1234")["next"] == "write"
    (reports / f"{TODAY}_daily-report_fills.json").write_text(json.dumps(_fills(md), ensure_ascii=False), encoding="utf-8")
    out = _run(capsys, root, "fill", "--company", "1234", "--build")
    assert out["ok"], out
    html = (reports / f"{TODAY}_daily-report.html").read_text(encoding="utf-8")
    assert "今日の注目" in html and "上方修正" in html and "2026-03-01_company-report.html" in html
    assert "新工場" in html and "報道" in html and "あと2日" in html
    assert "売買シナリオ（参考）" in html and "まだ保有していない場合" in html and "保有している場合" in html
    assert "先頭のシナリオのきっかけの価格" in html
    result = json.loads((reports / f"{TODAY}_daily-report.json").read_text(encoding="utf-8"))
    assert result["monthly"] == "2026-03-01" and result["points"]
    assert result["strategy"]["short_verdict"] == "ウォッチ"
    facts = json.loads((reports / f"{TODAY}_daily-report_facts.json").read_text(encoding="utf-8"))
    assert facts["strategy"]["buys"] and not facts["strategy"]["valuation"]  # no valuation analysis in the fixture
    assert _run(capsys, root, "check", "--company", "1234")["next"] == "report_existing"
    assert not _run(capsys, root, "prepare", "--company", "1234", "--skip-prices")["ok"]
    # --redo moves today's daily report aside, never the monthly report
    out = _run(capsys, root, "prepare", "--company", "1234", "--skip-prices", "--redo")
    assert out["ok"] and out["superseded"]
    assert (reports / "2026-03-01_company-report.json").exists()


def test_hourly_bars_feed_the_chart_the_brief_and_the_points(root, capsys):
    reports = root / "companies" / DIR / "reports"
    _monthly(reports)
    _news(root)
    out = _run(capsys, root, "prepare", "--company", "1234", "--skip-prices", "--skip-news")
    assert any("1時間足が無い" in w for w in out["warnings"])  # no data/prices_1h.csv yet
    _hourly(root / "companies" / DIR / "data" / "prices_1h.csv")
    out = _run(capsys, root, "prepare", "--company", "1234", "--skip-prices", "--skip-news", "--redo")
    assert not any("1時間足" in w for w in out["warnings"]), out["warnings"]
    facts = json.loads((reports / f"{TODAY}_daily-report_facts.json").read_text(encoding="utf-8"))
    hourly = facts["technical"]["hourly"]
    assert hourly["ok"] and hourly["label"] == "1時間足" and hourly["date"].endswith(" 15:00")
    assert len(facts["technical"]["hourly_view"]["chart"]["close"]) == 140
    brief = (reports / f"{TODAY}_daily-report_brief.md").read_text(encoding="utf-8")
    assert "### 1時間足（" in brief
    md = reports / f"{TODAY}_daily-report.md"
    (reports / f"{TODAY}_daily-report_fills.json").write_text(json.dumps(_fills(md), ensure_ascii=False), encoding="utf-8")
    assert _run(capsys, root, "fill", "--company", "1234", "--build")["ok"]
    html = (reports / f"{TODAY}_daily-report.html").read_text(encoding="utf-8")
    assert "1時間足の株価とチャートパターン" in html and "日足の株価とチャートパターン" in html
    assert "25本線" in html and "夜と休日の間は詰めて描く" in html


def test_a_started_draft_is_kept(root, capsys):
    reports = root / "companies" / DIR / "reports"
    _monthly(reports)
    _news(root)
    _run(capsys, root, "prepare", "--company", "1234", "--skip-prices")
    md = reports / f"{TODAY}_daily-report.md"
    text = md.read_text(encoding="utf-8")
    md.write_text(text.replace(text[text.index("<!-- FILL:summary"):text.index("-->", text.index("<!-- FILL:summary")) + 3],
                               "- 1\n- 2\n- 3"), encoding="utf-8")
    out = _run(capsys, root, "prepare", "--company", "1234", "--skip-prices")
    assert out["kept"] and "summary" not in out["fill_keys"]


def test_build_rejects_changed_lines_forecasts_and_lengths(root, capsys):
    reports = root / "companies" / DIR / "reports"
    _monthly(reports)
    _news(root)
    _run(capsys, root, "prepare", "--company", "1234", "--skip-prices")
    md = reports / f"{TODAY}_daily-report.md"
    fills = _fills(md)
    fills["summary"] = "- 1行だけ"
    fills["point_1"] = "買い時になる。" + "あ" * 200
    (reports / f"{TODAY}_daily-report_fills.json").write_text(json.dumps(fills, ensure_ascii=False), encoding="utf-8")
    _run(capsys, root, "fill", "--company", "1234")
    text = md.read_text(encoding="utf-8")
    md.write_text(text.replace("- 種類:", "- しゅるい:", 1), encoding="utf-8")
    out = _run(capsys, root, "build", "--company", "1234")
    issues = "\n".join(out["issues"])
    assert not out["ok"]
    assert "スクリプトの行が変わっている" in issues and "ちょうど 3 行ではない" in issues
    assert "買い時" in issues and "注目1:" in issues


def test_the_news_step_comes_before_prepare(root, capsys):
    reports = root / "companies" / DIR / "reports"
    _monthly(reports)
    out = _run(capsys, root, "prepare", "--company", "1234", "--skip-prices")
    assert not out["ok"] and out["next"] == "news"
    path = _news(root, earnings=None, fill=False)
    assert _run(capsys, root, "check", "--company", "1234")["next"] == "news_write"
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"<!-- FILL:queries .*?-->", "x", text, flags=re.S)
    text = re.sub(r"<!-- FILL:web .*?-->", "| 3/9 | 記事 | 要旨 | example.com | 二次 |", text, flags=re.S)
    path.write_text(re.sub(r"<!-- FILL:earnings .*?-->", "未定", text, flags=re.S), encoding="utf-8")
    out = _run(capsys, root, "check", "--company", "1234")
    assert out["next"] == "news_fix" and len(out["news"]["issues"]) == 3


def test_skip_news_is_a_warning_and_fetch_errors_are_listed(root, capsys):
    reports = root / "companies" / DIR / "reports"
    _monthly(reports)
    out = _run(capsys, root, "prepare", "--company", "1234", "--skip-prices", "--skip-news")
    assert out["ok"]
    facts = json.loads((reports / f"{TODAY}_daily-report_facts.json").read_text(encoding="utf-8"))
    assert any("開示・ニュース" in w for w in facts["warnings"]) and facts["earnings"] is None
    _news(root, errors=("TDnet: 503 Server Error",))
    out = _run(capsys, root, "prepare", "--company", "1234", "--skip-prices", "--redo")
    facts = json.loads((reports / f"{TODAY}_daily-report_facts.json").read_text(encoding="utf-8"))
    assert any("TDnet: 503" in w for w in facts["warnings"]) and facts["earnings"]["days"] == 2
    assert any(p["key"] == "earnings" for p in facts["watch"]["points"])


def test_monthly_reports_and_daily_reports_are_pruned_apart(tmp_path):
    reports = tmp_path
    for d in ("2026-01-01", "2026-02-01", "2026-03-01"):
        _monthly(reports, d)
    for i in range(1, 6):
        d = f"2026-03-0{i}"
        for suffix in (DR.MD_SUFFIX, DR.JSON_SUFFIX, DR.HTML_SUFFIX):
            (reports / f"{d}{suffix}").write_text("x", encoding="utf-8")
    removed = A.prune(reports, DR.MD_SUFFIX, keep=2, only_kind=True)
    names = sorted(p.name for p in reports.iterdir())
    assert all("daily-report" in p.name for p in removed) and len(removed) == 9
    assert "2026-01-01_company-report.json" in names and "2026-03-04_daily-report.md" in names
    removed = A.prune(reports, "_company-report.md", only_kind=True)
    assert all("company-report" in p.name for p in removed) and "2026-03-05_daily-report.md" in names


def test_wording_checks():
    assert D._wording("x", "3,000円まで上がる。")
    assert D._wording("x", "おそらく上がる")
    assert not D._wording("x", "終値で 3,000 を上抜けると流れが変わる")


def test_write_guard_rules(tmp_path):
    sys.path.insert(0, str(REPO / "tools" / "guard"))
    import write_guard as WG

    base = f"companies/{DIR}/reports"
    (tmp_path / base).mkdir(parents=True)
    for suffix in ("_daily-report.html", "_daily-report.json", "_daily-report_facts.json", "_daily-report_brief.md"):
        assert "スクリプトだけが書く" in WG.decide("Edit", f"{base}/{TODAY}{suffix}", tmp_path, TODAY)
    md = f"{base}/{TODAY}_daily-report.md"
    assert "daily_report.py prepare" in WG.decide("Edit", md, tmp_path, TODAY)  # not there yet
    (tmp_path / md).write_text("x", encoding="utf-8")
    assert WG.decide("Edit", md, tmp_path, TODAY) is None
    assert "上書きしない" in WG.decide("Write", md, tmp_path, TODAY)
    assert WG.decide("Write", f"{base}/{TODAY}_daily-report_fills.json", tmp_path, TODAY) is None
    old = f"{base}/2026-03-01_daily-report.md"
    (tmp_path / old).write_text("x", encoding="utf-8")
    (tmp_path / base / "2026-03-01_daily-report.json").write_text("{}", encoding="utf-8")
    assert "完成済み" in WG.decide("Edit", old, tmp_path, TODAY)
    assert "company_report.py" in WG.decide("Edit", f"{base}/{TODAY}_company-report.md", tmp_path, TODAY)
    news = f"companies/{DIR}/raw/news/{TODAY}_daily-news.md"
    assert "news_daily.py run" in WG.decide("Write", news, tmp_path, TODAY)
    (tmp_path / news).parent.mkdir(parents=True)
    (tmp_path / news).write_text("x", encoding="utf-8")
    assert WG.decide("Edit", news, tmp_path, TODAY) is None
    assert "上書きしない" in WG.decide("Write", news, tmp_path, TODAY)
    past = f"companies/{DIR}/raw/news/2026-03-09_daily-news.md"
    (tmp_path / past).write_text("x", encoding="utf-8")
    assert "過去の収集日" in WG.decide("Edit", past, tmp_path, TODAY)


def test_the_strategy_reading_is_required_and_checked(root, capsys):
    reports = root / "companies" / DIR / "reports"
    _monthly(reports)
    _news(root)
    _run(capsys, root, "prepare", "--company", "1234", "--skip-prices")
    md = reports / f"{TODAY}_daily-report.md"
    fills = _fills(md)
    fills["strategy"] = "今が買い時で、4,000 円まで上昇する見込み。"
    (reports / f"{TODAY}_daily-report_fills.json").write_text(json.dumps(fills, ensure_ascii=False), encoding="utf-8")
    out = _run(capsys, root, "fill", "--company", "1234", "--build")
    assert not out["ok"] and any(i.startswith("売買シナリオ") for i in out["issues"])
