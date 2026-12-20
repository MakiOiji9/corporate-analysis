"""facts.json of the company report: the nine analyses' conclusions, STEP 1・2・3, the three horizons, the price
history, the market outlook, the next review date and the legendary investors' views (cr_legends.py). Every number and judgement of the report comes from here;
the writer only adds words (cr_doc.py), and the HTML (cr_render.py) is drawn from this and the filled md.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import cf_metrics as CF
import cr_evidence as EVR
import cr_extras as X
import cr_factors as F
import cr_judge as J
import cr_legends as L
import cr_plain as P
import cr_positioning as POS
import cr_moves as MV
import cr_phase as PH
import cr_projection as PJ
import cr_scenarios as SC
import cr_winds as WI
import news_table as NT
import sector_map as SM
import cr_prices as CP
import cr_status as S
import cr_tech_cache as TC
import mdparse as M
import outlook as O
from sf_series import JAPAN_TICKER, unit_label

MARKETS = {"日本": "japan", "米国": "us"}
STATUS_EARNINGS = "四半期決算"
GAP_LIMIT = 12  # 材料不足の一覧に出す数（重複を除く）


def _get(d: object, *keys: str) -> object:
    for key in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(key)
    return d


def market_of(company: S.Company) -> str:
    return "日本" if JAPAN_TICKER.match(company.ticker.upper()) else "米国"


# ---------------------------------------------------------------- per analysis

def _five_forces(r: dict) -> dict:
    return {"industry": r.get("industry"), "total": r.get("total"),
            "factors": [{"name": f.get("name"), "rating": f.get("rating"), "reason": f.get("reason"),
                         "evidence": EVR.slim(f.get("evidence"))} for f in r.get("factors") or []]}


def _three_c(r: dict) -> dict:
    customer = r.get("customer") or {}
    return {"win_reason": r.get("win_reason"), "top_kbf": r.get("top_kbf"),
            "customer": customer.get("conclusion"), "customers": customer.get("customers"),
            "kbf": r.get("kbf") or customer.get("kbf") or [], "market": customer.get("seen"),
            "competitor": _get(r, "competitor", "rating"), "competitor_reason": _get(r, "competitor", "conclusion"),
            "growth": _get(r, "growth", "rating"), "growth_reason": _get(r, "growth", "reason"),
            "kbf_table": [{"kbf": k.get("kbf"), "self": k.get("self"), "peers": k.get("peers") or {},
                           "basis": k.get("basis")} for k in r.get("kbf_table") or []],
            "comparison": [{k: c.get(k) for k in ("name", "self", "year", "sales", "margin", "share", "cagr")}
                           for c in r.get("comparison") or []],
            "strengths": _get(r, "handoff", "strengths"), "weaknesses": _get(r, "handoff", "weaknesses"),
            "company_conclusion": r.get("company_conclusion"),
            "customer_evidence": EVR.slim(customer.get("evidence")),
            "competitor_evidence": EVR.slim(_get(r, "competitor", "evidence"))}


def _moat(r: dict) -> dict:
    returns = r.get("returns") or {}
    return {"durability": r.get("durability"), "effective": r.get("effective_moats") or [],
            "moats": [{"type": m.get("type"), "group": m.get("group"), "rating": m.get("rating"),
                       "mechanism": m.get("mechanism"),
                       "evidence": EVR.slim(m.get("evidence"))}
                      for m in r.get("moats") or []],
            "risks": r.get("risks") or [], "trend": r.get("trend"),
            "axes": {k: (v or {}).get("rating") for k, v in (r.get("axes") or {}).items()},
            "returns": {"hurdle": returns.get("hurdle"), "rating": returns.get("rating"), "basis": returns.get("basis"),
                        "rows": [{k: x.get(k) for k in ("year", "roic", "spread", "peer_median")}
                                 for x in returns.get("rows") or []]}}


def _swot(r: dict) -> dict:
    quadrants = {key: [{"id": i.get("id"), "fact": i.get("fact"), "impact": i.get("impact"),
                        "evidence": EVR.slim(i.get("evidence"))} for i in items]
                 for key, items in (r.get("quadrants") or {}).items()}
    return {"sentence": r.get("sentence"), "top_strength": r.get("top_strength"), "top_threat": r.get("top_threat"),
            "quadrants": quadrants}


def _profitability(r: dict) -> dict:
    last = (_get(r, "step2", "rows") or [{}])[-1] or {}
    return {"roe_average": _get(r, "step1", "average"), "roe_minimum": _get(r, "step1", "minimum"),
            "margin": {k: _get(r, "step2", k) for k in ("year", "self", "avg", "diff", "trend")},
            "peer_margins": [{"name": p.get("name"), "margin": p.get("margin")} for p in last.get("peers") or []],
            "source": _get(r, "step3", "source"),
            "roe_rows": [{"year": x.get("year"), "roe": x.get("roe")} for x in r.get("roe_rows") or []],
            "dupont": [{k: x.get(k) for k in ("year", "margin", "turnover", "leverage", "roe")}
                       for x in r.get("dupont") or []]}


def _growth(r: dict) -> dict:
    return {"sales_cagr": _get(r, "step1", "sales_cagr"), "eps_cagr": _get(r, "step1", "eps_cagr"),
            "growth_type": _get(r, "step1", "rating"), "plan": _get(r, "step3", "rating"),
            "plan_average": _get(r, "step3", "average"), "quality": _get(r, "step4", "quality"),
            "quality_sentence": _get(r, "step4", "sentence"), "progress": r.get("progress"), "mtp": r.get("mtp"),
            "cagr": {k: _get(r, "step1", "cagr", k, "value") for k in ("sales", "operating_income", "eps")},
            "cagr_span": [_get(r, "step1", "cagr", "sales", "first"), _get(r, "step1", "cagr", "sales", "last")],
            "rows": [{k: x.get(k) for k in ("year", "sales", "operating_income", "net_income", "eps")}
                     for x in r.get("rows") or []],
            "declines": [{"year": d.get("year"), "class": d.get("class")} for d in r.get("declines") or []]}


def _investment(r: dict) -> dict:
    """投資の質 for the report: what was invested in each year, the change points, the themes and the six axes."""
    contents = {y.get("year"): y for y in r.get("years") or []}
    themes = {t.get("id"): t.get("name") for t in r.get("themes") or []}
    rows = []
    for x in r.get("rows") or []:
        y = contents.get(x.get("year")) or {}
        rows.append({**{k: x.get(k) for k in ("year", "capex", "capex_share", "capex_to_dep", "rnd", "rnd_share",
                                               "acquisition", "impairment", "mix")},
                     "content": y.get("content"), "themes": [themes.get(i, i) for i in y.get("themes") or []]})
    backgrounds = {(p.get("year"), p.get("kind")): p.get("background") for p in r.get("point_backgrounds") or []}
    return {"axes": r.get("axes") or {}, "rows": rows,
            "points": [{**p, "background": backgrounds.get((p.get("year"), p.get("kind")))} for p in r.get("points") or []],
            "themes": [{k: t.get(k) for k in ("id", "name", "trend", "basis")} for t in r.get("themes") or []],
            "mtp": r.get("mtp") or {}, "plans": r.get("plans") or [], "top_segment": r.get("top_segment"),
            "growth_investment": r.get("growth_investment") or {}}


def _safety(r: dict) -> dict:
    s1 = r.get("step1") or {}
    return {"items": [{k: i.get(k) for k in ("name", "value", "peer_avg", "rating", "target")}
                      for i in s1.get("items") or []],
            "net_cash": s1.get("net_cash"), "debt_free": s1.get("debt_free"), "trend": _get(r, "step2", "rating"),
            "peers": [{"name": p.get("name"), "equity_ratio": p.get("equity_ratio")} for p in s1.get("peers") or []],
            "rows": [{k: x.get(k) for k in ("year", "equity_ratio", "net_cash", "debt")} for x in r.get("rows") or []]}


def _cash_flow(r: dict) -> dict:
    return {"steps": [{"rating": _get(r, k, "rating"), "sentence": _get(r, k, "sentence")}
                      for k in ("step1", "step2", "step3", "step4", "step5")],
            "ratio": _get(r, "step3", "ratio"),
            "rows": [{k: x.get(k) for k in ("year", "cfo", "cfi", "fcf", "net_income", "ratio")}
                     for x in r.get("cf_rows") or []]}


def _valuation(r: dict) -> dict:
    items = {name: {"rating": _get(r, key, "rating"), "sentence": _get(r, key, "sentence")}
             for key, name in (("per", "PER"), ("pbr", "PBR"), ("peg", "PEG"), ("ev", "EV/EBITDA"),
                               ("ncr", "ネットキャッシュ比率")) if key in r}
    axis = _get(r, "per", "rule", "axis1") or {}
    return {"price": r.get("price"), "items": items, "sheet": r.get("sheet"), "flip_prices": r.get("flip_prices") or [],
            "flip_values": r.get("flip_values") or {}, "per_guide": _get(r, "per", "guide"),
            "per_actual": _get(r, "per", "per_actual"), "per_forecast": _get(r, "per", "per_forecast"),
            "pbr": _get(r, "pbr", "pbr"), "per_range": {k: axis.get(k) for k in ("low", "high", "position")},
            "cheap_reason": _get(r, "handoff", "cheap_reason"), "final_check": _get(r, "step3", "final_check"),
            "average": _get(r, "step3", "average"), "scored": len(_get(r, "step3", "scores") or {}) or None,
            "scores": _get(r, "step3", "scores"),
            "peg_standard": _get(r, "peg", "peg", "standard"),
            "peg_cases": _get(r, "peg", "cases"), "pbr_fair": _get(r, "pbr", "fair"),
            "peg_candidates": [{"name": c.get("name"), "value": c.get("value")}
                               for c in _get(r, "peg", "candidates") or []],
            "raw_verdict": _get(r, "step3", "raw_verdict"),
            "ev_ebitda": _get(r, "ev", "value"), "eps_used": _get(r, "per", "eps", "eps_used"),
            "peers": [{k: p.get(k) for k in ("name", "per_actual", "per_forecast", "pbr", "ev_ebitda_calc", "cagr", "roe")}
                      for p in r.get("peers") or []]}


DETAILS = {"five_forces": _five_forces, "three_c": _three_c, "moat": _moat, "swot": _swot,
           "profitability": _profitability, "growth": _growth, "investment": _investment, "safety": _safety, "cash_flow": _cash_flow,
           "valuation": _valuation}


def _ratings(r: dict, *paths: tuple[str, str]) -> list:
    return [_get(r, *path) for path in paths]


SUBS = {  # the STEP 2 analyses' step ratings, which move a verdict half a step (cr_factors.half_step)
    "profitability": lambda r: _ratings(r, ("step1", "rating"), ("step2", "rating"), ("step3", "source")),
    "growth": lambda r: _ratings(r, ("step1", "rating"), ("step3", "rating"), ("step4", "quality")),
    "investment": lambda r: _ratings(r, *((("axes", k, "rating")) for k in ("efficiency", "plan", "trend", "failure",
                                                                              "discipline"))),
    "safety": lambda r: [i.get("rating") for i in _get(r, "step1", "items") or []]
    + _ratings(r, ("step2", "rating"), ("step3", "rating")),
    "cash_flow": lambda r: _ratings(r, *((k, "rating") for k in ("step1", "step2", "step3", "step4", "step5"))),
}


OLD_FLAG = "売れていない在庫・回収できていない売上の可能性"  # cash-flow analyses built before 2026-11-22 wrote both


def _flag_words(words: dict, flagged: list[str]) -> dict:
    """An older cash-flow analysis says 在庫 even when only 売上債権 grew faster than sales: name what was flagged."""
    meaning = "・".join(CF.FLAG_MEANING[n] for n in flagged if n in CF.FLAG_MEANING)
    if not meaning:
        return words
    return json.loads(json.dumps(words, ensure_ascii=False).replace(OLD_FLAG, f"{meaning}の可能性"))


def analysis(step: S.Step, company: S.Company) -> dict:
    found = S.latest(step, company)
    base = {"key": step.key, "label": step.label, "step": step.number, "skill": step.skill}
    if not found:
        return {**base, "date": None, "verdict": None, "reason": "未実施", "points": "", "gaps": [], "md": None,
                "detail": {}}
    date, r = found
    gaps = [g for g in r.get("gaps") or [] if not M.is_blank(g) and g != "なし"]
    # the analyses write for the next step ("手順1が良好", file paths); the report is read on its own
    words = P.plain_tree({"reason": r.get("verdict_reason") or "", "points": _get(r, "handoff", "report_points") or "",
                          "gaps": gaps, "conservative": r.get("conservative") or [],
                          "detail": DETAILS[step.key](r)}, step.key)
    if step.key == "cash_flow":
        words = _flag_words(words, _get(r, "step3", "flagged") or [])
    subs = SUBS[step.key](r) if step.key in SUBS else []
    quality = r.get("confidence") if isinstance(r.get("confidence"), dict) else {}
    return {**base, "date": date, "verdict": r.get(step.verdict_key), "md": r.get("md"), "subs": subs,
            "confidence": quality.get("level"), "confidence_why": quality.get("why"),
            "counter": P.plain(r.get("counter") or ""), **words}


# ---------------------------------------------------------------- outlook / review

def outlook_rows(root: Path, outlook: dict, market: str) -> dict:
    """{overall, summary, rows: {短期/中期/長期: {judgment, scenario, downside, watch}}} for the company's market."""
    if not outlook.get("path"):
        return {"overall": None, "summary": None, "rows": {}}
    parsed = O.parse((root / outlook["path"]).read_text(encoding="utf-8"))
    key = MARKETS[market]
    rows = {r["period"]: {k: r[k] for k in ("judgment", "scenario", "downside", "watch")}
            for r in parsed["outlook"] if r["market"] == key}
    overall = parsed["judgments"].get(key, {})
    return {"overall": overall.get("judgment"), "summary": overall.get("summary"), "rows": rows}


def next_review(company: S.Company) -> str:
    """The next earnings release as status.md states it (the framework reviews after each one)."""
    status = company.path / "status.md"
    if status.exists():
        for row in M.table_dicts(M.section(status.read_text(encoding="utf-8"), "1.")):
            if STATUS_EARNINGS in row.get("区分", "") and not M.is_blank(row.get("次回更新トリガー")):
                return row["次回更新トリガー"]
    return "次の決算発表の後（日付は IR カレンダーで確認）"


# ---------------------------------------------------------------- judgements

def judgements(found: dict[str, dict], prices: dict, outlook: dict) -> dict:
    v = {k: a["verdict"] for k, a in found.items()}
    margin_diff = _get(found["profitability"], "detail", "margin", "diff")
    s1 = J.step1(v["five_forces"], v["three_c"], v["moat"], v["swot"])
    mismatch = J.mismatches(v["moat"], v["three_c"], v["profitability"], margin_diff)
    cf_steps = _get(found["cash_flow"], "detail", "steps") or []
    burn = J.cash_burn(_get(found["cash_flow"], "detail", "rows") or [], cf_steps) if v["cash_flow"] else []
    flags = J.red_flags(cf_steps, v["safety"], _get(found["safety"], "detail", "trend"), burn)
    cautions = [b for b in burn if b not in flags]
    s2 = J.step2({"収益性": v["profitability"], "成長性": v["growth"], "安全性": v["safety"],
                  "キャッシュフロー": v["cash_flow"]}, mismatch, flags)
    s3 = F.step3_verdict(found["valuation"])
    factors = F.build(found, prices, outlook, burn)
    horizons = {h: {**J.horizon_score(h, factors[h], flags, s1["grade"], cautions),
                    "sensitivity": J.sensitivity(h, factors[h], flags, s1["grade"]),
                    "half_step": J.half_step_dependence(h, factors[h], flags, s1["grade"])} for h in factors}
    final_check = _get(found["valuation"], "detail", "final_check") or {}
    note = "割安だが理由あり（" + "・".join(final_check.get("concerns") or []) + "）" \
        if s3 == "割安" and final_check.get("concerns") else ""
    matrix = J.matrix_reference(s1, s2, s3)
    return {"step1": s1, "step2": {**s2, "mismatch": mismatch, "flags": flags, "cautions": cautions},
            "step3": {"verdict": s3, "note": note}, "horizons": horizons,
            "matrix": {**matrix, "disagree": J.matrix_note(matrix, horizons["long"])}}


def gaps(found: dict[str, dict]) -> list[dict]:
    seen, out = set(), []
    for a in found.values():
        for g in a["gaps"]:
            if g not in seen:
                seen.add(g)
                out.append({"label": a["label"], "gap": g})
    return out[:GAP_LIMIT]


def with_earnings(prices: dict, eps_cagr: float | None) -> dict:
    """The long-term trend with the price growth set against the EPS growth (growth analysis' CAGR)."""
    trend = prices.get("long_trend") or {}
    if not trend.get("basis"):
        return prices
    rate = trend["windows"][trend["basis"]]["annual"]
    return {**prices, "long_trend": {**trend, "vs_eps": CP.versus_earnings(rate, eps_cagr)}}


def build(root: Path, company: S.Company, today: str, status: dict) -> dict:
    found = {step.key: analysis(step, company) for step in S.STEPS}
    market = market_of(company)
    prices = with_earnings({**CP.summarize(company.path), "positioning": POS.summarize(company.path)},
                           _get(found["growth"], "detail", "cagr", "eps"))
    outlook = {**status["outlook"], **outlook_rows(root, status["outlook"], market)}
    # the technical analysis (付録B) before the judgements: its daily trend is the short horizon's technical factor
    technical = TC.ensure(company.path, CP.load(company.path / "data" / "prices.csv"))
    prices["daily_trend"] = (((technical.get("daily") or {}).get("aspects") or {}).get("trend")
                             if technical.get("ok") else None)
    price = _get(found["valuation"], "detail", "price") or {}
    per_forecast = _get(found["valuation"], "detail", "per_forecast")
    extras = {"dividends": X.dividends(company.path, price.get("value"), per_forecast),
              "peers": X.peer_table(found, company.display_name())}
    facts = {**extras,
        "company": company.dirname, "ticker": company.ticker, "name": company.display_name(), "market": market,
        "date": today, "unit": unit_label(company), "price": _get(found["valuation"], "detail", "price") or {},
        "analyses": found, "prices": prices, "outlook": outlook, "review": next_review(company),
        **judgements(found, prices, outlook), "technical_analysis": technical, "gaps": gaps(found),
        "steps": status["steps"],
        "materials": status.get("materials") or [],
        "stale": [{k: s[k] for k in ("skill", "label", "step", "date", "result", "reason")}
                  for s in status["steps"] if s["result"] != "fresh"],
    }
    context = {"outlook": outlook.get("overall"), "week": outlook.get("week"), "review": facts["review"],
               "trend": (prices.get("long_trend") or {}).get("verdict")}
    scenarios = SC.build(prices.get("technicals") or {},
                         _get(found["valuation"], "detail", "flip_values") or {}, context)
    profile = _profile(company)
    winds = WI.evaluate(root, profile, status["outlook"], _get(found["five_forces"], "detail", "industry") or "")
    return {**facts, "legends": L.evaluate(facts), "scenarios": scenarios, "projection": PJ.build(facts),
            "winds": winds,
            "moves": moves(root, company, profile, market, prices, winds), "phase": PH.evaluate(phase_context(facts)),
            "governance": governance(company), "management": management(company)}


GOVERNANCE_KEYS = ("as_of", "filed", "owner", "president", "issuances", "offering_within_5y", "offering_last")
TARGET_KINDS = ("期初予想", "中期経営計画", "年度方針")


def governance(company: S.Company) -> dict | None:
    """The owner's stake, the president and the new shares of data/governance.json (yuho_governance.py)."""
    path = company.path / "data" / "governance.json"
    try:
        g = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except ValueError:
        return None
    return {k: g.get(k) for k in GOVERNANCE_KEYS} if g else None


def _rate(text: str | None) -> float | None:
    m = re.search(r"(-?\d+(?:\.\d+)?)\s*%", text or "")
    return float(m.group(1)) if m else None


def management(company: S.Company) -> dict | None:
    """The targets against the results of the newest raw/ir/*_management.md (collect-ir): rows and the average
    achievement by kind of target (言行一致)."""
    files = sorted((company.path / "raw" / "ir").glob("*_management.md"))
    if not files:
        return None
    text = files[-1].read_text(encoding="utf-8")
    rows = [{"year": r.get("年度", ""), "kind": r.get("目標の種類", ""), "item": r.get("項目", ""),
             "target": r.get("目標値", ""), "actual": r.get("実績", ""), "rate": _rate(r.get("達成率")),
             "source": r.get("出典", "")}
            for r in M.table_dicts(M.section(text, "2.")) if not M.is_blank(r.get("項目"))]
    by_kind = {k: [r["rate"] for r in rows if r["kind"] == k and r["rate"] is not None] for k in TARGET_KINDS}
    messages = [{"date": r.get("日付", ""), "summary": r.get("要旨（目標・方針・約束）", ""), "source": r.get("出典", "")}
                for r in M.table_dicts(M.section(text, "3.")) if not M.is_blank(r.get("要旨（目標・方針・約束）"))]
    return {"file": files[-1].name[:10], "rows": rows, "messages": messages,
            "average": {k: round(sum(v) / len(v), 1) for k, v in by_kind.items() if v}}


def moves(root: Path, company: S.Company, profile: dict, market: str, prices: dict, winds: dict) -> dict:
    """The price move against the market and the sector, the big days and their disclosures (cr_moves)."""
    if prices.get("source") != "prices":
        return {"ok": False, "notes": ["日々の株価が無い"]}
    key = MARKETS[market]
    index_id, index_name = MV.INDEX[key]
    sector_id = SM.sector_id(profile)
    series = MV.load_series(root, key, {index_id} | ({sector_id} if sector_id else set()))
    return MV.evaluate(CP.load(company.path / "data" / "prices.csv"), series.get(index_id) or [],
                       series.get(sector_id) if sector_id else None, NT.load(company.path / "raw" / "news"),
                       prices.get("technicals") or {}, index_name, SM.NAMES.get(sector_id) if sector_id else None)


def phase_context(facts: dict) -> dict:
    """What cr_phase.evaluate reads, from the facts already built."""
    p = facts["prices"]
    w52 = next((w for w in p.get("ranges") or [] if w["label"] == "52週"), {})
    trend = p.get("long_trend") or {}
    t = p.get("technicals") or {}
    ma26 = next((a["gap"] for a in p.get("averages") or [] if a["label"] == "130日"), None)
    a = facts["analyses"]
    return {"from_high": w52.get("from_high"), "from_low": w52.get("from_low"), "pos52": w52.get("position"),
            "trend": trend.get("verdict"), "tech_state": t.get("state"),
            "rsi": (t.get("momentum") or {}).get("rsi"), "ma26_gap": ma26,
            "step1": facts["step1"]["grade"], "step2": facts["step2"]["grade"], "flags": facts["step2"].get("flags"),
            "step3": facts["step3"]["verdict"], "per_position": _get(a["valuation"], "detail", "per_range", "position"),
            "price_rate": (trend.get("windows") or {}).get(trend.get("basis"), {}).get("annual"),
            "eps_rate": _get(a["growth"], "detail", "cagr", "eps"),
            "long_verdict": (facts.get("horizons") or {}).get("long", {}).get("verdict")}


def _profile(company: S.Company) -> dict:
    path = company.path / "data" / "profile.json"
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError:
        return {}
