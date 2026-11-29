"""
홈 (첫 화면)
① 공시 브리핑 검색창 (DART 실제 연동) ② 플랫폼 바로가기
③ 최근 증권신고서 제출 기업 (DART 실제 연동) ④ 주목 종목 / 거래 TOP 5
⑤ 최신 비상장 뉴스 ⑥ 사기 주의 배너 + 면책 문구
"""
import streamlit as st

import dart
from utils import (PLATFORMS, cached_recent_offerings, get_secret, load_csv,
                   sample_badge, show_disclaimer)

DART_KEY = get_secret("DART_API_KEY")

st.title("📈 비상장 주식투자 도움 에이전트")
st.caption("출처가 확실한 자료로 비상장 기업 정보를 브리핑해 드립니다.")

# ① 검색창 → 기업명을 공시 브리핑 페이지로 넘김 (DART 실제 조회)
with st.form("search_form", border=False):
    col_input, col_btn = st.columns([5, 1], vertical_alignment="bottom")
    company_name = col_input.text_input(
        "기업 이름",
        placeholder="기업 이름을 입력하면 DART 공시를 브리핑해 드려요 (예: 컬리)",
        label_visibility="collapsed",
    )
    submitted = col_btn.form_submit_button("공시 브리핑", use_container_width=True)
st.caption("🟢 DART 실시간 연동" if DART_KEY else "⚪ DART API 키를 설정하면 실제 공시가 조회돼요")
if submitted and company_name.strip():
    st.session_state["pending_company"] = company_name.strip()
    st.switch_page("pages/dart_briefing.py")

# ② 거래·정보 플랫폼 바로가기 (카드 전체가 링크)
st.subheader("거래·정보 플랫폼 바로가기")
cols = st.columns(4)
for col, p in zip(cols, PLATFORMS):
    col.markdown(
        f"""
<a href="{p['url']}" target="_blank" style="text-decoration:none; color:inherit;">
  <div style="border:1px solid rgba(128,128,128,0.25); border-radius:12px; padding:16px; height:150px;">
    <div style="font-size:28px;">{p['icon']}</div>
    <div style="font-weight:600; font-size:17px; margin:4px 0;">{p['name']} ↗</div>
    <span style="background:{p['badge_color']}; color:{p['badge_text']}; font-size:12px;
                 padding:2px 8px; border-radius:6px;">{p['badge']}</span>
    <div style="font-size:13px; opacity:0.75; margin-top:8px;">{p['desc']}</div>
  </div>
</a>
""",
        unsafe_allow_html=True,
    )

st.write("")

# ③ IPO 일정 / ④ 주목 종목·거래 TOP 5
left, right = st.columns(2)

with left:
    with st.container(border=True):
        offerings = []
        if DART_KEY:
            try:
                offerings = cached_recent_offerings(DART_KEY, 30)
            except dart.DartError:
                offerings = []
        if offerings:
            st.markdown("#### 🚀 최근 증권신고서(지분증권) 제출")
            st.caption("공모주 청약이나 유상증자를 준비하는 기업이에요. (최근 30일, DART)")
            for d in offerings[:4]:
                market = dart.CORP_CLS.get(d.get("corp_cls", ""), "")
                url = dart.VIEWER_URL.format(rcept_no=d.get("rcept_no", ""))
                st.markdown(f"**{dart.fmt_date(d.get('rcept_dt', ''))}** · [{d.get('corp_name', '')}]({url}) — {market}")
            st.caption(f"출처: DART · 총 {len(offerings)}건")
        else:
            st.markdown("#### 🚀 상장 예비심사 청구 기업")
            ipo = load_csv("stocks.csv")
            for _, row in ipo[ipo["그룹"] == "상장 절차 진행"].head(4).iterrows():
                st.markdown(f"**{row['기업']}** · {row['섹터']} — {row['단계']}")
            st.caption("출처: 언론 보도 · 확인일 2026-11-29")
        st.page_link("pages/ipo.py", label="IPO 일정 전체 보기 →")

with right:
    with st.container(border=True):
        view = st.segmented_control(
            "보기", ["주목 종목", "거래 TOP 5"], default="주목 종목",
            label_visibility="collapsed",
        )
        if view == "거래 TOP 5":
            st.markdown("#### 📊 이번 주 거래 TOP 5")
            rank = load_csv("sample_ranking.csv")
            rank = rank[rank["플랫폼"] == "K-OTC"].head(5)
            for _, row in rank.iterrows():
                st.markdown(f"**{row['순위']}위** · {row['기업']} — 거래대금 {row['거래대금(억원)']}억원")
            st.caption("거래대금 기준 순위이며 투자 추천이 아닙니다.")
            sample_badge()
            st.page_link("pages/market.py", label="시장 현황 보기 →")
        else:
            st.markdown("#### 🗂️ 주목 종목")
            stocks = load_csv("stocks.csv")
            # 세 구분에서 골고루 보여줌 (구분별 앞쪽 기업)
            picks = stocks.groupby("그룹", sort=False).head(2).head(5)
            for _, row in picks.iterrows():
                st.markdown(f"**{row['기업']}** · {row['섹터']} · {row['단계']}")
            st.caption(f"총 {len(stocks)}개 기업 · 언론 보도 기준 · 투자 추천이 아닙니다.")
            st.page_link("pages/stock_cards.py", label="종목 카드 14개 보기 →")

# ⑤ 최신 비상장 뉴스 (네이버 뉴스 검색 API 연결 예정, 받은 그대로 표시)
with st.container(border=True):
    st.markdown("#### 📰 최신 비상장 뉴스")
    news = load_csv("sample_news.csv")
    keyword = st.segmented_control(
        "키워드", ["비상장", "IPO", "장외주식", "K-OTC"], default="비상장",
        label_visibility="collapsed",
    ) or "비상장"
    for _, row in news[news["키워드"] == keyword].iterrows():
        st.markdown(f"- [{row['제목']}]({row['링크']}) · {row['언론사']} · {row['날짜']}")
    st.caption("뉴스 제목과 링크는 네이버 뉴스 검색 결과를 가공 없이 보여줄 예정이에요. (현재 예시)")

# ⑥ 사기 주의 배너
st.warning(
    "전화·문자·리딩방에서 권유하는 장외주식은 사기일 수 있어요. "
    "거래 전 기업 실체와 정식 플랫폼 등록 여부를 꼭 확인하세요.",
    icon="🚨",
)

show_disclaimer()
