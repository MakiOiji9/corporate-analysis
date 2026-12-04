import json
import sys
from pathlib import Path

import pytest

COLLECT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(COLLECT), str(COLLECT / "market")]

import stock_prices_hourly as H  # noqa: E402
from series import ProviderError  # noqa: E402

JST = 32400
HOUR = 3600
D1 = 1764633600  # 2025-12-02 00:00 UTC = 09:00 JST
D2 = D1 + 86400
CLOSE_END = D1 + 6 * HOUR + 1800  # 15:30 JST


def _payload(stamps: list[int], closes: list, end: int = CLOSE_END, start: int | None = None, splits=None) -> dict:
    n = len(stamps)
    return {"chart": {"error": None, "result": [{
        "meta": {"currency": "JPY", "exchangeName": "JPX", "gmtoffset": JST,
                 "currentTradingPeriod": {"regular": {"start": start if start is not None else D1, "end": end}}},
        "timestamp": stamps, "events": {"splits": splits or {}},
        "indicators": {"quote": [{"open": closes, "high": [c and c + 2 for c in closes],
                                  "low": [c and c - 2 for c in closes], "close": closes, "volume": [100] * n}]}}]}}


class _Resp:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


def test_bars_are_stamped_in_local_time_and_nulls_dropped():
    rows, info = H.parse_chart(_payload([D1, D1 + HOUR, D1 + 2 * HOUR], [100, None, 102.5]), "2025-12-03")
    assert [r["date"] for r in rows] == ["2025-12-02 09:00", "2025-12-02 11:00"]
    assert rows[1] == {"date": "2025-12-02 11:00", "open": "102.5", "high": "104.5", "low": "100.5", "close": "102.5",
                       "volume": "100", "retrieved": "2025-12-03"}
    assert info["currency"] == "JPY" and info["splits"] == []


def test_the_closing_auction_bar_is_folded_into_the_last_bar():
    stamps = [D1 + 6 * HOUR, CLOSE_END]  # 15:00 and the 15:30 auction
    payload = _payload(stamps, [100, 104])
    payload["chart"]["result"][0]["indicators"]["quote"][0]["volume"] = [100, 50]
    rows, _ = H.parse_chart(payload, "2025-12-03")
    assert len(rows) == 1 and rows[0]["date"] == "2025-12-02 15:00"
    assert (rows[0]["close"], rows[0]["high"], rows[0]["low"], rows[0]["volume"]) == ("104", "106", "98", "150")


def test_bars_of_a_session_still_open_are_dropped():
    payload = _payload([D1, D2, D2 + HOUR], [100, 101, 102], start=D2, end=D2 + 6 * HOUR + 1800)
    rows, _ = H.parse_chart(payload, "2025-12-03", now=D2 + 2 * HOUR)
    assert [r["date"] for r in rows] == ["2025-12-02 09:00"]


def test_error_payload_raises():
    with pytest.raises(ProviderError):
        H.parse_chart({"chart": {"error": {"description": "No data"}, "result": None}}, "2025-12-03")


def _company(tmp_path):
    (tmp_path / "companies" / "6506_yaskawa" / "data").mkdir(parents=True)
    return tmp_path


def test_run_merges_with_the_stored_bars(tmp_path):
    root = _company(tmp_path)
    path = root / "companies" / "6506_yaskawa" / "data" / "prices_1h.csv"
    path.write_text("date,open,high,low,close,volume,retrieved\n2025-12-01 15:00,90,91,89,90,10,2025-12-01\n"
                    "2025-12-02 09:00,1,1,1,1,1,2025-12-01\n", encoding="utf-8")
    calls = []

    def get(url, params):
        calls.append((url, params))
        return _Resp(_payload([D1, D1 + HOUR], [100, 101]))
    out = H.run(root, "6506", 730, "2025-12-03", get, now=D2 + 12 * HOUR)
    assert out["ok"] and out["symbol"] == "6506.T" and out["rows"] == 3 and out["last"] == "2025-12-02 10:00"
    assert calls[0][1]["interval"] == "60m" and calls[0][1]["range"] == "730d"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[1].startswith("2025-12-01 15:00,90") and lines[2].startswith("2025-12-02 09:00,100")


def test_run_reports_a_fetch_error(tmp_path):
    def get(url, params):
        raise OSError("down")
    out = H.run(_company(tmp_path), "6506", 730, "2025-12-03", get)
    assert not out["ok"] and "1時間足を取得できなかった" in out["error"]
    assert not H.run(tmp_path, "9999", 730, "2025-12-03", get)["ok"]


def test_main_caps_the_days(tmp_path, capsys):
    seen = []

    def get(url, params):
        seen.append(params["range"])
        return _Resp(_payload([D1], [100]))
    assert H.main(["--company", "6506", "--days", "5000", "--date", "2025-12-03"], _company(tmp_path), get) == 0
    assert seen == ["730d"] and json.loads(capsys.readouterr().out)["ok"]
