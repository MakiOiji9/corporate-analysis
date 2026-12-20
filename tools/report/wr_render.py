"""Single-file HTML of the weekly report, from facts.json (numbers, the trend) and the filled md (words).

Uses the company report's page (stylesheet, theme switch) with the daily report's extra rules (cards, key numbers)
appended. Every piece of text goes through esc() (cr_html.py). One vertical page:
  01 今週のまとめ   02 前週の値動き (days, against the market and the sector, the reasons)   03 トレンドの判定
  04 今後の見通し (scenarios, the next earnings, 地合い)   05 チャート (weekly and daily)   06 開示・ニュース   07 前提
"""
from __future__ import annotations

from string import Template

import cr_ch_tech as CT
import cr_notes as N
import dr_doc as D
import dr_render as DR
import wr_doc as WD
from cr_html import esc, section
from slides import table

TOC = (("summary", "まとめ"), ("moves", "値動き"), ("trend", "トレンド"), ("outlook", "見通し"), ("chart", "チャート"),
       ("news", "開示・ニュース"), ("premise", "前提"))
TREND_CLASS = {"up": "v-consider", "down": "v-pass", "flat": "v-watch"}
DISCLAIMER = ("このレポートは、日々の株価から計算したテクニカル指標と公表された開示を、決まった規則で整理したもの。"
              "トレンドの判定と見通しは「この価格を超えたら・割り込んだら」という条件で、株価の予想でも売買の推奨でもない。"
              "投資の判断はご自身の責任で行ってください。")
_px = D._px


def _signed(v: float | None, unit: str = "%") -> str:
    return "—" if v is None else f"{v:+.1f}{unit}"


def masthead(facts: dict) -> str:
    w, o, m = facts["week"], facts.get("outlook") or {}, facts.get("monthly") or {}
    meta = [("対象週", f"{w['start']}〜{w['end']}"), ("作成日", facts["date"]), ("市場", facts["market"]),
            ("地合い", f"{o.get('overall') or '—'}（{o.get('week') or '—'} 週）"), ("月次レポート", m.get("date") or "—")]
    if facts.get("earnings"):
        meta.append(("次の決算", D.earnings_text(facts)))
    items = "".join(f"<span>{esc(k)} <b>{esc(v)}</b></span>" for k, v in meta)
    toc = "".join(f'<a href="#{sid}">{esc(label)}</a>' for sid, label in TOC)
    return (f'<header class="masthead"><div class="wrap"><div class="kicker">週次レポート ・ 値動きとトレンド</div>'
            f'<h1>{esc(facts["name"])}</h1><div class="meta">{items}</div></div></header>'
            f'<nav class="toc" aria-label="目次"><div class="wrap">{toc}</div></nav>')


def _kpis(facts: dict) -> str:
    r, now = facts["review"], (facts["trend"].get("now") or {})
    w, c = r.get("week") or {}, r.get("compare") or {}
    pct = w.get("change_pct")
    tone = "" if not pct else " pos" if pct > 0 else " neg"
    items = [("週の終値", _px(w.get("close")), ""), ("前週末比", _signed(pct), tone),
             (f"{(c.get('index') or {}).get('name') or '指数'}との差", _signed(c.get("vs_index"), " pt"), ""),
             (f"{(c.get('sector') or {}).get('name') or '業種'}との差", _signed(c.get("vs_sector"), " pt"), ""),
             ("トレンドの判定", f"{now.get('label') or '判定保留'}" + (f"（確度 {now['confidence']}）" if now else ""), ""),
             ("出来高（過去13週の平均比）", "—" if w.get("volume_ratio") is None else f"{w['volume_ratio']:.2f} 倍", "")]
    return '<div class="kpis">' + "".join(
        f'<div class="kpi"><div class="k">{esc(k)}</div><div class="v{t}">{esc(v)}</div></div>' for k, v, t in items) + "</div>"


def summary(facts: dict, parsed: dict) -> str:
    lines = "".join(f"<li>{esc(x)}</li>" for x in parsed["summary"])
    notice = "".join(f'<p class="notice">{esc(w)}</p>' for w in facts.get("warnings") or [])
    lead = f"{facts['week']['start']}〜{facts['week']['end']} の値動きと、今のトレンド、来週に確かめたい条件。"
    return section("summary", "01", "今週のまとめ", lead, notice + f'<ol class="summary">{lines}</ol>' + _kpis(facts))


def moves(facts: dict, parsed: dict) -> str:
    r = facts["review"]
    if not r.get("ok"):
        return section("moves", "02", "前週の値動き", "", f'<p class="muted">{esc(r.get("reason") or "")}</p>')
    rows = [[esc(d["date"]), esc(_px(d.get("open"))), esc(_px(d["close"])), esc(_signed(d["change_pct"])),
             esc("—" if d["volume_ratio"] is None else f"{d['volume_ratio']:.1f} 倍"), esc(_signed(d["index_change"])),
             esc("大きく動いた" if d["big"] else ""), esc("・".join(d["news"]) or "—")] for d in r["days"]]
    facts_list = "".join(f"<li>{esc(x[2:])}</li>" for x in WD.week_lines(r))
    reasons = "".join(f"<li>{esc(x)}</li>" for x in parsed["moves"])
    body = (f'<h3>動きの理由</h3><ul class="plain">{reasons}</ul><h3>週の数字</h3><ul class="facts">{facts_list}</ul>'
            + "<h3>日ごとの動き</h3>"
            + table(["日付", "始値", "終値", "前日比", "出来高（20日平均比）", "指数の前日比", "", "その日の開示・報道"], rows,
                    nowrap=frozenset({0, 1, 2, 3, 4, 5})))
    lead = "週の始値から終値までの動きを、市場全体（指数）と業種の動き、その週の開示・報道と並べた。"
    return section("moves", "02", "前週の値動き", lead, body)


def trend(facts: dict, parsed: dict) -> str:
    t = facts["trend"]
    now = t.get("now")
    if not now:
        return section("trend", "03", "トレンドの判定", "", '<p class="muted">株価の本数が足りず、判定しない。</p>')
    cls = TREND_CLASS.get(now["direction"], "v-watch")
    rows = [[esc(x["label"]), CT._badge(x["direction"]), esc(x["state"]), esc(x["confidence"]), esc(x["outlook"])]
            for x in (t.get("weekly"), t.get("daily")) if x]
    card = (f'<article class="point {cls}"><h3>{esc(now["label"])}<span class="score">　確度 {esc(now["confidence"])}</span></h3>'
            f'<p class="comment">{esc(parsed["trend"])}</p>'
            f'<div class="label">前週から</div><p class="small">{esc(t["change"]["kind"] or "—")}。{esc(t["change"]["text"])}</p>'
            f'<div class="label">判定の決め方</div><p class="small">{esc(now["rule"])}</p></article>')
    lead = ("週足のトレンドで向きを決め、日足のトレンドが同じ向きなら確度を上げ、逆向きなら下げた。"
            "確度は根拠の向きがどれだけそろっているかの目安で、当たる確率ではない。")
    turn = DR.reversal_card(facts.get("reversal"), "前週から")
    return section("trend", "03", "トレンドの判定", lead,
                   card + table(["足", "向き", "状態", "確度", "見立て"], rows, nowrap=frozenset({0, 1, 3}))
                   + (f"<h3>転換の兆し</h3>{turn}" if turn else ""))


def outlook(facts: dict, parsed: dict) -> str:
    rows = []
    sc = facts.get("scenarios")
    for key in ("weekly", "daily"):
        v = facts["technical"].get(key) or {}
        items = (sc.get(key) or []) if sc else (v.get("scenarios") or [])
        rows += [[esc(v.get("label") or key), esc(s["name"]), esc(s["text"]), esc(s["confidence"])] for s in items]
    lines = "".join(f"<li>{esc(x)}</li>" for x in parsed["outlook"])
    o = facts.get("outlook") or {}
    body = (f'<ul class="plain">{lines}</ul>'
            + (table(["足", "シナリオ", "条件（きっかけ・目安・崩れる条件）", "確度"], rows, nowrap=frozenset({0, 1, 3})) if rows else "")
            + "".join(f'<p class="small">{esc(n[2:])}</p>' for key in ("weekly", "daily")
                      for n in D.retarget_notes((sc or {}).get(key) or []))
            + f'<p>次の決算: {esc(D.earnings_text(facts))}。地合い: {esc(o.get("overall") or "—")}（{esc(o.get("week") or "—")} 週）</p>')
    lead = "テクニカル分析の強気・基本・弱気の3つの見方と、それぞれの条件の価格。どれになるかの予想ではない。"
    return section("outlook", "04", "今後の見通し", lead, body)


def chart(facts: dict) -> str:
    parts = []
    for key, title in (("weekly_view", "週足"), ("daily_view", "日足")):
        view = facts["technical"].get(key) or {}
        parts.append(f"<h3>{title}</h3>" + (CT._chart(view) if view.get("ok") else '<p class="muted">本数が足りない。</p>'))
    return section("chart", "05", "チャート", "終値と移動平均、いちばん近い支持線・抵抗線、見つかったチャートパターンの線。",
                   "".join(parts))


def news(facts: dict) -> str:
    n = facts["news"]
    rows = [[esc(x["date"]), esc(x.get("source") or "開示"), esc(x["kind"]), esc(x["title"]), esc(x["summary"])]
            for x in n["items"]]
    body = (table(["日付", "出所", "種類", "見出し", "要旨"], rows, nowrap=frozenset({0, 1, 2})) if rows
            else '<p class="muted">この週の開示・報道は無い。</p>')
    note = f'<p class="small muted">取得元: {esc(n["source"])}（{esc(facts["week"]["start"])}〜{esc(n["until"])}）</p>'
    return section("news", "06", "開示・ニュース", "", body + note)


def render(template: str, facts: dict, parsed: dict) -> str:
    main = (summary(facts, parsed) + moves(facts, parsed) + trend(facts, parsed) + outlook(facts, parsed) + chart(facts)
            + news(facts) + DR.premise(facts, "07", "週次"))
    body = (masthead(facts) + "<main>" + main + "</main>"
            + f'<footer><div class="wrap"><p>{esc(DISCLAIMER)}</p><p>{esc(N.READING)}</p>'
              f'<p>作成日 {esc(facts["date"])}。トレンドの判定の規則の改定 {esc(facts["trend"]["version"])}</p></div></footer>')
    return Template(template).safe_substitute(
        title=esc(f"{facts['name']} 週次レポート {facts['week']['start']}"), body=body)
