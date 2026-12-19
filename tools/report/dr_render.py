"""Single-file HTML of the daily report, from facts.json (numbers, points) and the filled md (words).

Uses the company report's page (stylesheet, theme switch) with the daily report's few extra rules appended. Every
piece of text goes through esc() (cr_html.py). One vertical page:
  01 今日の注目 (3行まとめ, the key numbers, one card per point)   02 チャート (daily and 1-hour, with the levels and
  the pattern)   03 テクニカルの状態 (daily aspects and scenarios, the weekly and 1-hour views)
  04 売買シナリオ（参考） (dr_strategy: the weighted scenarios, the prices for a holder and for one who holds none)
  05 開示・ニュース   06 前提 (the monthly report, 地合い)
"""
from __future__ import annotations

from string import Template

import cr_ch_tech as CT
import cr_notes as N
import dr_doc as D
import tr_reversal as RV
from cr_html import badge, esc, section
from slides import table

TOC = (("watch", "今日の注目"), ("chart", "チャート"), ("tech", "テクニカル"), ("strategy", "売買シナリオ"),
       ("news", "開示・ニュース"), ("premise", "前提"))
BIAS = {"up": ("上向きの材料", "v-consider"), "down": ("下向きの材料", "v-pass"), "flat": ("向きは中立", "v-watch")}
DISCLAIMER = ("このレポートは、日々の株価から計算したテクニカル指標と公表された開示を、決まった規則で整理したもの。"
              "注目ポイントは「この価格を超えたら・割り込んだら」という条件で、株価の予想でも売買の推奨でもない。"
              "投資の判断はご自身の責任で行ってください。")
WATCH_LEAD = ("終値・テクニカル指標・開示から、今日の値動きで確かめたい点を決まった規則で選び、注目度の高い順に並べた"
              "（注目度は規則の上での目安で、当たる確率ではない）。")
PERIODS = (("short", "短期", "〜3ヶ月"), ("mid", "中期", "6ヶ月〜1年"), ("long", "長期", "3年以上"))


def _px(v: float | None) -> str:
    return "—" if v is None else f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.2f}"


def masthead(facts: dict) -> str:
    ind, m, o = facts["indicators"], facts.get("monthly") or {}, facts.get("outlook") or {}
    change = "—" if ind.get("change_pct") is None else f"{ind['change_pct']:+.1f}%"
    meta = [("作成日", facts["date"]), ("市場", facts["market"]),
            ("終値", f"{_px(ind.get('close'))}{facts.get('currency') or ''}（{ind.get('date') or '—'}、前日比 {change}）"),
            ("地合い", f"{o.get('overall') or '—'}（{o.get('week') or '—'} 週）"),
            ("月次レポート", m.get("date") or "—")]
    if facts.get("earnings"):
        meta.append(("次の決算", D.earnings_text(facts)))
    items = "".join(f"<span>{esc(k)} <b>{esc(v)}</b></span>" for k, v in meta)
    toc = "".join(f'<a href="#{sid}">{esc(label)}</a>' for sid, label in TOC)
    return (f'<header class="masthead"><div class="wrap"><div class="kicker">日次レポート ・ テクニカルと開示</div>'
            f'<h1>{esc(facts["name"])}</h1><div class="meta">{items}</div></div></header>'
            f'<nav class="toc" aria-label="目次"><div class="wrap">{toc}</div></nav>')


def _kpis(facts: dict) -> str:
    ind = facts["indicators"]
    pct = ind.get("change_pct")
    tone = "" if not pct else " pos" if pct > 0 else " neg"
    daily = (facts["technical"].get("daily") or {})
    trend = next((a["state"] for a in daily.get("aspects") or [] if a["key"] == "trend"), "—")
    items = [("終値", _px(ind.get("close")), ""), ("前日比", "—" if pct is None else f"{pct:+.1f}%", tone),
             ("日足のトレンド", trend, ""), ("RSI（14日）", "—" if ind.get("rsi") is None else f"{ind['rsi']:.0f}", ""),
             ("出来高（20日平均比）", "—" if ind.get("volume_ratio") is None else f"{ind['volume_ratio']:.1f} 倍", ""),
             ("52週の高値・安値", f"{_px(ind.get('high_52w'))}・{_px(ind.get('low_52w'))}", "")]
    return '<div class="kpis">' + "".join(
        f'<div class="kpi"><div class="k">{esc(k)}</div><div class="v{t}">{esc(v)}</div></div>' for k, v, t in items) + "</div>"


def _point(p: dict, comment: str) -> str:
    word, cls = BIAS.get(p["bias"], BIAS["flat"])
    kind = p["kind"] + (f"（{p['timeframe']}）" if p.get("timeframe") else "")
    facts = "".join(f"<li>{esc(f)}</li>" for f in p["facts"])
    conds = "".join(f"<li>{esc(c)}</li>" for c in p["conditions"])
    return (f'<article class="point {cls}"><h3><span class="no">注目{p["no"]}</span>{esc(p["title"])}</h3>'
            f'<div class="tags"><span class="badge">{esc(kind)}</span><span class="badge {cls}">{esc(word)}</span>'
            f'<span class="score">注目度 {p["score"]}</span></div>'
            f'<p class="comment">{esc(comment)}</p>'
            f'<div class="label">根拠</div><ul class="facts">{facts}</ul>'
            f'<div class="label">見ておく条件</div><ul class="conds">{conds}</ul></article>')


REVERSAL_NOTE = ("転換の兆しは、今のトレンド（週足が基準）に逆らう材料を日足と週足で数え、決まった規則で4段階"
                 "（兆しなし・初期の兆し・転換の可能性が高い・転換）にしたもの。段階は上がるときはすぐ、下がるときは3営業日"
                 "続いてから変わる。確認ライン・否定ラインは条件の目安で、株価の予想ではない。")
REVERSAL_CLASS = {"up": "v-consider", "down": "v-pass"}


def reversal_card(rv: dict | None, word: str = "前日から") -> str:
    """The turn of the trend (tr_reversal) as a card; '' without it."""
    if not rv or not (rv.get("now") or {}).get("ok"):
        return ""
    now, ch = rv["now"], rv.get("change") or {}
    cls = REVERSAL_CLASS.get(now.get("toward") or "", "v-watch") if now.get("stage") != "兆しなし" else "v-watch"
    signs = "".join(f"<li>{esc(x['timeframe'])}: {esc(x['text'])}</li>" for x in now.get("signs") or [])
    conds = "".join(f"<li>{esc(c)}</li>" for c in RV.condition_lines(now))
    raised = ' <span class="badge v-pass">段階が上がった</span>' if ch.get("raised") else ""
    return (f'<article class="point {cls}"><h3>転換の兆し: {esc(now["stage"])}{raised}</h3>'
            f'<p class="comment">{esc(now["text"])}</p>'
            + (f'<div class="label">転換の材料</div><ul class="facts">{signs}</ul>' if signs else "")
            + (f'<div class="label">見ておく条件</div><ul class="conds">{conds}</ul>' if conds else "")
            + (f'<div class="label">{esc(word)}</div><p class="small">{esc(ch["text"])}</p>' if ch.get("kind") else "")
            + f'<p class="small muted">{esc(REVERSAL_NOTE)}</p></article>')


def watch(facts: dict, parsed: dict) -> str:
    summary = "".join(f"<li>{esc(line)}</li>" for line in parsed["summary"])
    points = "".join(_point(p, parsed["points"].get(p["no"], "")) for p in facts["watch"]["points"])
    notice = "".join(f'<p class="notice">{esc(w)}</p>' for w in facts.get("warnings") or [])
    card = reversal_card(facts.get("reversal"))
    body = (notice + f'<ol class="summary">{summary}</ol><h3>主な数字</h3>' + _kpis(facts)
            + (f'<h3>トレンドと転換の兆し</h3><p>今のトレンド: {esc(D.trend_text(facts))}</p>{card}' if card else "")
            + f'<h3>注目ポイント</h3><div class="points">{points or "<p class=muted>なし</p>"}</div>')
    return section("watch", "01", "今日の注目", WATCH_LEAD, body)


def chart(facts: dict) -> str:
    t = facts["technical"]
    view, hourly = t.get("daily_view") or {}, t.get("hourly_view") or {}
    daily = CT._chart(view) if view.get("ok") else '<p class="muted">日々の株価が足りないため、日足のチャートを出せない。</p>'
    hour = (CT._chart(hourly) if hourly.get("ok")
            else '<p class="muted">1時間足が無い・本数が足りないため、1時間足のチャートを出せない。</p>')
    lead = ("日足は直近1年ほど、1時間足は直近20営業日ほどの終値と移動平均（1時間足の移動平均は本数で数える）、"
            "いちばん近い支持線・抵抗線、見つかったチャートパターンの線。")
    return section("chart", "02", "チャート（日足・1時間足）", lead, daily + hour)


def _aspect_rows(v: dict) -> list[list[str]]:
    return [[esc(a["name"]), CT._badge(a["direction"]), esc(a["state"]), esc(a["confidence"]), esc(a["outlook"])]
            for a in v.get("aspects") or []]


def technical(facts: dict) -> str:
    t = facts["technical"]
    parts = []
    for key in ("daily", "weekly", "hourly"):
        v = t.get(key) or {}
        if not v.get("ok"):
            parts.append(f'<h3>{esc(v.get("label") or key)}</h3><p class="muted">本数が足りず判定しない。</p>')
            continue
        rows = [[esc(s["name"]), esc(s["text"]), esc(s["confidence"])] for s in v.get("scenarios") or []]
        parts.append(f'<h3>{esc(v["label"])}</h3><p><b>総合</b>: {esc(v["headline"])}</p>'
                     + table(["切り口", "向き", "状態", "確度", "見立て"], _aspect_rows(v), nowrap=frozenset({1, 3}))
                     + (table(["見立て", "内容（きっかけ・目安・崩れる条件）", "確度"], rows, nowrap=frozenset({2})) if rows else ""))
    align = f'<p><b>日足と週足の関係</b>: {esc(t["alignment"])}</p>' if t.get("alignment") else ""
    hour = (t.get("hourly") or {}).get("date")
    lead = (f"終値 {t.get('price_asof') or '—'} までの日足と週足、{hour or '—'} の足までの1時間足から、"
            "切り口ごとの今の状態と見立て。1時間足は数日の短い動きを見るもので、日足より早く変わる。"
            "確度は根拠の向きがどれだけそろっているかの目安で、当たる確率ではない。")
    return section("tech", "03", "テクニカルの状態", lead, align + "".join(parts))


STRATEGY_LEAD = ("日足と1時間足のシナリオと、保有している場合・まだ保有していない場合に見ておく価格。価格はすべて"
                 "チャート（支持線・抵抗線・1日の平均的な値幅）とバリュエーションから計算した条件の目安で、"
                 "株価の予想でも売買の推奨でもない。")
STRATEGY_NOTE = ("確度は根拠の向きがどれだけそろっているかの目安（当たる確率ではない）。日足は月次の企業分析レポートの"
                 "短期（〜3ヶ月）の判定で1段階まで調整し、テクニカルだけの確度も並べた。リスクリワードは、利益確定の目安"
                 "までの上げ幅を損切りの目安までの下げ幅で割った値。")


def _scenario_table(rows: list[dict], weighted: bool) -> str:
    head = ["シナリオ", "きっかけ", "目安", "崩れる条件", "確度"] + (["テクニカルだけ"] if weighted else [])
    body = [[esc(r["name"]), esc(_px(r["trigger"])), esc(_px(r["target"])), esc(_px(r["invalidation"])),
             esc(r["confidence"] + ("（調整）" if r.get("moved") else ""))] + ([esc(r["technical"])] if weighted else [])
            for r in rows]
    return table(head, body, nowrap=frozenset({1, 2, 3, 4, 5}))


def _lv(x: dict | None) -> str:
    return "—" if not x else f"{_px(x['price'])}（{x['label']}）"


def strategy(facts: dict, parsed: dict) -> str:
    st = facts.get("strategy")
    if not st:
        return section("strategy", "04", "売買シナリオ（参考）", "", '<p class="muted">この日次レポートには無い章。</p>')
    parts = [f'<p class="comment">{esc(parsed.get("strategy") or "")}</p>',
             f'<p><b>前提</b>: 月次の短期（〜3ヶ月）の判定 {esc(st.get("short_verdict") or "—")}。{esc(st["weight"])}。</p>']
    if st["daily"]:
        parts.append("<h3>日足のシナリオ（確度の高い順）</h3>" + _scenario_table(st["daily"], True))
    parts += [f'<p class="small">{esc(n[2:])}</p>' for n in D.retarget_notes(st["daily"])]
    if st["hourly"]:
        parts.append(f'<h3>1時間足のシナリオ（{esc(st.get("hourly_date") or "—")} の足まで。数日の動き）</h3>'
                     + _scenario_table(st["hourly"], False))
    parts.append("<h3>まだ保有していない場合</h3>")
    if st.get("pass_note"):
        parts.append(f'<p class="notice">{esc(st["pass_note"])}</p>')
    if st["buys"]:
        rows = [[esc(_px(b["price"])), esc(b["basis"]), esc(_lv(b["stop"])), esc(f"{b['down']:+.1f}%"),
                 esc(_lv(b["target1"])), esc("—" if b["up1"] is None else f"{b['up1']:+.1f}%"),
                 esc("—" if b["rr"] is None else f"{b['rr']:.2f}")] for b in st["buys"]]
        parts.append(table(["候補の価格", "根拠", "損切りの目安", "下げ幅", "利益確定の目安", "上げ幅", "リスクリワード"],
                           rows, nowrap=frozenset({0, 3, 5, 6})))
        risks = "".join(f"<li>{esc(_px(b['price']))}: {esc('／'.join(b['risks']))}</li>" for b in st["buys"] if b["risks"])
        if risks:
            parts.append(f'<div class="label">注意点</div><ul class="plain">{risks}</ul>')
        if st.get("rr_summary"):
            parts.append(f'<p class="small">{esc(st["rr_summary"])}</p>')
    else:
        parts.append('<p class="muted">株価の日数が足りず、候補の価格を計算できない。</p>')
    if not st.get("valuation"):
        parts.append('<p class="small muted">バリュエーション分析が無いため、候補はチャートの価格だけ。</p>')
    h = st["holder"]
    hs, hr = h["hourly"]["support"], h["hourly"]["resistance"]
    held = [("利益確定の目安（これらに近づいたら一部の利益確定を考える）", "・".join(_lv(x) for x in h["take"]) or "—"),
            ("損切りの目安（終値で下回ったら損切りを考える）", "・".join(_lv(x) for x in h["exit"]) or "—"),
            ("数日の動きで最初に見る線（1時間足）",
             f"下の支持線 {_px(hs['price']) if hs else '—'}・上の抵抗線 {_px(hr['price']) if hr else '—'}")]
    parts.append("<h3>保有している場合</h3>" + table(["見ておく価格", "値"], [[esc(k), esc(v)] for k, v in held]))
    parts.append(f'<p class="small muted">{esc(STRATEGY_NOTE)}</p>')
    return section("strategy", "04", "売買シナリオ（参考）", STRATEGY_LEAD, "".join(parts))


def news(facts: dict, parsed: dict) -> str:
    n = facts["news"]
    rows = [[esc(x["date"]), esc(x.get("source") or "開示"), esc(x["kind"]), esc(x["title"]), esc(x["summary"])]
            for x in n["recent"]]
    comment = "".join(f"<li>{esc(line)}</li>" for line in parsed["news"])
    body = (f'<ul class="plain">{comment}</ul>'
            + (table(["日付", "出所", "種類", "見出し", "要旨"], rows, nowrap=frozenset({0, 1, 2})) if rows else "")
            + f'<p class="small muted">取得元: {esc(n["source"])}（直近{n["days"]}日）</p>')
    return section("news", "05", "開示・ニュース", "", body)


def premise(facts: dict, no: str = "06", kind: str = "日次") -> str:
    m, o = facts.get("monthly") or {}, facts.get("outlook") or {}
    if not m:
        return section("premise", no, "前提", "", '<p class="muted">月次の企業分析レポートがまだ無い。</p>')
    h = m.get("horizons") or {}
    rows = [[esc(f"{label}（{span}）"), badge(h[k]["verdict"]) if k in h else esc("—"),
             esc("—" if (h.get(k) or {}).get("score") is None else f"{h[k]['score']:+.2f}")]
            for k, label, span in PERIODS]
    steps = (f"事業（STEP 1）{m.get('step1') or '—'}・財務（STEP 2）{m.get('step2') or '—'}・"
             f"株価の妥当性（STEP 3）{m.get('step3') or '—'}")
    link = f'<p class="small">月次レポート: <a href="{esc(m["html"])}">{esc(m["html"])}</a></p>' if m.get("html") else ""
    lead = (f"{m['date']} の月次の企業分析レポートの結論（{kind}では判定し直さず、引用だけする）と、地合い。"
            f"{'日々' if kind == '日次' else '週ごと'}の値動きは、この前提の上で見る。")
    body = (table(["期間", "判定", "点数"], rows, nowrap=frozenset({1, 2})) + f"<p>{esc(steps)}</p>"
            + f"<p>地合い: {esc(o.get('overall') or '—')}（{esc(o.get('week') or '—')} 週）。"
              f"次の決算: {esc(D.earnings_text(facts))}</p>" + link)
    return section("premise", no, "前提（月次レポートと地合い）", lead, body)


def page(base: str, css: str) -> str:
    """The company report's page with the daily report's rules appended to its stylesheet."""
    return base.replace("</style>", css + "\n</style>", 1)


def render(template: str, facts: dict, parsed: dict) -> str:
    main = (watch(facts, parsed) + chart(facts) + technical(facts) + strategy(facts, parsed) + news(facts, parsed)
            + premise(facts))
    body = (masthead(facts) + "<main>" + main + "</main>"
            + f'<footer><div class="wrap"><p>{esc(DISCLAIMER)}</p><p>{esc(N.READING)}</p>'
              f'<p>作成日 {esc(facts["date"])}。注目ポイントの規則の改定 {esc(facts["watch"]["version"])}</p></div></footer>')
    return Template(template).safe_substitute(title=esc(f"{facts['name']} 日次レポート {facts['date']}"), body=body)

