import datetime as dt
import io
import sys
from pathlib import Path

import pytest

COLLECT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(COLLECT)]

import news_daily as N  # noqa: E402

TODAY = "2026-12-04"  # a Friday


def _row(time: str, code: str, name: str, title: str, pdf: str) -> str:
    return (f'<tr>\n<td class="oddnew-L kjTime" noWrap>{time}</td>\n<td class="oddnew-M kjCode" noWrap>{code}</td>\n'
            f'<td class="oddnew-M kjName" noWrap>{name}   </td>\n<td class="oddnew-M kjTitle" align="left">'
            f'<a href="{pdf}" target="_blank">{title}</a></td>\n<td class="oddnew-M kjXbrl"> </td>\n</tr>')


def _page(total: int, rows: list[str]) -> str:
    return f'<div class="kaijiSum">1～100件&nbsp;/&nbsp;全{total}件</div><table id="main-list-table">' + "".join(rows) + "</table>"


class Resp:
    def __init__(self, text: str = "", content: bytes = b"", data: dict | None = None):
        self.text, self.content, self._data, self.encoding = text, content, data, None

    def json(self) -> dict:
        return self._data


def _xlsx(rows: list[tuple]) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(N, "CACHE_DIR", tmp_path / ".cache")


def _get_factory(pages: dict[str, str], xlsx: bytes | None = None, calls: list | None = None):
    def get(url: str, *a, **k):
        if calls is not None:
            calls.append(url)
        if url in pages:
            return Resp(text=pages[url])
        if url == N.JPX_INDEX:
            return Resp(text='<a href="/listing/x/kessan11_1203.xlsx">11月</a>' if xlsx else "")
        if url.endswith(".xlsx"):
            return Resp(content=xlsx)
        raise RuntimeError("404 Client Error: Not Found")
    return get


def test_parse_tdnet_rows_and_total():
    rows, total = N.parse_tdnet(_page(168, [_row("15:00", "65060", "安川電機", "業績予想の修正に関するお知らせ", "1.pdf")]))
    assert total == 168 and rows[0]["code"] == "65060" and rows[0]["name"] == "安川電機"
    assert rows[0]["url"] == N.TDNET_BASE + "1.pdf" and rows[0]["title"] == "業績予想の修正に関するお知らせ"


def test_tdnet_pages_filter_and_cache():
    url = lambda p, d: N.TDNET_LIST.format(page=p, date=d.replace("-", ""))  # noqa: E731
    pages = {url(1, "2026-12-03"): _page(150, [_row("15:00", "65060", "安川電機", "決算短信", "a.pdf"),
                                              _row("15:00", "37980", "ULS", "別の会社", "b.pdf")]),
             url(2, "2026-12-03"): _page(150, [_row("16:00", "65060", "安川電機", "配当予想の修正", "c.pdf")]),
             url(1, TODAY): _page(1, [_row("09:00", "65060", "安川電機", "自己株式の取得", "d.pdf")])}
    calls: list = []
    got = N.tdnet("6506", ["2026-12-03", TODAY], TODAY, _get_factory(pages, calls=calls), wait=0)
    assert [g["title"] for g in got] == ["自己株式の取得", "配当予想の修正", "決算短信"]
    assert got[0]["date"] == TODAY and len(calls) == 3
    calls.clear()
    N.tdnet("6506", ["2026-12-03", TODAY], TODAY, _get_factory(pages, calls=calls), wait=0)
    assert calls == [url(1, TODAY)]  # the past day comes from the cache, today is fetched again


def test_alphanumeric_code_and_missing_day():
    pages = {N.TDNET_LIST.format(page=1, date="20261203"): _page(1, [_row("15:00", "446A0", "ノースサンド", "x", "a.pdf")])}
    assert N.tdnet("446A", ["2026-12-03", "2026-12-02"], TODAY, _get_factory(pages), wait=0)[0]["code"] == "446A0"


def test_jpx_earnings_first_date_on_or_after_today():
    xlsx = _xlsx([("１１月に…", None), ("2026年12月03日 現在", None),
                  ("決算発表予定日", "コード", "会社名", "Issue", "期末", "業種", "Ind", "種別"),
                  (dt.datetime(2026, 11, 30), 6506, "安川電機", "", None, "", "", "第２四半期"),
                  (dt.datetime(2027, 1, 9), 6506, "安川電機", "", None, "", "", "第３四半期"),
                  (dt.datetime(2027, 1, 9), "446A", "ノースサンド", "", None, "", "", "本決算")])
    e = N.jpx_earnings("6506", TODAY, _get_factory({}, xlsx))
    assert e["date"] == "2027-01-09" and e["period"] == "第３四半期" and e["asof"] == "2026-12-03"
    assert N.jpx_earnings("446A", TODAY, _get_factory({}, xlsx))["period"] == "本決算"
    assert N.jpx_earnings("9999", TODAY, _get_factory({}, xlsx)) is None


def test_window_starts_at_the_previous_file(tmp_path):
    assert N.window(tmp_path, TODAY, 7) == "2026-11-27"
    (tmp_path / f"2026-12-02{N.SUFFIX}").write_text("x", encoding="utf-8")
    assert N.window(tmp_path, TODAY, 7) == "2026-12-02"
    (tmp_path / f"2026-11-01{N.SUFFIX}").unlink(missing_ok=True)
    assert N.window(tmp_path, TODAY, 100) == "2026-12-02"
    assert N._dates("2026-12-04", "2026-12-07") == ["2026-12-04", "2026-12-07"]  # no weekend lists


def _company(root: Path, name: str = "6506_yaskawa") -> Path:
    c = root / "companies" / name
    (c / "raw" / "news").mkdir(parents=True)
    (c / "overview.md").write_text("# 安川電機（6506）\n", encoding="utf-8")
    return c


def test_run_writes_once_and_check_validates(tmp_path):
    c = _company(tmp_path)
    pages = {N.TDNET_LIST.format(page=1, date="20261204"): _page(1, [_row("15:00", "65060", "安川電機", "決算短信", "a.pdf")])}
    xlsx = _xlsx([("2026年12月03日 現在",), ("h",), (dt.datetime(2027, 1, 9), 6506, "安川電機", "", None, "", "", "第３四半期")])
    r = N.run(tmp_path, "6506", TODAY, get=_get_factory(pages, xlsx), wait=0)
    assert r["created"] and r["state"] == "write" and r["fill_keys"] == ["queries", "web"] and r["earnings"] == "2027-01-09"
    path = c / "raw" / "news" / f"{TODAY}{N.SUFFIX}"
    text = path.read_text(encoding="utf-8")
    assert "| 2026-12-04 15:00 | 決算短信 |" in text and "安川電機（6506）" in text
    assert not N.run(tmp_path, "6506", TODAY, get=_get_factory({}), wait=0)["created"]  # never overwritten
    text = text.replace(text[text.index("<!-- FILL:queries"):text.index("-->", text.index("<!-- FILL:queries")) + 3], "安川電機 ニュース")
    web = text.index("<!-- FILL:web")
    bad = text[:web] + "| 12/1 | 記事 | 要旨 | example.com | 二次 |" + text[text.index("-->", web) + 3:]
    path.write_text(bad, encoding="utf-8")
    issues = N.check_file(path)["issues"]
    assert any("日付" in i for i in issues) and any("URL" in i for i in issues)
    good = text[:web] + "| 2026-12-02 | 記事 | 要旨 | https://example.com/a | 二次 |" + text[text.index("-->", web) + 3:]
    path.write_text(good, encoding="utf-8")
    assert N.check_file(path) == {"ok": True, "state": "done", "issues": []}
    assert N.latest_earnings(c / "raw" / "news", TODAY)["date"] == "2027-01-09"
    assert N.latest_earnings(c / "raw" / "news", "2027-01-10") is None


def test_run_keeps_going_when_a_source_fails(tmp_path):
    _company(tmp_path)
    r = N.run(tmp_path, "6506_yaskawa", TODAY, get=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")), wait=0)
    assert r["created"] and len(r["errors"]) == 2 and "earnings" in r["fill_keys"]


def test_edgar_titles(monkeypatch):
    import edgar as E

    monkeypatch.setattr(E, "lookup_cik", lambda t: 123)
    sub = {"filings": {"recent": {"form": ["8-K", "10-Q", "4"], "filingDate": ["2026-11-12", "2026-11-12", "2026-11-30"],
                                  "accessionNumber": ["0001-26-1", "0001-26-2", "0001-26-3"],
                                  "primaryDocument": ["a.htm", "b.htm", "c.xml"], "items": ["2.02,9.01", "", ""],
                                  "primaryDocDescription": ["8-K", "10-Q", ""]}}}
    got = N.edgar("CBRS", "2026-11-01", lambda url: Resp(data=sub))
    assert [g["title"] for g in got] == ["8-K: 決算", "四半期報告書（10-Q）"] and got[0]["summary"] == ""
    assert got[0]["url"] == "https://www.sec.gov/Archives/edgar/data/123/0001261/a.htm"
