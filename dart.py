"""
DART(금융감독원 전자공시) OpenAPI 연결 모듈

흐름: 기업명 입력 → 고유번호(corp_code) 찾기 → 기업개황 + 최근 공시 조회 → 핵심 공시 브리핑
- 고유번호 목록: https://opendart.fss.or.kr/api/corpCode.xml (ZIP 안의 CORPCODE.xml)
- 기업개황:     https://opendart.fss.or.kr/api/company.json
- 공시검색:     https://opendart.fss.or.kr/api/list.json

이 파일은 화면(Streamlit)과 분리되어 있어서 테스트하기 쉽습니다.
브리핑 문장은 AI가 지어내지 않고, DART가 돌려준 공시 제목과 날짜만으로 만듭니다(환각 방지).
"""
from __future__ import annotations

import gzip
import io
import json
import pickle
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
import zipfile
from datetime import date, timedelta

import pandas as pd
import requests

BASE_URL = "https://opendart.fss.or.kr/api"
VIEWER_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}"
TIMEOUT = 20

# DART 응답 상태 코드 → 이해하기 쉬운 안내
STATUS_MESSAGES = {
    "010": "등록되지 않은 인증키예요. DART API 키를 다시 확인해 주세요.",
    "011": "사용할 수 없는 인증키예요. OpenDART에서 키 상태를 확인해 주세요.",
    "012": "접근할 수 없는 IP예요.",
    "013": "조회된 데이터가 없어요.",
    "014": "파일이 존재하지 않아요.",
    "020": "오늘 요청 한도를 넘었어요. 내일 다시 시도해 주세요.",
    "021": "한 번에 조회할 수 있는 회사 수를 넘었어요.",
    "100": "요청 값이 올바르지 않아요.",
    "101": "부적절한 접근이에요.",
    "800": "DART 시스템 점검 중이에요. 잠시 후 다시 시도해 주세요.",
    "900": "DART에서 알 수 없는 오류가 났어요.",
    "901": "인증키 사용 기간이 끝났어요. OpenDART에서 키를 다시 발급해 주세요.",
}

# 법인구분(corp_cls) 코드
CORP_CLS = {"Y": "유가증권시장 상장", "K": "코스닥 상장", "N": "코넥스 상장", "E": "비상장(기타법인)"}

# 핵심 공시 분류 규칙: (분류 이름, 아이콘, 공시 제목에 들어가는 단어들, 투자자가 확인할 점)
CATEGORIES = [
    ("상장·공모 준비", "🚀",
     ["증권신고서(지분증권)", "투자설명서", "증권발행실적보고서", "상장", "공모"],
     "상장(IPO)이나 공모를 준비하고 있다는 신호예요. 청약 일정과 공모가 산정 근거를 확인해 보세요."),
    ("자금조달·지분 희석", "💧",
     ["유상증자", "전환사채", "신주인수권부사채", "교환사채", "주식관련사채", "제3자배정"],
     "새 주식이 늘어나면 기존 주주 지분이 희석될 수 있어요. 발행 규모와 발행가격(사채는 전환가격)을 확인해 보세요."),
    ("최대주주·지분 변동", "👥",
     ["최대주주", "주식등의대량보유", "임원ㆍ주요주주", "임원·주요주주", "소유주식"],
     "지배구조나 주요 주주의 지분이 바뀌었어요. 누가 사고팔았는지 확인해 보세요."),
    ("위험 신호", "🚨",
     ["소송", "횡령", "배임", "부도", "영업정지", "회생", "파산", "거래정지", "상장폐지", "감사의견"],
     "회사 경영에 큰 영향을 줄 수 있는 공시예요. 원문을 꼭 확인해 보세요."),
    ("합병·분할·영업양수도", "🔀",
     ["합병", "분할", "영업양수", "영업양도", "자산양수", "자산양도", "주식교환", "주식이전"],
     "회사 구조가 바뀌는 공시예요. 주식 가치와 교환 비율에 영향을 줄 수 있어요."),
    ("정기·감사 보고", "📄",
     ["사업보고서", "반기보고서", "분기보고서", "감사보고서", "연결감사보고서"],
     "회사의 실적과 재무 상태를 확인할 수 있는 보고서예요."),
]
OTHER = ("기타 공시", "📌", [], "")


class DartError(Exception):
    """DART 조회 중 생긴 문제를 화면에 알려주기 위한 오류"""


# ---------------------------------------------------------------------------
# 1. 고유번호(corp_code) 목록
# ---------------------------------------------------------------------------
def parse_corp_code_zip(content: bytes) -> pd.DataFrame:
    """corpCode.xml 응답(ZIP)을 표로 바꿉니다."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            xml_name = next(n for n in zf.namelist() if n.upper().endswith(".XML"))
            root = ET.fromstring(zf.read(xml_name))
    except (zipfile.BadZipFile, StopIteration):
        # 키가 잘못되면 ZIP 대신 오류 메시지(XML/JSON)가 옵니다.
        raise DartError(_status_from_text(content) or "기업 목록을 받지 못했어요. API 키를 확인해 주세요.")

    rows = []
    for item in root.iter("list"):
        rows.append({
            "corp_code": (item.findtext("corp_code") or "").strip(),
            "corp_name": (item.findtext("corp_name") or "").strip(),
            "stock_code": (item.findtext("stock_code") or "").strip(),
            "modify_date": (item.findtext("modify_date") or "").strip(),
        })
    return pd.DataFrame(rows, columns=["corp_code", "corp_name", "stock_code", "modify_date"])


BACKUP_FILE = Path(tempfile.gettempdir()) / "dart_corp_codes.pkl"
# 저장소에 넣어 둔 기업 목록 (해외 서버에서 corpCode.xml 내려받기가 시간 초과로 실패해서 미리 받아 둠)
LOCAL_FILE = Path(__file__).parent / "data" / "corp_codes.csv.gz"


def load_corp_codes(api_key: str) -> pd.DataFrame:
    """기업 목록: 저장소 파일이 있으면 그걸 쓰고(빠름), 없을 때만 DART에서 내려받습니다."""
    if LOCAL_FILE.exists():
        return pd.read_csv(LOCAL_FILE, dtype=str).fillna("")
    return download_corp_codes(api_key)


def save_corp_codes(df: pd.DataFrame, path: Path | None = None) -> None:
    """기업 목록을 압축 CSV로 저장합니다. (tools/make_corp_codes.py 에서 사용)"""
    path = path or LOCAL_FILE
    df[["corp_code", "corp_name", "stock_code", "modify_date"]].to_csv(path, index=False, compression="gzip")


def download_corp_codes(api_key: str) -> pd.DataFrame:
    """
    DART에 등록된 전체 회사의 고유번호 목록을 내려받습니다. (하루 한 번이면 충분)
    받으면 서버 임시 폴더에 백업해 두고, 다음에 내려받기가 실패하면 백업본을 씁니다.
    """
    try:
        df = parse_corp_code_zip(_get("corpCode.xml", api_key, retries=1).content)
    except DartError:
        if BACKUP_FILE.exists():
            with open(BACKUP_FILE, "rb") as f:
                return pickle.load(f)
        raise
    try:
        with open(BACKUP_FILE, "wb") as f:
            pickle.dump(df, f)
    except OSError:
        pass
    return df


# 서비스 이름 → DART 등록 회사 이름 (12/08: 장외 플랫폼에도 '토스'가 아닌 '비바리퍼블리카'로 등록돼 있음)
ALIASES = {"토스": "비바리퍼블리카", "업비트": "두나무", "조선미녀": "구다이글로벌", "티르티르": "구다이글로벌",
           "와우패스": "오렌지스퀘어", "마켓컬리": "컬리"}


def search_companies(corp_df: pd.DataFrame, query: str, limit: int = 20,
                     preferred: set[str] | None = None) -> pd.DataFrame:
    """
    회사 이름으로 찾습니다. 이름이 정확히 같은 회사를 맨 위에 보여줍니다.
    preferred(고유번호 모음)에 있는 회사는 같은 이름끼리에서 앞에 둡니다. (예: 리벨리온은 2곳이 등록됨)
    """
    q = _normalize(query)
    if not q or corp_df.empty:
        return corp_df.head(0)
    names = corp_df["corp_name"].map(_normalize)
    target = _normalize(ALIASES.get(q, ""))  # 별칭이면 실제 회사 이름도 함께 찾기
    mask = names.str.contains(q, regex=False)
    if target:
        mask = mask | (names == target)
    hits = corp_df[mask].copy()
    if hits.empty:
        return hits
    hits["_exact"] = hits["corp_name"].map(_normalize).isin({q, target} - {""})
    hits["_known"] = hits["corp_code"].isin(preferred or set())
    hits["_len"] = hits["corp_name"].str.len()
    hits = hits.sort_values(["_exact", "_known", "_len"], ascending=[False, False, True])
    return hits.drop(columns=["_exact", "_known", "_len"]).head(limit).reset_index(drop=True)


# ---------------------------------------------------------------------------
# 2. 기업개황 / 공시 목록
# ---------------------------------------------------------------------------
def get_company_info(api_key: str, corp_code: str) -> dict:
    """대표자, 업종, 설립일, 홈페이지 등 기업 기본 정보"""
    return _get_json("company.json", api_key, corp_code=corp_code)


def get_disclosures(api_key: str, corp_code: str, days: int = 365, max_pages: int = 3) -> list[dict]:
    """최근 N일 동안의 공시 목록 (최신순, 최대 300건)"""
    end = date.today()
    params = {
        "corp_code": corp_code,
        "bgn_de": (end - timedelta(days=days)).strftime("%Y%m%d"),
        "end_de": end.strftime("%Y%m%d"),
        "page_count": 100,
    }
    return _get_list_pages(api_key, params, max_pages)


def get_recent_offerings(api_key: str, days: int = 30) -> list[dict]:
    """최근 N일 동안 시장 전체에서 제출된 '증권신고서(지분증권)' (공모주 청약·유상증자 준비 기업)"""
    end = date.today()
    params = {
        "bgn_de": (end - timedelta(days=days)).strftime("%Y%m%d"),
        "end_de": end.strftime("%Y%m%d"),
        "pblntf_ty": "C",            # 발행공시
        "pblntf_detail_ty": "C001",  # 그중 증권신고서(지분증권)만
        "page_count": 100,
    }
    items = _get_list_pages(api_key, params, max_pages=3)
    return [d for d in items if "증권신고서(지분증권)" in d.get("report_nm", "")]


# ---------------------------------------------------------------------------
# 3. 분류와 브리핑
# ---------------------------------------------------------------------------
def classify(report_nm: str) -> tuple[str, str, str]:
    """공시 제목을 보고 분류합니다. (분류 이름, 아이콘, 확인할 점)"""
    title = report_nm.replace(" ", "")
    # '상장폐지'처럼 여러 분류에 걸리는 제목은 위험 신호를 먼저 확인합니다.
    priority = sorted(CATEGORIES, key=lambda c: c[0] != "위험 신호")
    for name, icon, keywords, note in priority:
        if any(k.replace(" ", "") in title for k in keywords):
            return name, icon, note
    return OTHER[0], OTHER[1], OTHER[3]


def build_briefing(company: dict, disclosures: list[dict], days: int = 365) -> dict:
    """
    기업개황과 공시 목록으로 브리핑을 만듭니다.
    돌려주는 값:
      headline  - 한 줄 요약
      points    - 핵심 포인트 문장 목록
      groups    - {분류 이름: [공시, ...]} (최신순)
      counts    - {분류 이름: 건수}
    """
    name = company.get("corp_name") or (disclosures[0].get("corp_name") if disclosures else "이 기업")
    market = CORP_CLS.get(company.get("corp_cls", ""), "구분 정보 없음")

    groups: dict[str, list[dict]] = {}
    for d in sorted(disclosures, key=lambda x: x.get("rcept_dt", ""), reverse=True):
        cat, icon, note = classify(d.get("report_nm", ""))
        item = dict(d)
        item.update({
            "category": cat,
            "icon": icon,
            "date": fmt_date(d.get("rcept_dt", "")),
            "url": VIEWER_URL.format(rcept_no=d.get("rcept_no", "")),
        })
        groups.setdefault(cat, []).append(item)

    order = [c[0] for c in CATEGORIES] + [OTHER[0]]
    groups = {k: groups[k] for k in order if k in groups}
    counts = {k: len(v) for k, v in groups.items()}
    total = sum(counts.values())

    period = f"최근 {days // 365}년" if days % 365 == 0 else f"최근 {days}일"
    headline = f"{name} · {market} · {period} DART 공시 {total}건"

    points: list[str] = []
    if total == 0:
        points.append(f"{period} 동안 DART에 제출된 공시가 없어요. 공시 의무가 적은 소규모 비상장 기업일 수 있어요.")
    else:
        for cat_name, icon, _keywords, note in CATEGORIES:
            items = groups.get(cat_name)
            if not items or cat_name == "정기·감사 보고":
                continue
            latest = items[0]
            points.append(
                f"{icon} **{cat_name}** 공시 {len(items)}건 · 가장 최근: "
                f"{latest['report_nm'].strip()} ({latest['date']}). {note}"
            )
        audits = [d for d in groups.get("정기·감사 보고", []) if "감사보고서" in d.get("report_nm", "")]
        if audits:
            points.append(f"📄 가장 최근 감사보고서는 {audits[0]['date']}에 제출됐어요. 재무 상태는 원문에서 확인할 수 있어요.")
        elif "정기·감사 보고" in groups:
            latest = groups["정기·감사 보고"][0]
            points.append(f"📄 가장 최근 정기보고서는 {latest['date']}에 제출된 {latest['report_nm'].strip()}예요. 실적과 재무 상태는 원문에서 확인할 수 있어요.")
        else:
            points.append(f"📄 {period} 동안 감사보고서·정기보고서 공시가 없어요. 재무 정보를 확인하기 어려운 점에 주의하세요.")
        if not any(c in groups for c in ("상장·공모 준비", "자금조달·지분 희석", "최대주주·지분 변동", "위험 신호", "합병·분할·영업양수도")):
            points.insert(0, "✅ 상장 준비, 지분 희석, 위험 신호로 분류되는 공시는 없었어요.")

    return {"headline": headline, "points": points, "groups": groups, "counts": counts, "total": total}


def fmt_date(yyyymmdd: str) -> str:
    """20261129 → 2026.11.29"""
    s = (yyyymmdd or "").strip()
    return f"{s[:4]}.{s[4:6]}.{s[6:8]}" if len(s) == 8 else s


# ---------------------------------------------------------------------------
# 내부 도우미
# ---------------------------------------------------------------------------
RETRIES = 3
QUICK_TIMEOUT = 10  # 저장 데이터가 있을 때 실시간 조회 대기 시간
SLOW_PATHS = {"corpCode.xml": 60}  # 기업 목록 ZIP은 수 MB라서 해외 서버에서는 오래 걸릴 수 있음


def _get(path: str, api_key: str, retries: int = RETRIES, **params) -> requests.Response:
    """DART 요청. 실패하면 잠깐 쉬었다가 다시 시도(기본 3번)하고, 원인을 구분해서 알려줍니다."""
    if not api_key:
        raise DartError("DART API 키가 설정되지 않았어요.")
    timeout = SLOW_PATHS.get(path, TIMEOUT)
    if path != "corpCode.xml" and retries == RETRIES and SNAPSHOT_FILE.exists():
        retries, timeout = 1, QUICK_TIMEOUT
    cause = ""
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(f"{BASE_URL}/{path}", params={"crtfc_key": api_key, **params}, timeout=timeout)
            if resp.status_code == 200:
                return resp
            cause = f"DART 서버가 오류 코드 {resp.status_code}로 응답함"
        except requests.Timeout:
            cause = f"응답 시간 초과({timeout}초)"
        except requests.ConnectionError:
            cause = "DART 서버에 접속하지 못함"
        except requests.RequestException as e:
            cause = type(e).__name__
        if attempt < retries:
            time.sleep(attempt * 2)
    raise DartError(f"DART 서버에 연결하지 못했어요. {retries}번 시도했지만 실패했어요. "
                    f"(원인: {cause}, 요청: {path}) 잠시 후 다시 시도해 주세요.")


def _get_json(path: str, api_key: str, **params) -> dict:
    data = _get(path, api_key, **params).json()
    status = data.get("status", "")
    if status == "013":
        return {}
    if status != "000":
        raise DartError(STATUS_MESSAGES.get(status, data.get("message", "DART 조회 중 문제가 생겼어요.")))
    return data


def _get_list_pages(api_key: str, params: dict, max_pages: int) -> list[dict]:
    items: list[dict] = []
    for page in range(1, max_pages + 1):
        data = _get_json("list.json", api_key, page_no=page, **params)
        items.extend(data.get("list", []))
        if not data or page >= int(data.get("total_page", 1) or 1):
            break
    return items


def _status_from_text(content: bytes) -> str:
    text = content.decode("utf-8", errors="ignore")
    for code, msg in STATUS_MESSAGES.items():
        if f">{code}<" in text or f'"{code}"' in text:
            return msg
    return ""


def _normalize(name: str) -> str:
    """'(주)', '주식회사', 공백을 빼고 비교합니다."""
    s = (name or "").strip()
    for token in ("주식회사", "(주)", "㈜", " "):
        s = s.replace(token, "")
    return s.lower()


# ---------------------------------------------------------------------------
# 저장된 DART 데이터(스냅샷) — 실시간 조회가 안 될 때 대체
# 해외(미국) 서버에서 DART 접속이 시간 초과로 실패해서, 한국에서 미리 받은 DART 응답을 저장소에 넣어 둠.
# 실시간 조회를 먼저 시도하고, 실패하면 저장된 데이터로 답하면서 기준일을 표시함.
# ---------------------------------------------------------------------------
SNAPSHOT_FILE = Path(__file__).parent / "data" / "dart_snapshot.json.gz"
DOWN_MINUTES = 10          # 실시간 조회가 실패하면 10분 동안은 바로 저장 데이터를 씀 (기다림 방지)
_down_until = 0.0
_snapshot_cache: dict | None = None
_snapshot_mtime = 0


def build_snapshot(folder: Path, created: str) -> dict:
    """한국에서 받은 DART 응답 파일들(company_*.json, list_*_N.json, offer_N.json)을 하나로 합칩니다."""
    snap = {"created": created, "companies": {}, "offerings": []}

    def read(p: Path) -> dict:
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return {}

    for p in sorted(folder.glob("company_*.json")):
        code = p.stem.split("_", 1)[1]
        info = read(p)
        if info.get("status") == "000":
            snap["companies"].setdefault(code, {"company": {}, "list": []})["company"] = info
    for p in sorted(folder.glob("list_*_*.json")):
        code = p.stem.split("_")[1]
        data = read(p)
        if data.get("status") == "000":
            snap["companies"].setdefault(code, {"company": {}, "list": []})["list"].extend(data.get("list", []))
    for p in sorted(folder.glob("fin_*_*_*.json")):  # 재무 주요계정: fin_{고유번호}_{연도}_{보고서코드}.json
        code = p.stem.split("_")[1]
        data = read(p)
        _, _, year, reprt = p.stem.split("_")
        snap["has_financials"] = True
        if data.get("status") == "000" and data.get("list"):
            snap["companies"].setdefault(code, {"company": {}, "list": []}).setdefault("financials", []).append(
                {"year": year, "reprt": reprt, "list": data["list"]})
    for entry in snap["companies"].values():
        entry["list"] = _dedupe(entry["list"])
    offers = []
    for p in sorted(folder.glob("offer_*.json")):
        data = read(p)
        if data.get("status") == "000":
            offers.extend(d for d in data.get("list", []) if "증권신고서(지분증권)" in d.get("report_nm", ""))
    snap["offerings"] = _dedupe(offers)
    return snap


def save_snapshot(snap: dict, path: Path | None = None) -> None:
    with gzip.open(path or SNAPSHOT_FILE, "wt", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False)


def load_snapshot() -> dict | None:
    """저장 데이터를 읽습니다. 파일이 새로 바뀌면 다시 읽습니다."""
    global _snapshot_cache, _snapshot_mtime
    if not SNAPSHOT_FILE.exists():
        return None
    mtime = SNAPSHOT_FILE.stat().st_mtime_ns
    if _snapshot_cache is None or mtime != _snapshot_mtime:
        with gzip.open(SNAPSHOT_FILE, "rt", encoding="utf-8") as f:
            _snapshot_cache = json.load(f)
        _snapshot_mtime = mtime
    return _snapshot_cache


def snapshot_company(corp_code: str) -> dict | None:
    snap = load_snapshot()
    entry = (snap or {}).get("companies", {}).get(corp_code)
    return entry["company"] if entry and entry["company"] else None


def snapshot_disclosures(corp_code: str, days: int) -> list[dict] | None:
    snap = load_snapshot()
    entry = (snap or {}).get("companies", {}).get(corp_code)
    if entry is None:
        return None
    since = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
    return [d for d in entry["list"] if d.get("rcept_dt", "") >= since]


def snapshot_financials(corp_code: str) -> list[dict] | None:
    """저장 데이터의 재무 정보. 저장 데이터에 이 회사가 없으면 None, 재무 숫자가 없으면 빈 목록."""
    import financials
    snap = load_snapshot()
    entry = (snap or {}).get("companies", {}).get(corp_code)
    if entry is None or not snap.get("has_financials"):
        return None  # 재무 정보를 받기 전에 만든 저장 데이터
    parsed = [f for f in (financials.parse(x["list"], x["reprt"], x["year"]) for x in entry.get("financials", [])) if f]
    return financials.pick(parsed)


def snapshot_offerings(days: int) -> list[dict] | None:
    snap = load_snapshot()
    if not snap:
        return None
    since = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
    return [d for d in snap["offerings"] if d.get("rcept_dt", "") >= since]


def with_fallback(live, snap, db=None):
    """
    실시간 조회(live) → DB 적재 데이터(db) → 저장 데이터(snap) 순서로 시도합니다.
    돌려주는 값: (데이터, 출처 정보)
      출처 정보 = {"type": "live"}
               | {"type": "db", "collected": 수집 시각, "reason": ...}        ← 한국 수집기가 DART에서 받아 적재한 데이터
               | {"type": "snapshot", "created": 기준 시각, "reason": ...}   ← 미리 받아 둔 저장 데이터
    db 는 (데이터, 수집 시각) 또는 None(적재된 적 없음)을 돌려주는 함수입니다.
    """
    global _down_until

    def from_db():
        if db is None:
            return None
        try:
            return db()
        except Exception:  # DB 문제로 화면이 멈추지 않게 (다음 단계로 넘어감)
            return None

    snap_data = snap()
    snapshot_info = {"type": "snapshot", "created": (load_snapshot() or {}).get("created", "")}
    if time.time() < _down_until:
        r = from_db()
        if r is not None:
            return r[0], {"type": "db", "collected": r[1], "reason": "DART 실시간 연결이 최근 실패해 DB 데이터를 사용 중"}
        if snap_data is not None:
            return snap_data, {**snapshot_info, "reason": "DART 실시간 연결이 최근 실패해 저장 데이터를 사용 중"}
    try:
        return live(), {"type": "live"}
    except DartError as e:
        _down_until = time.time() + DOWN_MINUTES * 60
        r = from_db()
        if r is not None:
            return r[0], {"type": "db", "collected": r[1], "reason": str(e)}
        if snap_data is None:
            raise
        return snap_data, {**snapshot_info, "reason": str(e)}


def source_label(src: dict) -> str:
    if src.get("type") == "snapshot":
        return f"🟡 저장된 DART 데이터 ({src.get('created', '')} 기준) · 실시간 연결이 안 돼 대체했어요"
    if src.get("type") == "db":
        return (f"🔵 DART 수집 데이터 ({src.get('collected', '')} 수집) · 한국 수집기가 DART에서 받아 DB에 적재한 데이터예요"
                " (수집기가 켜져 있을 때 1시간마다 갱신)")
    return "🟢 DART 실시간 조회"


def source_when(src: dict) -> str:
    """출처 문구 뒤에 붙는 기준 시각"""
    if src.get("type") == "snapshot":
        return f"저장 데이터 {src.get('created', '')} 기준"
    if src.get("type") == "db":
        return f"DB 수집 {src.get('collected', '')} 기준"
    return f"조회일 {date.today():%Y.%m.%d}"


def pick_source(*srcs: dict) -> dict:
    """여러 조회 중 가장 '오래된' 출처를 화면에 표시 (snapshot > db > live)"""
    rank = {"snapshot": 2, "db": 1, "live": 0}
    return max(srcs, key=lambda s: rank.get(s.get("type"), 0))


def _dedupe(items: list[dict]) -> list[dict]:
    seen, out = set(), []
    for d in sorted(items, key=lambda x: x.get("rcept_dt", ""), reverse=True):
        if d.get("rcept_no") not in seen:
            seen.add(d.get("rcept_no"))
            out.append(d)
    return out
