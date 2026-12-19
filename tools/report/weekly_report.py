"""weekly-report orchestrator: 週次レポート（前週の値動きの振り返り・トレンドの判定・今後の見通し）の単一 HTML.

Usage:
  weekly_report.py check   --company X [--date YYYY-MM-DD] [--week YYYY-MM-DD]
  weekly_report.py prepare --company X [--date YYYY-MM-DD] [--week YYYY-MM-DD] [--redo] [--skip-prices]
  weekly_report.py fill    --company X [--week YYYY-MM-DD] [--from JSON] [--build]
  weekly_report.py build   --company X [--week YYYY-MM-DD]

--company takes '3798', '3798_uls-group' or part of the directory name.
The week: the Monday-Friday week that ended most recently (on a weekend the week just ended, on a weekday the week
before; wr_review.week_of). --week gives its Monday. The files are named by that Monday:
reports/{Monday}_weekly-report.*.
check:   whether the monthly company report has ever been built (if not, next is company-report: run /company-report
         first; an old one is quoted as it is, never rebuilt from here) and the week's report -> "next": company-report,
         prepare, write (FILL left), build (filled, not built) or report_existing.
prepare: fetch the share prices (tools/collect/stock_prices.py) and the index and sector series the stock is compared
         with (wr_series.py: market/data is refreshed only on Mondays; it is not written), run the technical analysis
         as of the week's end and as of the week before (cr_tech_cache.analyze), review the week (wr_review.py), judge
         the trend (wr_trend.py), gather the week's disclosures and news (the daily reports' raw/news/*_daily-news.md;
         the weekdays no daily-news covers get their disclosures from TDnet / SEC EDGAR, kept in facts.json only; no
         web search) and write reports/{Monday}_weekly-report_facts.json, _brief.md and the .md skeleton. A draft
         somebody has written into is kept (--redo starts over). --skip-prices fetches nothing (prices, series, news).
fill:    pour the writer's JSON ({Monday}_weekly-report_fills.json by default) into the md; --build builds when no FILL
         is left.
build:   check the filled md (the script's lines unchanged, lengths, no advice word or price forecast), then write
         {Monday}_weekly-report.html and .json. Built reports older than the newest KEEP_REPORTS are deleted (git keeps
         them).
stdout is one JSON line. Exit 1 when not ok.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path[:0] = [str(HERE), str(TOOLS / "analysis"), str(TOOLS / "collect" / "market"), str(TOOLS / "collect")]

import an_common as A  # noqa: E402
import an_fill as AF  # noqa: E402
import cr_facts as F  # noqa: E402
import cr_lint as LT  # noqa: E402
import cr_moves as MV  # noqa: E402
import cr_plain as P  # noqa: E402
import cr_prices as CP  # noqa: E402
import cr_status as S  # noqa: E402
import cr_tech_cache as TC  # noqa: E402
import daily_report as DRP  # noqa: E402
import news_daily as ND  # noqa: E402
import news_table as NT  # noqa: E402
import sector_map as SM  # noqa: E402
import stock_prices as SP  # noqa: E402
import cr_technicals as CT  # noqa: E402
import dr_strategy as DS  # noqa: E402
import tr_reversal as RVS  # noqa: E402
import wr_doc as D  # noqa: E402
import wr_render as R  # noqa: E402
import wr_review as RV  # noqa: E402
import wr_series as WS  # noqa: E402
import wr_trend as TR  # noqa: E402
from common import atomic_write_text, load_env, utf8_stdout  # noqa: E402

KIND = "weekly-report"
MD_SUFFIX, JSON_SUFFIX, HTML_SUFFIX = f"_{KIND}.md", f"_{KIND}.json", f"_{KIND}.html"
FACTS_SUFFIX, BRIEF_SUFFIX, FILLS_SUFFIX = f"_{KIND}_facts.json", f"_{KIND}_brief.md", f"_{KIND}_fills.json"
KEEP_REPORTS = 12           # about three months of weeks
NEWS_SHOWN = 15
MONTHLY_OLD_DAYS = DRP.MONTHLY_OLD_DAYS
NEWS_SOURCE_JP = "適時開示（TDnet）・会社のプレスリリース・日次レポートの web 検索で見つけた報道"
NEWS_SOURCE_US = "SEC EDGAR の提出書類・会社のプレスリリース・日次レポートの web 検索で見つけた報道"

emit, _template, _resolve, monthly = DRP.emit, DRP._template, DRP._resolve, DRP.monthly


def _today(args: argparse.Namespace) -> str:
    return getattr(args, "date", None) or dt.date.today().isoformat()


def week(args: argparse.Namespace) -> tuple[str, str]:
    if getattr(args, "week", None):
        start = RV.monday_of(args.week)
        return start, (dt.date.fromisoformat(start) + dt.timedelta(days=4)).isoformat()
    return RV.week_of(_today(args))


def state(company: S.Company, start: str) -> str:
    md = company.file(start, MD_SUFFIX)
    if not md.exists():
        return "prepare"
    if A.is_draft(md):
        return "write"
    if company.file(start, JSON_SUFFIX).exists() and company.file(start, HTML_SUFFIX).exists():
        return "report_existing"
    return "build"


# ---------------------------------------------------------------- facts

def _item(d: dict) -> dict:
    return {"date": d["date"], "title": d["title"], "summary": d.get("summary") or "", "url": d.get("url") or "",
            "kind": NT.classify(d["title"], d.get("summary") or ""), "source": NT.PRESS}


def week_news(company: S.Company, start: str, until: str, today: str, fetch: bool) -> dict:
    """{items, filled: [weekdays fetched here], errors}: the week's disclosures and news (see the module docstring)."""
    news_dir = company.path / "raw" / "news"
    items = [n for n in NT.load(news_dir, include_web=True) if start <= n["date"] <= until]
    gaps = [d for d in ND._dates(start, min(until, today)) if d not in ND.coverage(news_dir)]
    out = {"items": items, "filled": [], "errors": [], "gaps": gaps}
    if not gaps or not fetch:
        return out
    try:
        found = (ND.tdnet(company.ticker, gaps, today) if ND.is_japan(company.ticker)
                 else [d for d in ND.edgar(company.ticker, gaps[0]) if d["date"] in gaps])
    except Exception as exc:  # noqa: BLE001 - the week's report goes on without them; the warning says so
        out["errors"].append(f"{'TDnet' if ND.is_japan(company.ticker) else 'SEC EDGAR'}: {WS.clean_error(exc)}")
        return out
    seen = {(n["date"], n["title"]) for n in items}
    added = [_item(d) for d in found if (d["date"], d["title"]) not in seen]
    out["items"] = sorted(items + added, key=lambda n: n["date"], reverse=True)
    out["filled"] = gaps
    return out


def _view(v: dict) -> dict:
    return DRP._view(v)


def build_facts(root: Path, company: S.Company, today: str, start: str, end: str, rows: list[dict],
                prices: dict, fetch: bool) -> dict:
    market = F.market_of(company)
    key = F.MARKETS[market]
    upto = [r for r in rows if r["date"] <= end]
    tech_now = TC.analyze(upto) if upto else {}
    before = [r for r in rows if r["date"] < start]
    tech_prev = TC.analyze(before) if before else {}
    index_id, index_name = MV.INDEX[key]
    sector_id = SM.sector_id(F._profile(company))
    series = WS.load(root, key, {index_id} | ({sector_id} if sector_id else set()), today, fetch=fetch)
    news_until = (dt.date.fromisoformat(end) + dt.timedelta(days=RV.NEWS_AFTER_DAYS)).isoformat()
    news = week_news(company, start, news_until, today, fetch)
    review = RV.evaluate(upto, series["series"].get(index_id) or [],
                         series["series"].get(sector_id) if sector_id else None, start, end, news["items"],
                         tech_now, tech_prev, index_name, SM.NAMES.get(sector_id) if sector_id else None)
    rev_now = RVS.evaluate(upto, DRP.patterns_of(tech_now)) if upto else {"ok": False, "text": "株価が無い"}
    rev_prev = RVS.evaluate(before, DRP.patterns_of(tech_prev)) if before else None
    reversal = {"version": RVS.VERSION, "now": rev_now, "prev": rev_prev, "change": RVS.change(rev_prev, rev_now)}
    trend = TR.evaluate(tech_now, tech_prev, rev_now)
    levels = ((CT.evaluate(upto).get("levels") or {}).get("lines")) if upto else None
    scenarios = {"weekly": DS.scenario_rows(tech_now.get("weekly") or {}, rev_now, levels),
                 "daily": DS.scenario_rows(tech_now.get("daily") or {}, rev_now, levels),
                 "weight": DS.weight_text(None, rev_now)}
    news_dir = company.path / "raw" / "news"
    earnings = ND.latest_earnings(news_dir, today)
    if earnings:
        earnings["days"] = (dt.date.fromisoformat(earnings["date"]) - dt.date.fromisoformat(today)).days
    m = monthly(company)
    outlook = A.latest_outlook(root, today)
    warnings = [f"指数・業種の系列を取り直せなかった（手元の系列で比べた）: {e}" for e in series["errors"]]
    warnings += [f"日次の開示・ニュースが無い日の開示を取れなかった: {e}" for e in news["errors"]]
    if news["gaps"] and not fetch:
        warnings.append(f"日次の開示・ニュースが無い日（{'・'.join(news['gaps'])}）の開示を取りに行っていない")
    if not prices.get("ok") and not prices.get("skipped"):
        warnings.append(f"株価を取り直せなかったため、手元の株価で作った（{prices.get('error') or '理由不明'}）")
    if review.get("ok") and review["last_day"] < (dt.date.fromisoformat(end) - dt.timedelta(days=1)).isoformat() \
            and today > end:
        warnings.append(f"週の最後の終値が {review['last_day']}（週の終わりは {end}）。株価が週の終わりまで取れていない可能性がある")
    if not review.get("ok"):
        warnings.append(review.get("reason") or "週の値動きを出せなかった")
    if m and (dt.date.fromisoformat(today) - dt.date.fromisoformat(m["date"])).days > MONTHLY_OLD_DAYS:
        warnings.append(f"前提の月次レポートが {m['date']} と古い（作り直さず、そのまま引用している）")
    return {
        "version": 1, "kind": KIND, "company": company.dirname, "name": company.display_name(),
        "ticker": company.ticker, "market": market, "currency": "円" if market == "日本" else "ドル", "date": today,
        "week": {"start": start, "end": end},
        "review": review, "trend": trend, "reversal": reversal, "scenarios": scenarios,
        "technical": {"price_asof": tech_now.get("price_asof"), "alignment": tech_now.get("alignment"),
                      "daily": _view(tech_now.get("daily")), "weekly": _view(tech_now.get("weekly")),
                      "daily_view": tech_now.get("daily") or {}, "weekly_view": tech_now.get("weekly") or {}},
        "series": {"index": index_id, "sector": sector_id, "fetched": series["fetched"]},
        "news": {"items": news["items"][:NEWS_SHOWN], "filled": news["filled"], "until": news_until,
                 "source": NEWS_SOURCE_JP if market == "日本" else NEWS_SOURCE_US},
        "monthly": m,
        "outlook": {**outlook, "overall": F.outlook_rows(root, outlook, market)["overall"] if outlook.get("path") else None},
        "earnings": earnings, "review_trigger": F.next_review(company), "warnings": warnings,
    }


# ---------------------------------------------------------------- commands

def cmd_check(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    start, end = week(args)
    m = monthly(company)
    return emit({"ok": True, "company": company.dirname, "name": company.display_name(), "date": _today(args),
                 "week": {"start": start, "end": end}, "monthly": m and m["date"],
                 "next": "company-report" if not m else state(company, start),
                 "md": company.rel(company.file(start, MD_SUFFIX))})


def _fields(company: S.Company, md_path: Path) -> dict:
    out = AF.prepare_fields(company, md_path)
    out["fills_json"] = company.rel(md_path.with_name(md_path.name[:10] + FILLS_SUFFIX))
    return out


def cmd_prepare(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    today = _today(args)
    start, end = week(args)
    if not monthly(company):
        return emit({"ok": False, "next": "company-report",
                     "error": "月次の企業分析レポートがまだ無い。先に /company-report を実行する"})
    now = state(company, start)
    md_path, brief_path = company.file(start, MD_SUFFIX), company.file(start, BRIEF_SUFFIX)
    if now == "report_existing" and not args.redo:
        return emit({"ok": False, "next": now,
                     "error": "この週の週次レポートは build 済み。作り直すのはユーザーが指示したときだけ（--redo）"})
    if now in ("write", "build") and not args.redo and not A.is_untouched(brief_path, md_path):
        return emit({"ok": True, "company": company.dirname, "week": {"start": start, "end": end}, "kept": True,
                     "brief": company.rel(brief_path), "md": company.rel(md_path), **_fields(company, md_path)})
    superseded = None
    if args.redo and company.file(start, JSON_SUFFIX).exists():
        superseded = A.supersede_today(company.reports_dir, start, KIND)
    fetch = not args.skip_prices
    prices = SP.run(root, company.dirname, SP.DEFAULT_YEARS, today) if fetch else {"ok": False, "skipped": True}
    path = company.path / "data" / "prices.csv"
    rows = RV.with_opens(CP.load(path), path)
    facts = build_facts(root, company, today, start, end, rows, prices, fetch)
    company.reports_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(company.file(start, FACTS_SUFFIX), json.dumps(facts, ensure_ascii=False, indent=1) + "\n")
    skeleton = D.render_skeleton(_template(root, KIND, "report.md"), facts, company.rel(brief_path))
    atomic_write_text(md_path, skeleton)
    atomic_write_text(brief_path, A.mark_skeleton(D.render_brief(facts, company.rel(md_path)), skeleton))
    r, t = facts["review"], facts["trend"]
    return emit({
        "ok": True, "company": company.dirname, "week": facts["week"], "date": today, "kept": False,
        "brief": company.rel(brief_path), "md": company.rel(md_path),
        "superseded": company.rel(superseded) if superseded else None, **_fields(company, md_path),
        "prices": {k: prices[k] for k in ("ok", "skipped", "rows", "last", "error") if k in prices},
        "change_pct": (r.get("week") or {}).get("change_pct"),
        "trend": (t.get("now") or {}).get("label"), "trend_change": t["change"]["kind"],
        "news": len(facts["news"]["items"]), "news_filled": facts["news"]["filled"],
        "monthly": facts["monthly"]["date"], "warnings": facts["warnings"],
    })


def _target(company: S.Company, args: argparse.Namespace) -> tuple[str, Path] | None:
    if getattr(args, "week", None):
        start = RV.monday_of(args.week)
        path = company.file(start, MD_SUFFIX)
        return (start, path) if path.exists() else None
    files = A.dated_files(company.reports_dir, MD_SUFFIX)
    return files[-1] if files else None


def result_json(company: S.Company, facts: dict, start: str, warnings: list[str]) -> dict:
    r, t = facts["review"], facts["trend"]
    w, c = r.get("week") or {}, r.get("compare") or {}
    return {
        "kind": KIND, "company": company.dirname, "name": facts["name"], "date": facts["date"],
        "week": facts["week"], "market": facts["market"],
        "price": {"close": w.get("close"), "change_pct": w.get("change_pct"), "last_day": r.get("last_day"),
                  "currency": facts["currency"]},
        "vs_index": c.get("vs_index"), "vs_sector": c.get("vs_sector"),
        "trend": {k: (t.get("now") or {}).get(k) for k in ("label", "direction", "confidence")},
        "trend_prev": {k: (t.get("prev") or {}).get(k) for k in ("label", "direction", "confidence")},
        "trend_change": t["change"]["kind"], "reversal": DRP.reversal_json(facts), "patterns": [e["title"] for e in r.get("patterns") or []],
        "news": len(facts["news"]["items"]), "earnings": (facts.get("earnings") or {}).get("date"),
        "monthly": (facts.get("monthly") or {}).get("date"),
        "warnings": warnings, "md": company.rel(company.file(start, MD_SUFFIX)),
        "html": company.rel(company.file(start, HTML_SUFFIX)),
    }


def cmd_build(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    target = _target(company, args)
    if not target:
        return emit({"ok": False, "error": "weekly-report.md が無い（先に prepare）"})
    start, md_path = target
    facts = A.load_result(company.file(start, FACTS_SUFFIX))
    if not facts:
        return emit({"ok": False, "error": f"{start} の facts.json が無い（prepare をやり直す）"})
    text = md_path.read_text(encoding="utf-8")
    brief_path = company.file(start, BRIEF_SUFFIX)
    skeleton = D.render_skeleton(_template(root, KIND, "report.md"), facts, company.rel(brief_path))
    brief = brief_path.read_text(encoding="utf-8") if brief_path.exists() else ""
    issues, warnings = D.validate(text, skeleton, facts, brief)
    if issues:
        return emit({"ok": False, "md": company.rel(md_path), "issues": issues, "warnings": warnings})
    template = DRP.R.page(_template(root, "company-report", "report.html"), _template(root, "daily-report", "daily.css"))
    page = R.render(template, facts, D.parse(text))
    leaks = P.leaks(page)
    if leaks:
        return emit({"ok": False, "md": company.rel(md_path), "warnings": warnings,
                     "issues": [f"読み手に通じない内部の言葉が本文に残っている（書いた欄なら言い換える）: {x}" for x in leaks]})
    warnings = warnings + [f"自動チェック（読みにくい書き方。レポートには出さない）: {c}" for c in LT.wording(page)]
    html_path, json_path = company.file(start, HTML_SUFFIX), company.file(start, JSON_SUFFIX)
    atomic_write_text(html_path, page)
    result = result_json(company, facts, start, facts.get("warnings", []) + warnings)
    atomic_write_text(json_path, json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    pruned = A.prune(company.reports_dir, MD_SUFFIX, keep=KEEP_REPORTS, only_kind=True)
    return emit({"ok": True, "html": result["html"], "json": company.rel(json_path), "week": facts["week"],
                 "trend": result["trend"]["label"], "trend_change": result["trend_change"],
                 "pruned": [company.rel(p) for p in pruned], "warnings": result["warnings"]})


def cmd_fill(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    found = _target(company, args)
    if not found:
        return emit({"ok": False, "error": "weekly-report.md が無い（先に prepare）"})
    start, md_path = found
    source = Path(args.source) if args.source else company.file(start, FILLS_SUFFIX)
    payload = AF.run_fill(md_path, source, atomic_write_text)
    if payload["ok"] and args.build and not payload["remaining"]:
        args.week = start
        return cmd_build(args, root)
    return emit({**payload, "md": company.rel(md_path)})


def main(argv: list[str] | None = None, root: Path = A.REPO_ROOT) -> int:
    utf8_stdout()
    load_env()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("check", "prepare", "fill", "build"):
        p = sub.add_parser(name)
        p.add_argument("--company", help="銘柄コード・企業ディレクトリ名・社名の一部")
        p.add_argument("--week", help="対象週の月曜（YYYY-MM-DD。週の中の日付でもよい）。省略時は直近に終わった週")
        if name in ("check", "prepare"):
            p.add_argument("--date", help="YYYY-MM-DD（今日の代わり）")
        if name == "prepare":
            p.add_argument("--redo", action="store_true", help="この週の build 済み・書きかけの週次レポートがあっても作り直す")
            p.add_argument("--skip-prices", action="store_true",
                           help="何も取りに行かない（株価・指数と業種の系列・日次が無い日の開示。手元のデータで作る）")
        if name == "fill":
            p.add_argument("--from", dest="source", help=f"書き手の JSON。省略時は reports/{{週の月曜}}{FILLS_SUFFIX}")
            p.add_argument("--build", action="store_true", help="流し込んで FILL が残らなければ、続けて build する")
    args = parser.parse_args(argv)
    for name in ("date", "week"):
        value = getattr(args, name, None)
        if value:
            try:
                dt.date.fromisoformat(value)
            except ValueError:
                return emit({"ok": False, "error": f"--{name} は YYYY-MM-DD で指定する: {value}"})
    handler = {"check": cmd_check, "prepare": cmd_prepare, "fill": cmd_fill, "build": cmd_build}[args.cmd]
    return handler(args, root)


if __name__ == "__main__":
    sys.exit(main())
