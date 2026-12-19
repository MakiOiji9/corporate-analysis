"""日次レポートの「売買シナリオ（参考）」: scenarios and the prices an investor would watch, as conditions.

Pure functions; every price comes from the scripts, nothing is predicted or recommended.

  scenarios   the daily view's 強気・基本・弱気 (cr_tech_views: trigger / target / invalidation) with their
              confidence moved by the monthly report's short verdict (〜3ヶ月): 投資検討 raises 強気 one step and
              lowers 弱気 one step, 見送り the reverse, ウォッチ・判定保留 leave them; ordered by the adjusted
              confidence (the technical confidence is kept beside it). The hourly view's three scenarios follow
              as they are (a few days' moves; not weighted).
  not held    the monthly report's trading scenarios (cr_scenarios.build on cr_technicals and the valuation's
              flip prices): entry candidates with their stop, take-profit, downside / upside and reward-to-risk.
              Shown whatever the short verdict; when it is 見送り a note says so.
  held        the take-profit and stop levels of the same build, plus the hourly view's nearest support and
              resistance (the first lines a few days' move meets).
  reversal    the turn of the trend (tr_reversal.evaluate) shapes the daily scenarios and the candidates:
              from 転換の可能性が高い it moves 強気 / 弱気 one step the turn's way, added to the monthly verdict's step and
              kept within one step in all (決定: 合計で最大1段); from 初期の兆し the scenario in the turn's direction takes
              the 確認ライン as its trigger and the 否定ライン as its invalidation (tr_reversal.retarget); a turn upward
              adds a candidate at the 確認ライン, a turn downward adds the 確認ライン to a holder's exits, and every
              candidate's risks name the stage.
"""
from __future__ import annotations

import cr_judge as J
import cr_patterns as P
import cr_scenarios as SC
import tr_reversal as R

CONF = ("低", "中", "高")
SHIFT = {J.CONSIDER: {"bull": 1, "bear": -1}, J.PASS: {"bull": -1, "bear": 1}}
KEYS = ("bull", "base", "bear")
PASS_NOTE = ("月次の企業分析レポートの短期（〜3ヶ月）の判定は「見送り」。下の価格はチャートとバリュエーションから"
             "計算した参考の目安で、判定を変えるものではない")


def _shift(conf: str, step: int) -> str:
    i = CONF.index(conf) if conf in CONF else 0
    return CONF[max(0, min(len(CONF) - 1, i + step))]


def _rows(view: dict, verdict: str | None, reversal: dict | None = None, levels: list[dict] | None = None) -> list[dict]:
    """The view's 強気・基本・弱気 with the confidence moved by the monthly short verdict and the turn of the trend
    (one step at most in all), the scenario in the turn's direction re-triggered at the 確認ライン."""
    sc = ((view or {}).get("overall") or {}).get("scenarios") or {}
    monthly, turn = SHIFT.get(verdict, {}), R.shifts(reversal)
    out = []
    for key in KEYS:
        s = sc.get(key)
        if not s:
            continue
        step = max(-1, min(1, monthly.get(key, 0) + turn.get(key, 0)))
        conf = _shift(s["confidence"], step)
        row = {"key": key, "name": s["name"], "trigger": s.get("trigger"), "target": s.get("target"),
               "invalidation": s.get("invalidation"), "text": s["text"], "technical": s["confidence"],
               "confidence": conf, "moved": conf != s["confidence"]}
        out.append(R.retarget(row, reversal, levels))
    return sorted(out, key=lambda r: -CONF.index(r["confidence"]) if r["confidence"] in CONF else 0)


def scenario_rows(view: dict, reversal: dict | None, levels: list[dict] | None = None) -> list[dict]:
    """The weekly report's outlook: the same rows without the monthly verdict."""
    return _rows(view, None, reversal, levels) if (view or {}).get("ok") else []


def weight_text(verdict: str | None, reversal: dict | None) -> str:
    parts = [{J.CONSIDER: "月次の判定で強気の確度を1段階上げ、弱気を1段階下げた",
              J.PASS: "月次の判定で強気の確度を1段階下げ、弱気を1段階上げた"}.get(verdict, "")]
    parts.append(R.reason(reversal) or "")
    parts = [p for p in parts if p]
    if not parts:
        return "確度は変えていない（テクニカルのまま）"
    return "。".join(parts) + ("（合わせて1段階まで）" if len(parts) > 1 else "")


def _turn_risk(r: dict) -> str | None:
    if not r or not r.get("ok") or not r.get("base") or (r.get("level") or 0) < R.STAGES.index(R.EARLY):
        return None
    base, toward = R.WORD[r["base"]], R.WORD[r["toward"]]
    c, n = r.get("confirm"), r.get("negate")
    if r["stage"] == R.TURNED:
        tail = f"終値で {R.px(n['price'])}（{n['label']}）を{'割り込む' if r['toward'] == P.UP else '上抜ける'}と転換が崩れる" if n else ""
        return f"週足のトレンドが{base}から{toward}に変わったばかり（{r['since']} の週から）" + (f"。{tail}" if tail else "")
    move = "上抜ける" if r["toward"] == P.UP else "割り込む"
    tail = f"。確認ライン {R.px(c['price'])}（{c['label']}）を{move}までは{base}トレンドの扱い" if c else ""
    return f"{base}トレンドの途中だが、{R.SIDE[r['toward']]}への転換の兆し（{r['stage']}）がある{tail}"


def _with_turn(trade: dict, technicals: dict, flips: dict, context: dict, r: dict | None) -> dict:
    """The candidates and the holder's exits with the turn of the trend (see the module docstring)."""
    buys, exits = list(trade["buys"]), list(trade["holder"]["exit"])
    risk = _turn_risk(r)
    if risk:
        buys = [{**b, "risks": b["risks"] + [risk]} for b in buys]
    c = (r or {}).get("confirm")
    if c and (r.get("level") or 0) >= R.STAGES.index(R.EARLY):
        if r["toward"] == P.UP and c["price"] > (technicals or {}).get("current", c["price"]):
            b = SC.buy_at(technicals, flips, context, f"確認ライン（{c['label']}）を上抜けたら", c["price"],
                          f"転換の確認ライン（{c['label']}）。終値で上抜けたときの目安", "confirm")
            if b:
                buys.append(b)
        elif r["toward"] == P.DOWN:
            exits.append({"label": f"転換の確認ライン（{c['label']}）を割り込む", "price": c["price"]})
    return {**trade, "buys": buys, "holder": {**trade["holder"], "exit": exits}}


def _leading(rows: list[dict]) -> str | None:
    """The first scenario when it stands out (not 低, not tied with the second)."""
    if not rows or rows[0]["confidence"] == "低" or (len(rows) > 1 and rows[0]["confidence"] == rows[1]["confidence"]):
        return None
    return rows[0]["name"]


def _nearest(view: dict) -> dict:
    lv = (((view or {}).get("aspects") or {}).get("levels") or {}) if (view or {}).get("ok") else {}
    pick = lambda xs: {"price": xs[0]["price"], "labels": xs[0].get("labels") or []} if xs else None  # noqa: E731
    return {"support": pick(lv.get("supports") or []), "resistance": pick(lv.get("resistances") or [])}


def build(daily: dict, hourly: dict, technicals: dict, flips: dict | None, context: dict,
          short_verdict: str | None, reversal: dict | None = None) -> dict:
    """daily / hourly: cr_tech_views.view of each timeframe; technicals: cr_technicals.evaluate of the daily rows;
    flips: the valuation's flip_values; context: cr_scenarios' (outlook, week, review, trend); reversal:
    tr_reversal.evaluate of the daily rows (None: the scenarios as before it existed)."""
    levels = ((technicals or {}).get("levels") or {}).get("lines")
    daily_rows = _rows(daily, short_verdict, reversal, levels) if (daily or {}).get("ok") else []
    hourly_rows = _rows(hourly, None) if (hourly or {}).get("ok") else []
    trade = _with_turn(SC.build(technicals, flips or {}, context), technicals, flips or {}, context, reversal)
    return {
        "ok": bool(daily_rows or trade["ok"]), "short_verdict": short_verdict,
        "weight": weight_text(short_verdict, reversal),
        "reversal": (reversal or {}).get("stage"),
        "daily": daily_rows, "daily_leading": _leading(daily_rows),
        "hourly": hourly_rows, "hourly_leading": _leading(hourly_rows),
        "hourly_date": (hourly or {}).get("date"),
        "buys": trade["buys"], "rr_summary": SC.rr_summary(trade["buys"]),
        "pass_note": PASS_NOTE if short_verdict == J.PASS else "",
        "holder": {**trade["holder"], "hourly": _nearest(hourly)},
        "valuation": bool(flips),
    }
