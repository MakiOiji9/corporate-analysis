"""週次レポートの md（骨組み・材料の brief・書いた欄の読み取りと検証）。

The skeleton comes from .ai/templates/weekly-report/report.md: the header and the "- " lines of the week's moves, the
trend and the outlook are the script's (from facts.json); the writer fills only the FILL markers (3行まとめ, the reasons
of the moves, how to read the trend, next week's conditions). validate() checks that the script's lines are still
there in order, that every field is written within its length, and that no advice word or price forecast is used.
The helpers shared with the daily report come from dr_doc.
"""
from __future__ import annotations

from string import Template

import dr_doc as D
import outlook as O
import tr_reversal as RV
from an_fill import FILL_MARKER

SUMMARY_LINES, SUMMARY_LIMIT = 3, 70
MOVES_LINES, OUTLOOK_LINES, LINE_LIMIT = (2, 4), (2, 3), 100
TREND_LIMIT = 150
SECTIONS = {"summary": "3行まとめ", "moves": "動きの理由", "trend": "読み方", "outlook": "来週の見通し"}
_px = D._px


def _md(date: str) -> str:
    return f"{int(date[5:7])}/{int(date[8:10])}"


def _signed(v: float | None, unit: str = "%") -> str:
    return "—" if v is None else f"{v:+.1f}{unit}"


def _price_change(w: dict) -> str:
    if w.get("change") is None:
        return "前週末比 —"
    fmt = "{:+,.0f}" if abs(w["close"]) >= 100 else "{:+,.2f}"
    return f"前週末比 {fmt.format(w['change'])}（{w['change_pct']:+.1f}%）"


def _compare_text(c: dict) -> str:
    parts = []
    for key, diff in (("index", "vs_index"), ("sector", "vs_sector")):
        s = c.get(key)
        if not s:
            continue
        if s.get("change") is None:
            parts.append(f"{s['name']} 比較なし（系列は {s['asof']} まで）")
        else:
            parts.append(f"{s['name']} {s['change']:+.1f}%（差 {c[diff]:+.1f} ポイント）")
    return "・".join(parts) or "比較できる指数・業種の系列が無い"


def week_lines(review: dict) -> list[str]:
    if not review.get("ok"):
        return [f"- 週の値動きを出せなかった: {review.get('reason') or '理由不明'}"]
    w = review["week"]
    head = f"始値 {_px(w['open'])} → 終値 {_px(w['close'])}" if w.get("open") is not None else f"終値 {_px(w['close'])}"
    lines = [f"- 週の値動き: {head}（{_price_change(w)}）",
             f"- 週の高値・安値: {_px(w['high'])}（{_md(w['high_date'])}）・{_px(w['low'])}（{_md(w['low_date'])}）"
             + ("" if w.get("range_pct") is None else f"、値幅は安値の {w['range_pct']:.1f}%"),
             "- 出来高: " + ("週の合計は過去13週の平均の —" if w.get("volume_ratio") is None
                           else f"週の合計は過去13週の平均の {w['volume_ratio']:.2f} 倍"),
             f"- 市場・業種との比較: {_compare_text(review['compare'])}"]
    s = review.get("split")
    if s:
        lines.append(f"- 市場の動きで説明できる分: β {s['beta']:.2f} × 指数の騰落 = {s['market']:+.1f}%、"
                     f"それ以外 {s['own']:+.1f}%（過去1年の連動から計算した目安）")
    big = [d for d in review["days"] if d["big"]]
    lines.append("- 大きく動いた日: " + ("・".join(f"{_md(d['date'])}（{d['change_pct']:+.1f}%）" for d in big) if big
                                      else "なし（ふだんの値幅の2倍を超えた日は無い）"))
    events = review.get("patterns") or []
    lines.append("- チャートパターン: " + ("・".join(e["title"] for e in events) if events
                                       else "今週、新しく形成・完成・失敗したパターンは無い"))
    lines += [f"- 注記: {n}" for n in review.get("notes") or []]
    return lines


def trend_lines(trend: dict) -> list[str]:
    now = trend.get("now")
    if not now:
        return ["- 判定: 判定保留（株価の本数が足りない）"]
    lines = [f"- 判定: {now['label']}（確度 {now['confidence']}）"]
    for key in ("weekly", "daily"):
        t = trend.get(key)
        lines.append(f"- {t['label']}: {t['state']}（確度 {t['confidence']}）。{t['outlook']}" if t
                     else f"- {'週足' if key == 'weekly' else '日足'}: 本数が足りず判定しない")
    lines += [f"- 判定の決め方: {now['rule']}", f"- 前週から: {trend['change']['kind'] or '—'}。{trend['change']['text']}"]
    return lines


def reversal_lines(facts: dict) -> list[str]:
    """The turn of the trend (tr_reversal) under the trend lines; none in facts made before it."""
    rv = facts.get("reversal")
    if not rv:
        return []
    out = RV.summary_lines(rv["now"], rv.get("change"))
    return [ln.replace("転換の兆しの変化: ", "転換の兆しの変化（前週から）: ") for ln in out]


def outlook_lines(facts: dict) -> list[str]:
    lines = []
    sc = facts.get("scenarios")
    if sc:
        for key in ("weekly", "daily"):
            label = (facts["technical"].get(key) or {}).get("label") or key
            for s in sc.get(key) or []:
                lines.append(f"- {label}のシナリオ（{s['name']}、確度 {s['confidence']}）: {s['text']}")
        if not lines:
            lines.append("- シナリオ: 株価の本数が足りず出せない")
        lines += [f"- {label}の{n[2:]}" for key in ("weekly", "daily")
                  for label in [(facts["technical"].get(key) or {}).get("label") or key]
                  for n in D.retarget_notes(sc.get(key) or [])]
        o = facts.get("outlook") or {}
        return lines + [f"- 次の決算: {D.earnings_text(facts)}", f"- 地合い: {o.get('overall') or '—'}（{o.get('week') or '—'} 週）"]
    for key in ("weekly", "daily"):
        v = facts["technical"].get(key) or {}
        for s in v.get("scenarios") or []:
            lines.append(f"- {v['label']}のシナリオ（{s['name']}、確度 {s['confidence']}）: {s['text']}")
    if not lines:
        lines.append("- シナリオ: 株価の本数が足りず出せない")
    o = facts.get("outlook") or {}
    lines += [f"- 次の決算: {D.earnings_text(facts)}", f"- 地合い: {o.get('overall') or '—'}（{o.get('week') or '—'} 週）"]
    return lines


def render_skeleton(template: str, facts: dict, brief_rel: str) -> str:
    r = facts["review"]
    return Template(template).safe_substitute(
        company=facts["name"], start=facts["week"]["start"], end=facts["week"]["end"],
        days=(r.get("week") or {}).get("trading_days", 0) if r.get("ok") else 0, date=facts["date"],
        monthly=D.monthly_text(facts.get("monthly")), brief=brief_rel,
        week_lines="\n".join(week_lines(r)), trend_lines="\n".join(trend_lines(facts["trend"]) + reversal_lines(facts)),
        outlook_lines="\n".join(outlook_lines(facts)))


# ---------------------------------------------------------------- brief

def _day_rows(review: dict) -> list[list[object]]:
    return [[d["date"], _px(d.get("open")), _px(d["close"]), _signed(d["change_pct"]),
             "—" if d["volume_ratio"] is None else f"{d['volume_ratio']:.1f}", _signed(d["index_change"]),
             "大" if d["big"] else "", "・".join(d["news"]) or "—"] for d in review.get("days") or []]


def render_brief(facts: dict, md_rel: str) -> str:
    r, m = facts["review"], facts.get("monthly") or {}
    lines = [f"# 週次レポートの材料 — {facts['name']}", "", f"- 作成日: {facts['date']}",
             f"- 対象週: {facts['week']['start']}〜{facts['week']['end']}", f"- 書く md: {md_rel}", ""]
    if facts.get("warnings"):
        lines += ["## 注意", ""] + [f"- {w}" for w in facts["warnings"]] + [""]
    lines += ["## 週の値動き（md の「前週の値動き」と同じ）", ""] + week_lines(r) + [""]
    if r.get("ok"):
        lines += ["## 日ごとの動き", ""]
        lines += D._table(["日付", "始値", "終値", "前日比", "出来高（20日平均の倍率）", "指数の前日比", "大きく動いた日", "その日の開示・報道"],
                          _day_rows(r))
        lines += [""]
        for e in r.get("patterns") or []:
            lines.append(f"- パターン（{e['title']}）: {e['sentence']}")
        lines += [""]
    lines += [f"## 開示・ニュース（{facts['week']['start']}〜{facts['news']['until']}）", ""]
    if facts["news"]["items"]:
        lines += D._table(["日付", "出所", "種類", "見出し", "要旨"],
                          [[n["date"], n.get("source") or "開示", n["kind"], n["title"], n["summary"]] for n in facts["news"]["items"]])
        lines += ["", "- 出所の「開示」は会社の適時開示・SEC 提出書類、「報道」は日次レポートの web 検索で見つけた記事"]
    else:
        lines += ["- この週の開示・報道は無い"]
    if facts["news"].get("filled"):
        lines += [f"- 日次の開示・ニュースが無かった日（{'・'.join(facts['news']['filled'])}）の開示は、週次でスクリプトが取り直した（報道は含まない）"]
    lines += ["", "## トレンドの判定（md の「トレンドの判定」と同じ）", ""] + trend_lines(facts["trend"]) + reversal_lines(facts) + [""]
    lines += ["## 見通し（md の「今後の見通し」と同じ）", ""] + outlook_lines(facts) + [""]
    lines += ["## 前提（月次の企業分析レポート。引用するだけで判定し直さない）", ""]
    if m:
        lines += [f"- 月次レポート: {D.monthly_text(m)}。STEP 1 {m.get('step1')}・STEP 2 {m.get('step2')}・株価の妥当性 {m.get('step3')}", ""]
    lines += [D.WRITING_RULES, "",
              "- 書くのは md の FILL の欄だけ（3行まとめ・動きの理由・トレンドの読み方・来週の見通し）",
              "- 数字は上の表と行にあるものだけを使う。動きの理由は、上の日ごとの動き・開示・報道・比較の行から書き、無い理由を推測で補わない",
              "- 報道（出所が「報道」）は「〜と報じられた」と書き、会社が発表した事実として書かない",
              "- 見通しは条件として書く（「終値で X を上抜けると…」）。株価の予想・推奨は書かない",
              f"- 使わない言葉: {'・'.join(O.FORBIDDEN)}", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- read and check the written md

def _bullets(block: str) -> list[str]:
    return [ln.strip()[2:].strip() for ln in block.splitlines() if ln.strip().startswith("- ")]


def parse(text: str) -> dict:
    """{summary: [lines], moves: [lines], trend: text, outlook: [lines]} from a filled md."""
    trend = " ".join(ln.strip() for ln in D._section(text, SECTIONS["trend"]).splitlines()
                     if ln.strip() and not ln.strip().startswith("#"))
    return {"summary": _bullets(D._section(text, SECTIONS["summary"])),
            "moves": _bullets(D._section(text, SECTIONS["moves"])), "trend": trend,
            "outlook": _bullets(D._section(text, SECTIONS["outlook"]))}


def validate(text: str, skeleton: str, facts: dict, brief: str) -> tuple[list[str], list[str]]:
    """(issues that stop the build, warnings)."""
    issues, warnings = [], []
    left = [m.group(1) for m in FILL_MARKER.finditer(text)]
    if left:
        issues.append(f"FILL が残っている: {', '.join(left)}")
    missing = D._missing_in_order(D._fixed_lines(skeleton), text)
    issues += [f"スクリプトの行が変わっている・消えている（元に戻す）: {ln}" for ln in missing[:5]]
    p = parse(text)
    if len(p["summary"]) != SUMMARY_LINES:
        issues.append(f"3行まとめ: 「- 」の行がちょうど {SUMMARY_LINES} 行ではない（{len(p['summary'])} 行）")
    issues += [f"3行まとめ {i} 行目: {len(ln)}字（{SUMMARY_LIMIT}字以内）"
               for i, ln in enumerate(p["summary"], 1) if len(ln) > SUMMARY_LIMIT]
    for key, (lo, hi) in (("moves", MOVES_LINES), ("outlook", OUTLOOK_LINES)):
        label = SECTIONS[key]
        if not lo <= len(p[key]) <= hi:
            issues.append(f"{label}: 「- 」の行を{lo}〜{hi}行にする（{len(p[key])} 行）")
        warnings += [f"{label} {i} 行目: {len(ln)}字（目安 {LINE_LIMIT}字以内）"
                     for i, ln in enumerate(p[key], 1) if len(ln) > LINE_LIMIT]
    stage = ((facts.get("reversal") or {}).get("now") or {}).get("stage")
    if stage and stage != RV.NONE and not any(stage in ln for ln in p["summary"]):
        issues.append(f"3行まとめ: 転換の兆しの段階（{stage}）が無い（2行目に入れる）")
    if not p["trend"]:
        issues.append("読み方: 空")
    elif len(p["trend"]) > TREND_LIMIT:
        issues.append(f"読み方: {len(p['trend'])}字（{TREND_LIMIT}字以内）")
    written = {"3行まとめ": "\n".join(p["summary"]), "動きの理由": "\n".join(p["moves"]), "読み方": p["trend"],
               "来週の見通し": "\n".join(p["outlook"])}
    for label, body in written.items():
        issues += D._wording(label, body)
    known = D._numbers(brief) | D._numbers(skeleton)
    for label, body in written.items():
        unknown = sorted(D._numbers(body) - known)
        if unknown:
            warnings.append(f"{label}: brief に無い数字がある（書き写しの誤りでないか確かめる）: {', '.join(unknown)}")
    return issues, warnings
