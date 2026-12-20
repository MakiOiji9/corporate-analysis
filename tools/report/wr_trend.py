"""The trend of one stock for the weekly report: up / sideways / down with a confidence, and the change from the
week before. Pure functions over the technical analysis (cr_tech_cache.analyze) as of this week and as of last week.

The weekly trend decides the direction; the daily trend moves the confidence one step (決定: 週足が主、日足で確度を調整):
  週足 上向き   日足 上向き → 上昇（確度 +1）   日足 横ばい → 上昇   日足 下向き → 上昇の中の調整（確度 −1）
  週足 下向き   日足 下向き → 下降（確度 +1）   日足 横ばい → 下降   日足 上向き → 下降の中の戻り（確度 −1）
  週足 横ばい   日足 上向き → もみ合い（日足は上向き）  日足 下向き → もみ合い（日足は下向き）  日足 横ばい → もみ合い
The confidence starts from the weekly trend's own (cr_tech_views: 低 / 中 / 高) and stays within 低〜高. When the weekly
view has too few bars, the daily trend alone gives the direction with the confidence 低.
Change from last week: 継続 (same direction and label), 継続（中身が変化） (same direction, another label: e.g. 上昇 →
上昇の中の調整), 転換の兆し (same direction, the turn of the trend at 初期の兆し or 転換の可能性が高い: tr_reversal),
転換 (another direction).
"""
from __future__ import annotations

import cr_patterns as P
import tr_reversal as RV

VERSION = "2"  # 2: 前週からの変化に「転換の兆し」
LEVELS = ("低", "中", "高")
WORD = {P.UP: "上昇", P.DOWN: "下降", P.FLAT: "もみ合い"}
AGAINST = {P.UP: "上昇の中の調整", P.DOWN: "下降の中の戻り"}
SIDE = {P.UP: "上向き", P.DOWN: "下向き", P.FLAT: "横ばい"}


def _step(conf: str | None, n: int) -> str:
    i = LEVELS.index(conf) if conf in LEVELS else 0
    return LEVELS[max(0, min(len(LEVELS) - 1, i + n))]


def _trend(tech: dict, tf: str) -> dict | None:
    v = (tech or {}).get(tf) or {}
    a = (v.get("aspects") or {}).get("trend") if v.get("ok") else None
    if not a or a.get("direction") is None:
        return None
    return {"label": v.get("label") or tf, "state": a["state"], "direction": a["direction"],
            "confidence": a.get("confidence"), "outlook": a.get("outlook") or ""}


def combine(weekly: dict | None, daily: dict | None) -> dict | None:
    """{label, direction, confidence, rule} from the weekly and the daily trend (see the module docstring)."""
    if not weekly and not daily:
        return None
    if not weekly:
        return {"label": WORD[daily["direction"]], "direction": daily["direction"], "confidence": "低",
                "rule": "週足は本数が足りないため、日足のトレンドだけで判定した（確度は低）"}
    w, d = weekly["direction"], (daily or {}).get("direction")
    conf = weekly.get("confidence") or "低"
    if w == P.FLAT:
        label = f"もみ合い（日足は{SIDE[d]}）" if d in (P.UP, P.DOWN) else "もみ合い"
        return {"label": label, "direction": w, "confidence": conf,
                "rule": "週足が横ばいのため、もみ合いとし、日足の向きを添えた"}
    if d == w:
        return {"label": WORD[w], "direction": w, "confidence": _step(conf, 1),
                "rule": f"週足と日足がともに{SIDE[w]}のため、週足の確度を1段上げた"}
    if d in (P.UP, P.DOWN):
        return {"label": AGAINST[w], "direction": w, "confidence": _step(conf, -1),
                "rule": f"週足は{SIDE[w]}、日足は{SIDE[d]}で食い違うため、週足の確度を1段下げた"}
    return {"label": WORD[w], "direction": w, "confidence": conf,
            "rule": f"週足は{SIDE[w]}、日足は横ばい（または判定できない）ため、週足の確度のままとした"}


def change(prev: dict | None, now: dict | None, reversal: dict | None = None) -> dict:
    if not prev or not now:
        return {"kind": None, "text": "前週の判定を出せないため、変化は示さない"}
    head = f"前週 {prev['label']}（確度 {prev['confidence']}）→ 今週 {now['label']}（確度 {now['confidence']}）"
    if prev["direction"] != now["direction"]:
        return {"kind": "転換", "text": f"{head}。流れの向きが変わった"}
    if (reversal or {}).get("stage") in (RV.EARLY, RV.LIKELY):
        return {"kind": "転換の兆し", "text": f"{head}。向きは同じだが、転換の兆し（{reversal['stage']}）がある"}
    if prev["label"] != now["label"]:
        return {"kind": "継続（中身が変化）", "text": f"{head}。向きは同じで、日足との関係が変わった"}
    if prev["confidence"] != now["confidence"]:
        return {"kind": "継続", "text": f"{head}。向きは同じで、確度が変わった"}
    return {"kind": "継続", "text": f"{head}。変わらない"}


def evaluate(tech_now: dict, tech_prev: dict, reversal: dict | None = None) -> dict:
    """{ok, version, now, prev, weekly, daily, prev_weekly, prev_daily, change}."""
    weekly, daily = _trend(tech_now, "weekly"), _trend(tech_now, "daily")
    now = combine(weekly, daily)
    prev = combine(_trend(tech_prev, "weekly"), _trend(tech_prev, "daily"))
    return {"ok": now is not None, "version": VERSION, "now": now, "prev": prev, "weekly": weekly, "daily": daily,
            "change": change(prev, now, reversal)}
