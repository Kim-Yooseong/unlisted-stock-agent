"""
# (12/08) 새 공시 알림 함수 추가: is_new, watch_recent, render_watch_recent
여러 페이지에서 같이 쓰는 기능 모음
"""
import os
from pathlib import Path

import pandas as pd
import streamlit as st

import dart
import manual_data

DATA_DIR = Path(__file__).parent / "data"

# 거래·정보 플랫폼 4곳 (링크는 새 창으로 열림)
PLATFORMS = [
    {
        "name": "Npay 비상장",
        "icon": "🟢",
        "desc": "구 증권플러스 비상장 · 제휴 증권사 계좌로 거래",
        "badge": "사설 거래 플랫폼",
        "badge_color": "#E1F5EE",
        "badge_text": "#085041",
        "url": "https://ustock.naver.com",
        # 12/17 직접 확인한 추천 메뉴: (이름, 링크, 어디에 있는지 · 무엇에 좋은지)
        "menus": [
            ("공모주 IPO 캘린더", "https://ustock.naver.com", "첫 화면 위쪽 메뉴 · 청약·상장 일정을 달력으로"),
            ("자주하는 질문", "https://ustock.naver.com", "첫 화면 위쪽 메뉴 · 계좌·주문·입출금 등 이용 방법"),
            ("공지사항", "https://ustock.naver.com", "첫 화면 위쪽 메뉴 · 거래 시간 변경·종목 거래 중단 같은 소식"),
        ],
    },
    {
        "name": "서울거래 비상장",
        "icon": "🔵",
        "desc": "금융위 지정 혁신금융서비스 · NH·신한 계좌로 거래",
        "badge": "사설 거래 플랫폼",
        "badge_color": "#E1F5EE",
        "badge_text": "#085041",
        "url": "https://www.seoulexchange.kr",
        "menus": [
            ("IPO 일정", "https://www.seoulexchange.kr/stocks/ipo/schedule/", "위쪽 메뉴 · 공모주 청약·상장 일정"),
            ("최신 뉴스", "https://www.seoulexchange.kr", "첫 화면 가운데 · 비상장 기업 뉴스를 날짜별로"),
            ("기업 백과사전", "https://seoulex.notion.site/by-33d75704424e4087988f1d06fe62b626",
             "첫 화면 아래 '투자 전 알아야 할 기업의 모든 것' → 노션 · 종목 카드에 없는 기업 찾아보기"),
            ("자주 묻는 질문", "https://www.seoulexchange.kr/boards/faq/", "첫 화면 아래 · 계좌 연동·매수/매도·거래 이후"),
            ("투자자 안내 사항", "https://www.seoulexchange.kr/info/invest", "일반기업부·전문기업부 구분, 세금 원천징수 안내"),
        ],
    },
    {
        "name": "K-OTC",
        "icon": "🏛️",
        "desc": "금융투자협회 운영 · 국내 유일 제도권 장외시장",
        "badge": "제도권 시장",
        "badge_color": "#EEEDFE",
        "badge_text": "#3C3489",
        "url": "https://www.k-otc.or.kr",
        "menus": [
            ("투자자 유의사항", "https://www.k-otc.or.kr/public/rule/investorNotice", "제도/규정 메뉴 · 투자 전 꼭 알아야 할 위험"),
            ("기업·기술 분석보고서", "https://www.k-otc.or.kr/public/invest/corpReport", "투자정보 메뉴 · 금융투자협회가 공개한 기업 분석 자료"),
            ("자주 묻는 질문", "https://www.k-otc.or.kr/public/board/faqList", "참여마당 메뉴 · 매매 방법·거래 시간·세금"),
            ("참여 증권사", "https://www.k-otc.or.kr/public/rule/tradeComp", "참여마당 메뉴 · 어느 증권사 앱에서 거래할 수 있는지"),
        ],
    },
    {
        "name": "38커뮤니케이션",
        "icon": "📰",
        "desc": "장외 시세·IPO 정보 · 개인 간 직거래 게시판 주의",
        "badge": "정보·게시판",
        "badge_color": "#F1EFE8",
        "badge_text": "#444441",
        "url": "https://www.38.co.kr",
        "menus": [
            ("공모주 청약일정", "https://www.38.co.kr/html/fund/?o=k", "IPO 메뉴 · 청약일·공모가·주관사를 한 표로"),
            ("수요예측 결과", "https://www.38.co.kr/html/fund/?o=r1", "IPO 메뉴 · 기관 경쟁률·의무보유 확약 비율"),
            ("예비심사 청구·승인 종목", "https://www.38.co.kr/html/ipo/ipo.htm?key=2", "IPO 메뉴 · 거래소 상장 심사 중·통과 기업 목록"),
            ("상장예정일", "https://www.38.co.kr/html/ipo/listed_plan.php", "IPO 메뉴 · 곧 상장하는 기업과 날짜"),
            ("비상장주식 FAQ", "https://www.38.co.kr/html/board/?code=380047", "비상장 메뉴 · 장외 거래 기초 질문"),
        ],
        # 매매 게시판(팝니다·삽니다)·추천종목 게시판은 개인 간 직거래·권유 위험이 있어 추천하지 않음
    },
]

MENUS_CHECKED = "2026-12-17"   # 추천 메뉴 위치를 직접 확인한 날 (플랫폼 화면이 바뀌면 달라질 수 있음)

DISCLAIMER = (
    "본 서비스의 정보는 투자 판단을 위한 참고 자료이며, 특정 종목의 매수·매도를 권유하지 않습니다. "
    "비상장주식은 원금 손실 위험이 크며, 투자에 대한 책임은 투자자 본인에게 있습니다. "
    "이 서비스는 대가를 받지 않는 정보 제공 서비스(수업 과제)로, 개인별 투자 조언을 하지 않습니다."
)


def known_corp_codes() -> set[str]:
    """종목 카드 기업들의 DART 고유번호 (같은 이름 기업이 여러 곳일 때 우선 선택)"""
    stocks = load_csv("stocks.csv").fillna("")
    if "DART고유번호" not in stocks.columns:
        return set()
    return set(stocks["DART고유번호"].astype(str).str.zfill(8))


def get_secret(name: str) -> str:
    """
    API 키 읽기. 순서: Streamlit Secrets → 환경변수
    - 배포: Streamlit Community Cloud의 App settings → Secrets 에 입력
    - 내 컴퓨터: .streamlit/secrets.toml 파일에 입력 (GitHub에는 올라가지 않음)
    """
    try:
        value = st.secrets.get(name, "")
    except Exception:
        value = ""
    return value or os.environ.get(name, "")


# ----- DART 조회 결과 저장(캐시): 같은 요청을 반복하지 않아 빠르고 요청 한도도 아낌 -----
@st.cache_data(ttl=60 * 60 * 24, show_spinner="DART 기업 목록을 불러오는 중이에요...")
def cached_corp_codes(api_key: str) -> pd.DataFrame:
    return dart.load_corp_codes(api_key)


@st.cache_data(ttl=60 * 60, show_spinner=False)
def cached_company_info(api_key: str, corp_code: str) -> dict:
    return dart.get_company_info(api_key, corp_code)


@st.cache_data(ttl=60 * 60, show_spinner=False)
def cached_disclosures(api_key: str, corp_code: str, days: int) -> list[dict]:
    return dart.get_disclosures(api_key, corp_code, days)


@st.cache_data(ttl=60 * 60 * 3, show_spinner=False)
def cached_recent_offerings(api_key: str, days: int) -> list[dict]:
    return dart.get_recent_offerings(api_key, days)


@st.cache_data(ttl=60 * 60 * 6, show_spinner=False)
def cached_financials(api_key: str, corp_code: str) -> list[dict]:
    import financials
    return financials.fetch_live(api_key, corp_code)


# ----- DB(Supabase) 조회: 한국 수집기가 DART에서 받아 적재한 데이터 -----
def get_db():
    """
    공개용 키(읽기 전용)로 DB 연결. 키가 없으면 None (DB 단계를 건너뜀)
    (12/08: st.cache_resource로 연결 객체를 저장했더니, 코드 업데이트 뒤에도 예전 버전 객체를 계속 써서
     'recent_for' 기능이 없다는 오류가 남 → 연결 객체는 가볍기 때문에 저장하지 않고 매번 만듦)
    """
    from db import DB
    url, key = get_secret("SUPABASE_URL"), get_secret("SUPABASE_ANON_KEY")
    return DB(url, key) if url and key else None


@st.cache_data(ttl=120, show_spinner=False)
def db_company(corp_code: str):
    from db import kst_label
    r = get_db().company(corp_code)
    return (r[0], kst_label(r[1])) if r else None


@st.cache_data(ttl=120, show_spinner=False)
def db_disclosures(corp_code: str, days: int):
    from db import kst_label
    db = get_db()
    r = db.company(corp_code)  # 적재된 적 있는 기업만 (없으면 None → 다음 단계)
    return (db.disclosures(corp_code, days), kst_label(r[1])) if r else None


@st.cache_data(ttl=120, show_spinner=False)
def db_financials(corp_code: str):
    import financials
    from db import kst_label
    db = get_db()
    r = db.company(corp_code)
    if not r:
        return None
    parsed = [f for f in (financials.parse(x["items"], x["reprt_code"], x["bsns_year"])
                          for x in db.financial_rows(corp_code)) if f]
    return financials.pick(parsed), kst_label(r[1])


@st.cache_data(ttl=300, show_spinner=False)
def db_offerings(days: int):
    from db import kst_label
    db = get_db()
    run = db.last_run()
    return (db.offerings(days), kst_label(run["finished_at"])) if run else None


def _db(fn, *args):
    return (lambda: fn(*args)) if get_db() else None


def clear_db_cache():
    for f in (db_company, db_disclosures, db_financials, db_offerings):
        f.clear()


# ----- 실시간 조회 → DB 적재 데이터 → 저장 데이터 순서로 대체. (데이터, 출처 정보)를 돌려줌 -----
def fetch_company(api_key: str, corp_code: str):
    return dart.with_fallback(lambda: cached_company_info(api_key, corp_code),
                              lambda: dart.snapshot_company(corp_code), _db(db_company, corp_code))


def fetch_disclosures(api_key: str, corp_code: str, days: int):
    return dart.with_fallback(lambda: cached_disclosures(api_key, corp_code, days),
                              lambda: dart.snapshot_disclosures(corp_code, days), _db(db_disclosures, corp_code, days))


def fetch_financials(api_key: str, corp_code: str):
    """재무 주요계정 (실시간 → DB → 저장 데이터). 숫자가 없으면 빈 목록."""
    try:
        return dart.with_fallback(lambda: cached_financials(api_key, corp_code),
                                  lambda: dart.snapshot_financials(corp_code), _db(db_financials, corp_code))
    except dart.DartError:
        return [], {"type": "none"}


def fetch_offerings(api_key: str, days: int):
    return dart.with_fallback(lambda: cached_recent_offerings(api_key, days),
                              lambda: dart.snapshot_offerings(days), _db(db_offerings, days))


def request_and_wait(corp_code: str, corp_name: str, wait_sec: int = 45) -> str:
    """
    실시간·DB·저장 데이터 어디에도 없는 기업 → DB 요청 대기열에 넣고 수집기가 처리할 때까지 기다림
    돌려주는 값: "done" | "error:<이유>" | "timeout" | "nodb"
    """
    import time
    from db import DBError
    db = get_db()
    if db is None:
        return "nodb"
    try:
        db.request_fetch(corp_code, corp_name)
        bar = st.progress(0.0, text=f"'{corp_name}'은(는) 아직 DB에 없어서 한국 수집기에 DART 수집을 요청했어요…")
        for i in range(wait_sec // 3):
            time.sleep(3)
            r = db.request_status(corp_code) or {}
            bar.progress(min(1.0, (i + 1) * 3 / wait_sec),
                         text=f"수집기가 DART에서 받아 DB에 적재하는 중이에요… ({(i + 1) * 3}초)")
            if r.get("status") == "done":
                bar.empty()
                clear_db_cache()
                return "done"
            if r.get("status") == "error":
                bar.empty()
                return f"error:{r.get('error', '')}"
        bar.empty()
        return "timeout"
    except DBError as e:
        return f"error:{e}"


NEW_DAYS = 3      # 이 기간 안에 올라온 공시는 🆕
WATCH_DAYS = 7    # 홈의 '관심 기업 새 공시' 기간


def is_new(rcept_dt: str, days: int = NEW_DAYS) -> bool:
    """접수일이 최근 N일 안이면 True (🆕 표시)"""
    from datetime import date, timedelta
    return (rcept_dt or "") >= (date.today() - timedelta(days=days)).strftime("%Y%m%d")


def watch_codes() -> dict[str, str]:
    """종목 카드 기업의 {DART 고유번호: 카드 이름}"""
    df = load_csv("stocks.csv").fillna("")
    return {str(r["DART고유번호"]).split(".")[0].zfill(8): r["기업"] for _, r in df.iterrows() if str(r["DART고유번호"]).strip()}


@st.cache_data(ttl=120, show_spinner=False)
def watch_recent(days: int = WATCH_DAYS) -> tuple[list[dict], str]:
    """
    관심 기업(종목 카드)의 최근 공시. DB가 있으면 한 번의 조회로, 없으면 저장 데이터에서.
    (실시간 DART를 14번 부르지 않으려고 DB·저장 데이터만 사용)
    돌려주는 값: (공시 목록, 출처 문구)
    """
    from db import kst_label
    codes = watch_codes()
    db = get_db()
    note = ""
    if db:
        try:
            run = db.last_run()
            if run:
                return db.recent_for(list(codes), days), f"🔵 DART 수집 데이터 ({kst_label(run['finished_at'])} 수집 · 수집기가 켜져 있을 때 1시간마다 갱신)"
            note = " · DB 연결됨, 아직 수집 기록 없음"
        except Exception as e:
            note = f" · DB 조회 실패: {str(e)[:120]}"
    else:
        note = " · DB 미연결 (Secrets에 SUPABASE_URL·SUPABASE_ANON_KEY 없음)"
    items = []
    for code in codes:
        items += dart.snapshot_disclosures(code, days) or []
    items.sort(key=lambda d: d.get("rcept_dt", ""), reverse=True)
    created = (dart.load_snapshot() or {}).get("created", "")
    return items, f"🟡 저장된 DART 데이터 ({created} 기준){note}"


def render_watch_recent(limit: int = 8):
    """🔔 관심 기업 새 공시 (홈)"""
    items, label = watch_recent(30)
    recent = [d for d in items if is_new(d.get("rcept_dt", ""), WATCH_DAYS)]
    names = watch_codes()
    with st.container(border=True):
        st.markdown(f"#### 🔔 관심 기업 새 공시 (최근 {WATCH_DAYS}일)")
        if not recent:
            st.caption(f"최근 {WATCH_DAYS}일 동안 종목 카드 기업의 새 공시는 없어요. 최근 30일 공시를 보여드릴게요.")
            recent = items[:5]
        items = recent
        for d in items[:limit]:
            cat, icon, note = dart.classify(d.get("report_nm", ""))
            url = dart.VIEWER_URL.format(rcept_no=d.get("rcept_no", ""))
            badge = "🆕 " if is_new(d.get("rcept_dt", "")) else ""
            name = names.get(d.get("corp_code", ""), d.get("corp_name", ""))
            st.markdown(f"{badge}**{dart.fmt_date(d.get('rcept_dt', ''))}** · **{name}** · "
                        f"[{d.get('report_nm', '').strip()}]({url})  \n<span style='font-size:.85em;opacity:.75'>"
                        f"{icon} {cat}" + (f" — {note}" if note else " — 투자 판단에 직접 영향이 적은 일반 공시예요") + "</span>", unsafe_allow_html=True)
        if len(items) > limit:
            st.caption(f"외 {len(items) - limit}건은 종목 카드나 공시 브리핑에서 확인하세요.")
        st.caption(f"{label} · 🆕 = 최근 {NEW_DAYS}일 · 휴대폰 푸시 알림은 금융감독원 DART 앱 'My공시설정'에 관심 기업을 등록하면 받을 수 있어요 (최대 20개사).")


def show_source(src: dict):
    """출처 표시: 저장 데이터는 노란 경고, DB 수집 데이터는 파란 안내, 실시간은 작은 글씨"""
    label = dart.source_label(src)
    if src.get("type") == "snapshot":
        st.warning(label)
    elif src.get("type") == "db":
        st.info(label)
    else:
        st.caption(label)


def load_csv(name: str) -> pd.DataFrame:
    """
    data 폴더의 CSV 파일을 읽어 표(DataFrame)로 돌려줍니다.
    파일 수정 시각을 함께 넘겨서, 파일 내용이 바뀌면 저장(캐시)해 둔 표 대신 새로 읽습니다.
    (12/03 오류: 종목 파일에 칸을 추가했는데 예전 표를 계속 써서 KeyError가 남)
    """
    path = DATA_DIR / name
    return _read_csv(name, path.stat().st_mtime_ns)


@st.cache_data
def _read_csv(name: str, mtime: int) -> pd.DataFrame:
    return pd.read_csv(DATA_DIR / name)


# 화면에 보여줄 데이터 출처 구분 (자동 vs 수동) — 교수님 조언 반영
DATA_SOURCES = [
    {"데이터": "기업 공시·기업개황 (공시 브리핑, AI 브리핑)", "방식": "🟢 자동", "출처": "DART OpenAPI → 🔵 DB(한국 수집기 적재) → 🟡 저장 데이터", "갱신": "조회할 때마다 · 수집기 1시간마다"},
    {"데이터": "관심 기업 새 공시 (🆕)", "방식": "🟢 자동", "출처": "Supabase DB (한국 수집기가 DART에서 적재)", "갱신": "1시간마다"},
    {"데이터": "재무 실적 (매출·이익·부채비율)", "방식": "🟢 자동", "출처": "DART 재무제표 주요계정 API (사업·분기보고서 제출 회사만)", "갱신": "6시간 저장 · 실패 시 저장 데이터"},
    {"데이터": "투자 전 체크리스트", "방식": "📏 규칙 계산", "출처": "DART 공시·재무 + 종목 카드", "갱신": "조회할 때마다"},
    {"데이터": "증권신고서 제출 기업 (IPO 일정)", "방식": "🟢 자동", "출처": "DART OpenAPI", "갱신": "3시간마다"},
    {"데이터": "AI 답변 문장", "방식": "🤖 AI 생성", "출처": "Gemini (근거 안에서만, 🧠 일반 설명은 표시 후 허용)", "갱신": "질문할 때마다"},
    {"데이터": "종목 카드 최근 이슈", "방식": "✋ 수동", "출처": "언론 보도 인용", "갱신": "확인일 표시"},
    {"데이터": "거래 플랫폼 등록 여부", "방식": "✋ 수동", "출처": "직접 확인 / 언론 보도 인용", "갱신": "확인일 + 오래된 정보 표시"},
    {"데이터": "플랫폼별 거래 순위 (시장 현황)", "방식": "✋ 수동", "출처": "직접 확인 / 언론 보도 인용", "갱신": "확인일 + 오래된 정보 표시, 입력 화면"},
    {"데이터": "뉴스", "방식": "🔗 링크만", "출처": "네이버 뉴스 검색", "갱신": "수집하지 않음 (약관상 AI 활용 제한)"},
]


def show_data_sources():
    """자동/수동 데이터 구분 표"""
    st.dataframe(pd.DataFrame(DATA_SOURCES), hide_index=True, use_container_width=True)
    st.caption("공개 API가 없는 거래 플랫폼은 이용약관상 자동 수집(크롤링)이 제한되어 있어, "
               "크롤링하지 않고 출처·확인일·확인 방법과 함께 직접 입력하는 방식을 택했어요.")


def freshness_badge(checked: str) -> str:
    """확인일 → '🟢 최신 (2일 전 확인)' 같은 표시"""
    f = manual_data.freshness(checked)
    return f"{f['icon']} {f['label']}"


def load_faq() -> list[dict]:
    """가이드 FAQ (파일이 바뀌면 자동으로 새로 읽음)"""
    return load_csv("guide_faq.csv").fillna("").astype(str).to_dict("records")


def why_faq(stock: dict):
    """일반 투자자가 사기 어려운 이유를 설명하는 가이드 FAQ 번호와 버튼 문구 (종목 카드·AI 브리핑 공용)"""
    note = stock.get("플랫폼비고", "")
    if stock.get("주권구분") == "비통일 주권":
        return "G2", "비통일 주권이면 왜 사기 어려워요?"
    if "모두 미등록" in note:
        return "G5", "장외에서 못 사면 어떻게 해요?"
    if "전문종목" in note:
        return "G3", "전문종목은 왜 일반인이 못 사요?"
    return None


def stock_context(corp_code: str, corp_name: str):
    """종목 카드 기업이면 그 행(dict)과 관련 가이드 FAQ 목록을 돌려줍니다."""
    stocks = load_csv("stocks.csv").fillna("").astype(str)
    stocks["DART고유번호"] = stocks["DART고유번호"].str.zfill(8)
    match = stocks[stocks["DART고유번호"] == str(corp_code)]
    if match.empty:
        match = stocks[stocks["기업"] == corp_name]
    if match.empty:
        return None, []
    row = match.iloc[0].to_dict()
    faqs = load_faq()
    picked = []
    why = why_faq(row)
    if why:
        picked.append(next(f for f in faqs if f["id"] == why[0]))
    if "예비심사" in row.get("단계", "") or "IPO" in row.get("단계", ""):
        picked.append(next(f for f in faqs if f["id"] == "R2"))  # 상장 후 보호예수 해제
    return row, picked


def render_faq(item: dict, expanded: bool = False):
    """FAQ 한 개를 펼침 상자로 보여줍니다. (답변 · 확인할 점 · 출처·확인일)"""
    with st.expander(f"**Q. {item['질문']}**", expanded=expanded):
        st.markdown(item["답변"])
        if item.get("확인할점"):
            st.info(f"✅ 확인할 점: {item['확인할점']}")
        st.caption(f"출처: [{item['출처명']}]({item['출처URL']}) · 확인일 {item['확인일']} "
                   f"({freshness_badge(item['확인일'])}) · 제도와 세법은 바뀔 수 있어요")


def show_disclaimer():
    """페이지 맨 아래 면책 문구"""
    st.divider()
    st.caption("⚠️ " + DISCLAIMER)


def coming_soon(title: str, icon: str, items: list[str]):
    """아직 만들지 않은 페이지에 공통으로 보여줄 안내"""
    st.title(f"{icon} {title}")
    st.info("이 페이지는 준비 중이에요. 아래 내용이 들어갈 예정입니다.")
    for item in items:
        st.markdown(f"- {item}")
    show_disclaimer()


def render_checklist(stock: dict | None, briefing: dict, period: str, fins: list[dict] | None = None,
                     corp_name: str = ""):
    """🧭 투자 전 체크리스트 + 상장 진행 단계 (AI 브리핑·공시 브리핑 공용)"""
    import checklist
    items = checklist.build_checklist(stock, briefing, period, fins, corp_name)
    step, basis = checklist.ipo_stage(stock, briefing.get("groups", {}))
    with st.container(border=True):
        st.markdown(f"**🧭 투자 전 체크리스트** · {checklist.summary(items)}")
        if step >= 0:
            steps = checklist.IPO_STEPS
            line = " → ".join(f"**[{s}]**" if i == step else (s if i < step else f"<span style='opacity:.4'>{s}</span>")
                              for i, s in enumerate(steps))
            st.markdown(f"🚀 상장 진행: {line}", unsafe_allow_html=True)
            st.progress((step + 1) / len(steps))
            st.caption(f"단계 근거: {basis}")
        for it in items:
            basis_txt = f"[{it['basis']}]({it['url']})" if it["url"] else it["basis"]
            st.markdown(f"{checklist.ICON[it['status']]} **{it['topic']}** — {it['text']}"
                        + (f"  \n<span style='font-size:.85em;opacity:.7'>근거: {basis_txt}</span>" if basis_txt else ""),
                        unsafe_allow_html=True)
        st.caption("규칙으로 판단한 결과예요 (AI 아님). 매수·매도 추천이 아니라 투자 전에 확인할 점이에요.")


def render_financials(fins: list[dict], src: dict, reports_note: str = ""):
    """📊 재무 실적 표 (DART 주요계정). 숫자가 없으면 이유를 안내."""
    import financials
    with st.container(border=True):
        st.markdown("#### 📊 재무 실적 (DART 재무제표 주요계정)")
        if not fins and src.get("type") == "none":
            st.info("재무 정보를 불러오지 못했어요. DART 실시간 연결이 안 되고, 저장 데이터에도 아직 재무 숫자가 없어요. "
                    + (reports_note or ""))
            return
        if not fins:
            st.info("이 회사는 사업·분기보고서를 내지 않아(감사보고서만 제출) DART 재무 API로 숫자를 받을 수 없어요. "
                    + (reports_note or "감사보고서 원문의 손익계산서에서 직접 확인해 주세요."))
            return
        for fin in fins:
            f = financials.facts(fin)
            st.markdown(f"**[{fin['report']}]({fin['url']})** · {fin['basis']} 기준 · {fin['this_label']} vs {fin['prev_label']}")
            cols = st.columns(4)
            if "매출액" in f:
                m = f["매출액"]
                cols[0].metric("매출액", financials.eok(m["cur"]),
                               f"{m['growth']:+}%" if m["growth"] is not None else None)
            for col, k in zip(cols[1:3], ("영업이익", "당기순이익")):
                if k in f:
                    x = f[k]
                    col.metric(k, financials.eok(x["cur"]), x["change"] or x["word"],
                               delta_color="normal" if x["cur"] is None or x["cur"] >= 0 else "inverse")
            if "매출액" not in f:
                cols[0].metric("매출액", "항목 없음", help="DART 주요계정에 매출 계정이 없는 회사예요 (예: 영업수익으로 따로 공시). 원문에서 확인하세요.")
            if f.get("자본잠식"):
                cols[3].metric("부채비율", "자본잠식")
            elif f.get("부채비율") is not None:
                cols[3].metric("부채비율", f"{f['부채비율']}%")
        label = dart.source_label(src) if src.get("type") in ("live", "snapshot", "db") else ""
        st.caption(f"출처: 금융감독원 DART 단일회사 주요계정 API · {label} · 성장률·부채비율은 앱이 계산한 값이에요. "
                   "금액은 억원 단위로 반올림했어요.")
