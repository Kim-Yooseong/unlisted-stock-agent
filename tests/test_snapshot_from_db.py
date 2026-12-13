"""DB → 저장 데이터 변환이 화면에서 쓰는 형식(dart.snapshot_*)과 맞는지 확인"""
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import snapshot_from_db as sfd  # noqa: E402

import dart  # noqa: E402


class FakeDB:
    def company(self, code):
        return ({"corp_name": "테스트", "corp_cls": "E", "status": "000"}, "2026-12-14T00:00:00Z") if code == "00000001" else None

    def disclosures(self, code, days):
        return [{"rcept_no": "1", "rcept_dt": "20261201", "report_nm": "분기보고서 (2026.09)", "corp_name": "테스트"}]

    def financial_rows(self, code):
        return [{"bsns_year": 2025, "reprt_code": "11011", "items": [{"account_nm": "매출액"}]}]

    def offerings(self, days):
        return [{"report_nm": "증권신고서(지분증권)", "rcept_dt": "20261201"}]


def test_build_matches_snapshot_format(tmp_path, monkeypatch):
    snap = sfd.build(FakeDB(), ["00000001", "00000002"])
    assert list(snap["companies"]) == ["00000001"] and snap["has_financials"]
    path = tmp_path / "s.json.gz"
    dart.save_snapshot(snap, path)
    monkeypatch.setattr(dart, "SNAPSHOT_FILE", path)
    dart._snapshot_cache = None
    assert dart.snapshot_company("00000001")["corp_name"] == "테스트"
    assert dart.snapshot_disclosures("00000001", 730)[0]["report_nm"].startswith("분기보고서")
    assert json.loads(gzip.open(path, "rt", encoding="utf-8").read())["companies"]["00000001"]["financials"][0]["year"] == "2025"
    dart._snapshot_cache = None
