"""Changes since the previous monthly company report: the verdicts and the key figures, then and now.

previous() reads the newest built report before today ({date}_company-report.json: its figures, or for a report built
before the json carried them, its _facts.json while it is kept: an_common.prune keeps the latest two). evaluate() lists one row per item, the changed ones first:
  判定: 長期・中期・短期の判定（点数）、STEP 1〜3、10の分析の結論、テクニカルの状態、投資の神の評価
  数値: 株価、ROE（平均）、営業利益率、自己資本比率、売上の伸び（年率）、予想PER（cr_dashboard.key_figures と同じ値）
A verdict row changes when its word changes (a score moving inside the same verdict is shown, not counted). A figure row
is shown with its difference; it never counts as a change of verdict. Only facts; why a verdict moved is the writer's.
"""
from __future__ import annotations

from pathlib import Path

import an_common as A
import cr_dashboard as DB
import cr_legends as L

VERSION = "1"
PERIODS = (("long", "長期の判定"), ("mid", "中期の判定"), ("short", "短期の判定"))
STEPS = (("step1", "STEP 1（事業）", "grade"), ("step2", "STEP 2（財務）", "grade"), ("step3", "STEP 3（株価の妥当性）", "verdict"))
FIGURES = (("price", "株価", ""), ("roe", "ROE（平均）", "%"), ("margin", "営業利益率", "%"), ("equity", "自己資本比率", "%"),
           ("sales_cagr", "売上の伸び（年率）", "%"), ("per", "予想PER", "倍"))


def _get(d: dict | None, *keys):
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def figures(facts: dict) -> dict:
    """The numbers of the key figures (cr_dashboard.key_figures shows the same ones, formatted)."""
    a = facts.get("analyses") or {}
    safety = _get(a, "safety", "detail") or {}
    equity = next((i.get("value") for i in safety.get("items") or [] if i.get("name") == "自己資本比率"), None)
    return {"price": (facts.get("price") or {}).get("value"),
            "roe": _get(a, "profitability", "detail", "roe_average"),
            "margin": _get(a, "profitability", "detail", "margin", "self"), "equity": equity,
            "sales_cagr": _get(a, "growth", "detail", "cagr", "sales"),
            "per": DB._valuation(facts).get("per_forecast") if a else None}


def snapshot(facts: dict, technical: dict) -> dict:
    """What is compared, from this month's facts and its technical state (the same shape as the previous json)."""
    return {"horizons": {k: {"verdict": h.get("verdict"), "score": h.get("score")} for k, h in facts["horizons"].items()},
            "step1": {"grade": facts["step1"].get("grade")}, "step2": {"grade": facts["step2"].get("grade")},
            "step3": {"verdict": facts["step3"].get("verdict")},
            "analyses": {k: {"label": a.get("label"), "verdict": a.get("verdict")} for k, a in facts["analyses"].items()},
            "technical": technical or {},
            "legends": {k: v.get("verdict") for k, v in (facts.get("legends") or {}).items()},
            "figures": figures(facts)}


def previous(reports_dir: Path, today: str, md_suffix: str, json_suffix: str, facts_suffix: str) -> dict | None:
    """{date, result, figures} of the newest built report dated before today, or None."""
    for date, _ in reversed(A.dated_files(reports_dir, md_suffix)):
        if date >= today:
            continue
        result = A.load_result(reports_dir / f"{date}{json_suffix}")
        if not result:
            continue
        figs = result.get("figures")
        if not figs:  # reports built before the json carried its figures: their facts.json, while it is kept
            old = A.load_result(reports_dir / f"{date}{facts_suffix}")
            figs = figures(old) if old and old.get("analyses") else {"price": (result.get("price") or {}).get("value")}
        return {"date": date, "result": result, "figures": figs}
    return None


def _fmt(value, unit: str) -> str:
    if value is None:
        return "—"
    if unit == "":
        return f"{value:,.0f}" if abs(value) >= 100 else f"{value:,.2f}"
    return f"{value:.1f}{unit}"


def _diff(before, after, unit: str) -> str:
    if before is None or after is None:
        return "—"
    if unit == "":
        return f"{(after / before - 1) * 100:+.1f}%" if before else "—"
    return f"{after - before:+.1f}{'ポイント' if unit == '%' else unit}"


def _score(h: dict | None) -> str:
    return "" if not h or h.get("score") is None else f"（{h['score']:+.2f}）"


def evaluate(now: dict, prev: dict | None) -> dict:
    """{ok, version, prev_date, rows: [{group, item, before, after, change, changed}], changed: [items]}."""
    if not prev:
        return {"ok": False, "version": VERSION, "prev_date": None, "rows": [], "changed": [],
                "reason": "前回の月次レポートが無い（今回が初回）"}
    r = prev["result"]
    rows = []

    def verdict_row(item: str, before: str | None, after: str | None, b_extra: str = "", a_extra: str = "") -> None:
        changed = bool(before and after and before != after)
        change = "—" if not before or not after else (f"{before} → {after}" if changed else "変わらない")
        rows.append({"group": "判定", "item": item, "before": f"{before or '—'}{b_extra}", "after": f"{after or '—'}{a_extra}",
                     "change": change, "changed": changed})

    for key, item in PERIODS:
        b, a = (r.get("horizons") or {}).get(key), now["horizons"].get(key)
        verdict_row(item, (b or {}).get("verdict"), (a or {}).get("verdict"), _score(b), _score(a))
    for key, item, field in STEPS:
        verdict_row(item, (r.get(key) or {}).get(field), (now.get(key) or {}).get(field))
    for key, a in now["analyses"].items():
        verdict_row(a.get("label") or key, ((r.get("analyses") or {}).get(key) or {}).get("verdict"), a.get("verdict"))
    verdict_row("テクニカルの状態", (r.get("technical") or {}).get("state"), (now.get("technical") or {}).get("state"))
    for key, verdict in (now.get("legends") or {}).items():
        verdict_row(f"投資の神: {L.NAMES.get(key, key)}", (r.get("legends") or {}).get(key), verdict)
    figures_now, figures_prev = now.get("figures") or {}, prev.get("figures") or {}
    for key, item, unit in FIGURES:
        b, a = figures_prev.get(key), figures_now.get(key)
        if b is None and a is None:
            continue
        rows.append({"group": "数値", "item": item, "before": _fmt(b, unit), "after": _fmt(a, unit),
                     "change": _diff(b, a, unit), "changed": False})
    ordered = ([x for x in rows if x["changed"]] + [x for x in rows if x["group"] == "判定" and not x["changed"]]
               + [x for x in rows if x["group"] == "数値"])
    return {"ok": True, "version": VERSION, "prev_date": prev["date"], "rows": ordered,
            "changed": [x["item"] for x in rows if x["changed"]]}
