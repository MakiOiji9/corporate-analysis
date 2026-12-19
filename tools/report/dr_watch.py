"""日次レポートの「今日の注目ポイント」: the chart and the latest disclosures -> a few points to watch today.

Pure functions. Inputs are the daily price rows (cr_prices.load, oldest first), the saved technical analysis
(analysis/technical/technical.json, cr_tech_cache; its "hourly" key, when given, is the 1-hour view of
cr_tech_views.view(rows, HOURLY) that daily_report.py adds) and the disclosures (news_table.load rows). Each rule below makes
candidate points with a score (注目度, 0-100) from fixed constants; the highest MAX_POINTS at or above MIN_SCORE are
shown (at least one: when nothing reaches MIN_SCORE, the range between the nearest support and resistance).

  水準          the nearest resistance / support (technical.json) within NEAR_ATR × ATR of the close; the hourly
                view's (1時間足) too, HOURLY_PENALTY lower, unless a daily level on the same side is within
                SAME_LEVEL_ATR × ATR of it
  高値・安値     a new 60-day / 52-week high or low, or the 52-week extreme within one ATR
  移動平均       the close crossed the 25・75・200-day line today; the 25-day line about to cross (or just crossed)
                the 75-day line (golden / dead cross)
  チャートパターン a forming pattern near its trigger line (三尊・ダブルトップ…), a pattern just completed (its target
                and failure line), a failed one; daily, weekly (WEEKLY_PENALTY lower) and hourly (HOURLY_PENALTY lower)
  勢い          RSI(14) at or beyond 70 / 30; the close outside the Bollinger band; the band squeezed
  値動き・出来高  a day's move of BIG_MOVE_ATR × ATR or more; volume VOLUME_SPIKE × its 20-day average or more
  開示・報道      disclosures (and the press the writer found, scored lower) dated within NEWS_DAYS days of the close
  決算発表       the next scheduled earnings date within EARNINGS_DAYS days of the report date
  トレンド転換    the turn of the trend (tr_reversal): the stage raised since the day before (REVERSAL_RAISED; 転換
                REVERSAL_TURNED), else a stage of 転換の可能性が高い or 転換 (REVERSAL_HIGH) or 初期の兆し
                (REVERSAL_EARLY, under MIN_SCORE: the fixed line at the top shows it anyway); +REVERSAL_NEAR when the
                close is within NEAR_ATR ATRs of the 確認ライン

Every point carries the facts it stands on and the conditions to watch ("終値で X を上抜けると…"). They are conditions,
not forecasts or advice; the writer only adds one or two sentences on what each condition would mean.
"""
from __future__ import annotations

import datetime as dt

import cr_patterns as P
import cr_technicals as T
import tr_reversal as RV

VERSION = "1"
MAX_POINTS, MIN_SCORE = 5, 50
MAX_NEWS_POINTS = 2
NEAR_ATR = 1.5            # a level within this many ATRs of the close is in play today
PATTERN_NEAR_ATR = 2.0    # a forming pattern's trigger within this many ATRs
MA_DAYS = (25, 75, 200)
MA_CROSS_SCORE = {25: 55, 75: 62, 200: 70}
CROSS_GAP = 0.015         # the 25- and 75-day lines within 1.5% of the price and closing in
CROSS_LOOKBACK = 5        # ... compared with this many days ago; a cross this recent counts as 発生
RECENT_DAYS, YEAR_DAYS = 60, 250
VOLUME_DAYS, VOLUME_SPIKE = 20, 2.0
BIG_MOVE_ATR = 2.0
SQUEEZE_PCT = 10.0        # band width in the lowest 10% of the last year
NEWS_DAYS = 3
NEWS_SCORE = {"業績修正": 85, "決算": 80, "配当・自社株": 72, "M&A・提携": 72, "その他": 60}
WEB_SCORE_CAP = 60        # press found by a web search: below the company's own disclosures
EARNINGS_DAYS = ((0, 90), (3, 80), (10, 66), (14, 52))  # (days until, score): the first bound the gap fits
RANGE_SCORE = 30
REVERSAL_TURNED, REVERSAL_RAISED, REVERSAL_HIGH, REVERSAL_EARLY, REVERSAL_NEAR = 92, 86, 62, 45, 8
MAX_REVERSAL_FACTS = 4
WEEKLY_PENALTY = 5        # a weekly pattern scores this much below the same daily one
HOURLY_PENALTY = 10       # an hourly level or pattern scores this much below the same daily one (shorter-lived)
SAME_LEVEL_ATR = 0.25     # an hourly level this close to a daily level on the same side repeats it (dropped)

LEVEL, HIGHLOW, MA, PATTERN, MOMENTUM, MOVE, NEWS, EARNINGS = ("水準", "高値・安値", "移動平均", "チャートパターン", "勢い",
                                                              "値動き・出来高", "開示・ニュース", "決算発表")
REVERSAL = "トレンド転換"
UP, DOWN, FLAT = P.UP, P.DOWN, P.FLAT


def px(v: float | None) -> str:
    return "—" if v is None else P.px(v)


def _point(key: str, kind: str, title: str, bias: str, score: float, facts: list[str], conditions: list[str],
           timeframe: str | None = "日足", prices: dict | None = None) -> dict:
    return {"key": key, "kind": kind, "timeframe": timeframe, "title": title, "bias": bias,
            "score": int(round(max(0.0, min(100.0, score)))), "facts": facts, "conditions": conditions,
            "prices": prices or {}}


# ---------------------------------------------------------------- indicators

def indicators(rows: list[dict]) -> dict:
    """The numbers the points and the report show, at the last row (None where there are too few rows)."""
    if not rows:
        return {"ok": False}
    closes = [r["close"] for r in rows]
    close = closes[-1]
    prev = closes[-2] if len(closes) >= 2 else None
    mas = {n: T.sma(closes, n) for n in MA_DAYS}
    upper, lower = T.bollinger(closes)
    rsi = T.rsi(closes)
    vols = [r.get("volume") for r in rows]
    base = [v for v in vols[-VOLUME_DAYS - 1:-1] if v]
    ratio = vols[-1] / (sum(base) / len(base)) if vols[-1] and base else None
    year = closes[-YEAR_DAYS:]
    band = None
    if upper[-1] is not None and upper[-1] != lower[-1]:
        band = {"upper": round(upper[-1], 2), "lower": round(lower[-1], 2),
                "percent_b": round((close - lower[-1]) / (upper[-1] - lower[-1]) * 100, 1)}
    a = T.atr(rows)
    return {
        "ok": True, "date": rows[-1]["date"], "close": close, "prev_close": prev,
        "prev_date": rows[-2]["date"] if len(rows) >= 2 else None,
        "change": None if prev is None else round(close - prev, 2),
        "change_pct": None if not prev else round((close / prev - 1) * 100, 2),
        "volume": vols[-1], "volume_ratio": None if ratio is None else round(ratio, 2),
        "ma": {str(n): (None if mas[n][-1] is None else round(mas[n][-1], 2)) for n in MA_DAYS},
        "rsi": None if rsi[-1] is None else round(rsi[-1], 1),
        "band": band, "atr": None if a is None else round(a, 2),
        "atr_pct": None if not a else round(a / close * 100, 2),
        "high_52w": max(year), "low_52w": min(year),
    }


# ---------------------------------------------------------------- rules

def _level_text(item: dict) -> str:
    labels = "・".join(item.get("labels") or [])
    return f"{px(item['price'])}（{labels}）" if labels else px(item["price"])


def level_points(close: float, atr: float, levels: dict, label: str = "日足", penalty: float = 0,
                 skip: dict | None = None) -> list[dict]:
    """The nearest resistance above and support below, when within NEAR_ATR ATRs; plus the range (fallback, daily
    only). label / penalty: the timeframe (日足, or 1時間足 scored `penalty` lower, keys level_hourly_*); skip:
    the daily levels ({resistances, supports}) an hourly level repeats when within SAME_LEVEL_ATR ATRs."""
    res, sup = levels.get("resistances") or [], levels.get("supports") or []
    daily = label == "日足"
    key, tag = ("level", "") if daily else ("level_hourly", f"{label}の")
    skip = skip or {}

    def repeats(price: float, side: str) -> bool:
        return any(abs(price - x["price"]) <= SAME_LEVEL_ATR * atr for x in (skip.get(side) or [])[:1])

    out = []
    if res:
        r = res[0]
        d = (r["price"] - close) / atr
        if 0 <= d <= NEAR_ATR and not repeats(r["price"], "resistances"):
            nxt = f"{tag}次の抵抗線 {_level_text(res[1])}が目安になる" if len(res) > 1 else "上の目安は直近の高値になる"
            conds = [f"終値で {px(r['price'])} を上抜けると、{nxt}",
                     f"{px(r['price'])} の手前で押し戻されると、" +
                     (f"{tag}支持線 {px(sup[0]['price'])} までの範囲で動く形が続く" if sup else "上値の重さが確かめられる")]
            score = 55 + 25 * (1 - d / NEAR_ATR) + 5 * min(2, len(r.get("labels") or []) - 1) - penalty
            out.append(_point(f"{key}_resistance", LEVEL, f"{tag}抵抗線 {px(r['price'])} を上抜けるか", UP, score,
                              [f"終値 {px(close)}、{tag}上の抵抗線 {_level_text(r)}まで {(r['price'] / close - 1):+.1%}"
                               f"（1日の平均的な値幅 ATR {px(atr)} の {d:.1f} 倍）"], conds,
                              timeframe=label, prices={"抵抗線": r["price"]}))
    if sup:
        s = sup[0]
        d = (close - s["price"]) / atr
        if 0 <= d <= NEAR_ATR and not repeats(s["price"], "supports"):
            nxt = f"{tag}次の支持線 {_level_text(sup[1])}が目安になる" if len(sup) > 1 else "下の目安は直近の安値になる"
            conds = [f"終値で {px(s['price'])} を割り込むと、{nxt}",
                     f"{px(s['price'])} の上で踏みとどまれば、支持線として働いていることが確かめられる"]
            score = 55 + 25 * (1 - d / NEAR_ATR) + 5 * min(2, len(s.get("labels") or []) - 1) - penalty
            out.append(_point(f"{key}_support", LEVEL, f"{tag}支持線 {px(s['price'])} を守れるか", DOWN, score,
                              [f"終値 {px(close)}、{tag}下の支持線 {_level_text(s)}まで {(s['price'] / close - 1):+.1%}"
                               f"（ATR {px(atr)} の {d:.1f} 倍）"], conds, timeframe=label,
                              prices={"支持線": s["price"]}))
    if daily and res and sup:
        r, s = res[0]["price"], sup[0]["price"]
        out.append(_point("level_range", LEVEL, f"支持線 {px(s)} と抵抗線 {px(r)} のどちらに向かうか", FLAT, RANGE_SCORE,
                          [f"終値 {px(close)} は、支持線 {_level_text(sup[0])} と抵抗線 {_level_text(res[0])} の間"],
                          [f"終値で {px(r)} を上抜けるか、{px(s)} を割り込むまでは、この範囲の中の動きと見る"],
                          prices={"支持線": s, "抵抗線": r}))
    return out


def high_low_points(closes: list[float], atr: float) -> list[dict]:
    """New 60-day / 52-week highs and lows (against the days before today), or the 52-week extreme within one ATR."""
    if len(closes) < RECENT_DAYS + 1:
        return []
    close, before = closes[-1], closes[:-1]
    year, recent = before[-(YEAR_DAYS - 1):], before[-RECENT_DAYS:]
    out = []
    if close > max(year):
        out.append(_point("high_52w", HIGHLOW, "52週高値の更新が続くか", UP, 72,
                          [f"終値 {px(close)} はこれまでの52週高値 {px(max(year))} を上回った"],
                          [f"終値で {px(max(year))} を上回って推移すれば、上値を抑える過去の水準が少ない状態が続く",
                           f"{px(max(year))} を割り込んで戻ると、高値更新は一時的だったことになる"], prices={"52週高値": max(year)}))
    elif close < min(year):
        out.append(_point("low_52w", HIGHLOW, "52週安値の更新が続くか", DOWN, 72,
                          [f"終値 {px(close)} はこれまでの52週安値 {px(min(year))} を下回った"],
                          [f"終値で {px(min(year))} を下回って推移すれば、下げの流れが続いていることになる",
                           f"{px(min(year))} の上に戻れば、安値更新は一時的だったことになる"], prices={"52週安値": min(year)}))
    elif close > max(recent):
        out.append(_point("high_60d", HIGHLOW, f"直近{RECENT_DAYS}日の高値を更新", UP, 62,
                          [f"終値 {px(close)} は直近{RECENT_DAYS}日の高値 {px(max(recent))} を上回った"],
                          [f"終値で {px(max(recent))} の上を保てるかが、上抜けが定着するかの目安"], prices={"直近高値": max(recent)}))
    elif close < min(recent):
        out.append(_point("low_60d", HIGHLOW, f"直近{RECENT_DAYS}日の安値を更新", DOWN, 62,
                          [f"終値 {px(close)} は直近{RECENT_DAYS}日の安値 {px(min(recent))} を下回った"],
                          [f"終値で {px(min(recent))} の上に戻れるかが、下抜けが続くかの目安"], prices={"直近安値": min(recent)}))
    else:
        top, bottom = max(year), min(year)
        if (top - close) / atr <= 1:
            out.append(_point("near_high_52w", HIGHLOW, f"52週高値 {px(top)} に迫る", UP, 55,
                              [f"終値 {px(close)}、52週高値 {px(top)} まで {(top / close - 1):+.1%}"],
                              [f"終値で {px(top)} を上抜けると52週高値の更新になる"], prices={"52週高値": top}))
        elif (close - bottom) / atr <= 1:
            out.append(_point("near_low_52w", HIGHLOW, f"52週安値 {px(bottom)} に近づく", DOWN, 55,
                              [f"終値 {px(close)}、52週安値 {px(bottom)} まで {(bottom / close - 1):+.1%}"],
                              [f"終値で {px(bottom)} を割り込むと52週安値の更新になる"], prices={"52週安値": bottom}))
    return out


def ma_points(closes: list[float], dates: list[str]) -> list[dict]:
    """The close crossing a moving average today, and the 25 / 75-day golden or dead cross (near or just made)."""
    out = []
    mas = {n: T.sma(closes, n) for n in MA_DAYS}
    if len(closes) >= 2:
        close, prev = closes[-1], closes[-2]
        for n in MA_DAYS:
            now, before = mas[n][-1], mas[n][-2]
            if now is None or before is None:
                continue
            if prev <= before and close > now:
                out.append(_point(f"ma{n}_up", MA, f"{n}日線 {px(now)} を上抜けた", UP, MA_CROSS_SCORE[n],
                                  [f"前日の終値 {px(prev)} は {n}日線の下、今日の終値 {px(close)} は上"],
                                  [f"次の日以降も終値で {px(now)} を上回り続ければ、上抜けが定着したと見られる",
                                   f"すぐに {px(now)} の下へ戻ると、だましの上抜けになる"], prices={f"{n}日線": now}))
            elif prev >= before and close < now:
                out.append(_point(f"ma{n}_down", MA, f"{n}日線 {px(now)} を割り込んだ", DOWN, MA_CROSS_SCORE[n],
                                  [f"前日の終値 {px(prev)} は {n}日線の上、今日の終値 {px(close)} は下"],
                                  [f"次の日以降も終値で {px(now)} を下回り続ければ、割り込みが定着したと見られる",
                                   f"すぐに {px(now)} の上へ戻ると、だましの割り込みになる"], prices={f"{n}日線": now}))
    fast, slow = mas[25], mas[75]
    if len(closes) > CROSS_LOOKBACK and None not in (fast[-1], slow[-1], fast[-1 - CROSS_LOOKBACK], slow[-1 - CROSS_LOOKBACK]):
        gap = (fast[-1] - slow[-1]) / closes[-1]
        recent = [(fast[i] - slow[i]) for i in range(-1 - CROSS_LOOKBACK, 0)]
        crossed = next((i for i in range(1, len(recent)) if recent[i - 1] * recent[i] < 0), None)
        if crossed is not None:
            up = recent[-1] > 0
            day = dates[len(dates) - len(recent) + crossed]
            name = "ゴールデンクロス" if up else "デッドクロス"
            out.append(_point("ma_cross", MA, f"{name}（25日線が75日線を{'上' if up else '下'}抜け）が発生", UP if up else DOWN, 64,
                              [f"{day} に25日線と75日線が交差した（25日線 {px(fast[-1])}、75日線 {px(slow[-1])}）"],
                              [f"終値が75日線 {px(slow[-1])} の{'上' if up else '下'}にある間は、交差の向きの流れが続いていると見る"],
                              prices={"25日線": fast[-1], "75日線": slow[-1]}))
        elif abs(gap) <= CROSS_GAP and abs(fast[-1] - slow[-1]) < abs(fast[-1 - CROSS_LOOKBACK] - slow[-1 - CROSS_LOOKBACK]):
            up = gap < 0  # the 25-day line is below and closing in
            name = "ゴールデンクロス" if up else "デッドクロス"
            out.append(_point("ma_cross_near", MA, f"{name}が近い（25日線と75日線の差 {abs(gap):.1%}）", UP if up else DOWN, 58,
                              [f"25日線 {px(fast[-1])}・75日線 {px(slow[-1])}。差は{CROSS_LOOKBACK}日前より縮んでいる"],
                              [f"25日線が75日線を{'上' if up else '下'}抜ければ{name}になる。抜けずに離れていけば、今の並びが続く"],
                              prices={"25日線": fast[-1], "75日線": slow[-1]}))
    return out


def _distance_atr(close: float, price: float | None, atr: float) -> float | None:
    return None if price is None else abs(close - price) / atr


def pattern_points(close: float, atr: float, tech: dict) -> list[dict]:
    """Forming patterns near their trigger, completed ones (target / failure line), failed ones; daily, weekly and
    hourly (the distances are in daily ATRs: how far today's move has to go)."""
    out = []
    for key, penalty in (("daily", 0), ("weekly", WEEKLY_PENALTY), ("hourly", HOURLY_PENALTY)):
        view = tech.get(key) or {}
        if not view.get("ok"):
            continue
        label = view.get("label") or P.LABEL[key]
        for p in (view.get("patterns") or {}).get("patterns") or []:
            name, status, bias = p["name"], p["status"], p.get("bias") or FLAT
            trigger, target, inv = p.get("trigger"), p.get("target"), p.get("invalidation")
            facts = [f"{label}: {p['sentence']}"]
            h = p.get("history") or {}
            if h.get("n"):
                facts.append(f"この銘柄の過去 {h['n']} 回で、{h['after']}{h['unit']}後に想定の向きへ進んだのは "
                             f"{h['hit_rate']:.0%}" + ("（件数が少ない参考値）" if h.get("ref") else ""))
            prices = {k: v for k, v in (("成立の線", trigger), ("目標", target), ("失敗の線", inv)) if v is not None}
            pkey = f"pattern_{key}_{p['key']}"
            if status == P.FORMING and trigger is not None:
                d = _distance_atr(close, trigger, atr)
                side = "割り込む" if bias == DOWN else "上抜ける"
                score = (60 + 20 * max(0.0, 1 - d / PATTERN_NEAR_ATR) if d <= PATTERN_NEAR_ATR * 1.5 else 45) - penalty
                conds = [f"終値で {px(trigger)} を{side}と{name}が成立する" + (f"（形の上の目安は {px(target)}）" if target else "")]
                if inv is not None:
                    conds.append(f"終値で {px(inv)} を{'上抜ける' if bias == DOWN else '割り込む'}と、このかたちは当てはまらなくなる")
                out.append(_point(pkey, PATTERN, f"{name}が成立するか（{label}、{px(trigger)} を{side}と成立）", bias, score,
                                  facts + [f"成立の線 {px(trigger)} まで {(trigger / close - 1):+.1%}（ATR の {d:.1f} 倍）"],
                                  conds, timeframe=label, prices=prices))
            elif status == P.DONE:
                d = _distance_atr(close, inv, atr)
                near = d is not None and d <= 1
                score = 65 - penalty + (10 if near else 0)
                title = (f"{name}（{label}）の失敗の線 {px(inv)} に近い" if near
                         else f"{name}（{label}）が完成。目標 {px(target)} へ向かうか" if target is not None
                         else f"{name}（{label}）が完成")
                conds = []
                if target is not None:
                    conds.append(f"形の上の目安は {px(target)}（予想ではなく、かたちから計算した値）")
                if inv is not None:
                    conds.append(f"終値で {px(inv)} を{'上抜ける' if bias == DOWN else '割り込む'}と、完成したかたちは失敗になる")
                out.append(_point(pkey, PATTERN, title, bias, score, facts, conds, timeframe=label, prices=prices))
            elif status == P.FAILED:
                opposite = UP if bias == DOWN else DOWN if bias == UP else FLAT
                out.append(_point(pkey, PATTERN, f"{name}（{label}）は失敗", opposite, 45 - penalty, facts,
                                  ["かたちが崩れた向きへの動きが続くかを見る"], timeframe=label, prices=prices))
    return out


def momentum_points(closes: list[float], ind: dict) -> list[dict]:
    out = []
    r = ind.get("rsi")
    if r is not None and r >= T.RSI_HIGH:
        out.append(_point("rsi_high", MOMENTUM, f"RSI {r:.0f} の買われすぎ圏。過熱が冷めるか", DOWN, 52 + min(10, r - T.RSI_HIGH),
                          [f"RSI（14日）{r:.1f}。{T.RSI_HIGH:.0f} 以上は買われすぎの目安"],
                          [f"RSI が {T.RSI_HIGH:.0f} を下回ると、勢いが一服したことになる",
                           "強い上昇の途中では、買われすぎのまま上がり続けることもある"]))
    elif r is not None and r <= T.RSI_LOW:
        out.append(_point("rsi_low", MOMENTUM, f"RSI {r:.0f} の売られすぎ圏。戻りが出るか", UP, 52 + min(10, T.RSI_LOW - r),
                          [f"RSI（14日）{r:.1f}。{T.RSI_LOW:.0f} 以下は売られすぎの目安"],
                          [f"RSI が {T.RSI_LOW:.0f} を上回ると、下げの勢いが一服したことになる",
                           "強い下落の途中では、売られすぎのまま下がり続けることもある"]))
    band, close = ind.get("band"), closes[-1]
    if band and close > band["upper"]:
        out.append(_point("band_upper", MOMENTUM, "ボリンジャーバンドの上限（+2σ）を上回った", UP, 55,
                          [f"終値 {px(close)} はバンドの上限 {px(band['upper'])} の上"],
                          ["上限の外にとどまり続ければ強い上昇（バンドウォーク）、内側に戻れば行き過ぎの戻しと見る"],
                          prices={"バンド上限": band["upper"]}))
    elif band and close < band["lower"]:
        out.append(_point("band_lower", MOMENTUM, "ボリンジャーバンドの下限（−2σ）を下回った", DOWN, 55,
                          [f"終値 {px(close)} はバンドの下限 {px(band['lower'])} の下"],
                          ["下限の外にとどまり続ければ強い下落、内側に戻れば行き過ぎの戻しと見る"],
                          prices={"バンド下限": band["lower"]}))
    upper, lower = T.bollinger(closes)
    mid = T.sma(closes, T.BB_DAYS)
    widths = [(u - lo) / m for u, lo, m in zip(upper, lower, mid) if u is not None and m]
    hist = widths[-YEAR_DAYS:]
    if len(hist) >= 100:
        pct = sum(w <= widths[-1] for w in hist) / len(hist) * 100
        if pct <= SQUEEZE_PCT and band:
            out.append(_point("squeeze", MOMENTUM, "値動きの幅が縮んでいる（スクイーズ）。どちらに放れるか", FLAT, 56,
                              [f"ボリンジャーバンドの幅は直近1年の下位 {pct:.0f}%"],
                              [f"終値でバンドの上限 {px(band['upper'])} を上抜けるか、下限 {px(band['lower'])} を割り込むかで、"
                               "放れる向きが分かる"], prices={"バンド上限": band["upper"], "バンド下限": band["lower"]}))
    return out


def move_points(rows: list[dict], ind: dict) -> list[dict]:
    out = []
    if len(rows) < T.ATR_DAYS + 3:
        return out
    prev_atr = T.atr(rows[:-1])
    change = ind.get("change")
    if prev_atr and change is not None and abs(change) >= BIG_MOVE_ATR * prev_atr:
        up = change > 0
        out.append(_point("big_move", MOVE, f"前日比 {ind['change_pct']:+.1f}% の大きな値動き", UP if up else DOWN,
                          60 + min(15, (abs(change) / prev_atr - BIG_MOVE_ATR) * 5),
                          [f"前日比 {change:+,.0f}（{ind['change_pct']:+.1f}%）。ふだんの1日の値幅（ATR {px(prev_atr)}）の "
                           f"{abs(change) / prev_atr:.1f} 倍"],
                          [f"次の日以降に今日の{'上げ' if up else '下げ'}を打ち消すかどうかで、動きが続くかを見る"]))
    ratio = ind.get("volume_ratio")
    if ratio is not None and ratio >= VOLUME_SPIKE:
        bias = UP if (change or 0) > 0 else DOWN if (change or 0) < 0 else FLAT
        out.append(_point("volume_spike", MOVE, f"出来高が急増（{VOLUME_DAYS}日平均の {ratio:.1f} 倍）", bias,
                          58 + min(12, (ratio - VOLUME_SPIKE) * 4),
                          [f"今日の出来高は直前{VOLUME_DAYS}日の平均の {ratio:.1f} 倍。値動きは前日比 "
                           + ("—" if change is None else f"{ind['change_pct']:+.1f}%")],
                          ["出来高を伴った動きは、伴わない動きより続きやすいとされる。次の日以降の出来高と値動きを見る"]))
    return out


def news_points(news: list[dict], asof: str, days: int = NEWS_DAYS) -> list[dict]:
    """Disclosures dated within `days` days before the close date (or after it), most important first."""
    since = (dt.date.fromisoformat(asof) - dt.timedelta(days=days)).isoformat()
    recent = [n for n in news if n["date"] >= since]
    recent.sort(key=lambda n: n["date"], reverse=True)
    recent.sort(key=lambda n: -_news_score(n))  # stable: the newest first within a score
    out = []
    for i, n in enumerate(recent[:MAX_NEWS_POINTS]):
        web = n.get("source") == "報道"
        facts = [f"{n['date']} {n['kind']}（{'報道' if web else '会社の開示'}）: {n['title']}"] + \
            ([n["summary"]] if n.get("summary") else [])
        out.append(_point(f"news_{i + 1}", NEWS, f"{'報道' if web else '開示'}: {n['title']}", FLAT, _news_score(n), facts,
                          [f"{'報道' if web else '開示'}の内容が今日の値動きと出来高にどう表れるかを見る"], timeframe=None))
    return out


def _news_score(n: dict) -> int:
    score = NEWS_SCORE.get(n["kind"], 60)
    return min(score, WEB_SCORE_CAP) if n.get("source") == "報道" else score


def earnings_points(earnings: dict | None, today: str) -> list[dict]:
    """The next scheduled earnings release, when it is EARNINGS_DAYS[-1][0] days away or less."""
    if not earnings or not earnings.get("date"):
        return []
    days = (dt.date.fromisoformat(earnings["date"]) - dt.date.fromisoformat(today)).days
    score = next((s for bound, s in EARNINGS_DAYS if 0 <= days <= bound), None)
    if score is None:
        return []
    when = "今日" if days == 0 else f"{days}日後"
    return [_point("earnings", EARNINGS, f"決算発表（{earnings['date']}、{when}）", FLAT, score,
                   [f"次の決算発表予定日: {earnings.get('text') or earnings['date']}"],
                   ["決算の前後は値動きが大きくなりやすい。発表の内容（業績・会社の予想の修正）と、その後の値動きが"
                    "注目ポイントの水準を超えるかを見る"], timeframe=None, prices={})]


# ---------------------------------------------------------------- selection

def reversal_points(close: float, atr: float, rev: dict | None, change: dict | None) -> list[dict]:
    """The turn of the trend as a point to watch (see the module docstring)."""
    if not rev or not rev.get("ok") or not rev.get("base") or rev["stage"] == RV.NONE:
        return []
    raised = bool((change or {}).get("raised"))
    base, toward = RV.WORD[rev["base"]], RV.WORD[rev["toward"]]
    if rev["stage"] == RV.TURNED:
        title = f"週足のトレンドが{base}から{toward}に転換" + ("（今日判定が変わった）" if raised else f"（{rev['since']} の週から）")
        score = REVERSAL_TURNED if raised else REVERSAL_HIGH
    else:
        title = (f"{base}トレンドの転換の兆しが「{rev['stage']}」に上がった" if raised
                 else f"{base}トレンドの転換の兆し「{rev['stage']}」が続く")
        score = REVERSAL_RAISED if raised else REVERSAL_HIGH if rev["stage"] == RV.LIKELY else REVERSAL_EARLY
    c = rev.get("confirm")
    if c and atr and abs(c["price"] - close) <= NEAR_ATR * atr:
        score += REVERSAL_NEAR
    facts = [f"{x['timeframe']}: {x['text']}" for x in rev.get("signs") or []][:MAX_REVERSAL_FACTS]
    if change and change.get("kind"):
        facts.append(f"前日から: {change['text']}")
    prices = {k: v["price"] for k, v in (("確認ライン", c), ("否定ライン", rev.get("negate"))) if v}
    return [_point("reversal", REVERSAL, title, rev["toward"], score, facts, RV.condition_lines(rev),
                   timeframe="日足・週足", prices=prices)]


def select(candidates: list[dict], limit: int = MAX_POINTS, floor: int = MIN_SCORE) -> list[dict]:
    """The highest-scoring points at or above floor (ties: the order the rules made them), numbered from 1.
    When none reaches floor, the single best candidate (the range between the levels, usually)."""
    ranked = sorted(enumerate(candidates), key=lambda x: (-x[1]["score"], x[0]))
    chosen = [c for _, c in ranked if c["score"] >= floor][:limit]
    if not chosen and ranked:
        chosen = [ranked[0][1]]
    if any(c["key"] == "level_range" for c in chosen) and any(c["key"].startswith("level_") and c["key"] != "level_range"
                                                              for c in chosen):
        chosen = [c for c in chosen if c["key"] != "level_range"]  # the range repeats the nearer level's point
    return [{**c, "no": i + 1} for i, c in enumerate(chosen)]


def evaluate(rows: list[dict], tech: dict | None, news: list[dict], earnings: dict | None = None,
             today: str | None = None, reversal: dict | None = None, reversal_change: dict | None = None) -> dict:
    """The indicators and today's points to watch. ok is False when there are too few rows for an ATR.
    earnings: {date, text} of the next scheduled release (news_daily.latest_earnings); today: the report date;
    reversal / reversal_change: tr_reversal.evaluate of today and tr_reversal.change from the day before."""
    ind = indicators(rows)
    if not ind.get("ok") or not ind.get("atr"):
        return {"version": VERSION, "ok": False, "reason": "日々の株価が足りない（ATR を出せない）", "indicators": ind,
                "points": [], "candidates": 0, "others": []}
    closes, dates = [r["close"] for r in rows], [r["date"] for r in rows]
    close, atr = closes[-1], ind["atr"]
    daily = (tech or {}).get("daily") or {}
    levels = ((daily.get("aspects") or {}).get("levels") or {}) if daily.get("ok") else {}
    hourly = (tech or {}).get("hourly") or {}
    hourly_levels = ((hourly.get("aspects") or {}).get("levels") or {}) if hourly.get("ok") else {}
    candidates = (level_points(close, atr, levels)
                  + level_points(close, atr, hourly_levels, P.LABEL[P.HOURLY], HOURLY_PENALTY, levels)
                  + high_low_points(closes, atr) + ma_points(closes, dates)
                  + pattern_points(close, atr, tech or {}) + momentum_points(closes, ind) + move_points(rows, ind)
                  + news_points(news, ind["date"]) + earnings_points(earnings, today or ind["date"])
                  + reversal_points(close, atr, reversal, reversal_change))
    points = select(candidates)
    chosen = {p["key"] for p in points}
    others = sorted((c for c in candidates if c["key"] not in chosen), key=lambda c: -c["score"])[:MAX_POINTS]
    return {"version": VERSION, "ok": True, "indicators": ind, "points": points, "candidates": len(candidates),
            "others": [{k: c[k] for k in ("key", "title", "score")} for c in others]}
