"""
DART 연결 모듈 테스트 (실제 DART 서버 대신 가짜 응답을 사용)
실행: python -m pytest tests -v
"""
import io
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dart  # noqa: E402


# ---------- 가짜 DART 응답 만들기 ----------
def make_corp_zip(companies):
    items = "".join(
        f"<list><corp_code>{c}</corp_code><corp_name>{n}</corp_name>"
        f"<stock_code>{s}</stock_code><modify_date>20261101</modify_date></list>"
        for c, n, s in companies
    )
    xml = f'<?xml version="1.0" encoding="UTF-8"?><result>{items}</result>'.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("CORPCODE.xml", xml)
    return buf.getvalue()


COMPANIES = [
    ("00000001", "예시테크", ""),
    ("00000002", "예시테크솔루션", ""),
    ("00000003", "주식회사 다른회사", "123456"),
]

DISCLOSURES_PAGE1 = [
    {"corp_code": "00000001", "corp_name": "예시테크", "corp_cls": "E", "report_nm": "증권신고서(지분증권)",
     "rcept_no": "20261120000001", "flr_nm": "예시테크", "rcept_dt": "20261120"},
    {"corp_code": "00000001", "corp_name": "예시테크", "corp_cls": "E", "report_nm": "주요사항보고서(전환사채권발행결정)",
     "rcept_no": "20260901000002", "flr_nm": "예시테크", "rcept_dt": "20260901"},
]
DISCLOSURES_PAGE2 = [
    {"corp_code": "00000001", "corp_name": "예시테크", "corp_cls": "E", "report_nm": "감사보고서 (2025.12)",
     "rcept_no": "20260401000003", "flr_nm": "예시회계법인", "rcept_dt": "20260401"},
    {"corp_code": "00000001", "corp_name": "예시테크", "corp_cls": "E", "report_nm": "최대주주등소유주식변동신고서",
     "rcept_no": "20260301000004", "flr_nm": "예시테크", "rcept_dt": "20260301"},
]


class FakeResponse:
    def __init__(self, content=b"", data=None, status_code=200):
        self.content = content
        self._data = data
        self.status_code = status_code

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    """테스트마다 백업 파일 위치를 따로 쓰고, 재시도 대기 시간을 없앱니다."""
    monkeypatch.setattr(dart, "BACKUP_FILE", tmp_path / "corp.pkl")
    monkeypatch.setattr(dart, "LOCAL_FILE", tmp_path / "corp_codes.csv.gz")
    monkeypatch.setattr(dart.time, "sleep", lambda s: None)


@pytest.fixture
def fake_dart(monkeypatch):
    """requests.get 을 가짜 DART 서버로 바꿉니다."""
    calls = []

    def fake_get(url, params=None, timeout=None):
        calls.append((url, params))
        if params.get("crtfc_key") == "BADKEY":
            if url.endswith("corpCode.xml"):
                return FakeResponse(content=b'<result><status>010</status><message>bad</message></result>')
            return FakeResponse(data={"status": "010", "message": "등록되지 않은 키입니다."})
        if url.endswith("corpCode.xml"):
            return FakeResponse(content=make_corp_zip(COMPANIES))
        if url.endswith("company.json"):
            return FakeResponse(data={"status": "000", "corp_name": "예시테크", "corp_cls": "E",
                                      "ceo_nm": "홍길동", "est_dt": "20180301", "hm_url": "www.example.com"})
        if url.endswith("list.json"):
            if params.get("corp_code") == "00000003":
                return FakeResponse(data={"status": "013", "message": "조회된 데이타가 없습니다."})
            page = params.get("page_no", 1)
            items = DISCLOSURES_PAGE1 if page == 1 else DISCLOSURES_PAGE2
            return FakeResponse(data={"status": "000", "page_no": page, "total_page": 2, "list": items})
        raise AssertionError(url)

    monkeypatch.setattr(dart.requests, "get", fake_get)
    return calls


# ---------- 테스트 ----------
def test_corp_code_and_search(fake_dart):
    df = dart.download_corp_codes("KEY")
    assert len(df) == 3
    hits = dart.search_companies(df, "예시테크")
    assert list(hits["corp_name"]) == ["예시테크", "예시테크솔루션"]  # 정확히 같은 이름이 먼저
    assert dart.search_companies(df, "다른회사(주)").iloc[0]["corp_code"] == "00000003"  # (주)·주식회사 무시
    assert dart.search_companies(df, "없는회사").empty


def test_full_briefing_loop(fake_dart):
    """기업명 입력 → 고유번호 → 기업개황 + 공시(2페이지) → 브리핑, 한 바퀴"""
    df = dart.download_corp_codes("KEY")
    corp = dart.search_companies(df, "예시테크").iloc[0]
    company = dart.get_company_info("KEY", corp["corp_code"])
    disclosures = dart.get_disclosures("KEY", corp["corp_code"], days=365)
    assert len(disclosures) == 4  # 두 페이지를 모두 가져옴

    b = dart.build_briefing(company, disclosures, days=365)
    assert b["headline"] == "예시테크 · 비상장(기타법인) · 최근 1년 DART 공시 4건"
    assert b["counts"] == {"상장·공모 준비": 1, "자금조달·지분 희석": 1, "최대주주·지분 변동": 1, "정기·감사 보고": 1}
    text = "\n".join(b["points"])
    assert "증권신고서(지분증권) (2026.11.20)" in text
    assert "전환사채권발행결정" in text
    assert "감사보고서는 2026.04.01" in text
    assert b["groups"]["상장·공모 준비"][0]["url"].endswith("rcpNo=20261120000001")


def test_regular_report_sentence():
    d = [{"report_nm": "분기보고서 (2026.09)", "rcept_dt": "20261110", "rcept_no": "1"}]
    b = dart.build_briefing({"corp_name": "주식회사 컬리", "corp_cls": "E"}, d)
    assert "2026.11.10에 제출된 분기보고서 (2026.09)예요" in b["points"][-1]


def test_no_disclosures(fake_dart):
    b = dart.build_briefing({"corp_name": "다른회사", "corp_cls": "K"},
                            dart.get_disclosures("KEY", "00000003"), days=365)
    assert b["total"] == 0
    assert "공시가 없어요" in b["points"][0]


def test_bad_key_messages(fake_dart):
    with pytest.raises(dart.DartError, match="등록되지 않은 인증키"):
        dart.download_corp_codes("BADKEY")
    with pytest.raises(dart.DartError, match="등록되지 않은 인증키"):
        dart.get_disclosures("BADKEY", "00000001")
    with pytest.raises(dart.DartError, match="설정되지 않았"):
        dart.get_company_info("", "00000001")


def test_recent_offerings_filter(fake_dart):
    items = dart.get_recent_offerings("KEY", days=30)
    assert [d["report_nm"] for d in items] == ["증권신고서(지분증권)"]


@pytest.mark.parametrize("title,expected", [
    ("주요사항보고서(유상증자결정)", "자금조달·지분 희석"),
    ("[기재정정]증권신고서(지분증권)", "상장·공모 준비"),
    ("주식등의대량보유상황보고서(일반)", "최대주주·지분 변동"),
    ("주요사항보고서(소송등의제기)", "위험 신호"),
    ("상장폐지결정", "위험 신호"),  # '상장'이 들어가도 위험 신호가 먼저
    ("주요사항보고서(회사합병결정)", "합병·분할·영업양수도"),
    ("반기보고서 (2026.06)", "정기·감사 보고"),
    ("기업설명회(IR)개최", "기타 공시"),
])
def test_classify(title, expected):
    assert dart.classify(title)[0] == expected


def test_retry_then_success(monkeypatch):
    """처음 두 번은 시간 초과, 세 번째에 성공 → 정상 결과"""
    monkeypatch.setattr(dart, "RETRIES", 3)
    tries = []

    def flaky(url, params=None, timeout=None):
        tries.append(timeout)
        if len(tries) < 3:
            raise dart.requests.Timeout()
        return FakeResponse(content=make_corp_zip(COMPANIES))

    monkeypatch.setattr(dart.requests, "get", flaky)
    assert dart._get("corpCode.xml", "KEY").status_code == 200
    assert tries == [60, 60, 60]  # 기업 목록은 60초까지 기다림


def test_error_message_explains_cause(monkeypatch):
    monkeypatch.setattr(dart.requests, "get", lambda *a, **k: FakeResponse(status_code=503))
    with pytest.raises(dart.DartError, match="오류 코드 503") as e:
        dart.get_disclosures("KEY", "00000001")
    assert "3번 시도" in str(e.value) and "list.json" in str(e.value)


def test_backup_used_when_download_fails(fake_dart, monkeypatch):
    assert len(dart.download_corp_codes("KEY")) == 3      # 성공 → 백업 저장
    def down(*a, **k):
        raise dart.requests.ConnectionError()
    monkeypatch.setattr(dart.requests, "get", down)
    assert len(dart.download_corp_codes("KEY")) == 3      # 실패 → 백업본 사용


def test_corp_code_download_tries_once(monkeypatch):
    """기업 목록 내려받기는 1번만 시도 (오래 기다리지 않게)"""
    tries = []

    def slow(url, params=None, timeout=None):
        tries.append(1)
        raise dart.requests.Timeout()

    monkeypatch.setattr(dart.requests, "get", slow)
    with pytest.raises(dart.DartError, match="1번 시도"):
        dart.download_corp_codes("KEY")
    assert len(tries) == 1


def test_local_file_preferred(fake_dart):
    """저장소 파일이 있으면 DART에 요청하지 않음 (앞자리 0도 유지)"""
    dart.save_corp_codes(dart.download_corp_codes("KEY"))
    fake_dart.clear()
    df = dart.load_corp_codes("KEY")
    assert fake_dart == [] and len(df) == 3
    assert df.iloc[0]["corp_code"] == "00000001" and df.iloc[2]["stock_code"] == "123456"
