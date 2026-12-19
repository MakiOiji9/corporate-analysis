import datetime as dt
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO / ".github" / "scripts")]

import slack_post as SP  # noqa: E402

TODAY = dt.date(2026, 11, 13)
REPORT = {
    "company": "1234_example", "name": "サンプル（1234）", "date": "2026-11-13",
    "horizons": {"short": {"verdict": "見送り", "provisional": None},
                 "mid": {"verdict": "ウォッチ", "provisional": "x"},
                 "long": {"verdict": "投資検討", "provisional": None}},
    "step1": {"grade": "B"}, "step2": {"grade": "A"}, "step3": {"verdict": "妥当"},
    "price": {"value": 3773.0, "date": "2026-11-10", "currency": "円"},
    "md": "companies/1234_example/reports/2026-11-13_company-report.md",
    "html": "companies/1234_example/reports/2026-11-13_company-report.html",
}


def _repo(tmp_path, report=REPORT, html=True):
    reports = tmp_path / "companies" / "1234_example" / "reports"
    reports.mkdir(parents=True)
    (reports / "2026-11-13_company-report.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    if html:
        (reports / "2026-11-13_company-report.html").write_text("<html>レポート</html>", encoding="utf-8")
    return tmp_path


class FakeSlack:
    def __init__(self, complete_ok=True):
        self.calls = []
        self.complete_ok = complete_ok

    def __call__(self, url, body, headers):
        self.calls.append((url, body, headers))
        if url.endswith("files.getUploadURLExternal"):
            return {"ok": True, "upload_url": "https://files.slack.com/upload/v1/abc", "file_id": "F1"}
        if url.endswith("files.completeUploadExternal"):
            return {"ok": True} if self.complete_ok else {"ok": False, "error": "not_in_channel"}
        return {}


def test_comment_has_verdicts_steps_price_and_links():
    text = SP.comment(REPORT, "owner/repo", "https://github.com/owner/repo/actions/runs/1")
    assert "*企業分析レポート — サンプル（1234）*（2026-11-13）" in text
    assert "短期 *見送り* / 中期 *ウォッチ*（暫定） / 長期 *投資検討*" in text
    assert "STEP 1 B・STEP 2 A・STEP 3 妥当" in text
    assert "株価 3,773円（2026-11-10）" in text
    assert "<https://github.com/owner/repo/blob/main/companies/1234_example/reports/2026-11-13_company-report.md|" in text
    assert "<https://github.com/owner/repo/actions/runs/1|実行ログ>" in text


def test_comment_tolerates_missing_fields():
    text = SP.comment({"company": "1234_example"}, "owner/repo", None)
    assert "短期 *—* / 中期 *—* / 長期 *—*" in text
    assert "株価" not in text and "実行ログ" not in text


def test_upload_runs_the_three_step_flow(tmp_path):
    root = _repo(tmp_path)
    fake = FakeSlack()
    _, html = SP.todays_report("1234_example", TODAY, root)

    file_id = SP.upload(html, "本文", "xoxb-t", "C1", fake)

    assert file_id == "F1"
    (u1, b1, h1), (u2, b2, h2), (u3, b3, h3) = fake.calls
    assert u1 == f"{SP.API}/files.getUploadURLExternal" and h1["Authorization"] == "Bearer xoxb-t"
    assert b"filename=2026-11-13_company-report.html" in b1 and f"length={html.stat().st_size}".encode() in b1
    assert u2 == "https://files.slack.com/upload/v1/abc" and b2 == html.read_bytes() and "Authorization" not in h2
    done = json.loads(b3.decode("utf-8"))
    assert done == {"files": [{"id": "F1", "title": "2026-11-13_company-report.html"}], "channel_id": "C1",
                    "initial_comment": "本文"}


def test_main_skips_without_credentials(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)
    monkeypatch.delenv("SLACK_CHANNEL_ID", raising=False)
    fake = FakeSlack()
    assert SP.main(["company", "--company", "1234_example", "--repo", "o/r"], fake, TODAY, _repo(tmp_path)) == 0
    assert fake.calls == [] and "投稿しない" in capsys.readouterr().out


def test_main_posts(tmp_path, monkeypatch):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-t")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C1")
    fake = FakeSlack()
    assert SP.main(["company", "--company", "1234_example", "--repo", "o/r"], fake, TODAY, _repo(tmp_path)) == 0
    assert len(fake.calls) == 3


def test_main_fails_when_slack_refuses(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-t")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C1")
    fake = FakeSlack(complete_ok=False)
    assert SP.main(["company", "--company", "1234_example", "--repo", "o/r"], fake, TODAY, _repo(tmp_path)) == 1
    assert "not_in_channel" in capsys.readouterr().out


def test_main_fails_without_todays_report(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-t")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C1")
    fake = FakeSlack()
    root = _repo(tmp_path, html=False)
    assert SP.main(["company", "--company", "1234_example", "--repo", "o/r"], fake, TODAY, root) == 1
    assert fake.calls == [] and "HTML が無い" in capsys.readouterr().out


def _env(monkeypatch):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-t")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C1")


def _market(root, name="2026-11-09_market-report.html"):
    report = root / "market" / "report"
    report.mkdir(parents=True)
    (report / name).write_text("<html>地合い</html>", encoding="utf-8")
    return f"market/report/{name}"


def test_file_posts_a_market_report_with_its_link_and_message(tmp_path, monkeypatch):
    _env(monkeypatch)
    rel = _market(tmp_path)
    fake = FakeSlack()

    code = SP.main(["file", "--path", rel, "--message", "今週の地合い", "--repo", "o/r"], fake, TODAY, tmp_path)

    assert code == 0
    done = json.loads(fake.calls[2][1].decode("utf-8"))
    assert done["files"][0]["title"] == "2026-11-09_market-report.html"
    assert done["initial_comment"].splitlines()[:2] == ["今週の地合い", "*2026-11-09_market-report.html*"]
    assert f"<https://github.com/o/r/blob/main/{rel}|GitHub で見る>" in done["initial_comment"]


def test_file_uses_the_company_report_comment_for_a_company_report(tmp_path, monkeypatch):
    _env(monkeypatch)
    root = _repo(tmp_path)
    fake = FakeSlack()

    code = SP.main(["file", "--path", REPORT["html"], "--repo", "o/r"], fake, TODAY, root)

    assert code == 0
    text = json.loads(fake.calls[2][1].decode("utf-8"))["initial_comment"]
    assert text.startswith("*企業分析レポート — サンプル（1234）*") and "STEP 1 B" in text


def test_file_accepts_windows_separators(tmp_path):
    rel = _market(tmp_path)
    assert SP.resolve_target(rel.replace("/", "\\"), tmp_path).name == "2026-11-09_market-report.html"


@pytest.mark.parametrize("path", ["tools/README.md", ".env", "/etc/passwd", "market/../.env",
                                  "market/report/none.html", "", "market"])
def test_file_refuses_paths_outside_the_outputs(tmp_path, monkeypatch, capsys, path):
    _env(monkeypatch)
    _market(tmp_path)
    (tmp_path / ".env").write_text("SECRET=1", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "README.md").write_text("x", encoding="utf-8")
    fake = FakeSlack()

    assert SP.main(["file", "--path", path, "--repo", "o/r"], fake, TODAY, tmp_path) == 1
    assert fake.calls == [] and "::error::" in capsys.readouterr().out


def test_file_refuses_a_link_leading_outside(tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_text("x", encoding="utf-8")
    (tmp_path / "repo" / "market").mkdir(parents=True)
    try:
        (tmp_path / "repo" / "market" / "link.txt").symlink_to(outside)
    except OSError:
        pytest.skip("symlinks are not available")
    with pytest.raises(SP.SlackError):
        SP.resolve_target("market/link.txt", tmp_path / "repo")


def test_file_fails_without_credentials(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)
    monkeypatch.delenv("SLACK_CHANNEL_ID", raising=False)
    rel = _market(tmp_path)
    assert SP.main(["file", "--path", rel, "--repo", "o/r"], FakeSlack(), TODAY, tmp_path) == 1
    assert "::error::" in capsys.readouterr().out


DAILY = {"kind": "daily-report", "company": "1234_example", "name": "サンプル（1234）", "date": "2026-11-13",
         "price": {"date": "2026-11-12", "close": 3773.0, "change_pct": -1.24, "currency": "円"}, "trend": "上向き",
         "points": [{"no": i, "title": f"ポイント{i}", "kind": "水準", "bias": "up", "score": 80 - i} for i in range(1, 6)],
         "earnings": "2026-11-20", "md": "companies/1234_example/reports/2026-11-13_daily-report.md",
         "html": "companies/1234_example/reports/2026-11-13_daily-report.html"}
WEEKLY = {"kind": "weekly-report", "company": "1234_example", "name": "サンプル（1234）", "date": "2026-11-13",
          "week": {"start": "2026-11-02", "end": "2026-11-06"},
          "price": {"close": 3773.0, "change_pct": 2.04, "last_day": "2026-11-06", "currency": "円"}, "vs_index": 1.5,
          "trend": {"label": "上昇", "direction": "up", "confidence": "中"}, "trend_change": "継続",
          "md": "companies/1234_example/reports/2026-11-02_weekly-report.md",
          "html": "companies/1234_example/reports/2026-11-02_weekly-report.html"}


def test_daily_comment_lists_the_top_points():
    text = SP.daily_comment(DAILY, "o/r", None)
    assert "*日次レポート — サンプル（1234）*（2026-11-13）" in text
    assert "終値 3,773円（2026-11-12、前日比 -1.2%）・日足のトレンド 上向き" in text
    assert "3. ポイント3" in text and "ポイント4" not in text and "次の決算発表予定日 2026-11-20" in text
    assert "予想・推奨ではない" in text
    assert "注目ポイント: なし" in SP.daily_comment({**DAILY, "points": []}, "o/r", None)


def test_weekly_comment_has_the_move_and_the_trend():
    text = SP.weekly_comment(WEEKLY, "o/r", None)
    assert "*週次レポート — サンプル（1234）*（2026-11-02〜2026-11-06）" in text
    assert "週末の終値 3,773円（前週末比 +2.0%）・指数との差 +1.5 ポイント" in text
    assert "トレンド 上昇（確度 中）・前週から 継続" in text
    assert "トレンド 判定保留" in SP.weekly_comment({**WEEKLY, "trend": {}}, "o/r", None)


def test_week_monday_is_the_week_that_ended():
    assert SP.week_monday(dt.date(2026, 11, 13)) == dt.date(2026, 11, 2)  # a Friday: the week before
    assert SP.week_monday(dt.date(2026, 11, 14)) == dt.date(2026, 11, 9)  # a Saturday: the week just ended
    assert SP.week_monday(dt.date(2026, 11, 15)) == dt.date(2026, 11, 9)


@pytest.mark.parametrize("kind,report,name", [("daily", DAILY, "2026-11-13_daily-report"),
                                              ("weekly", WEEKLY, "2026-11-02_weekly-report")])
def test_main_posts_daily_and_weekly(tmp_path, monkeypatch, kind, report, name):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-t")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C1")
    reports = tmp_path / "companies" / "1234_example" / "reports"
    reports.mkdir(parents=True)
    (reports / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    (reports / f"{name}.html").write_text("<html>r</html>", encoding="utf-8")
    fake = FakeSlack()
    assert SP.main([kind, "--company", "1234_example", "--repo", "o/r"], fake, TODAY, tmp_path) == 0
    done = json.loads(fake.calls[-1][1].decode("utf-8"))
    assert done["files"][0]["title"] == f"{name}.html" and ("日次" if kind == "daily" else "週次") in done["initial_comment"]


def test_daily_without_todays_report_is_a_warning(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-t")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C1")
    (tmp_path / "companies" / "1234_example" / "reports").mkdir(parents=True)
    assert SP.main(["daily", "--company", "1234_example", "--repo", "o/r"], FakeSlack(), TODAY, tmp_path) == 1
    assert "::warning::" in capsys.readouterr().out


JUDGMENT = {"week": "2026-11-30", "judgments": {"japan": "警戒", "us": "注意"},
            "periods": {"短期": {"japan": "警戒", "us": "注意"}, "中期": {"japan": "注意", "us": "注意"},
                        "長期": {"japan": "平常", "us": "注意"}}}


def test_market_comment_has_the_levels_by_market_and_period():
    text = SP.market_comment(JUDGMENT, "o/r", None)
    assert "*地合いレポート*（2026-11-30 週）" in text and "注意の度合い: 日本 *警戒* / 米国 *注意*" in text
    assert "短期: 日本 警戒・米国 注意" in text and "長期: 日本 平常・米国 注意" in text
    assert "<https://github.com/o/r/blob/main/market/report/2026-11-30_outlook.md|地合い判断（outlook.md）>" in text


def _market_dir(tmp_path, judgment=True):
    d = tmp_path / "market" / "report"
    d.mkdir(parents=True)
    (d / "2026-11-30_market-report.html").write_text("<html>m</html>", encoding="utf-8")
    if judgment:
        (d / "2026-11-30_judgment.json").write_text(json.dumps(JUDGMENT, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def test_main_posts_this_weeks_market_report(tmp_path, monkeypatch):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-t")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C1")
    fake = FakeSlack()
    # 2026-12-01 is a Tuesday: the default week is that Monday
    assert SP.main(["market", "--repo", "o/r"], fake, dt.date(2026, 12, 1), _market_dir(tmp_path)) == 0
    done = json.loads(fake.calls[-1][1].decode("utf-8"))
    assert done["files"][0]["title"] == "2026-11-30_market-report.html" and "警戒" in done["initial_comment"]


def test_market_without_judgment_still_posts_and_without_html_warns(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-t")
    monkeypatch.setenv("SLACK_CHANNEL_ID", "C1")
    root = _market_dir(tmp_path, judgment=False)
    assert SP.main(["market", "--week", "2026-11-30", "--repo", "o/r"], FakeSlack(), TODAY, root) == 0
    assert SP.main(["market", "--week", "2026-11-23", "--repo", "o/r"], FakeSlack(), TODAY, root) == 1
    assert "::warning::" in capsys.readouterr().out


def test_market_skips_without_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("SLACK_BOT_TOKEN", raising=False)
    monkeypatch.delenv("SLACK_CHANNEL_ID", raising=False)
    assert SP.main(["market", "--repo", "o/r"], FakeSlack(), TODAY, _market_dir(tmp_path)) == 0


def test_daily_and_weekly_comments_emphasize_a_raised_turn():
    turn = {"stage": "転換の可能性が高い", "prev_stage": "初期の兆し", "base": "down", "raised": True,
            "confirm": {"label": "26週線", "price": 4684.73}}
    daily = SP.daily_comment({"name": "x", "date": "2026-12-18", "reversal": turn}, "o/r", None)
    assert "*【転換の兆し】前日から 初期の兆し → 転換の可能性が高い*" in daily and "4,685" in daily
    weekly = SP.weekly_comment({"name": "x", "week": {"start": "a", "end": "b"}, "reversal": turn}, "o/r", None)
    assert "【転換の兆し】前週から" in weekly
    kept = SP.daily_comment({"name": "x", "reversal": {**turn, "raised": False}}, "o/r", None)
    assert "【転換の兆し】" not in kept and "転換の兆し 転換の可能性が高い（下降トレンド" in kept
    assert "転換の兆し" not in SP.daily_comment({"name": "x", "reversal": {"stage": "兆しなし"}}, "o/r", None)
    assert "転換の兆し" not in SP.daily_comment({"name": "x"}, "o/r", None)
