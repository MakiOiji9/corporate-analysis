"""トレンド転換の兆し: the daily and weekly signs that the current trend is turning, in four stages.

Pure functions over the daily price rows (cr_prices.load, oldest first). Shared by the weekly report (section 3 and the
outlook) and the daily report (the fixed line, a point to watch and the trading scenarios). Not scored: the company
report's horizons do not use it (決定: 点数には入れない).

The trend being challenged (基準のトレンド) is the weekly trend (cr_tech_views.trend on the weekly bars):
  - weekly up / down now, and the same for the last TURN_WEEKS weeks or more: that direction
  - weekly up / down now after the opposite direction within the last TURN_WEEKS weeks: stage 転換 (the old direction
    is named with the new one and the week it turned)
  - weekly flat now: the last up / down weekly trend within LOOKBACK_WEEKS weeks, and the flat weekly trend itself is
    one sign (週足のトレンドが横ばいに変わった)
  - no up / down weekly trend in that window (or too few weekly bars: then the daily trend): no stage
    (兆しなし, はっきりしたトレンドが無い)

Signs against the trend, on the daily and the weekly bars each (points; a group counts at most GROUP_CAP per timeframe):
  構造     the close beyond the latest swing high (in a down trend; swing low in an up trend) 3;
           the lows rising (highs falling) 1
  移動平均  the close beyond the mid line (75日線 / 26週線) 2; the short line (25日線 / 13週線) turning 1;
           a golden (dead) cross of the short over the mid line within the cross window 2
  パターン  a pattern the other way 完成 3 / 形成中 1 (cr_patterns; the best one)
  勢い     a divergence (cr_tech_views._divergence) 1; the MACD crossing its signal line the other way within RECENT bars 1
  出来高   within RECENT bars, a move the other way of BIG_MOVE_ATR ATRs or more on VOLUME_RATIO × the 20-bar volume 1
Stages: 兆しなし under EARLY_POINTS; 初期の兆し from EARLY_POINTS; 転換の可能性が高い from LIKELY_POINTS with a strong
sign (構造 or a completed pattern, either timeframe); 転換 as above.

Hold (決定: 下がるのは遅く): a stage goes up at once and goes down only after HOLD_DAYS trading days in a row below
it (evaluate; raw is one day alone).

Lines: 確認ライン = the nearest of the 26週線 and the weekly swing high (low) still beyond the close: closing beyond it
would confirm the turn. 否定ライン = the daily swing low (high) the move started from: closing beyond it the signs are
gone. For 転換 the 否定ライン is the 26週線 when the close is on the new side. Conditions, not forecasts.

The scenarios (日次の売買シナリオ・週次の見通し) use the result: shifts() moves the confidence of the scenario in the
turn's direction one step up and the other one down from 転換の可能性が高い; retarget() puts the 確認ライン in as the
trigger (and the 否定ライン as the invalidation) of the scenario in the turn's direction from 初期の兆し.
"""
from __future__ import annotations

import cr_patterns as P
import cr_technicals as T
import cr_tech_views as V

VERSION = "1"
NONE, EARLY, LIKELY, TURNED = "兆しなし", "初期の兆し", "転換の可能性が高い", "転換"
STAGES = (NONE, EARLY, LIKELY, TURNED)
LOOKBACK_WEEKS = 26
TURN_WEEKS = 4
EARLY_POINTS, LIKELY_POINTS = 2, 5
STRONG, MID, WEAK = 3, 2, 1
GROUP_CAP = 3
HOLD_DAYS = 3        # a stage goes down only after this many trading days in a row below it
HOLD_WINDOW = 40     # trading days replayed to find the held stage
RECENT = {P.DAILY: 5, P.WEEKLY: 2}
SHORT_TURN = {P.DAILY: 5, P.WEEKLY: 2}   # bars over which the short line's slope is read
VOLUME_RATIO, BIG_MOVE_ATR, VOLUME_BASE = 1.5, 1.5, 20
FLAT_POINTS = MID
STRUCTURE, MAS, PATTERN, MOMENTUM, VOLUME, WEEKLY_FLAT = "構造", "移動平均", "パターン", "勢い", "出来高", "週足のトレンド"
WORD = {P.UP: "上昇", P.DOWN: "下降"}
SIDE = {P.UP: "上向き", P.DOWN: "下向き"}
OPP = {P.UP: P.DOWN, P.DOWN: P.UP}


def px(v: float | None) -> str:
    return "—" if v is None else P.px(v)


def _sign(d: str) -> int:
    return 1 if d == P.UP else -1


def _pivots(closes: list[float], tf: str) -> list[dict]:
    return P.zigzag(closes, P.CONFIG[tf]["zig"] * 0.7)


def _settled(piv: list[dict], n: int) -> list[dict]:
    """Pivots before the last bar (the zigzag's last pivot can sit on the newest bar, not yet a turn)."""
    return [q for q in piv if q["i"] < n - 1]


def _weekly_directions(weeks: list[dict]) -> list[tuple[str, str | None]]:
    """[(date, direction)] of the weekly trend at each of the last LOOKBACK_WEEKS + 1 weekly bars (oldest first)."""
    out = []
    for k in range(max(1, len(weeks) - LOOKBACK_WEEKS), len(weeks) + 1):
        part = weeks[:k]
        a = V.trend(part, P.WEEKLY, _pivots([w["close"] for w in part], P.WEEKLY))
        out.append((part[-1]["date"], a["direction"]))
    return out


def base_trend(rows: list[dict]) -> dict:
    """{base, now, turned_from, since, source, note}: the trend being challenged (see the module docstring)."""
    weeks = P.weekly(rows)
    dirs = [(d, x) for d, x in _weekly_directions(weeks) if x is not None]
    if not dirs:
        a = V.trend(rows, P.DAILY, _pivots([r["close"] for r in rows], P.DAILY)) if len(rows) >= V.MIN_ROWS else {}
        d = a.get("direction")
        if d in (P.UP, P.DOWN):
            return {"base": d, "now": d, "turned_from": None, "since": None, "source": "日足",
                    "note": "週足の本数が足りないため、日足のトレンドを基準にした"}
        return {"base": None, "now": d, "turned_from": None, "since": None, "source": "日足",
                "note": "週足の本数が足りず、日足にもはっきりしたトレンドが無い"}
    now = dirs[-1][1]
    if now in (P.UP, P.DOWN):
        run = 0
        for _, x in reversed(dirs):
            if x != now:
                break
            run += 1
        before = next((x for _, x in reversed(dirs[:len(dirs) - run]) if x in (P.UP, P.DOWN)), None)
        if run <= TURN_WEEKS and before == OPP[now]:
            return {"base": before, "now": now, "turned_from": before, "since": dirs[len(dirs) - run][0],
                    "source": "週足", "note": None}
        return {"base": now, "now": now, "turned_from": None, "since": None, "source": "週足", "note": None}
    last = next((x for _, x in reversed(dirs) if x in (P.UP, P.DOWN)), None)
    if last is None:
        return {"base": None, "now": now, "turned_from": None, "since": None, "source": "週足",
                "note": f"直近{LOOKBACK_WEEKS}週に週足のはっきりしたトレンドが無い"}
    return {"base": last, "now": now, "turned_from": None, "since": None, "source": "週足", "note": None}


# ---------------------------------------------------------------- signs

def _sig(tf: str, group: str, points: int, text: str, strong: bool = False) -> dict:
    return {"timeframe": P.LABEL[tf], "group": group, "points": points, "text": text, "strong": strong}


def signs(rows: list[dict], tf: str, toward: str, patterns: list[dict] | None = None) -> list[dict]:
    """The signs on one timeframe's bars that the price is turning `toward` (P.UP / P.DOWN)."""
    if len(rows) < V.MIN_ROWS:
        return []
    s = _sign(toward)
    closes, dates = [r["close"] for r in rows], [r["date"] for r in rows]
    close, n, unit = closes[-1], len(rows), V.UNIT[tf]
    piv = _settled(_pivots(closes, tf), n)
    out: list[dict] = []
    # 構造
    ext = [q for q in piv if q["kind"] == ("H" if s > 0 else "L")]
    other = [q for q in piv if q["kind"] == ("L" if s > 0 else "H")]
    if ext and s * (close - ext[-1]["price"]) > 0:
        word = "戻り高値" if s > 0 else "押し安値"
        out.append(_sig(tf, STRUCTURE, STRONG, f"終値 {px(close)} が直近の{word} {px(ext[-1]['price'])}"
                        f"（{dates[ext[-1]['i']]}）を{'上抜けた' if s > 0 else '割り込んだ'}", True))
    elif len(other) >= 2 and s * (other[-1]["price"] - other[-2]["price"]) > 0:
        out.append(_sig(tf, STRUCTURE, WEAK, f"{'安値' if s > 0 else '高値'}が{'切り上がった' if s > 0 else '切り下がった'}"
                        f"（{px(other[-2]['price'])} → {px(other[-1]['price'])}）"))
    # 移動平均
    a, b, _ = V.MA[tf]
    ma_a, ma_b = T.sma(closes, a), T.sma(closes, b)
    if ma_b[-1] is not None and s * (close - ma_b[-1]) > 0:
        out.append(_sig(tf, MAS, MID, f"終値が{b}{unit}線 {px(ma_b[-1])} の{'上' if s > 0 else '下'}にある"))
    k = SHORT_TURN[tf]
    if len(ma_a) > 2 * k and None not in (ma_a[-1], ma_a[-1 - k], ma_a[-1 - 2 * k]):
        if s * (ma_a[-1] - ma_a[-1 - k]) > 0 and s * (ma_a[-1 - k] - ma_a[-1 - 2 * k]) <= 0:
            out.append(_sig(tf, MAS, WEAK, f"{a}{unit}線が{SIDE[toward]}に変わった"))
    cross = T.last_cross(ma_a, ma_b, dates, V.CROSS[tf])
    if cross and (cross["kind"] == "golden") == (s > 0):
        out.append(_sig(tf, MAS, MID, f"{a}{unit}線が{b}{unit}線を{'上抜けた（ゴールデンクロス' if s > 0 else '下抜けた（デッドクロス'}、"
                        f"{cross['date']}）"))
    # パターン
    pats = P.detect(rows, tf) if patterns is None else patterns
    mine = [p for p in pats if p["bias"] == toward and p["status"] != P.FAILED]
    done = next((p for p in mine if p["status"] == P.DONE), None)
    if done:
        out.append(_sig(tf, PATTERN, STRONG, f"{done['name']}が完成した（{P.BIAS_WORD[toward]}につながる形）", True))
    elif mine:
        out.append(_sig(tf, PATTERN, WEAK, f"{mine[0]['name']}を形成中（{P.BIAS_WORD[toward]}につながる形。まだ成立していない）"))
    # 勢い
    if V._divergence(closes, T.rsi(closes), piv) == s:
        out.append(_sig(tf, MOMENTUM, WEAK, "ダイバージェンス（" + ("株価は安値を切り下げたが RSI は切り下げていない）" if s > 0
                                                         else "株価は高値を切り上げたが RSI は切り上げていない）")))
    line, signal, _ = T.macd(closes)
    mc = T.last_cross(line, signal, dates, RECENT[tf])
    if mc and (mc["kind"] == "golden") == (s > 0):
        out.append(_sig(tf, MOMENTUM, WEAK, f"MACD がシグナル線を{'上抜けた' if s > 0 else '下抜けた'}（{mc['date']}）"))
    # 出来高
    atr = T.atr(rows)
    if atr:
        for i in range(n - 1, max(VOLUME_BASE, n - RECENT[tf]) - 1, -1):
            base = [r.get("volume") or 0 for r in rows[i - VOLUME_BASE:i]]
            avg = sum(base) / len(base) if base else 0
            vol = rows[i].get("volume") or 0
            move = closes[i] - closes[i - 1]
            if avg and s * move >= BIG_MOVE_ATR * atr and vol >= VOLUME_RATIO * avg:
                out.append(_sig(tf, VOLUME, WEAK, f"{dates[i]} に{'大きく上げた' if s > 0 else '大きく下げた'}"
                                f"（{move / closes[i - 1]:+.1%}）日の出来高が{VOLUME_BASE}{unit}平均の {vol / avg:.1f} 倍"))
                break
    return out


def _total(items: list[dict]) -> int:
    groups: dict[tuple, int] = {}
    for x in items:
        key = (x["timeframe"], x["group"])
        groups[key] = min(GROUP_CAP, groups.get(key, 0) + x["points"])
    return sum(groups.values())


# ---------------------------------------------------------------- lines

def _line(label: str, price: float | None) -> dict | None:
    return None if price is None else {"label": label, "price": round(price, 2)}


def lines(rows: list[dict], base: str, stage: str) -> tuple[dict | None, dict | None]:
    """(確認ライン, 否定ライン) for a turn away from `base` (see the module docstring)."""
    toward = OPP[base]
    s = _sign(toward)
    close = rows[-1]["close"]
    weeks = P.weekly(rows)
    wcl = [w["close"] for w in weeks]
    mid_n = V.MA[P.WEEKLY][1]
    mid = T.sma(wcl, mid_n)[-1] if len(wcl) >= mid_n else None
    wpiv = _settled(_pivots(wcl, P.WEEKLY), len(weeks))
    wext = [q for q in wpiv if q["kind"] == ("H" if s > 0 else "L")]
    dcl = [r["close"] for r in rows]
    dpiv = _settled(_pivots(dcl, P.DAILY), len(rows))
    dstart = [q for q in dpiv if q["kind"] == ("L" if s > 0 else "H")]
    mid_label = f"{mid_n}週線"
    if stage == TURNED:
        if mid is not None and s * (close - mid) > 0:
            return None, _line(mid_label, mid)
        return None, _line("直近の安値" if s > 0 else "直近の高値", dstart[-1]["price"]) if dstart else None
    beyond = [x for x in ((mid_label, mid), ("週足の" + ("戻り高値" if s > 0 else "押し安値"), wext[-1]["price"] if wext else None))
              if x[1] is not None and s * (x[1] - close) > 0]
    confirm = min(beyond, key=lambda x: abs(x[1] - close)) if beyond else None
    neg = next((q for q in reversed(dstart) if s * (close - q["price"]) > 0), None)
    return (_line(*confirm) if confirm else None,
            _line("直近の安値" if s > 0 else "直近の高値", neg["price"]) if neg else None)


# ---------------------------------------------------------------- evaluate

def raw(rows: list[dict], patterns: dict | None = None) -> dict:
    """The stage of one day without the hold (see evaluate).
    {ok, version, stage, level, base, toward, turned_from, since, points, signs, confirm, negate, text, note}.
    patterns: {"daily": [...], "weekly": [...]} already found (cr_tech_views.view's patterns), else detected here."""
    if len(rows) < V.MIN_ROWS:
        return {"ok": False, "version": VERSION, "stage": None, "level": None, "text": "株価の本数が足りず、転換の兆しは判定しない"}
    bt = base_trend(rows)
    base = bt["base"]
    out = {"ok": True, "version": VERSION, "base": base, "toward": OPP.get(base), "turned_from": bt["turned_from"],
           "since": bt["since"], "source": bt["source"], "note": bt["note"], "signs": [], "points": 0,
           "confirm": None, "negate": None}
    if base is None:
        return {**out, "stage": NONE, "level": 0, "text": f"{NONE}（{bt['note']}）"}
    toward = OPP[base]
    pats = patterns or {}
    items = signs(rows, P.DAILY, toward, pats.get("daily"))
    weeks = P.weekly(rows)
    items += signs(weeks, P.WEEKLY, toward, pats.get("weekly"))
    if bt["source"] == "週足" and bt["now"] == P.FLAT:
        items.append(_sig(P.WEEKLY, WEEKLY_FLAT, FLAT_POINTS, f"週足のトレンドが{WORD[base]}から横ばい（もみ合い）に変わった"))
    points = _total(items)
    if bt["turned_from"]:
        stage = TURNED
    elif points >= LIKELY_POINTS and any(x["strong"] for x in items):
        stage = LIKELY
    elif points >= EARLY_POINTS:
        stage = EARLY
    else:
        stage = NONE
    confirm, negate = lines(rows, base, stage)
    if stage == TURNED:
        text = f"{TURNED}（週足のトレンドが{WORD[base]}から{WORD[toward]}に変わった。{bt['since']} の週から）"
    else:
        text = f"{stage}（{WORD[base]}トレンドに対して、{SIDE[toward]}への転換の材料 {points}点）"
    return {**out, "stage": stage, "level": STAGES.index(stage), "signs": items, "points": points,
            "confirm": confirm, "negate": negate, "text": text}


def evaluate(rows: list[dict], patterns: dict | None = None) -> dict:
    """The stage with the hold (決定: 下がるのは遅く): a stage goes up on the day its conditions are met, and goes
    down only after HOLD_DAYS trading days in a row below it (then to the highest of those days). A change of the
    trend being challenged starts over. The signs, the points and the lines are always today's; held says the stage
    is kept although today's signs are fewer."""
    today = raw(rows, patterns)
    if not today.get("ok") or not today.get("base"):
        return {**today, "held": False, "raw_stage": today.get("stage")}
    start = max(V.MIN_ROWS, len(rows) - HOLD_WINDOW)
    days = [raw(rows[:k]) for k in range(start, len(rows))] + [today]
    level, below = None, []
    for d in days:
        if not d.get("ok") or d.get("base") != today["base"]:
            level, below = None, []
            continue
        if level is None or d["level"] >= level:
            level, below = d["level"], []
            continue
        below.append(d["level"])
        if len(below) >= HOLD_DAYS:
            level, below = max(below), []
    held = level is not None and level > today["level"]
    if not held:
        return {**today, "held": False, "raw_stage": today["stage"]}
    stage = STAGES[level]
    text = (f"{stage}（{WORD[today['base']]}トレンドに対して。今日の材料は {today['points']}点で「{today['stage']}」の水準だが、"
            f"{HOLD_DAYS}営業日続くまで段階を下げない。あと{HOLD_DAYS - len(below)}営業日）")
    out = {**today, "stage": stage, "level": level, "held": True, "raw_stage": today["stage"], "text": text,
           "hold_left": HOLD_DAYS - len(below)}
    if stage != TURNED:
        out["confirm"], out["negate"] = lines(rows, today["base"], stage)
    return out


def condition_lines(r: dict) -> list[str]:
    """The conditions to watch, from the 確認ライン and the 否定ライン."""
    if not r.get("ok") or not r.get("base"):
        return []
    toward = r["toward"]
    up = toward == P.UP
    out = []
    if r.get("confirm"):
        c = r["confirm"]
        out.append(f"終値で {px(c['price'])}（{c['label']}）を{'上抜ける' if up else '割り込む'}と、{WORD[r['base']]}トレンドからの転換の確認になる")
    elif r["stage"] != TURNED and r["stage"] != NONE:
        out.append(f"確認ライン（26週線・週足の{'戻り高値' if up else '押し安値'}）はすでに{'上抜けている' if up else '割り込んでいる'}。"
                   f"週足のトレンドが{WORD[toward]}に変わると転換になる")
    if r.get("negate"):
        n = r["negate"]
        what = "転換が崩れる" if r["stage"] == TURNED else "転換の兆しは消える"
        out.append(f"終値で {px(n['price'])}（{n['label']}）を{'割り込む' if up else '上抜ける'}と、{what}")
    return out


def change(prev: dict | None, now: dict) -> dict:
    """{kind: 上がった / 下がった / 変わらない / None, text, raised: bool} between two evaluations."""
    if not prev or not prev.get("ok") or not now.get("ok"):
        return {"kind": None, "text": "前回の判定が無いため、変化は示さない", "raised": False}
    head = f"{prev['stage']} → {now['stage']}"
    if prev.get("base") != now.get("base") and now["stage"] != TURNED:
        return {"kind": "基準が変わった", "text": f"{head}（基準のトレンドが変わった）", "raised": False}
    if now["level"] > prev["level"]:
        return {"kind": "上がった", "text": f"{head}（段階が上がった）", "raised": True}
    if now["level"] < prev["level"]:
        return {"kind": "下がった", "text": f"{head}（段階が下がった）", "raised": False}
    return {"kind": "変わらない", "text": f"{head}（変わらない）", "raised": False}


def summary_lines(r: dict, ch: dict | None = None) -> list[str]:
    """The script's lines shown in the reports (stage, signs, lines, change)."""
    if not r.get("ok"):
        return [f"- 転換の兆し: {r.get('text')}"]
    lines_ = [f"- 転換の兆し: {r['text']}"]
    if r.get("signs"):
        lines_.append("- 転換の材料: " + "・".join(f"{x['timeframe']}の{x['text']}" for x in r["signs"]))
    lines_ += [f"- 転換の条件: {c}" for c in condition_lines(r)]
    if ch and ch.get("kind"):
        lines_.append(f"- 転換の兆しの変化: {ch['text']}")
    return lines_


# ---------------------------------------------------------------- scenarios

def shifts(r: dict | None) -> dict[str, int]:
    """{bull, bear}: ±1 from 転換の可能性が高い (the turn's direction up, the other down), else {}."""
    if not r or not r.get("ok") or (r.get("level") or 0) < STAGES.index(LIKELY) or not r.get("toward"):
        return {}
    return {"bull": 1, "bear": -1} if r["toward"] == P.UP else {"bull": -1, "bear": 1}


def reason(r: dict | None) -> str | None:
    s = shifts(r)
    if not s:
        return None
    up, down = ("強気", "弱気") if r["toward"] == P.UP else ("弱気", "強気")
    return f"転換の兆し（{r['stage']}）で{up}の確度を1段階上げ、{down}を1段階下げた"


def retarget(row: dict, r: dict | None, levels: list[dict] | None = None) -> dict:
    """A scenario row ({key, trigger, target, invalidation, text}) with the 確認ライン as its trigger, when it is the
    scenario in the turn's direction and the stage is 初期の兆し or above with a 確認ライン; otherwise the row as is.
    levels: every price line low to high (cr_technicals levels.lines) for a target beyond the 確認ライン."""
    if not r or not r.get("ok") or not r.get("confirm") or (r.get("level") or 0) < STAGES.index(EARLY):
        return row
    up = r["toward"] == P.UP
    if row.get("key") != ("bull" if up else "bear"):
        return row
    s = 1 if up else -1
    c = r["confirm"]["price"]
    target = row.get("target")
    if target is None or s * (target - c) <= c * 0.01:
        name = r["confirm"]["label"]  # the same line computed another way (130日 vs 26 weekly closes) is not a target
        beyond = [x["price"] for x in (levels or []) if s * (x["price"] - c) > c * 0.01 and name not in x["label"]]
        target = (min(beyond) if up else max(beyond)) if beyond else None
    neg = (r.get("negate") or {}).get("price", row.get("invalidation"))
    move = "上抜ける" if up else "割り込む"
    text = f"終値で {px(c)}（{r['confirm']['label']}）を{move}と、{WORD[r['base']]}トレンドからの転換の確認になる形。"
    text += f"目安は {px(target)}。" if target is not None else ""
    if neg is not None:
        text += f"終値で {px(neg)} を{'割り込む' if up else '上抜ける'}と、この見方は崩れる。"
    return {**row, "trigger": c, "target": target, "invalidation": neg, "text": text, "retargeted": True,
            "trigger_label": r["confirm"]["label"]}
