"""Post a report file to Slack (.github/workflows/{company,daily,weekly,market}-report.yml and slack-post.yml).

Usage: SLACK_BOT_TOKEN=xoxb-... SLACK_CHANNEL_ID=C0123 slack_post.py <command> --repo OWNER/REPO [--run-url URL]
  company --company DIR             today's companies/{dir}/reports/{today}_company-report.html (company-report.yml)
  daily --company DIR               today's {today}_daily-report.html (daily-report.yml)
  weekly --company DIR              the {monday}_weekly-report.html of the week that ended most recently (weekly-report.yml)
  market [--week YYYY-MM-DD]        market/report/{week}_market-report.html (market-report.yml; default: this week's Monday)
  file --path PATH [--message TEXT] any file under companies/ or market/ (slack-post.yml)

A company report HTML is posted with a comment holding the three horizon verdicts, STEP 1-3 and the price, read
from the JSON next to it (a daily report: the close, the trend, the turn of the trend — a bold line when its stage went
up — and the top points to watch; a weekly report: the turn of the trend the same way and the
week's move, the trend and its change; a market report: the caution level of Japan and the US and of each period,
from {week}_judgment.json); any other file with its name and a link to it on main. Uses the Slack upload flow
files.getUploadURLExternal -> upload -> files.completeUploadExternal (files.upload is retired); the bot needs the
files:write scope and must be a member of the channel. company / daily / weekly / market do nothing without SLACK_BOT_TOKEN /
SLACK_CHANNEL_ID (exit 0: the notification of a scheduled run is optional); file fails without them. Exit 1 when the
file is missing or refused, or Slack refuses. Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
API = "https://slack.com/api"
HORIZONS = (("short", "短期"), ("mid", "中期"), ("long", "長期"))
TIMEOUT = 60
ALLOWED_TOPS = ("companies", "market")  # the outputs of the reports; nothing else of the repository is posted
MAX_BYTES = 50 * 1024 * 1024
MAX_MESSAGE = 2000
REPORT_SUFFIX = "_company-report.html"
KINDS = {"company": ("_company-report", "企業分析レポート"), "daily": ("_daily-report", "日次レポート"),
         "weekly": ("_weekly-report", "週次レポート")}
REPORT_COMMANDS = (*KINDS, "market")
MARKETS = (("japan", "日本"), ("us", "米国"))
POINTS_SHOWN = 3

# (url, body, headers) -> parsed JSON (or {} for the raw upload); swapped out by the tests.
Sender = Callable[[str, bytes, dict], dict]


class SlackError(RuntimeError):
    pass


def _read_report(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SlackError(f"レポートの JSON が読めない: {path.name}（{e}）") from e


def week_monday(today: dt.date) -> dt.date:
    """The Monday of the Monday-Friday week that ended most recently (tools/report/wr_review.week_of)."""
    return today - dt.timedelta(days=today.weekday() + (0 if today.weekday() >= 5 else 7))


def todays_report(company: str, today: dt.date, root: Path = ROOT, kind: str = "company") -> tuple[dict, Path]:
    date = week_monday(today) if kind == "weekly" else today
    report = _read_report(root / "companies" / company / "reports" / f"{date.isoformat()}{KINDS[kind][0]}.json")
    html = root / report.get("html", "")
    if not report.get("html") or not html.is_file():
        raise SlackError(f"レポートの HTML が無い: {report.get('html') or '（JSON に html が無い）'}")
    return report, html


def resolve_target(path: str, root: Path = ROOT) -> Path:
    """A file of the repository under companies/ or market/ (no absolute path, .., or link leading outside)."""
    rel = PurePosixPath(path.strip().replace("\\", "/"))
    if not rel.parts or rel.is_absolute() or ".." in rel.parts or rel.parts[0] not in ALLOWED_TOPS:
        raise SlackError(f"投稿できるのは {'/・'.join(ALLOWED_TOPS)}/ 配下のファイルだけ: {path}")
    target = (root / rel).resolve()
    if not target.is_relative_to(root.resolve()) or not target.is_file():
        raise SlackError(f"ファイルが無い: {rel}")
    if target.stat().st_size > MAX_BYTES:
        raise SlackError(f"ファイルが大きすぎる（{MAX_BYTES // 1024 // 1024}MB まで）: {rel}")
    return target


def _links(repo: str, md: str | None, run_url: str | None, md_label: str = "文章（md）") -> str | None:
    links = []
    if md:
        links.append(f"<https://github.com/{repo}/blob/main/{md}|{md_label}>")
    if run_url:
        links.append(f"<{run_url}|実行ログ>")
    return " / ".join(links) or None


def comment(report: dict, repo: str, run_url: str | None) -> str:
    horizons = report.get("horizons") or {}
    verdicts = []
    for key, label in HORIZONS:
        h = horizons.get(key) or {}
        verdicts.append(f"{label} *{h.get('verdict', '—')}*" + ("（暫定）" if h.get("provisional") else ""))
    s1, s2, s3 = (report.get(k) or {} for k in ("step1", "step2", "step3"))
    lines = [f"*企業分析レポート — {report.get('name') or report.get('company', '')}*（{report.get('date', '')}）",
             " / ".join(verdicts),
             f"STEP 1 {s1.get('grade', '—')}・STEP 2 {s2.get('grade', '—')}・STEP 3 {s3.get('verdict', '—')}"]
    price = report.get("price") or {}
    if price.get("value") is not None:
        lines.append(f"株価 {price['value']:,.0f}{price.get('currency', '')}（{price.get('date', '')}）")
    lines.append(_links(repo, report.get("md"), run_url))
    lines.append("添付の HTML はダウンロードしてブラウザで開く")
    return "\n".join(line for line in lines if line)


def _price(value, currency: str = "") -> str:
    if value is None:
        return "—"
    return f"{value:,.0f}{currency}" if abs(value) >= 100 else f"{value:,.2f}{currency}"


def _pct(value, unit: str = "%") -> str:
    return "—" if value is None else f"{value:+.1f}{unit}"


WORD = {"up": "上昇", "down": "下降"}


def reversal_lines(report: dict, since: str) -> list[str]:
    """The turn of the trend (tr_reversal): an emphasized line when its stage went up, else the stage in one line."""
    rv = report.get("reversal") or {}
    stage = rv.get("stage")
    if not stage:
        return []
    base = WORD.get(rv.get("base") or "", "")
    confirm = rv.get("confirm")
    tail = f"・確認ライン {_price(confirm['price'])}（{confirm['label']}）" if confirm else ""
    if rv.get("raised"):
        return [f"*【転換の兆し】{since} {rv.get('prev_stage') or '—'} → {stage}*（{base}トレンド{tail}）"]
    if stage == "兆しなし":
        return []
    return [f"転換の兆し {stage}（{base}トレンド{tail}）"]


def daily_comment(report: dict, repo: str, run_url: str | None) -> str:
    p = report.get("price") or {}
    lines = [f"*日次レポート — {report.get('name') or report.get('company', '')}*（{report.get('date', '')}）",
             f"終値 {_price(p.get('close'), p.get('currency', ''))}（{p.get('date') or '—'}、前日比 {_pct(p.get('change_pct'))}）"
             f"・日足のトレンド {report.get('trend') or '—'}"]
    lines[1:1] = reversal_lines(report, "前日から")
    points = report.get("points") or []
    if points:
        lines.append("注目ポイント:")
        lines += [f"{i}. {pt.get('title', '')}" for i, pt in enumerate(points[:POINTS_SHOWN], 1)]
    else:
        lines.append("注目ポイント: なし")
    if report.get("earnings"):
        lines.append(f"次の決算発表予定日 {report['earnings']}")
    lines.append(_links(repo, report.get("md"), run_url))
    lines.append("注目ポイントは条件で、予想・推奨ではない。添付の HTML はダウンロードしてブラウザで開く")
    return "\n".join(line for line in lines if line)


def weekly_comment(report: dict, repo: str, run_url: str | None) -> str:
    week, p = report.get("week") or {}, report.get("price") or {}
    t = report.get("trend") or {}
    lines = [f"*週次レポート — {report.get('name') or report.get('company', '')}*（{week.get('start', '')}〜{week.get('end', '')}）",
             f"週末の終値 {_price(p.get('close'), p.get('currency', ''))}（前週末比 {_pct(p.get('change_pct'))}）"
             f"・指数との差 {_pct(report.get('vs_index'), ' ポイント')}",
             f"トレンド {t.get('label') or '判定保留'}（確度 {t.get('confidence') or '—'}）・前週から {report.get('trend_change') or '—'}"]
    lines[1:1] = reversal_lines(report, "前週から")
    lines.append(_links(repo, report.get("md"), run_url))
    lines.append("見通しは条件で、予想・推奨ではない。添付の HTML はダウンロードしてブラウザで開く")
    return "\n".join(line for line in lines if line)


def monday(today: dt.date) -> dt.date:
    return today - dt.timedelta(days=today.weekday())


def market_report(week: str, root: Path = ROOT) -> tuple[dict, Path]:
    report_dir = root / "market" / "report"
    html = report_dir / f"{week}_market-report.html"
    if not html.is_file():
        raise SlackError(f"地合いレポートの HTML が無い: market/report/{html.name}")
    judgment = report_dir / f"{week}_judgment.json"
    return (_read_report(judgment) if judgment.is_file() else {"week": week}), html


def market_comment(report: dict, repo: str, run_url: str | None) -> str:
    week = report.get("week", "")
    j = report.get("judgments") or {}
    lines = [f"*地合いレポート*（{week} 週）",
             "注意の度合い: " + " / ".join(f"{label} *{j.get(key) or '—'}*" for key, label in MARKETS)]
    for period, row in (report.get("periods") or {}).items():
        lines.append(f"{period}: " + "・".join(f"{label} {(row or {}).get(key) or '—'}" for key, label in MARKETS))
    lines.append(_links(repo, f"market/report/{week}_outlook.md" if week else None, run_url, "地合い判断（outlook.md）"))
    lines.append("注意の度合いは地合いの状態で、株価の予想・推奨ではない。添付の HTML はダウンロードしてブラウザで開く")
    return "\n".join(line for line in lines if line)


COMMENTS = {"company": comment, "daily": daily_comment, "weekly": weekly_comment}


def file_comment(target: Path, repo: str, run_url: str | None, message: str | None, root: Path = ROOT) -> str:
    """The company report comment when target is one (its JSON is next to it), otherwise the file name and link."""
    rel = target.relative_to(root.resolve()).as_posix()
    head = [message.strip()[:MAX_MESSAGE]] if message and message.strip() else []
    if target.name.endswith(REPORT_SUFFIX):
        json_path = target.with_name(target.name[: -len(".html")] + ".json")
        if json_path.is_file():
            return "\n".join(head + [comment(_read_report(json_path), repo, run_url)])
    lines = head + [f"*{target.name}*", _links(repo, rel, run_url, "GitHub で見る")]
    if target.suffix.lower() == ".html":
        lines.append("添付の HTML はダウンロードしてブラウザで開く")
    return "\n".join(line for line in lines if line)


def _send(url: str, body: bytes, headers: dict) -> dict:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:  # noqa: S310 (Slack's https URLs only)
        raw = res.read()
    if not url.startswith(API):
        return {}  # the upload URL answers with plain text
    return json.loads(raw.decode("utf-8"))


def _api(send: Sender, token: str, method: str, body: bytes, content_type: str) -> dict:
    out = send(f"{API}/{method}", body, {"Authorization": f"Bearer {token}", "Content-Type": content_type})
    if not out.get("ok"):
        raise SlackError(f"{method} が失敗: {out.get('error', 'unknown')}")
    return out


def upload(path: Path, text: str, token: str, channel: str, send: Sender = _send) -> str:
    data = path.read_bytes()
    form = urllib.parse.urlencode({"filename": path.name, "length": len(data)}).encode("ascii")
    ticket = _api(send, token, "files.getUploadURLExternal", form, "application/x-www-form-urlencoded")
    if not str(ticket.get("upload_url", "")).startswith("https://"):
        raise SlackError("files.getUploadURLExternal が https の upload_url を返さなかった")
    send(ticket["upload_url"], data, {"Content-Type": "application/octet-stream"})
    done = {"files": [{"id": ticket["file_id"], "title": path.name}], "channel_id": channel,
            "initial_comment": text}
    _api(send, token, "files.completeUploadExternal", json.dumps(done, ensure_ascii=False).encode("utf-8"),
         "application/json; charset=utf-8")
    return ticket["file_id"]


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", required=True)
    common.add_argument("--run-url")
    p = argparse.ArgumentParser(description="Post a report file to Slack")
    sub = p.add_subparsers(dest="command", required=True)
    for kind, (_, name) in KINDS.items():
        report = sub.add_parser(kind, parents=[common], help=f"today's {kind} report（{name}）")
        report.add_argument("--company", required=True)
    market = sub.add_parser("market", parents=[common], help="this week's market report（地合いレポート）")
    market.add_argument("--week", help="the Monday of the report's week (default: this week's)")
    file = sub.add_parser("file", parents=[common], help="a file under companies/ or market/")
    file.add_argument("--path", required=True)
    file.add_argument("--message")
    return p


def main(argv: list[str] | None = None, send: Sender = _send, today: dt.date | None = None,
         root: Path = ROOT) -> int:
    args = _parser().parse_args(argv)
    is_report = args.command in REPORT_COMMANDS
    label = (args.week or "今週") if args.command == "market" else args.company if is_report else args.path
    token, channel = os.environ.get("SLACK_BOT_TOKEN", ""), os.environ.get("SLACK_CHANNEL_ID", "")
    if not token or not channel:
        if is_report:
            print("SLACK_BOT_TOKEN / SLACK_CHANNEL_ID が未設定。Slack には投稿しない")
            return 0
        print("::error::SLACK_BOT_TOKEN / SLACK_CHANNEL_ID が未設定")
        return 1
    level = "warning" if is_report else "error"
    try:
        if args.command == "market":
            report, target = market_report(args.week or monday(today or dt.date.today()).isoformat(), root)
            text = market_comment(report, args.repo, args.run_url)
        elif is_report:
            report, target = todays_report(args.company, today or dt.date.today(), root, args.command)
            text = COMMENTS[args.command](report, args.repo, args.run_url)
        else:
            target = resolve_target(args.path, root)
            text = file_comment(target, args.repo, args.run_url, args.message, root)
        file_id = upload(target, text, token, channel, send)
    except (SlackError, OSError, ValueError, KeyError) as e:
        print(f"::{level}::{label}: Slack に投稿できなかった: {e}")
        return 1
    print(f"Slack に投稿した: {target.name}（file {file_id}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
