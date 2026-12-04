"""The company report's writing side: brief.md (what the writer reads), the md skeleton, and the checks build runs.

The skeleton is .ai/templates/company-report/report.md with the conclusion table filled by the script; the writer
replaces only the <!-- FILL:... --> markers. build re-renders the conclusion table from facts.json and rejects an
md whose table, headings or verdict words differ, which still has FILL markers, or which uses the words the
policy forbids (recommendations, guesses, price targets).
"""
from __future__ import annotations

from string import Template

import charts as C
import cr_judge as J
import cr_legends as L
import cr_materials as MT
import cr_scenarios as SC
import cr_technicals as T
import mdparse as M
import outlook as O
from validate import check_fill, check_structure, check_tables

HORIZONS = (("short", "短期（〜3ヶ月）"), ("mid", "中期（6ヶ月〜1年）"), ("long", "長期（3年以上）"))
TEXT_KEYS = (("about", "2."), ("short", "3.1"), ("mid", "3.2"), ("long", "3.3"),
             ("thesis", "4.1"), ("break", "4.2"), ("watch", "4.3"),
             ("buffett", "5.1"), ("soros", "5.2"), ("rogers", "5.3"), ("technical", "6.1"), ("moves", "6.2"),
             ("phase", "6.3"), ("winds", "6.4"), ("changes", "8.1"))
LIST_KEYS = ("break", "watch")
LEGEND_LIMIT = 200
PHASE_HEAD = "株価の局面: "
LIMITS = {"about": 200, "short": 300, "mid": 300, "long": 350, "thesis": 200, "technical": 250,
          "moves": 300, "phase": 200, "winds": 150, "changes": 200,
          **{key: LEGEND_LIMIT for key in L.KEYS}}
SUMMARY_TITLE, SUMMARY_LINES, SUMMARY_LIMIT = "3行まとめ", 3, 60
LIST_RANGE = (2, 4)
OK_MARK = {True: "○", False: "×", None: "不明"}
WRITING_RULES = "## 7. 書き方"  # the brief's last section; its term list is not the report's text (glossary)


def cell(text: object) -> str:
    return str(text if text not in (None, "") else "—").replace("|", "／").replace("\n", " ")


def verdict_label(h: dict) -> str:
    return f"{J.PENDING}（暫定: {h['provisional']}）" if h.get("provisional") else h["verdict"]


def score_text(score: float | None) -> str:
    return "—" if score is None else f"{score:+.2f}"


def short_label(label: str) -> str:
    """'株価の割安さ（STEP 3）' -> '株価の割安さ' (what a sentence about the factor names)."""
    return label.split("（")[0]


def horizon_rows(facts: dict) -> str:
    rows = []
    for key, label in HORIZONS:
        h = facts["horizons"][key]
        rows.append(f"| {label} | {verdict_label(h)} | {score_text(h['score'])} | {cell(h['why'])} |")
    return "\n".join(rows)


# ---------------------------------------------------------------- brief

CHANGE_HEADER = "| 区分 | 項目 | 前回 | 今回 | 変化 |"


def change_head(facts: dict) -> str:
    c = facts.get("changes") or {}
    if not c.get("ok"):
        return f"前回の月次レポート: なし（{c.get('reason') or '今回が初回'}）"
    return f"前回の月次レポート: {c['prev_date']}（判定が変わった項目 {len(c['changed'])} 件）"


def change_rows(facts: dict) -> str:
    """The rows of 8章 (cr_changes): the changed verdicts first, then the others, then the key figures."""
    c = facts.get("changes") or {}
    if not c.get("ok"):
        return "| — | 前回の月次レポートは無い | — | — | — |"
    return "\n".join(f"| {cell(r['group'])} | {cell(r['item'])} | {cell(r['before'])} | {cell(r['after'])} | {cell(r['change'])} |"
                     for r in c["rows"])


def no_change_text(facts: dict) -> str | None:
    """8.1 when the writer has nothing to explain: no previous report, or no verdict changed."""
    c = facts.get("changes") or {}
    if not c.get("ok"):
        return "前回の月次レポートが無いため、変化は示さない（今回が初回）。"
    if not c["changed"]:
        return f"前回（{c['prev_date']}）から判定の変化は無い。数値の差は表のとおり。"
    return None


def _table(header: list[str], rows: list[list[object]]) -> list[str]:
    body = ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + (
        body or ["| " + " | ".join("—" for _ in header) + " |"])


def _condition_table(rows: list[dict]) -> list[str]:
    return _table(["条件", "値", "情報源", "満たす"],
                  [[r["condition"], r["value"], r["source"], OK_MARK[r["ok"]]] for r in rows])


def _analyses(facts: dict) -> list[str]:
    d = facts["analyses"]
    lines = ["## 2. 各分析の結論", ""]
    lines += _table(["STEP", "分析", "分析日", "結論", "理由", "ファイル"],
                    [[a["step"], a["label"], a["date"], a["verdict"], a["reason"], a["md"]] for a in d.values()])
    lines += [f"\n- **{a['label']}の要点**: {a['points']}" for a in d.values() if a["points"]]
    ff, tc, sw = d["five_forces"]["detail"], d["three_c"]["detail"], d["swot"]["detail"]
    lines += ["", "### 事業・競争環境の補足", "",
              f"- 業界: {ff.get('industry') or '—'}。5要因: "
              + "、".join(f"{f['name']} {f['rating']}" for f in ff.get("factors") or []),
              f"- 勝てる理由: {tc.get('win_reason') or '—'}（顧客: {tc.get('customer') or '—'}）",
              f"- モート: {d['moat']['detail'].get('durability') or '—'}",
              f"- SWOT: {sw.get('sentence') or '—'}"]
    v = d["valuation"]["detail"]
    lines += ["", "### 株価の妥当性の補足", ""]
    lines += [f"- {name}: {cell(item.get('rating'))}。{item.get('sentence') or '—'}"
              for name, item in (v.get("items") or {}).items()]
    lines += [f"- 判定が変わる株価: {p}" for p in v.get("flip_prices") or []]
    if v.get("cheap_reason"):
        lines.append(f"- 安い理由として説明できること: {v['cheap_reason']}")
    div = facts.get("dividends") or {}
    if div.get("source"):
        lines += ["", "### 株主還元", "",
                  f"- 1株配当: 実績 {div.get('actual')}円、会社予想 {div.get('forecast')}円。配当利回り "
                  f"{div.get('yield')}%、配当性向（予想）{div.get('payout_forecast')}%"]
    med = (facts.get("peers") or {}).get("median") or {}
    if med:
        lines += ["", "### 同業の中央値（同業比較の表）", "",
                  "- " + "、".join(f"{label} {med.get(key)}" for key, label, _ in (facts["peers"].get("columns") or [])
                                   if med.get(key) is not None)]
    return lines


def _horizons(facts: dict) -> list[str]:
    lines = ["## 3. 期間ごとの判定（スクリプトが決めた。変えない）", ""]
    for name, key in (("STEP 1 総合", "step1"), ("STEP 2 総合", "step2")):
        s = facts[key]
        lines += [f"### {name}: {s['grade']}{'（暫定。判定保留を含む）' if s['pending'] else ''}", "",
                  f"理由: {s['why']}", ""] + _condition_table(s["rows"]) + [""]
    note = f"（{facts['step3']['note']}）" if facts["step3"].get("note") else ""
    lines += [f"### STEP 3: {facts['step3']['verdict'] or '—'}{note}", ""]
    for key, label in HORIZONS:
        lines += _horizon_lines(facts, key, label)
    m = facts.get("matrix") or {}
    lines += ["### 長期の参考: フレームワークの判定マトリクス", "",
              f"- {m.get('verdict', '—')}{'（' + m['note'] + '）' if m.get('note') else ''}。{m.get('why', '')}"]
    lines += [f"- {m['disagree']}", ""] if m.get("disagree") else [""]
    return lines


def _points(rows: list[dict]) -> list[str]:
    return [f"- {r['label']}（重み {r['weight']}%、点数 {r['score']:+.1f}、寄与 {r['contribution']:+.3f}）: {r['value']}。"
            f"{r['reason']}（{r['source']}）" + (f" 点数の数え方: {r['note']}。" if r.get("note") else "") for r in rows]


def _horizon_lines(facts: dict, key: str, label: str) -> list[str]:
    h = facts["horizons"][key]
    lines = [f"### {label}: {verdict_label(h)}（点数 {score_text(h['score'])}）", "", f"理由: {h['why']}", ""]
    lines += _table(["要素", "重み", "点数", "寄与", "値", "情報源"],
                    [[r["label"] + ("（判定保留）" if r["pending"] else ""), f"{r['weight']}%",
                      "不明" if r["score"] is None else f"{r['score']:+.1f}",
                      "—" if r["contribution"] is None else f"{r['contribution']:+.3f}", r["value"], r["source"]]
                     for r in h["rows"]])
    lines += ["", "良い点（点数を押し上げた要素）:"] + (_points(h["good"]) or ["- なし"])
    lines += ["", "悪い点（点数を押し下げた要素）:"] + (_points(h["bad"]) or ["- なし"])
    s = h.get("sensitivity") or {}
    movers = [f"{m['label']}が{m['direction']} {m['verdict']}" for m in s.get("movers") or []]
    if h.get("half_step"):
        lines += ["", "判定の頑健さ: " + J.half_step_text(h["half_step"])]
    lines += ["", "判定を動かす要因: " + (J.distance_text(s) or "—")
              + ("。" + "、".join(movers) if movers else "。1段の変化で判定が変わる要素は無い"), ""]
    return lines


def technicals(facts: dict) -> dict:
    return (facts.get("prices") or {}).get("technicals") or {}


def _prices(facts: dict) -> list[str]:
    p = facts["prices"]
    lines = ["## 4. 株価の過去レンジ", ""]
    if p["source"] != "prices":
        table = p.get("fallback")
        lines.append("- 日々の株価（data/prices.csv）が無い。"
                     + (f"{table['source']} の「{table['title']}」を載せる" if table else "株価のレンジは不明"))
        return lines
    lines += [f"- 期間: {p['first']}〜{p['last']}（{p['days']} 営業日、分割調整済み）。現在 {C.fmt(p['current'], 0)}", ""]
    lines += _table(["期間", "高値（日付）", "安値（日付）", "現在の位置", "高値から"],
                    [[w["label"] + ("（取得期間のみ）" if w["partial"] else ""),
                      f"{C.fmt(w['high'], 0)}（{w['high_date']}）", f"{C.fmt(w['low'], 0)}（{w['low_date']}）",
                      f"{w['position']:.0f}%", f"{C.fmt(w['from_high'], 1, True)}%"] for w in p["ranges"]])
    lines += ["", "- 移動平均: " + "、".join(
        f"{a['label']} {C.fmt(a['value'], 0)}（乖離 {C.fmt(a['gap'], 1, True)}%）" for a in p["averages"])]
    trend = p.get("long_trend") or {}
    if trend.get("verdict"):
        lines.append(f"- 長期の流れ: {trend['verdict']}。{trend['sentence']}"
                     + (f"。{trend['vs_eps']}" if trend.get("vs_eps") else ""))
    return lines


UP_WORD, DOWN_WORD, PRICE_WORD = "改善", "悪化", "株価"
DIRECTION_MARKS = tuple(f"【{w}】" for w in (UP_WORD, DOWN_WORD))
MOVERS_SHOWN = 3


def peer_median(facts: dict, key: str) -> float | None:
    return ((facts.get("peers") or {}).get("median") or {}).get(key)


def with_median(avg: float, median: float | None, unit: str = "%") -> str:
    """'同業平均 12.9%（中央値 10.1%）': the average beside the median (one outlier peer moves an average)."""
    return f"同業平均 {avg}{unit}" + (f"（中央値 {median}{unit}）" if median is not None else "")


def _improvements(facts: dict) -> list[str]:
    """What would raise a horizon: the gap to the nearest better verdict and the single factors that would do it."""
    out = []
    for key, label in HORIZONS:
        h = facts["horizons"][key]
        s = h.get("sensitivity") or {}
        ups = [m for m in s.get("movers") or [] if m["direction"] == "1段良くなれば"][:MOVERS_SHOWN]
        # the concrete condition only: a score gap ("+0.10 上がれば") means nothing to the reader
        out += [f"{label}の判定: {J.mover_text(m, h['rows'])}" for m in ups]
    return out


def break_candidates(facts: dict) -> list[dict]:
    """Numbers-backed conditions the writer can pick for 4.2, each {direction: 改善 / 悪化 / 株価, text}: what
    would lower today's verdicts (the framework's examples, with today's values), what would raise them, and the
    prices at which the valuation verdicts change."""
    d = facts["analyses"]
    out: list[dict] = []

    def add(direction: str, text: str) -> None:
        out.append({"direction": direction, "text": text})

    margin = d["profitability"]["detail"].get("margin") or {}
    median = peer_median(facts, "margin")
    if margin.get("self") is not None and margin.get("avg") is not None:
        add(DOWN_WORD, f"営業利益率が2期連続で同業平均を下回る（{margin.get('year')} は {margin['self']}%、"
                       f"{with_median(margin['avg'], median)}）")
        if median is not None and margin["self"] < median:
            add(UP_WORD, f"営業利益率が同業の中央値を上回る（{margin.get('year')} は {margin['self']}%、中央値 {median}%）")
    roe = (d["profitability"]["detail"].get("roe_rows") or [])[-1:]
    if roe and roe[0].get("roe") is not None:
        add(DOWN_WORD, f"ROE が2期連続で8%を下回る（{roe[0]['year']} は {roe[0]['roe']}%）")
    ratio = d["cash_flow"]["detail"].get("ratio")
    if ratio is not None:
        add(DOWN_WORD, f"営業CF対純利益比率（5年平均と累計の低い方）が0.8倍を下回ったまま（今は {ratio}倍。"
                       "キャッシュフロー分析の判定に使った値）")
    g = d["growth"]["detail"]
    if g.get("plan_average") is not None:
        add(DOWN_WORD, f"会社計画の達成率が90%を下回る年が続く（過去の平均 {g['plan_average']:.0f}%、{g.get('plan') or '—'}）")
    threat = d["swot"]["detail"].get("top_threat") or {}
    if threat.get("fact"):
        add(DOWN_WORD, f"SWOT の最大の脅威（{threat.get('id')}: {threat['fact']}）が業績の数字に表れる")
    for text in _improvements(facts):
        add(UP_WORD, text)
    for p in d["valuation"]["detail"].get("flip_prices") or []:
        add(PRICE_WORD, f"株価が判定の変わる水準に動く（{p}）")
    return out


def _fmt_pct(value: float | None, signed: bool = False) -> str:
    return "—" if value is None else (f"{value:+.1f}%" if signed else f"{value:.1f}%")


def _recent(facts: dict) -> list[str]:
    """The newest facts on both sides (the price fall, this year's progress, the SWOT items that weigh most), so the
    short and mid explanations do not tell only one side."""
    lines = ["## 直近の材料（3.1 短期・3.2 中期の説明で触れる。良い材料と悪い材料の両方）", ""]
    p = facts["prices"]
    w52 = next((w for w in p.get("ranges") or [] if w["label"] == "52週"), None)
    if w52:
        lines.append(f"- 株価: 52週高値から {C.fmt(w52['from_high'], 1, True)}%（高値 {C.fmt(w52['high'], 0)}"
                     f"（{w52['high_date']}）、現在 {C.fmt(p.get('current'), 0)}）。52週の値動きの幅の下から "
                     f"{w52['position']:.0f}% の位置")
    progress = facts["analyses"]["growth"]["detail"].get("progress") or {}
    items = progress.get("items") or {}
    if items:
        parts = [f"{i.get('name') or k} 前年同期比 {_fmt_pct(i.get('yoy'), True)}、通期予想に対する進捗 "
                 f"{_fmt_pct(i.get('progress'))}（前年同期 {_fmt_pct(i.get('prior_progress'))}）" for k, i in items.items()]
        lines.append(f"- 今期の進捗（{progress.get('fy') or '—'} 第{progress.get('quarter') or '—'}四半期累計）: "
                     + "、".join(parts))
    sw = facts["analyses"]["swot"]["detail"]
    quadrants = sw.get("quadrants") or {}
    for key, name, impacts in (("S", "強み", ("大", "中")), ("O", "機会", ("大", "中")), ("W", "弱み", ("大",)),
                               ("T", "脅威", ("大",))):
        lines += [f"- {name} {i.get('id')}（影響度 {i.get('impact')}）: {i.get('fact')}"
                  for i in quadrants.get(key) or [] if i.get("impact") in impacts]
    if not quadrants:
        for word, top in (("最大の強み", sw.get("top_strength")), ("最大の脅威", sw.get("top_threat"))):
            if top and top.get("fact"):
                lines.append(f"- {word} {top.get('id')}（影響度 {top.get('impact') or '—'}）: {top['fact']}")
    if len(lines) == 2:
        lines.append("- なし")
    return lines + [""]


def _conditions(facts: dict) -> list[str]:
    found = break_candidates(facts)

    def of(direction: str) -> list[str]:
        return [f"- {c['text']}" for c in found if c["direction"] == direction] or ["- なし"]
    return (["## 5. 判断が変わる条件の候補（4.2 の材料。各行の先頭に【改善】か【悪化】を付けて書く）", "",
             "### 5.1 判定が上がる条件（【改善】）", ""] + of(UP_WORD)
            + ["", "### 5.2 判定が下がる条件（【悪化】）", ""] + of(DOWN_WORD)
            + ["", "### 5.3 株価の水準で判定が変わる条件（下がれば【改善】、上がれば【悪化】）", ""] + of(PRICE_WORD) + [""])


def _scenario_lines(s: dict) -> list[str]:
    """4.2 売買シナリオ (the HTML draws the table; the technical text may refer to these prices, as conditions)."""
    if not s.get("ok"):
        return []
    lines = ["## 4.2 売買シナリオ（参考。スクリプトが HTML に表で載せる。条件の目安で予想・推奨ではない）", ""]
    for b in s["buys"]:
        t1, t2 = b["target1"] or {}, b["target2"] or {}
        lines.append(f"- {C.fmt(b['price'], 0)}（{b['basis']}）: 損切り {C.fmt(b['stop']['price'], 0)}"
                     f"（{C.fmt(b['down'], 1, True)}%）、利益確定1 {C.fmt(t1.get('price'), 0)}（{t1.get('label') or '—'}）、"
                     f"利益確定2 {C.fmt(t2.get('price'), 0)}（{t2.get('label') or '—'}）、リスクリワード "
                     f"{'—' if b['rr'] is None else format(b['rr'], '.2f')}"
                     + (f"（{SC.rr_note(b['rr'])}）" if SC.rr_note(b["rr"]) else "")
                     + f"。リスク: {'／'.join(b['risks'])}")
    if SC.rr_summary(s["buys"]):
        lines.append(f"- {SC.rr_summary(s['buys'])}")
    holder = s.get("holder") or {}
    lines.append("- 保有者の目安: 利益確定 " + "、".join(f"{C.fmt(x['price'], 0)}（{x['label']}）" for x in holder.get("take") or [])
                 + "。撤退 " + "、".join(f"{C.fmt(x['price'], 0)}（{x['label']}）" for x in holder.get("exit") or []))
    return lines + [""]


def _projection_lines(p: dict) -> list[str]:
    """長期の3年後・5年後の水準 (the HTML draws the table and the exits; the long text may mention the assumption)."""
    if not p:
        return []
    head = ["## 4.3 長期の3年後・5年後の水準（参考。スクリプトが HTML に表と売りの目安を載せる。仮定の水準で予想ではない）", ""]
    if not p.get("ok"):
        return head + [f"- 出していない: {p.get('reason') or '—'}", ""]
    lines = [f"- 起点: EPS {C.fmt(p['eps0'], 1)} × {p['per_basis']} {C.fmt(p['per'], 1)}倍"]
    for c in p["cases"]:
        levels = "、".join(f"{r['years']}年後 {C.fmt(r['price'], 0)}" for r in p["rows"] if r["case"] == c["name"])
        lines.append(f"- {c['name']}（EPS 年 {c['rate']:.1f}%。{c['basis']}）: {levels}")
    return head + lines + [""]


RESIDUAL_NOTE = ("残差には、業種の動き・市場全体以外の要因・β の推計の誤差も含まれる。会社の材料だけで動いた分とは限らず、"
                 "値動きの原因を示す値ではない")


def _pct_or_dash(v: float | None) -> str:
    return "—" if v is None else f"{v:+.1f}%"


def _move_lines(m: dict) -> list[str]:
    """4.4 今の株価の動き (6.2 is written from these lines only)."""
    if not m.get("ok"):
        return []
    lines = ["## 4.4 今の株価の動き（6.2 の材料。HTML に表で載る）", "",
             f"- 騰落率（{m['end']} まで。{m['index_name']}・業種 {m.get('sector_name') or '—'} と比べる）:"]
    lines += [f"  - {r['label']}: 株価 {_pct_or_dash(r['stock'])}、{m['index_name']} {_pct_or_dash(r['index'])}"
              f"（差 {_pct_or_dash(r['vs_index'])}）、業種 {_pct_or_dash(r['sector'])}（差 {_pct_or_dash(r['vs_sector'])}）"
              for r in m["returns"]]
    s = m.get("split")
    if m.get("weak_link"):
        lines.append(f"- 市場の動きで説明できる分: {m['weak_link']}（β を使った分解は書かない）")
    if s:
        lines.append(f"- 市場の動きで説明できる分と、できない分（{s['span']}、β {s['beta']:.2f}。β は過去1年の週ごとの値動きから"
                     f"推計）: 株価 {_pct_or_dash(s['stock'])} のうち、市場の動きで説明できる分 {_pct_or_dash(s['market'])}、"
                     f"指数の動きで説明できない分（残差） {_pct_or_dash(s['own'])}。{RESIDUAL_NOTE}")
    for d in m.get("big_days") or []:
        news = "、".join(f"{n['date']} {n['kind']}「{n['title']}」" + (f"（{n['summary']}）" if n["summary"] else "")
                        for n in d["news"]) or "前後2営業日に開示なし"
        lines.append(f"- 大きく動いた日 {d['date']}: {_pct_or_dash(d['change'])}（出来高 {d['volume_ratio'] or '—'}倍、"
                     f"{m['index_name']} {_pct_or_dash(d['index_change'])}）。開示: {news}")
    if not m.get("big_days"):
        lines.append("- 大きく動いた日: 直近120営業日になし（ふだんの値幅の2倍以上かつ出来高1.5倍以上）")
    lines += [f"- テクニカルの合意: {'／'.join(m.get('consensus') or []) or '—'}"]
    lines += [f"- 注意: {n}" for n in m.get("notes") or []]
    return lines + [""]


def _governance_lines(g: dict | None, m: dict | None) -> list[str]:
    """4.6 経営と株主 (HTML shows it in STEP 1; the long-term text may cite it)."""
    lines = ["## 4.6 経営と株主（参考。HTML の STEP 1 に載る）", ""]
    if g:
        owner, p = g.get("owner") or {}, g.get("president") or {}
        lines.append(f"- 創業者・親族の保有 {owner.get('ratio')}%（{'オーナー企業' if owner.get('is_owner') else 'オーナー企業ではない'}）。"
                     f"社長 {p.get('name') or '—'}（{p.get('age') or '—'}歳）。有報 {g.get('as_of')} 期")
        lines.append("- 発行済株式数の増加: " + ("、".join(f"{i['period_end'][:7]} {i['kind']}" for i in g.get("issuances") or [])
                                         or "なし") + ("（5年以内に公募増資・第三者割当あり）" if g.get("offering_within_5y") else ""))
    else:
        lines.append("- 大株主・役員: 材料なし（有価証券報告書の XBRL から集めていない）")
    if m and m.get("average"):
        lines.append("- 経営者の目標の達成率の平均: " + "、".join(f"{k} {v:.1f}%" for k, v in m["average"].items()))
    elif not m:
        lines.append("- 経営者の目標と実績: 材料なし")
    return lines + [""]


def _phase_lines(p: dict) -> list[str]:
    """4.5 株価の局面 (6.3)."""
    if not p:
        return []
    marks = {True: "○", False: "×", None: "不明"}
    return (["## 4.5 株価の局面（6.3 の材料。参考の見方で点数に入らない）", "",
             f"- 局面: {p['phase']}。結論: {p['verdict']}"]
            + ([f"- {p['note']}（6.3 で必ず触れる）"] if p.get("note") else [])
            + [f"  - {c['item']}: {c['value']} → {marks[c['ok']]}" for c in p["checks"]] + [""])


def _wind_lines(w: dict) -> list[str]:
    """4.3 業界の追い風・向かい風 (the HTML draws the table)."""
    if not w:
        return []
    head = ["## 4.3 業界の追い風・向かい風（参考。地合いレポートから。点数に入らない）", ""]
    if not w.get("ok"):
        return head + [f"- 材料なし（{w.get('why')}）", ""]
    lines = [f"- {w['market']}・{w['sector']}: {w['verdict']}。{w['why']}（{w['week']} の週）"]
    lines += [f"  - {i['direction']}（{i['kind']}）: {i['basis']}（{i['source']}）" for i in w["items"]]
    lines += [f"  - 事業に関係しうる出来事: {r}" for r in w.get("related") or []]
    return head + lines + [""]


def _premise(facts: dict) -> list[str]:
    o, price = facts["outlook"], facts["price"] or {}
    lines = ["## 1. 対象と前提", "",
             f"- 市場: {facts['market']}。金額の単位: {facts['unit']}",
             f"- 株価: {price.get('value') or '—'}{price.get('currency') or ''}（{price.get('date') or '—'} 終値。"
             "バリュエーション分析の基準日）",
             f"- 地合い: {o.get('path') or '—'}（{o.get('week') or '—'} 週、{facts['market']}の注意の度合い "
             f"{o.get('overall') or '—'}）" + (f"。要約: {o['summary']}" if o.get("summary") else "")]
    for period in ("短期", "中期", "長期"):
        row = (o.get("rows") or {}).get(period)
        if row:
            lines.append(f"  - {period}: {row['judgment']}。{row['scenario']}（下振れ要因: {row['downside']}）")
    if o.get("stale"):
        lines.append("  - 注意: 地合い判断が35日より古い")
    latest = (facts["analyses"]["growth"]["detail"].get("rows") or [{}])[-1]
    if latest.get("year"):
        lines.append(f"- 主要な数字（{latest['year']}、成長性分析）: 売上高 {C.fmt(latest.get('sales'), 0)}・"
                     f"営業利益 {C.fmt(latest.get('operating_income'), 0)}・純利益 {C.fmt(latest.get('net_income'), 0)}"
                     f"（{facts['unit']}）、EPS {C.fmt(latest.get('eps'), 1)}")
    lines.append(f"- 次回の見直し: {facts['review']}")
    if facts.get("materials"):
        lines.append(f"- 材料の基準日: {MT.as_of_line(facts['materials'])}。古い材料に基づく記述は、基準日の時点のことと分かるように書く")
    for s in facts.get("stale") or []:
        lines.append(f"- 注意: {s['label']}（{s['date']}）は分析後に材料が変わったが作り直していない（{s['reason']}）。"
                     "4.3 に確かめることとして書く")
    return lines + [""]


def render_brief(facts: dict, md_rel: str) -> str:
    lines = [f"# 企業分析レポートの材料 — {facts['name']}", "",
             f"作成日: {facts['date']}。書く先: {md_rel}（FILL の欄だけ）。判定と数値はこの brief のものを使い、変えない。", ""]
    lines += _premise(facts) + _analyses(facts) + [""] + _horizons(facts) + _prices(facts) + [""]
    lines += T.brief_lines(technicals(facts), facts["horizons"]["long"]["verdict"],
                           (facts.get("prices") or {}).get("positioning"))
    lines += (_scenario_lines(facts.get("scenarios") or {}) + _projection_lines(facts.get("projection") or {})
              + _wind_lines(facts.get("winds") or {}))
    lines += _move_lines(facts.get("moves") or {}) + _phase_lines(facts.get("phase") or {})
    lines += _governance_lines(facts.get("governance"), facts.get("management"))
    lines += _recent(facts) + _conditions(facts) + L.brief_lines(facts)
    lines += ["## 前回の月次からの変化（8章の材料。表は md の8章と同じ）", "", change_head(facts), "", CHANGE_HEADER,
              "|---|---|---|---|---|", change_rows(facts), ""]
    lines += ["## 6. 材料不足（4.3 の材料）", ""]
    lines += [f"- {g['label']}: {g['gap']}" for g in facts["gaps"]] or ["- なし"]
    lines += ["", WRITING_RULES, "",
              "- 判定語（投資検討・ウォッチ・見送り・判定保留）は表と同じものを使う。各期間の説明は判定語から書き始める",
              "- 専門用語（ROE・PER・PBR・FCF・モートなど）は初めて出るところで「（＝…）」と言い換える。用語集は HTML に自動で付く",
              "- 使わない語: " + "・".join(O.FORBIDDEN) + "。株価の水準の予想も書かない",
              "- 分析ファイルに無いこと（一般論・推測）を補わない。分からないことは「不明」と書き、良い方に解釈しない",
              "- 「予想ではない」「推奨ではない」の注意書きは各欄に書かない（01章の判定の読み方とレポートの最後に HTML が出す）",
              "- レポートだけを読む人に通じる言葉で書く。「手順N」は確かめた中身（例: 「ROE の水準と安定性」）に、ファイル名は"
              "資料の名前（例: 有価証券報告書・地合いレポート）に言い換え、brief・FILL・収集エージェントの名前は書かない"
              "（残っていると build が止まる）"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- fields the script writes (an_fill.prefill)

BREAK_PER_SIDE = 2


def _with_check(text: str) -> str:
    where = "株価で確認" if text.startswith("株価") else "次の決算短信で確認"
    return f"{text}。{where}"


def _break_lines(facts: dict) -> list[str]:
    """4.2: up to two candidates per side, the side that matters first (改善 unless the long verdict is 投資検討)."""
    found = break_candidates(facts)
    order = (DOWN_WORD, UP_WORD) if facts["horizons"]["long"]["verdict"] == "投資検討" else (UP_WORD, DOWN_WORD)
    lines = []
    for direction in order:
        lines += [f"【{direction}】{_with_check(c['text'])}" for c in found
                  if c["direction"] == direction][:BREAK_PER_SIDE]
    return lines


def _watch_lines(facts: dict) -> list[str]:
    """4.3: the next results and the first gap of each analysis (one line per analysis, at most the range)."""
    lines = [f"次の決算（{facts['review']}）の決算短信で、決算の進捗と 02章の「判断が変わる条件」を確かめる"]
    lines += [f"{s['label']}（{s['date']}）は分析後に材料が変わった（{s['reason']}）。作り直して結論が変わるかを確かめる"
              for s in facts.get("stale") or []]
    seen = set()
    for g in facts["gaps"]:
        if g["label"] not in seen:
            seen.add(g["label"])
            lines.append(f"{g['label']}: {g['gap']}")
    return lines[:LIST_RANGE[1]]


def auto_fills(facts: dict) -> dict[str, str | None]:
    """break and watch from the brief's candidates and gaps; None when there is too little to fill the range."""
    out = {}
    for key, lines in (("break", _break_lines(facts)), ("watch", _watch_lines(facts))):
        out[key] = "\n".join(f"- {line}" for line in lines) if len(lines) >= LIST_RANGE[0] else None
    winds = facts.get("winds") or {}
    out["winds"] = None if winds.get("ok") else f"材料なし（{winds.get('why') or '地合いレポートが無い'}）。"
    out["changes"] = no_change_text(facts)
    return out


# ---------------------------------------------------------------- skeleton / parse / validate

def render_skeleton(template: str, facts: dict, brief_rel: str) -> str:
    price, o = facts["price"] or {}, facts["outlook"]
    values = {
        "company": facts["name"], "date": facts["date"], "brief": brief_rel,
        "analyses": "、".join(f"{a['label']} {a['date'] or '未実施'}" for a in facts["analyses"].values()),
        "price_date": f"{price.get('date') or '不明'}（{C.fmt(price.get('value'), 0)}{price.get('currency') or ''}）",
        "outlook": (f"{o['path']}（{facts['market']}: {o.get('overall') or '—'}。参照のみ）" if o.get("path")
                    else "—（完成済みの outlook.md なし）"),
        "horizon_rows": horizon_rows(facts), "legend_rows": L.rows(facts), "review": facts["review"],
        "change_head": change_head(facts), "change_rows": change_rows(facts),
        "technical_rows": T.table_rows(technicals(facts)),
        **{f"{key}_verdict": verdict_label(facts["horizons"][key]) for key, _ in HORIZONS},
        "phase_verdict": (facts.get("phase") or {}).get("verdict") or "—",
        "winds_verdict": (facts.get("winds") or {}).get("verdict") or "材料なし",
    }
    return Template(template).safe_substitute(values)


def _body(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(">")).strip()


def _section(text: str, number: str) -> str:
    return M.section(text, number, level=2 if number.endswith(".") else 3)


def parse(text: str) -> dict:
    out: dict = {"summary": M.bullets(M.section(text, SUMMARY_TITLE, level=3))}
    for key, number in TEXT_KEYS:
        body = _body(_section(text, number))
        out[key] = M.bullets(body) if key in LIST_KEYS else body
    return out


def _check_phase_and_winds(parsed: dict, facts: dict) -> list[str]:
    """6.3 starts with the script's phase verdict; 6.4 states the script's tailwind word."""
    issues = []
    phase = (facts.get("phase") or {}).get("verdict")
    if phase and not M.is_blank(parsed["phase"]) and not parsed["phase"].startswith(PHASE_HEAD + phase.split("（")[0]):
        issues.append(f"6.3 は「{PHASE_HEAD}{phase}。」で書き始める（結論はスクリプトの判定）")
    wind = (facts.get("winds") or {}).get("verdict")
    if wind and not M.is_blank(parsed["winds"]) and wind not in parsed["winds"]:
        issues.append(f"6.4 に業界の追い風・向かい風の結論（{wind}）が無い")
    return issues


def validate(text: str, template: str, facts: dict) -> tuple[list[str], list[str]]:
    """(issues that block build, warnings to fix when possible)."""
    issues = check_structure(text, template) + check_fill(text) + check_tables(text)
    want = horizon_rows(facts).splitlines()
    got = [line.strip() for line in _section(text, "1.").splitlines()
           if line.startswith("| ") and not line.startswith("| 期間")]
    if got != want:
        issues.append("1章の結論の表がスクリプトの判定と違う（表は変更しない。元に戻す）")
    want = change_rows(facts).splitlines()
    got = [line.strip() for line in _section(text, "8.").splitlines()
           if line.startswith("| ") and not line.startswith(CHANGE_HEADER)]
    if got != want:
        issues.append("8章の前回からの変化の表がスクリプトのものと違う（表は変更しない。元に戻す）")
    changes = facts.get("changes") or {}
    parsed = parse(text)
    names = dict(TEXT_KEYS)
    if len(parsed["summary"]) != SUMMARY_LINES:
        issues.append(f"3行まとめは箇条書きでちょうど{SUMMARY_LINES}行（今 {len(parsed['summary'])} 行）")
    for key in LIST_KEYS:
        if not LIST_RANGE[0] <= len(parsed[key]) <= LIST_RANGE[1]:
            issues.append(f"{names[key]} は箇条書きで{LIST_RANGE[0]}〜{LIST_RANGE[1]}行（今 {len(parsed[key])} 行）")
    unmarked = [b for b in parsed["break"] if not b.strip().startswith(DIRECTION_MARKS)]
    if unmarked:
        issues.append(f"{names['break']} の各行は {'か'.join(DIRECTION_MARKS)} で始める（判定が上がる条件か下がる条件かを"
                      f"示す。今: 「{unmarked[0][:20]}…」）")
    issues += [f"{names[key]} が空" for key in LIMITS if M.is_blank(parsed[key])]
    for key, label in HORIZONS:
        h = facts["horizons"][key]
        if M.is_blank(parsed[key]):
            continue
        if h["verdict"] not in parsed[key]:
            issues.append(f"{label}の説明に判定（{h['verdict']}）が無い（判定語から書き始める）")
        for side, rows in (("良い点", h.get("good") or []), ("悪い点", h.get("bad") or [])):
            factors = [short_label(r["label"]) for r in rows]
            if factors and not any(n in parsed[key] for n in factors):
                issues.append(f"{label}の説明に{side}（{'・'.join(factors)} のどれか）が無い（根拠の数値と一緒に書く）")
    issues += L.validate(parsed, _section(text, "5."), facts)
    issues += T.validate(parsed["technical"], _section(text, "6."), technicals(facts))
    issues += _check_phase_and_winds(parsed, facts)
    issues += O._check_words(_body(text))
    warnings = [f"{names[k]} が {len(parsed[k])} 字（目安 {n} 字以内）" for k, n in LIMITS.items() if len(parsed[k]) > n]
    warnings += [f"3行まとめの{i}行目が {len(s)} 字（目安 {SUMMARY_LIMIT} 字以内）"
                 for i, s in enumerate(parsed["summary"], 1) if len(s) > SUMMARY_LIMIT]
    keys = [i.replace("の判定", "").split("（")[0].replace("投資の神: ", "") for i in changes.get("changed") or []]
    if keys and not M.is_blank(parsed["changes"]) and not any(k in parsed["changes"] for k in keys):
        warnings.append(f"{names['changes']} に判定が変わった項目（{'・'.join(keys)} のどれか）が無い")
    if (facts["prices"].get("source") == "prices" and not M.is_blank(parsed["short"])
            and not any(w in parsed["short"] for w in ("52週", "高値から"))):
        warnings.append(f"{names['short']} に52週高値からの下落・上昇（brief「直近の材料」）が無い")
    return issues, warnings
