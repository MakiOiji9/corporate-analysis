"""日次レポートの md（骨組み・材料の brief・書いた欄の読み取りと検証）。

The skeleton comes from .ai/templates/daily-report/report.md: the header and every point's heading, 根拠 and 条件
lines are the script's (from facts.json); the writer fills only the FILL markers (3行まとめ, one comment per point,
the disclosures, the trading scenarios' reading). validate() checks that the script's lines are still there in order, that every field is written
within its length, and that no advice word or price forecast is used.
"""
from __future__ import annotations

import re
from string import Template

import cr_technicals as T
import outlook as O
import tr_reversal as RV
from an_fill import FILL_MARKER

SUMMARY_LINES, SUMMARY_LIMIT = 3, 70
POINT_LIMIT, NEWS_LIMIT, NEWS_LINES = 150, 80, 3
STRATEGY_LIMIT = 150
STRATEGY_HEAD = "3. 売買シナリオ（参考）"
STRATEGY_HINT = ("1〜2文、{limit}字以内。brief「売買シナリオ」から、先頭のシナリオとそのきっかけの価格、保有している場合・"
                 "まだ保有していない場合にまず見る価格を、条件の形（「〜を下回ったら」「〜に近づいたら」）で書く。"
                 "表にある価格だけを使う。売買の推奨・株価の予想は書かない")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
POINT_HEAD = re.compile(r"^#### 注目(\d+) ", re.M)
SECTION_HEAD = re.compile(r"^#{2,4} ", re.M)
POINT_HINT = ("1〜2文、{limit}字以内。上の「条件」が満たされたら何を意味するか（流れが変わる・続く・崩れる）を、"
              "初心者に分かる言葉で書く。根拠の数字（価格）を1つ以上入れる。予想・推奨は書かない")
BIAS_WORD = {"up": "上向きの材料", "down": "下向きの材料", "flat": "向きは中立"}
NO_NEWS = "- 直近{days}日に新しい開示・ニュースは見当たらない"


def change_text(ind: dict) -> str:
    if ind.get("change") is None:
        return "前日比 —"
    return f"前日比 {ind['change']:+,.0f}（{ind['change_pct']:+.1f}%）" if abs(ind["close"]) >= 100 else \
        f"前日比 {ind['change']:+,.2f}（{ind['change_pct']:+.1f}%）"


def monthly_text(m: dict | None) -> str:
    if not m:
        return "なし"
    h = m.get("horizons") or {}
    words = "・".join(f"{label} {h[k]['verdict']}" for k, label in (("short", "短期"), ("mid", "中期"), ("long", "長期"))
                     if k in h)
    return f"{m['date']} 作成（{words}）"


def point_lines(p: dict) -> list[str]:
    """The script's lines of one point (heading, 種類, 根拠, 条件)."""
    kind = p["kind"] + (f"（{p['timeframe']}）" if p.get("timeframe") else "")
    lines = [f"#### 注目{p['no']} {p['title']}", "",
             f"- 種類: {kind}・{BIAS_WORD.get(p['bias'], p['bias'])}・注目度 {p['score']}"]
    lines += [f"- 根拠: {f}" for f in p["facts"]]
    lines += [f"- 条件: {c}" for c in p["conditions"]]
    return lines


def points_block(facts: dict) -> str:
    blocks = []
    for p in facts["watch"]["points"]:
        hint = POINT_HINT.format(limit=POINT_LIMIT)
        blocks.append("\n".join(point_lines(p) + ["", f"<!-- FILL:point_{p['no']} {hint} -->"]))
    return "\n\n".join(blocks) if blocks else "- 今日の注目ポイントは出せなかった（株価の本数が足りない）"


def strategy_block(facts: dict) -> str:
    """The script's lines of the trading scenarios section and the writer's FILL (none in facts made before it)."""
    st = facts.get("strategy")
    if not st:
        return "- 売買シナリオは出していない（この日次レポートを作ったときには無かった章）"
    lines = [f"- 前提: 月次の短期（〜3ヶ月）の判定 {st.get('short_verdict') or '—'}。{st['weight']}",
             f"- 先頭のシナリオ（日足）: {st.get('daily_leading') or '目立つものは無い'}",
             f"- 先頭のシナリオ（1時間足）: {st.get('hourly_leading') or '目立つものは無い'}"]
    return "\n".join(lines + ["", f"<!-- FILL:strategy {STRATEGY_HINT.format(limit=STRATEGY_LIMIT)} -->"])


def trend_text(facts: dict) -> str:
    """The daily and weekly trend in one line (the technical views)."""
    parts = []
    for key in ("daily", "weekly"):
        v = facts["technical"].get(key) or {}
        a = next((a for a in v.get("aspects") or [] if a["key"] == "trend"), None)
        parts.append(f"{v.get('label') or key} {a['state']}（確度 {a['confidence']}）" if a else f"{v.get('label') or key} 判定しない")
    return "・".join(parts)


def reversal_block(facts: dict) -> str:
    """The script's lines of 「トレンドと転換の兆し」 (fixed at the top every day; none in facts made before it)."""
    rv = facts.get("reversal")
    if not rv:
        return ""
    return "\n".join([f"- 今のトレンド: {trend_text(facts)}"] + RV.summary_lines(rv["now"], rv.get("change")))


REVERSAL_SECTION = "### トレンドと転換の兆し\n\n${reversal}\n\n"


def render_skeleton(template: str, facts: dict, brief_rel: str) -> str:
    ind = facts["indicators"]
    if not facts.get("reversal"):  # a draft prepared before the section existed keeps its old shape
        template = template.replace(REVERSAL_SECTION, "")
    return Template(template).safe_substitute(
        company=facts["name"], date=facts["date"], price_date=ind.get("date") or "—",
        change=change_text(ind), monthly=monthly_text(facts.get("monthly")), brief=brief_rel,
        points=points_block(facts), strategy=strategy_block(facts), reversal=reversal_block(facts))


def auto_fills(facts: dict) -> dict[str, str | None]:
    """The disclosures field when there is nothing new (the writer has nothing to add)."""
    return {"news": None if facts["news"]["recent"] else NO_NEWS.format(days=facts["news"]["days"])}


# ---------------------------------------------------------------- brief

WRITING_RULES = "## 書き方の規則"


def _table(header: list[str], rows: list[list[object]]) -> list[str]:
    cell = lambda v: "—" if v is None or v == "" else str(v).replace("|", "｜").replace("\n", " ")  # noqa: E731
    return (["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
            + ["| " + " | ".join(cell(v) for v in r) + " |" for r in rows])


def _px(v: float | None) -> str:
    return "—" if v is None else f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.2f}"


def _tech_lines(t: dict) -> list[str]:
    out = []
    for key in ("daily", "weekly", "hourly"):
        v = t.get(key) or {}
        if not v.get("ok"):
            out += [f"- {v.get('label') or key}: 本数が足りず判定しない", ""]
            continue
        asof = f"（{v['date']} の足まで。数日の短い動きを見るもので、日足より早く変わる）" if key == "hourly" else ""
        out += [f"### {v['label']}{asof}", "", f"- 総合: {v['headline']}"]
        out += [f"- {a['name']}: {a['state']}（確度 {a['confidence']}）。見立て: {a['outlook']}" for a in v["aspects"]]
        for s in v.get("scenarios") or []:
            out.append(f"- シナリオ（{s['name']}、確度 {s['confidence']}）: {s['text']}")
        out.append("")
    if t.get("alignment"):
        out += [f"- 日足と週足の関係: {t['alignment']}", ""]
    return out


def _scenario_table(rows: list[dict], weighted: bool) -> list[str]:
    head = ["シナリオ", "きっかけ", "目安", "崩れる条件", "確度"] + (["テクニカルだけの確度"] if weighted else [])
    return _table(head, [[r["name"], _px(r["trigger"]) if r["trigger"] is not None else "—",
                          _px(r["target"]) if r["target"] is not None else "—",
                          _px(r["invalidation"]) if r["invalidation"] is not None else "—", r["confidence"]]
                         + ([r["technical"]] if weighted else []) for r in rows])


def _lv(x: dict | None) -> str:
    return "—" if not x else f"{_px(x['price'])}（{x['label']}）"


def retarget_notes(rows: list[dict]) -> list[str]:
    """One line for each scenario whose trigger is the turn's 確認ライン (tr_reversal.retarget)."""
    return [f"- {r['name']}のきっかけ {_px(r['trigger'])} は、転換の確認ライン（{r.get('trigger_label')}）"
            for r in rows if r.get("retargeted")]


def strategy_lines(facts: dict) -> list[str]:
    st = facts.get("strategy")
    if not st:
        return []
    out = ["## 売買シナリオ（参考。スクリプトが計算したもの。md の「3. 売買シナリオ」に1〜2文を書く）", "",
           f"- 前提: 月次の短期（〜3ヶ月）の判定 {st.get('short_verdict') or '—'}。{st['weight']}", ""]
    if st["daily"]:
        out += ["### 日足のシナリオ（確度の高い順）", ""] + _scenario_table(st["daily"], True) + [""]
        out += retarget_notes(st["daily"]) + ([""] if retarget_notes(st["daily"]) else [])
    if st["hourly"]:
        out += [f"### 1時間足のシナリオ（{st.get('hourly_date') or '—'} の足まで。数日の動き。月次の判定では調整しない）", ""]
        out += _scenario_table(st["hourly"], False) + [""]
    out += ["### まだ保有していない場合（買いの候補の価格ごとの目安）", ""]
    if st.get("pass_note"):
        out += [f"- 注記: {st['pass_note']}", ""]
    if st["buys"]:
        out += _table(["候補の価格", "根拠", "損切りの目安", "下げ幅", "利益確定の目安", "上げ幅", "リスクリワード"],
                      [[_px(b["price"]), b["basis"], _lv(b["stop"]), f"{b['down']:+.1f}%", _lv(b["target1"]),
                        "—" if b["up1"] is None else f"{b['up1']:+.1f}%", "—" if b["rr"] is None else b["rr"]]
                       for b in st["buys"]])
        out += [""] + [f"- 注意点（{_px(b['price'])}）: {'／'.join(b['risks'])}" for b in st["buys"] if b["risks"]]
        if st.get("rr_summary"):
            out += [f"- {st['rr_summary']}"]
    else:
        out += ["- 株価の日数が足りず、候補の価格を計算できない"]
    if not st.get("valuation"):
        out += ["- バリュエーション分析が無いため、候補はチャートの価格だけ"]
    h = st["holder"]
    out += ["", "### 保有している場合", ""]
    out += [f"- 利益確定の目安: {'・'.join(_lv(x) for x in h['take']) or '—'}",
            f"- 損切りの目安: {'・'.join(_lv(x) for x in h['exit']) or '—'}"]
    hs, hr = h["hourly"]["support"], h["hourly"]["resistance"]
    out += [f"- 数日の動きで最初に見る線（1時間足）: 下の支持線 {_px(hs['price']) if hs else '—'}・"
            f"上の抵抗線 {_px(hr['price']) if hr else '—'}", ""]
    return out


def earnings_text(facts: dict) -> str:
    """The next earnings date from today's daily-news (with the days left), else the status.md trigger."""
    e = facts.get("earnings")
    if e:
        days = e.get("days")
        left = "" if days is None else ("（今日）" if days == 0 else f"（あと{days}日）")
        return f"{e.get('text') or e['date']}{left}"
    return facts.get("review_trigger") or "—"


def render_brief(facts: dict, md_rel: str) -> str:
    ind, m, o = facts["indicators"], facts.get("monthly") or {}, facts.get("outlook") or {}
    lines = [f"# 日次レポートの材料 — {facts['name']}", "",
             f"- 作成日: {facts['date']}", f"- 書く md: {md_rel}", ""]
    if facts.get("warnings"):
        lines += ["## 注意", ""] + [f"- {w}" for w in facts["warnings"]] + [""]
    lines += ["## 株価", ""]
    lines += _table(["項目", "値"], [
        ["終値の日付", ind.get("date")], ["終値", _px(ind.get("close"))], ["前日の終値", _px(ind.get("prev_close"))],
        ["前日比", change_text(ind).replace("前日比 ", "")],
        ["出来高（20日平均に対する倍率）", ind.get("volume_ratio")],
        ["25日線・75日線・200日線", " / ".join(_px(ind["ma"].get(k)) for k in ("25", "75", "200"))],
        ["RSI（14日）", ind.get("rsi")],
        ["ボリンジャーバンド（+2σ / −2σ）", " / ".join(_px((ind.get("band") or {}).get(k)) for k in ("upper", "lower"))],
        ["ATR（1日の平均的な値幅）", f"{_px(ind.get('atr'))}（株価の {ind.get('atr_pct')}%）"],
        ["52週高値・安値", f"{_px(ind.get('high_52w'))} / {_px(ind.get('low_52w'))}"]])
    lines += ["", "## トレンドと転換の兆し（md の「トレンドと転換の兆し」と同じ。段階はスクリプトが決めた。変えない）", ""]
    lines += reversal_block(facts).splitlines() + [""]
    lines += ["", "## テクニカルの状態", ""] + _tech_lines(facts["technical"])
    lines += ["## 今日の注目ポイント（スクリプトが選んだもの。md の各ポイントに1〜2文を書く）", ""]
    for p in facts["watch"]["points"]:
        lines += point_lines(p)[0:1] + point_lines(p)[2:] + [""]
    others = facts["watch"].get("others") or []
    if others:
        lines += ["### 選ばれなかった候補（参考。md には書かない）", ""] + [f"- {o['title']}（注目度 {o['score']}）" for o in others] + [""]
    lines += strategy_lines(facts)
    news = facts["news"]
    lines += [f"## 開示・ニュース（直近{news['days']}日）", ""]
    if news["recent"]:
        lines += _table(["日付", "出所", "種類", "見出し", "要旨"],
                        [[n["date"], n.get("source") or "開示", n["kind"], n["title"], n["summary"]] for n in news["recent"]])
        lines += ["", "- 出所の「開示」は会社の適時開示・SEC 提出書類、「報道」は web 検索で見つけた記事（確度は表の元のファイルを参照）"]
    else:
        lines += [f"- 直近{news['days']}日の開示・ニュースは無い（取得元: {news['source']}）"]
    lines += ["", "## 前提（月次の企業分析レポートと地合い。引用するだけで判定し直さない）", ""]
    if m:
        lines += [f"- 月次レポート: {monthly_text(m)}。STEP 1 {m.get('step1')}・STEP 2 {m.get('step2')}・"
                  f"株価の妥当性 {m.get('step3')}"]
    lines += [f"- 地合い: {o.get('overall') or '—'}（{o.get('week') or '—'} 週）", f"- 次の決算: {earnings_text(facts)}", ""]
    lines += [WRITING_RULES, "",
              "- 書くのは md の FILL の欄だけ（3行まとめ・各注目ポイントの1〜2文・開示・ニュース・売買シナリオの読み方）",
              "- 数字は上の表と注目ポイントの「根拠」「条件」にあるものだけを使う",
              "- 条件として書く（「終値で X を上抜けると…」「X を割り込むと…」）。株価の予想・推奨は書かない",
              f"- 使わない言葉: {'・'.join(O.FORBIDDEN)}", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- read and check the written md

def _section(text: str, title: str) -> str:
    m = re.search(rf"^#{{2,3}} {re.escape(title)}\s*$", text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = SECTION_HEAD.search(rest)
    return rest[:nxt.start()] if nxt else rest


def _written(block: str) -> str:
    """The writer's part of a block: lines that are not the script's "- " lines, headings or blank."""
    return "\n".join(line.strip() for line in block.splitlines()
                     if line.strip() and not line.lstrip().startswith(("- 種類:", "- 根拠:", "- 条件:", "#")))


def parse(text: str) -> dict:
    """{summary: [lines], points: {no: text}, news: [lines], strategy: text} from a filled md."""
    summary = [ln.strip()[2:].strip() for ln in _section(text, "3行まとめ").splitlines() if ln.strip().startswith("- ")]
    news = [ln.strip()[2:].strip() for ln in _section(text, "2. 開示・ニュース").splitlines() if ln.strip().startswith("- ")]
    points = {}
    heads = list(POINT_HEAD.finditer(text))
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else (SECTION_HEAD.search(text, h.end()) or re.search(r"\Z", text)).start()
        block = text[h.end():end]
        nl = block.find("\n")
        points[int(h.group(1))] = _written(block[nl + 1:] if nl >= 0 else "")
    strategy = "\n".join(ln.strip() for ln in _section(text, STRATEGY_HEAD).splitlines()
                         if ln.strip() and not ln.lstrip().startswith(("- ", "#", ">", "<!--")))
    return {"summary": summary, "points": points, "news": news, "strategy": strategy}


def _fixed_lines(skeleton: str) -> list[str]:
    return [ln for ln in skeleton.splitlines() if ln.strip() and not FILL_MARKER.search(ln)]


def _missing_in_order(lines: list[str], text: str) -> list[str]:
    have, i, missing = text.splitlines(), 0, []
    for line in lines:
        try:
            i = have.index(line, i) + 1
        except ValueError:
            missing.append(line)
    return missing


def _wording(label: str, text: str) -> list[str]:
    found = sorted({w for w in O.FORBIDDEN if w in text})
    issues = [f"{label}: 推奨・推測の表現が含まれる: {', '.join(found)}"] if found else []
    issues += [f"{label}: 株価の予想に読める表現: 「{m.group(0)}」" for m in O.PRICE_TARGET.finditer(text)]
    issues += [f"{label}: 株価の予想に読める表現: 「{m.group(0)}」" for m in T.FORECAST.finditer(text)]
    return issues


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER.findall(text) if len(n.replace(",", "").split(".")[0]) >= 3}


def validate(text: str, skeleton: str, facts: dict, brief: str) -> tuple[list[str], list[str]]:
    """(issues that stop the build, warnings)."""
    issues, warnings = [], []
    left = [m.group(1) for m in FILL_MARKER.finditer(text)]
    if left:
        issues.append(f"FILL が残っている: {', '.join(left)}")
    missing = _missing_in_order(_fixed_lines(skeleton), text)
    issues += [f"スクリプトの行が変わっている・消えている（元に戻す）: {ln}" for ln in missing[:5]]
    parsed = parse(text)
    if len(parsed["summary"]) != SUMMARY_LINES:
        issues.append(f"3行まとめ: 「- 」の行がちょうど {SUMMARY_LINES} 行ではない（{len(parsed['summary'])} 行）")
    for i, line in enumerate(parsed["summary"], 1):
        if len(line) > SUMMARY_LIMIT:
            issues.append(f"3行まとめ {i} 行目: {len(line)}字（{SUMMARY_LIMIT}字以内）")
    for p in facts["watch"]["points"]:
        body = parsed["points"].get(p["no"], "")
        if not body:
            issues.append(f"注目{p['no']}: 説明が空")
        elif len(body.replace("\n", "")) > POINT_LIMIT:
            issues.append(f"注目{p['no']}: {len(body.replace(chr(10), ''))}字（{POINT_LIMIT}字以内）")
    if not parsed["news"] or len(parsed["news"]) > NEWS_LINES:
        issues.append(f"開示・ニュース: 「- 」の行を1〜{NEWS_LINES}行にする（{len(parsed['news'])} 行）")
    for i, line in enumerate(parsed["news"], 1):
        if len(line) > NEWS_LIMIT:
            warnings.append(f"開示・ニュース {i} 行目: {len(line)}字（目安 {NEWS_LIMIT}字以内）")
    if facts.get("strategy"):
        body = parsed["strategy"].replace("\n", "")
        if not body:
            issues.append("売買シナリオ: 読み方の1〜2文が空")
        elif len(body) > STRATEGY_LIMIT:
            issues.append(f"売買シナリオ: {len(body)}字（{STRATEGY_LIMIT}字以内）")
    written = {"3行まとめ": "\n".join(parsed["summary"]), "開示・ニュース": "\n".join(parsed["news"]),
               "売買シナリオ": parsed["strategy"], **{f"注目{k}": v for k, v in parsed["points"].items()}}
    for label, body in written.items():
        issues += _wording(label, body)
    known = _numbers(brief) | _numbers(skeleton)
    for label, body in written.items():
        unknown = sorted(_numbers(body) - known)
        if unknown:
            warnings.append(f"{label}: brief に無い数字がある（書き写しの誤りでないか確かめる）: {', '.join(unknown)}")
    return issues, warnings
