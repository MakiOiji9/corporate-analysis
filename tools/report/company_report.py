"""company-report orchestrator: STEP 1〜3 の分析結果をまとめた企業分析レポート（単一 HTML）。

Usage:
  company_report.py list
  company_report.py check   --company X [--redo] [--skip-prices]
  company_report.py prepare --company X [--redo] [--skip-prices] [--skip-market-report]
  company_report.py build   --company X [--date YYYY-MM-DD]
  company_report.py technical --company X [--redo] [--skip-prices]

--company takes '3798', '3798_uls-group' or part of the directory name.
list:    companies with how many of the nine analyses are not fresh and the state of their latest report.
check:   the nine analyses in dependency order (each script's own evaluate()), the market outlook and today's
         report -> "next": the skill to run (five-forces ... valuation, market-report), prepare, write (FILL left),
         build (filled, not built) or report_existing. Once every analysis but the valuation is usable, check
         (and prepare, run) first take the newest close of the company and its peers (refresh_valuation.py,
         "price_sync"); a valuation built on an older close is then expired, so the report's price is the newest.
prepare: fetch the share prices (tools/collect/stock_prices.py), compute every judgement into
         reports/{date}_company-report_facts.json, write {date}_company-report_brief.md (what the writer reads)
         and the {date}_company-report.md skeleton (conclusion table by script, FILL markers for the words).
build:   check the filled md against the template and facts.json, then write {date}_company-report.html and
         {date}_company-report.json.
technical: the technical analysis (cr_tech_cache.py) alone: analysis/technical/technical.{json,md}, redone only when the
         latest close date moved on (prepare does the same and the report's chapter 08 draws it).
stdout is one JSON line so the calling agent spends few tokens. Exit 1 when not ok.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path[:0] = [str(HERE), str(TOOLS / "analysis"), str(TOOLS / "collect" / "market"), str(TOOLS / "collect")]

import an_common as A  # noqa: E402
import an_fill as AF  # noqa: E402
import cr_batch as B  # noqa: E402
import cr_changes as CH  # noqa: E402
import cr_doc as D  # noqa: E402
import cr_facts as F  # noqa: E402
import cr_judge as J  # noqa: E402
import cr_legends as L  # noqa: E402
import cr_lint as LT  # noqa: E402
import cr_plain as P  # noqa: E402
import cr_prices as CP  # noqa: E402
import cr_projection as PJ  # noqa: E402
import cr_render as R  # noqa: E402
import cr_status as S  # noqa: E402
import cr_tech_cache as TC  # noqa: E402
import cr_technicals as T  # noqa: E402
import stock_prices as SP  # noqa: E402
from common import atomic_write_text, utf8_stdout  # noqa: E402

TEMPLATE_DIR = A.REPO_ROOT / ".ai" / "templates" / "company-report"
HORIZON_ROW = re.compile(r"^\| (短期|中期|長期)（.*$", re.M)
CHANGE_TABLE = re.compile(r"(^\| 区分 \| 項目 \| 前回 \| 今回 \| 変化 \|\n\|[-|]+\|\n)((?:\|.*\n?)*)", re.M)
CHANGE_HEAD = re.compile(r"^前回の月次レポート: .*$", re.M)


def emit(payload: dict) -> int:
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload.get("ok", True) else 1


def _template(root: Path, name: str) -> str:
    path = root / ".ai" / "templates" / "company-report" / name
    return (path if path.exists() else TEMPLATE_DIR / name).read_text(encoding="utf-8")


def _resolve(root: Path, arg: str | None) -> tuple[S.Company | None, dict | None]:
    if not arg:
        return None, {"ok": False, "error": "--company を指定する（候補は list で確認）"}
    company, candidates = S.resolve_company(root, arg)
    if company and A.peer_only(company.path):
        # made for another company's peer comparison: only its originals are on file (they are not fetched again)
        return None, {"ok": False, "company_missing": True, "peer_only": True, "dir": company.dirname,
                      "error": f"{company.dirname} は同業比較のために原本だけを集めた未分析の企業。"
                               "collect-company-info（mode=full）で収集する（取得済みの原本は取り直さない）"}
    if company:
        return company, None
    if candidates:
        return None, {"ok": False, "error": f"「{arg}」に複数の企業が当たる", "candidates": candidates}
    return None, {"ok": False, "company_missing": True, "error": f"companies/ に「{arg}」の企業が無い。"
                  "collect-company-info（mode=full）で収集する（ホームページ URL が要る）"}


def _today(args: argparse.Namespace) -> str:
    return getattr(args, "date", None) or dt.date.today().isoformat()


def _compact(steps: list[dict]) -> list[dict]:
    return [{k: s[k] for k in ("step", "skill", "result", "date", "verdict", "reason")} for s in steps]


def _grade(s: dict) -> str:
    return s["grade"] + ("（暫定）" if s["pending"] else "")


# ---------- commands ----------

def cmd_list(args: argparse.Namespace, root: Path) -> int:
    today = _today(args)
    rows = []
    for path in A.company_dirs(root):
        company = S.Company(root, path)
        steps = [S.step_state(step, company, today) for step in S.STEPS]
        report = S.report_state(company)
        rows.append({"dir": company.dirname, "peer_only": A.peer_only(path),
                     "ticker": company.ticker, "name": company.display_name(),
                     "not_fresh": [s["skill"] for s in steps if s["result"] != "fresh"],
                     "report_date": report["date"], "report_state": report["state"]})
    return emit({"ok": True, "companies": rows})


def cmd_check(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    today = _today(args)
    status = S.check(root, company, today, args.redo, args.use_existing, args.use_stale, sync=not args.skip_prices)
    return emit({"ok": True, "company": company.dirname, "name": company.display_name(), "date": today,
                 "steps": _compact(status["steps"]), "outlook": status["outlook"], "report": status["report"],
                 "price_sync": status["price_sync"],
                 "materials": _materials(status["materials"]), "collect": status["collect"],
                 "next": status["next"]})


def _materials(rows: list[dict]) -> list[dict]:
    return [{k: m[k] for k in ("key", "label", "date", "stale", "why", "by")} for m in rows]


def _prepare_gate(status: dict, args: argparse.Namespace) -> str | None:
    pending = [s for s in status["steps"] if not S.usable(s, args.use_existing)]
    if pending:
        first = pending[0]
        hint = "" if args.use_existing or first["result"] != "triggered" else \
            "（作り直さずに既存の結果を使うなら --use-existing）"
        return (f"先に {first['skill']} を最後まで実行する（{first['result']}: {first['reason']}）{hint}。"
                f"新しくないもの: {', '.join(s['skill'] for s in pending)}")
    if status["outlook"].get("stale") and not args.skip_market_report:
        return ("地合い判断（outlook.md）が無いか35日より古い。先に market-report を実行する"
                "（実行しても作れなかったときだけ --skip-market-report）")
    if status["next"] == "report_existing":
        return "今日のレポートは build 済み。作り直すのはユーザーが指示したときだけ（--redo）"
    return None


def _refresh_table(md: str, facts: dict) -> str:
    """A started draft keeps its words; the script-owned rows (conclusion, 投資の神, テクニカル) follow today's
    facts."""
    for pattern, text in ((HORIZON_ROW, D.horizon_rows(facts)), (L.ROW, L.rows(facts)),
                          (T.ROW, T.table_rows(D.technicals(facts)))):
        rows = iter(text.splitlines())
        md = pattern.sub(lambda _, rows=rows: next(rows, ""), md)
    md = CHANGE_HEAD.sub(lambda _: D.change_head(facts), md, count=1)
    return CHANGE_TABLE.sub(lambda m: m.group(1) + D.change_rows(facts) + "\n", md, count=1)


def changes(company: S.Company, facts: dict, today: str) -> dict:
    """Changes since the previous monthly report (cr_changes)."""
    prev = CH.previous(company.reports_dir, today, S.MD_SUFFIX, S.JSON_SUFFIX, S.FACTS_SUFFIX)
    return CH.evaluate(CH.snapshot(facts, _technical(facts)), prev)


def _legends(facts: dict) -> dict:
    return {k: v["verdict"] for k, v in (facts.get("legends") or {}).items()}


def _technical(facts: dict) -> dict:
    t = D.technicals(facts)
    return {"state": t.get("state"), "score": t.get("score")}


def _projection(facts: dict) -> dict:
    """The long-term levels for the summary: the base case's growth rate and its 3- and 5-year prices."""
    p = facts.get("projection") or {}
    if not p.get("ok"):
        return {"ok": False, "reason": p.get("reason")}
    base = {str(r["years"]): round(r["price"]) for r in p["rows"] if r["case"] == "基本"}
    return {"ok": True, "per": p["per"], "base": {"rate": PJ.rate(p, "基本"), **base}}


def cmd_prepare(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    today = _today(args)
    status = S.check(root, company, today, args.redo, args.use_existing, args.use_stale, sync=not args.skip_prices)
    gate = _prepare_gate(status, args)
    if gate:
        return emit({"ok": False, "error": gate, "next": status["next"], "steps": _compact(status["steps"])})
    superseded = None
    if args.redo and company.file(today, S.JSON_SUFFIX).exists():  # today's built report moves aside
        superseded = A.supersede_today(company.reports_dir, today, "company-report")
    prices = ({"ok": False, "skipped": True} if args.skip_prices
              else SP.run(root, company.dirname, SP.DEFAULT_YEARS, today))
    facts = F.build(root, company, today, status)
    facts["changes"] = changes(company, facts, today)
    md_path, brief_path = company.file(today, S.MD_SUFFIX), company.file(today, S.BRIEF_SUFFIX)
    kept = md_path.exists() and A.is_draft(md_path) and not args.redo
    atomic_write_text(company.file(today, S.FACTS_SUFFIX), json.dumps(facts, ensure_ascii=False, indent=1) + "\n")
    atomic_write_text(brief_path, D.render_brief(facts, company.rel(md_path)))
    auto = D.auto_fills(facts)
    if kept:
        atomic_write_text(md_path, AF.prefill(_refresh_table(md_path.read_text(encoding="utf-8"), facts), auto))
    else:
        atomic_write_text(md_path, AF.prefill(D.render_skeleton(_template(root, "report.md"), facts,
                                                                company.rel(brief_path)), auto))
    return emit({
        "ok": True, "company": company.dirname, "date": today, "brief": company.rel(brief_path),
        "superseded": company.rel(superseded) if superseded else None,
        "md": company.rel(md_path), "kept": kept, **AF.prepare_fields(company, md_path),
        "prices": {k: prices[k] for k in ("ok", "skipped", "rows", "first", "last", "error") if k in prices},
        "price_sync": status["price_sync"], "price_source": facts["prices"]["source"], "step1": _grade(facts["step1"]), "step2": _grade(facts["step2"]),
        "step3": facts["step3"]["verdict"],
        "horizons": {k: D.verdict_label(h) for k, h in facts["horizons"].items()}, "legends": _legends(facts),
        "technical": _technical(facts),
        "outlook": facts["outlook"].get("path"), "outlook_stale": facts["outlook"].get("stale"),
        "used_existing": [f"{s['skill']}（{s['date']}）" for s in facts["stale"]],
        "changes": {"prev": facts["changes"]["prev_date"], "changed": facts["changes"]["changed"]},
    })


def _target(company: S.Company, date: str | None) -> tuple[str, Path] | None:
    if date:
        path = company.file(date, S.MD_SUFFIX)
        return (date, path) if path.exists() else None
    files = A.dated_files(company.reports_dir, S.MD_SUFFIX)
    return files[-1] if files else None


def result_json(company: S.Company, facts: dict, date: str, warnings: list[str]) -> dict:
    p = facts["prices"]
    w52 = next((w for w in p.get("ranges") or [] if w["label"] == "52週"), None)
    return {
        "rules_version": J.RULES_VERSION,
        "company": company.dirname, "name": facts["name"], "date": date, "market": facts["market"],
        "horizons": {k: {"verdict": h["verdict"], "provisional": h["provisional"], "why": h["why"],
                         "score": h.get("score"), "coverage": h.get("coverage")}
                     for k, h in facts["horizons"].items()},
        "step1": {k: facts["step1"][k] for k in ("grade", "pending", "why")},
        "step2": {k: facts["step2"][k] for k in ("grade", "pending", "why", "mismatch")},
        "step3": facts["step3"], "price": facts["price"], "legends": _legends(facts), "technical": _technical(facts),
        "projection": _projection(facts),
        "price_range": {"source": p["source"], "current": p.get("current"), "first": p.get("first"),
                        "last": p.get("last"), "position_52w": w52["position"] if w52 else None},
        "analyses": {k: {"date": a["date"], "verdict": a["verdict"]} for k, a in facts["analyses"].items()},
        "figures": CH.figures(facts),
        "changes": {"prev": (facts.get("changes") or {}).get("prev_date"),
                    "changed": (facts.get("changes") or {}).get("changed") or []},
        "outlook": facts["outlook"].get("path"), "review": facts["review"], "warnings": warnings,
        "used_existing": [{k: s[k] for k in ("skill", "date", "reason")} for s in facts.get("stale") or []],
        "md": company.rel(company.file(date, S.MD_SUFFIX)), "html": company.rel(company.file(date, S.HTML_SUFFIX)),
    }


def cmd_build(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    target = _target(company, args.date)
    if not target:
        return emit({"ok": False, "error": "company-report.md が無い（先に prepare）"})
    date, md_path = target
    facts = A.load_result(company.file(date, S.FACTS_SUFFIX))
    if not facts:
        return emit({"ok": False, "error": f"{date} の facts.json が無い（prepare をやり直す）"})
    text = md_path.read_text(encoding="utf-8")
    issues, warnings = D.validate(text, _template(root, "report.md"), facts)
    if issues:
        return emit({"ok": False, "md": company.rel(md_path), "issues": issues, "warnings": warnings})
    html_path, json_path = company.file(date, S.HTML_SUFFIX), company.file(date, S.JSON_SUFFIX)
    page = R.render(_template(root, "report.html"), facts, D.parse(text), text)
    leaks = P.leaks(page)
    if leaks:  # the page is read on its own: no step numbers, file paths or tool names
        return emit({"ok": False, "md": company.rel(md_path), "warnings": warnings,
                     "issues": [f"読み手に通じない内部の言葉が本文に残っている（書いた欄なら言い換える）: {x}" for x in leaks]})
    wrong = LT.mismatches(facts)  # chapters that disagree: a script bug, so the report is not written
    if wrong:
        return emit({"ok": False, "md": company.rel(md_path), "warnings": warnings,
                     "issues": [f"章どうしの食い違い（スクリプトの不具合。tools/report を直す）: {x}" for x in wrong]})
    warnings = warnings + [f"自動チェック（読みにくい書き方。レポートには出さない）: {c}" for c in LT.wording(page)]
    atomic_write_text(html_path, page)
    result = result_json(company, facts, date, warnings)
    atomic_write_text(json_path, json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    pruned = A.prune(company.reports_dir, S.MD_SUFFIX, only_kind=True)  # the latest report and the one before it (reports/ also holds the daily and weekly reports)
    return emit({"ok": True, "html": result["html"], "json": company.rel(json_path), "date": date,
                 "pruned": [company.rel(p) for p in pruned],
                 "horizons": {k: D.verdict_label(h) for k, h in facts["horizons"].items()},
                 "step1": _grade(facts["step1"]), "step2": _grade(facts["step2"]), "step3": facts["step3"]["verdict"],
                 "legends": _legends(facts), "technical": _technical(facts), "warnings": warnings})


def cmd_run(args: argparse.Namespace, root: Path) -> int:
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    return emit({"company": company.dirname, **B.run(root, company, _today(args), args.use_existing, args.use_stale,
                                                     sync=not args.skip_prices)})


def cmd_technical(args: argparse.Namespace, root: Path) -> int:
    """テクニカル分析だけを作る・更新する（prepare でも同じ関数が走る）。終値の日付が変わらなければ既存を使う。"""
    company, error = _resolve(root, args.company)
    if error:
        return emit(error)
    prices = ({"ok": False, "skipped": True} if args.skip_prices
              else SP.run(root, company.dirname, SP.DEFAULT_YEARS, _today(args)))
    t = TC.ensure(company.path, CP.load(company.path / "data" / "prices.csv"), force=args.redo)
    return emit({"ok": t["ok"], "company": company.dirname, "price_asof": t["price_asof"], "reused": t["reused"],
                 "generated_at": t.get("generated_at"), "path": company.rel(company.path / TC.DIR / TC.JSON_NAME),
                 "prices": {k: prices[k] for k in ("ok", "skipped", "rows", "last", "error") if k in prices},
                 "alignment": t.get("alignment")})


def cmd_fill(args: argparse.Namespace, root: Path) -> int:
    return AF.cmd_fill(args, root, resolve=_resolve, target=_target, build=cmd_build, name="company-report.md",
                       emit=emit, write=atomic_write_text)


def main(argv: list[str] | None = None, root: Path = A.REPO_ROOT) -> int:
    utf8_stdout()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    lister = sub.add_parser("list")
    lister.add_argument("--date", help="YYYY-MM-DD（今日の代わり）")
    for name in ("check", "prepare", "run", "fill", "build", "technical"):
        p = sub.add_parser(name)
        p.add_argument("--company", help="銘柄コード・企業ディレクトリ名・社名の一部")
        p.add_argument("--date", help="YYYY-MM-DD（check/prepare: 今日の代わり、build: 対象のレポートの日付）")
        if name in ("check", "prepare", "run", "technical"):
            p.add_argument("--redo", action="store_true", help="今日の build 済み・作成途中のレポートがあっても作り直す")
            p.add_argument("--use-existing", action="store_true",
                           help="分析後に材料が変わった（triggered）分析を作り直さず既存の結果で進む（レポートに明記）。"
                                "期限切れ・未実施・作成途中の分析は実行する")
            p.add_argument("--use-stale", action="store_true",
                           help="古い材料（直近のニュース・アナリスト予想・地合い）を収集し直さずに進む。"
                                "収集を1回試しても新しくならなかったときだけ（レポートに「古い材料」と出る）")
            p.add_argument("--skip-prices", action="store_true",
                           help="株価を取りに行かない（バリュエーションの株価と data/prices.csv をそのまま使う）")
        if name == "prepare":
            p.add_argument("--skip-market-report", action="store_true",
                           help="地合い判断が古いまま進む（market-report を実行しても作れなかったときだけ）")
        if name == "fill":
            AF.add_fill_args(p)
    args = parser.parse_args(argv)
    if getattr(args, "date", None):
        try:
            dt.date.fromisoformat(args.date)
        except ValueError:
            return emit({"ok": False, "error": f"--date は YYYY-MM-DD で指定する: {args.date}"})
    handler = {"list": cmd_list, "check": cmd_check, "prepare": cmd_prepare, "run": cmd_run, "fill": cmd_fill,
               "build": cmd_build, "technical": cmd_technical}[args.cmd]
    return handler(args, root)


if __name__ == "__main__":
    sys.exit(main())
