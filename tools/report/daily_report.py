"""daily-report orchestrator: 日次レポート（テクニカルと最新の開示から、今日の注目ポイント）の単一 HTML。

Usage:
  daily_report.py check   --company X [--date YYYY-MM-DD]
  daily_report.py prepare --company X [--date YYYY-MM-DD] [--redo] [--skip-prices] [--skip-news]
  daily_report.py fill    --company X [--date YYYY-MM-DD] [--from JSON] [--build]
  daily_report.py build   --company X [--date YYYY-MM-DD]

--company takes '3798', '3798_uls-group' or part of the directory name.
check:   whether the monthly company report has ever been built (if not, next is company-report: run /company-report
         first; an old one is quoted as it is, never rebuilt from here), today's disclosures and news
         (raw/news/{date}_daily-news.md, tools/collect/news_daily.py) and today's daily report -> "next":
         company-report, news (run news_daily.py run), news_write (the writer's web search, FILL left), news_fix (the
         writer's rows malformed), prepare, write (FILL left), build (filled, not built) or report_existing.
prepare: (today's daily-news must be done, or --skip-news) fetch the share prices (tools/collect/stock_prices.py) and
         the 1-hour bars (tools/collect/stock_prices_hourly.py -> data/prices_1h.csv; --skip-prices skips both),
         refresh the technical analysis when the close moved (cr_tech_cache.py), read the hourly view
         (cr_tech_views.view over the last HOURLY_BARS bars; not saved to analysis/technical), build the trading
         scenarios (dr_strategy.py: the daily and hourly scenarios weighted by the monthly short verdict, the entry
         candidates / stops / take-profits of cr_scenarios with the latest valuation's flip prices), pick today's points to watch (dr_watch.py) and write reports/{date}_daily-report_facts.json,
         {date}_daily-report_brief.md (what the writer reads) and the {date}_daily-report.md skeleton (FILL markers for
         the 3行まとめ, one comment per point and the disclosures). A draft somebody has written into is kept (--redo
         starts over).
fill:    pour the writer's JSON ({date}_daily-report_fills.json by default) into the md; --build builds when no FILL is
         left.
build:   check the filled md (the script's lines unchanged, lengths, no advice word or price forecast), then write
         {date}_daily-report.html and {date}_daily-report.json. Built reports older than the newest KEEP_REPORTS are
         deleted (git keeps them).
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
import cr_plain as P  # noqa: E402
import cr_prices as CP  # noqa: E402
import cr_status as S  # noqa: E402
import cr_patterns as CPT  # noqa: E402
import cr_tech_cache as TC  # noqa: E402
import cr_tech_views as TV  # noqa: E402
import cr_technicals as CT  # noqa: E402
import dr_doc as D  # noqa: E402
import dr_render as R  # noqa: E402
import dr_strategy as DS  # noqa: E402
import dr_watch as W  # noqa: E402
import news_daily as ND  # noqa: E402
import news_table as NT  # noqa: E402
import stock_prices as SP  # noqa: E402
import stock_prices_hourly as SPH  # noqa: E402
import tr_reversal as RVS  # noqa: E402
from common import atomic_write_text, utf8_stdout  # noqa: E402

KIND = "daily-report"
MD_SUFFIX, JSON_SUFFIX, HTML_SUFFIX = f"_{KIND}.md", f"_{KIND}.json", f"_{KIND}.html"
FACTS_SUFFIX, BRIEF_SUFFIX, FILLS_SUFFIX = f"_{KIND}_facts.json", f"_{KIND}_brief.md", f"_{KIND}_fills.json"
TEMPLATE_DIR = A.REPO_ROOT / ".ai" / "templates"
KEEP_REPORTS = 10           # about two weeks of trading days (the weekly report reads the week's daily reports)
NEWS_SECTION_DAYS = 7       # the disclosures section lists this many days
NEWS_SHOWN = 10
PRICE_STALE_DAYS = 4        # a close older than this many days (a long weekend is 3-4) is flagged
MONTHLY_OLD_DAYS = 45       # the monthly report is quoted as it is; past this it is flagged, not rebuilt
NEWS_SOURCE_JP = "適時開示（TDnet）・会社のプレスリリース・web 検索で見つけた報道"
NEWS_SOURCE_US = "SEC EDGAR の提出書類・会社のプレスリリース・web 検索で見つけた報道"
NEWS_NEXT = {"write": "news_write", "issues": "news_fix"}
HOURLY_BARS = 3500          # the hourly view reads the last this many 1-hour bars (about 2 years of Tokyo's 7 a day)
HOURLY_STALE_DAYS = 4       # the last hourly bar this many days older than the close is flagged


def emit(payload: dict) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload.get("ok", True) else 1


def _template(root: Path, *parts: str) -> str:
    path = root.joinpath(".ai", "templates", *parts)
    return (path if path.exists() else TEMPLATE_DIR.joinpath(*parts)).read_text(encoding="utf-8")


def _resolve(root: Path, arg: str | None) -> tuple[S.Company | None, dict | None]:
    if not arg:
        return None, {"ok": False, "error": "--company を指定する"}
    company, candidates = S.resolve_company(root, arg)
    if company and A.peer_only(company.path):
        return None, {"ok": False, "peer_only": True, "dir": company.dirname,
                      "error": f"{company.dirname} は同業比較のために原本だけを集めた未分析の企業"}
    if company:
        return company, None
    if candidates:
        return None, {"ok": False, "error": f"「{arg}」に複数の企業が当たる", "candidates": candidates}
    return None, {"ok": False, "company_missing": True, "error": f"companies/ に「{arg}」の企業が無い"}


def _today(args: argparse.Namespace) -> str:
    return getattr(args, "date", None) or dt.date.today().isoformat()


def monthly(company: S.Company) -> dict | None:
    """The newest built monthly company report (its json), as the premise quoted by the daily report."""
    found = A.latest_result(company.reports_dir, S.MD_SUFFIX, S.JSON_SUFFIX)
    if not found:
        return None
    date, r = found
    return {"date": date, "html": Path(r.get("html") or f"{date}{S.HTML_SUFFIX}").name,
            "horizons": {k: {"verdict": h.get("verdict"), "score": h.get("score")}
                         for k, h in (r.get("horizons") or {}).items()},
            "step1": (r.get("step1") or {}).get("grade"), "step2": (r.get("step2") or {}).get("grade"),
            "step3": (r.get("step3") or {}).get("verdict")}


def news_state(company: S.Company, today: str) -> dict:
    """Today's raw/news/{date}_daily-news.md: state none / write / issues / done (news_daily.check_file)."""
    path = company.path / "raw" / "news" / f"{today}{ND.SUFFIX}"
    if not path.exists():
        return {"state": "none", "path": company.rel(path)}
    return {**ND.check_file(path), "path": company.rel(path)}


def next_step(company: S.Company, today: str) -> tuple[str, dict]:
    """(next, the news state): the daily-news step comes before prepare; a report already started goes on."""
    now = state(company, today)
    news = news_state(company, today)
    if now == "prepare" and news["state"] != "done":
        return ("news" if news["state"] == "none" else NEWS_NEXT[news["state"]]), news
    return now, news


def state(company: S.Company, today: str) -> str:
    md = company.file(today, MD_SUFFIX)
    if not md.exists():
        return "prepare"
    if A.is_draft(md):
        return "write"
    if company.file(today, JSON_SUFFIX).exists() and company.file(today, HTML_SUFFIX).exists():
        return "report_existing"
    return "build"


# ---------------------------------------------------------------- facts

def _view(v: dict) -> dict:
    """What the brief and the page show of one timeframe of technical.json."""
    if not v or not v.get("ok"):
        return {"ok": False, "label": (v or {}).get("label")}
    sc = (v.get("overall") or {}).get("scenarios") or {}
    return {"ok": True, "label": v["label"], "headline": v["overall"]["headline"],
            "aspects": [{k: a[k] for k in ("key", "name", "state", "direction", "confidence", "outlook")}
                        for a in v["aspects"].values()],
            "scenarios": [{k: sc[s][k] for k in ("name", "text", "confidence")} for s in ("bull", "base", "bear") if s in sc]}


def hourly_view(company: S.Company) -> dict:
    """The 1-hour view (cr_tech_views.view, HOURLY) of data/prices_1h.csv's last HOURLY_BARS bars; ok False with
    no file or too few bars."""
    rows = CP.load(company.path / "data" / SPH.FILE)[-HOURLY_BARS:]
    if not rows:
        return {"ok": False, "timeframe": CPT.HOURLY, "label": CPT.LABEL[CPT.HOURLY], "date": None}
    return TV.view(rows, CPT.HOURLY)


def valuation_flips(company: S.Company) -> tuple[dict, str | None]:
    """(flip_values, date) of the newest finished valuation analysis; ({}, None) without one."""
    found = A.latest_result(company.path / "analysis" / "valuation", "_valuation.md", "_valuation.json")
    return ((found[1].get("flip_values") or {}), found[0]) if found else ({}, None)


def patterns_of(tech: dict) -> dict:
    """{"daily": [...], "weekly": [...]} of the saved technical analysis (the patterns tr_reversal would find again)."""
    out = {}
    for key in ("daily", "weekly"):
        v = (tech or {}).get(key) or {}
        if v.get("ok") and isinstance(v.get("patterns"), dict):
            out[key] = v["patterns"].get("patterns") or []
    return out


def reversal(rows: list[dict], tech: dict | None = None) -> dict:
    """{now, prev, change}: the turn of the trend today and on the trading day before (tr_reversal)."""
    now = RVS.evaluate(rows, patterns_of(tech or {})) if rows else {"ok": False, "text": "株価が無い"}
    prev = RVS.evaluate(rows[:-1]) if len(rows) > 1 else None
    return {"version": RVS.VERSION, "now": now, "prev": prev, "change": RVS.change(prev, now)}


def strategy(company: S.Company, rows: list[dict], tech: dict, hourly: dict, m: dict | None, outlook: dict,
             trend_verdict: str | None = None, turn: dict | None = None) -> dict:
    flips, vdate = valuation_flips(company)
    context = {"outlook": outlook.get("overall"), "week": outlook.get("week"), "review": F.next_review(company),
               "trend": trend_verdict if trend_verdict is not None else (CP.long_trend(rows).get("verdict") if rows else None)}
    short = (((m or {}).get("horizons") or {}).get("short") or {}).get("verdict")
    out = DS.build(tech.get("daily") or {}, hourly, CT.evaluate(rows), flips, context, short, turn)
    return {**out, "valuation_date": vdate}


def build_facts(root: Path, company: S.Company, today: str, rows: list[dict], tech: dict, prices: dict,
                hourly: dict | None = None, hourly_prices: dict | None = None) -> dict:
    market = F.market_of(company)
    news_dir = company.path / "raw" / "news"
    news_all = NT.load(news_dir, include_web=True)
    earnings = ND.latest_earnings(news_dir, today)
    if earnings:
        earnings["days"] = (dt.date.fromisoformat(earnings["date"]) - dt.date.fromisoformat(today)).days
    hourly = hourly or {"ok": False, "label": CPT.LABEL[CPT.HOURLY], "date": None}
    hourly_prices = hourly_prices or {"ok": False, "skipped": True}
    rev = reversal(rows, tech)
    watch = W.evaluate(rows, {**tech, "hourly": hourly}, news_all, earnings, today, rev["now"], rev["change"])
    ind = watch["indicators"]
    since = (dt.date.fromisoformat(today) - dt.timedelta(days=NEWS_SECTION_DAYS)).isoformat()
    m = monthly(company)
    outlook = A.latest_outlook(root, today)
    warnings = []
    news = news_state(company, today)
    if news["state"] != "done":
        warnings.append("今日の開示・ニュースの取得・記入が終わらないまま作った（開示・ニュースの章が欠けている可能性がある）")
    else:
        warnings += [f"開示・ニュースの取得元を読めなかった: {e}" for e in ND.fetch_errors(root / news["path"])]
    if not prices.get("ok") and not prices.get("skipped"):
        warnings.append(f"株価を取り直せなかったため、手元の株価で作った（{prices.get('error') or '理由不明'}）")
    if not hourly_prices.get("ok") and not hourly_prices.get("skipped"):
        warnings.append(f"1時間足を取り直せなかったため、手元の1時間足で作った（{hourly_prices.get('error') or '理由不明'}）")
    if not hourly.get("ok"):
        warnings.append("1時間足が無い・本数が足りないため、1時間足のチャートと見立てを出せない")
    elif ind.get("date") and (dt.date.fromisoformat(ind["date"])
                              - dt.date.fromisoformat(hourly["date"][:10])).days > HOURLY_STALE_DAYS:
        warnings.append(f"1時間足の最後の足 {hourly['date']} が終値の日付 {ind['date']} より古い")
    if ind.get("date") and (dt.date.fromisoformat(today) - dt.date.fromisoformat(ind["date"])).days > PRICE_STALE_DAYS:
        warnings.append(f"終値の日付 {ind['date']} が古い（作成日 {today}）")
    if not watch["ok"]:
        warnings.append(watch.get("reason") or "注目ポイントを出せなかった")
    if m and (dt.date.fromisoformat(today) - dt.date.fromisoformat(m["date"])).days > MONTHLY_OLD_DAYS:
        warnings.append(f"前提の月次レポートが {m['date']} と古い（作り直さず、そのまま引用している）")
    return {
        "version": 1, "kind": KIND, "company": company.dirname, "name": company.display_name(),
        "ticker": company.ticker, "market": market, "currency": "円" if market == "日本" else "ドル", "date": today,
        "indicators": ind,
        "technical": {"price_asof": tech.get("price_asof"), "generated_at": tech.get("generated_at"),
                      "alignment": tech.get("alignment"), "daily": _view(tech.get("daily")),
                      "weekly": _view(tech.get("weekly")), "daily_view": tech.get("daily") or {},
                      "hourly": {**_view(hourly), "date": hourly.get("date")}, "hourly_view": hourly},
        "reversal": rev,
        "watch": {"version": W.VERSION, "ok": watch["ok"], "points": watch["points"],
                  "others": watch.get("others", []), "candidates": watch["candidates"]},
        "news": {"days": NEWS_SECTION_DAYS, "source": NEWS_SOURCE_JP if market == "日本" else NEWS_SOURCE_US,
                 "recent": [n for n in news_all if n["date"] >= since][:NEWS_SHOWN]},
        "monthly": m,
        "strategy": strategy(company, rows, tech, hourly, m, outlook, turn=rev["now"]),
        "outlook": {**outlook, "overall": F.outlook_rows(root, outlook, market)["overall"] if outlook.get("path") else None},
        "earnings": earnings, "review_trigger": F.next_review(company), "warnings": warnings,
    }


# ---------------------------------------------------------------- commands

def cmd_check(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    today = _today(args)
    m = monthly(company)
    nxt, news = ("company-report", news_state(company, today)) if not m else next_step(company, today)
    return emit({"ok": True, "company": company.dirname, "name": company.display_name(), "date": today,
                 "monthly": m and m["date"], "next": nxt, "news": news,
                 "md": company.rel(company.file(today, MD_SUFFIX))})


def _fields(company: S.Company, md_path: Path) -> dict:
    out = AF.prepare_fields(company, md_path)
    out["fills_json"] = company.rel(md_path.with_name(md_path.name[:10] + FILLS_SUFFIX))
    return out


def cmd_prepare(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    today = _today(args)
    if not monthly(company):
        return emit({"ok": False, "next": "company-report",
                     "error": "月次の企業分析レポートがまだ無い。先に /company-report を実行する"})
    now = state(company, today)
    md_path, brief_path = company.file(today, MD_SUFFIX), company.file(today, BRIEF_SUFFIX)
    if now == "report_existing" and not args.redo:
        return emit({"ok": False, "next": now, "error": "今日の日次レポートは build 済み。作り直すのはユーザーが指示したときだけ（--redo）"})
    if now in ("write", "build") and not args.redo and not A.is_untouched(brief_path, md_path):
        return emit({"ok": True, "company": company.dirname, "date": today, "kept": True,
                     "brief": company.rel(brief_path), "md": company.rel(md_path), **_fields(company, md_path)})
    news = news_state(company, today)
    if news["state"] != "done" and not args.skip_news:
        step = "news" if news["state"] == "none" else NEWS_NEXT[news["state"]]
        return emit({"ok": False, "next": step, "news": news,
                     "error": "先に今日の開示・ニュース（news_daily.py run と web 検索の記入）を終える"
                              "（取得も記入もできなかったときだけ --skip-news）"})
    superseded = None
    if args.redo and company.file(today, JSON_SUFFIX).exists():
        superseded = A.supersede_today(company.reports_dir, today, KIND)
    prices = ({"ok": False, "skipped": True} if args.skip_prices
              else SP.run(root, company.dirname, SP.DEFAULT_YEARS, today))
    hourly_prices = ({"ok": False, "skipped": True} if args.skip_prices
                     else SPH.run(root, company.dirname, SPH.DEFAULT_DAYS, today))
    rows = CP.load(company.path / "data" / "prices.csv")
    tech = TC.ensure(company.path, rows) if rows else {"ok": False}
    facts = build_facts(root, company, today, rows, tech, prices, hourly_view(company), hourly_prices)
    company.reports_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(company.file(today, FACTS_SUFFIX), json.dumps(facts, ensure_ascii=False, indent=1) + "\n")
    skeleton = AF.prefill(D.render_skeleton(_template(root, KIND, "report.md"), facts, company.rel(brief_path)),
                          D.auto_fills(facts))
    atomic_write_text(md_path, skeleton)
    atomic_write_text(brief_path, A.mark_skeleton(D.render_brief(facts, company.rel(md_path)), skeleton))
    return emit({
        "ok": True, "company": company.dirname, "date": today, "kept": False, "brief": company.rel(brief_path),
        "md": company.rel(md_path), "superseded": company.rel(superseded) if superseded else None,
        **_fields(company, md_path),
        "prices": {k: prices[k] for k in ("ok", "skipped", "rows", "last", "error") if k in prices},
        "hourly_prices": {k: hourly_prices[k] for k in ("ok", "skipped", "rows", "last", "error") if k in hourly_prices},
        "price_date": facts["indicators"].get("date"),
        "points": [f"注目{p['no']} {p['title']}（{p['score']}）" for p in facts["watch"]["points"]],
        "news": len(facts["news"]["recent"]), "earnings": (facts.get("earnings") or {}).get("date"),
        "monthly": facts["monthly"]["date"], "warnings": facts["warnings"],
    })


def _target(company: S.Company, date: str | None) -> tuple[str, Path] | None:
    if date:
        path = company.file(date, MD_SUFFIX)
        return (date, path) if path.exists() else None
    files = A.dated_files(company.reports_dir, MD_SUFFIX)
    return files[-1] if files else None


def reversal_json(facts: dict) -> dict | None:
    """The turn of the trend in the report's json (Slack reads raised)."""
    rv = facts.get("reversal")
    if not rv:
        return None
    now, ch = rv.get("now") or {}, rv.get("change") or {}
    return {"stage": now.get("stage"), "base": now.get("base"), "toward": now.get("toward"),
            "prev_stage": (rv.get("prev") or {}).get("stage"), "change": ch.get("kind"), "raised": bool(ch.get("raised")),
            "text": now.get("text"), "confirm": now.get("confirm"), "negate": now.get("negate")}


def result_json(company: S.Company, facts: dict, date: str, warnings: list[str]) -> dict:
    ind, daily = facts["indicators"], facts["technical"]["daily"]
    trend = next((a["state"] for a in daily.get("aspects") or [] if a["key"] == "trend"), None)
    return {
        "kind": KIND, "company": company.dirname, "name": facts["name"], "date": date, "market": facts["market"],
        "price": {"date": ind.get("date"), "close": ind.get("close"), "change_pct": ind.get("change_pct"),
                  "currency": facts["currency"]},
        "trend": trend, "reversal": reversal_json(facts),
        "points": [{k: p[k] for k in ("no", "title", "kind", "bias", "score")} for p in facts["watch"]["points"]],
        "news": len(facts["news"]["recent"]), "earnings": (facts.get("earnings") or {}).get("date"),
        "monthly": (facts.get("monthly") or {}).get("date"),
        "strategy": {k: (facts.get("strategy") or {}).get(k) for k in ("short_verdict", "daily_leading", "hourly_leading")},
        "warnings": warnings, "md": company.rel(company.file(date, MD_SUFFIX)),
        "html": company.rel(company.file(date, HTML_SUFFIX)),
    }


def cmd_build(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    target = _target(company, args.date)
    if not target:
        return emit({"ok": False, "error": "daily-report.md が無い（先に prepare）"})
    date, md_path = target
    facts = A.load_result(company.file(date, FACTS_SUFFIX))
    if not facts:
        return emit({"ok": False, "error": f"{date} の facts.json が無い（prepare をやり直す）"})
    text = md_path.read_text(encoding="utf-8")
    brief_path = company.file(date, BRIEF_SUFFIX)
    skeleton = D.render_skeleton(_template(root, KIND, "report.md"), facts, company.rel(brief_path))
    brief = brief_path.read_text(encoding="utf-8") if brief_path.exists() else ""
    issues, warnings = D.validate(text, skeleton, facts, brief)
    if issues:
        return emit({"ok": False, "md": company.rel(md_path), "issues": issues, "warnings": warnings})
    template = R.page(_template(root, "company-report", "report.html"), _template(root, KIND, "daily.css"))
    page = R.render(template, facts, D.parse(text))
    leaks = P.leaks(page)
    if leaks:
        return emit({"ok": False, "md": company.rel(md_path), "warnings": warnings,
                     "issues": [f"読み手に通じない内部の言葉が本文に残っている（書いた欄なら言い換える）: {x}" for x in leaks]})
    warnings = warnings + [f"自動チェック（読みにくい書き方。レポートには出さない）: {c}" for c in LT.wording(page)]
    html_path, json_path = company.file(date, HTML_SUFFIX), company.file(date, JSON_SUFFIX)
    atomic_write_text(html_path, page)
    result = result_json(company, facts, date, facts.get("warnings", []) + warnings)
    atomic_write_text(json_path, json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    pruned = A.prune(company.reports_dir, MD_SUFFIX, keep=KEEP_REPORTS, only_kind=True)
    return emit({"ok": True, "html": result["html"], "json": company.rel(json_path), "date": date,
                 "points": [p["title"] for p in result["points"]], "pruned": [company.rel(p) for p in pruned],
                 "warnings": result["warnings"]})


def cmd_fill(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    found = _target(company, args.date)
    if not found:
        return emit({"ok": False, "error": "daily-report.md が無い（先に prepare）"})
    date, md_path = found
    source = Path(args.source) if args.source else company.file(date, FILLS_SUFFIX)
    payload = AF.run_fill(md_path, source, atomic_write_text)
    if payload["ok"] and args.build and not payload["remaining"]:
        args.date = date
        return cmd_build(args, root)
    return emit({**payload, "md": company.rel(md_path)})


def main(argv: list[str] | None = None, root: Path = A.REPO_ROOT) -> int:
    utf8_stdout()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("check", "prepare", "fill", "build"):
        p = sub.add_parser(name)
        p.add_argument("--company", help="銘柄コード・企業ディレクトリ名・社名の一部")
        p.add_argument("--date", help="YYYY-MM-DD（check/prepare: 今日の代わり、fill/build: 対象のレポートの日付）")
        if name == "prepare":
            p.add_argument("--redo", action="store_true", help="今日の build 済み・書きかけの日次レポートがあっても作り直す")
            p.add_argument("--skip-prices", action="store_true", help="株価と1時間足を取りに行かない（data/prices.csv・data/prices_1h.csv をそのまま使う）")
            p.add_argument("--skip-news", action="store_true",
                           help="今日の開示・ニュースが終わっていなくても進む（取得も記入もできなかったときだけ。レポートに出る）")
        if name == "fill":
            p.add_argument("--from", dest="source", help=f"書き手の JSON。省略時は reports/{{日付}}{FILLS_SUFFIX}")
            p.add_argument("--build", action="store_true", help="流し込んで FILL が残らなければ、続けて build する")
    args = parser.parse_args(argv)
    if getattr(args, "date", None):
        try:
            dt.date.fromisoformat(args.date)
        except ValueError:
            return emit({"ok": False, "error": f"--date は YYYY-MM-DD で指定する: {args.date}"})
    handler = {"check": cmd_check, "prepare": cmd_prepare, "fill": cmd_fill, "build": cmd_build}[args.cmd]
    return handler(args, root)


if __name__ == "__main__":
    sys.exit(main())
