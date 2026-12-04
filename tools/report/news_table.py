"""The disclosures and news under raw/news/, as one list.

- *_press-releases.md (collect-ir): the first table (日付・見出し・要旨・URL)
- *_daily-news.md (tools/collect/news_daily.py, the daily report): 1章 the disclosures (TDnet / SEC EDGAR) and, only with
  include_web, 3章 the press found by the writer's web search (source 報道)
An update file holds only what is new, so the files are joined and a row repeated in two files is kept once. Each item
gets a kind from the words of its heading and summary, and a source: 開示 (the company or the exchange) or 報道.
"""
from __future__ import annotations

import re
from pathlib import Path

import mdparse as M

ISO = re.compile(r"(\d{4}-\d{2}-\d{2})")
KINDS = (("業績修正", ("修正", "下方", "上方")), ("決算", ("決算", "業績概要", "四半期報告", "半期報告", "有価証券報告書")),
         ("配当・自社株", ("配当", "自己株式", "自社株")), ("M&A・提携", ("買収", "合併", "株式交換", "提携", "子会社化", "譲渡")))


NO_REVISION = re.compile(r"(?:修正|変更)(?:は)?(?:なし|無し|ありません)")


def classify(title: str, summary: str) -> str:
    """業績修正 / 決算 / 配当・自社株 / M&A・提携 / その他 (a revision is told before the results it came with;
    「予想の修正なし」 is not one)."""
    text = NO_REVISION.sub("", f"{title} {summary}")
    return next((kind for kind, words in KINDS if any(w in text for w in words)), "その他")


DAILY_SUFFIX = "_daily-news.md"
PRESS, WEB = "開示", "報道"


def _daily_parts(text: str, include_web: bool) -> list[tuple[str, list[dict[str, str]]]]:
    parts = [(PRESS, M.table_dicts(M.section(text, "1.")))]
    if include_web:
        parts.append((WEB, M.table_dicts(M.section(text, "3."))))
    return parts


def load(news_dir: Path, include_web: bool = False) -> list[dict]:
    """[{date, title, summary, url, kind, source}] newest first, from raw/news (see the module docstring)."""
    seen, out = set(), []
    if not news_dir.exists():
        return []
    files = [(p, [(PRESS, M.table_dicts(p.read_text(encoding="utf-8")))]) for p in sorted(news_dir.glob("*_press-releases.md"))]
    files += [(p, _daily_parts(p.read_text(encoding="utf-8"), include_web)) for p in sorted(news_dir.glob(f"*{DAILY_SUFFIX}"))]
    for _, parts in files:
        for source, rows in parts:
            for row in rows:
                m = ISO.search(row.get("日付", ""))
                title = (row.get("見出し") or "").strip()
                if not m or M.is_blank(title) or (m.group(1), title) in seen:
                    continue
                seen.add((m.group(1), title))
                summary = "" if M.is_blank(row.get("要旨")) else row["要旨"].strip()
                out.append({"date": m.group(1), "title": title, "summary": summary, "url": row.get("URL", ""),
                            "kind": classify(title, summary), "source": source})
    return sorted(out, key=lambda x: x["date"], reverse=True)
