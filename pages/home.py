"""
홈 (첫 화면)
① 공시 브리핑 검색창 (DART 실제 연동) ② 플랫폼 바로가기
③ 최근 증권신고서 제출 기업 (DART 실제 연동) ④ 주목 종목 / 거래 TOP 5
⑤ 최신 비상장 뉴스 ⑥ 사기 주의 배너 + 면책 문구
"""
import streamlit as st

import dart
import manual_data as md
from utils import (render_watch_recent, PLATFORMS, MENUS_CHECKED, fetch_offerings, freshness_badge, get_secret,
                   load_csv, show_disclaimer)

DART_KEY = get_secret("DART_API_KEY")

st.title("📈 비상장 주식투자 도움 에이전트")
st.caption("흩어져 있는 공시(DART)·거래 플랫폼·공식 기관 정보를 한곳에 모아, 출처와 함께 브리핑해 드려요. "
           "거래는 각 플랫폼에서, 판단에 필요한 정보는 여기서.")

# 핵심 기능 바로가기 (12/16: 첫 화면에서 새 기능이 보이지 않던 점 보완)
q1, q2, q3 = st.columns(3)
with q1.container(border=True):
    st.page_link("pages/ai_briefing.py", label="🤖 AI에게 묻기", help="여러 기업 비교도 OK · 문장마다 근거 번호")
    st.caption("예: 토스랑 두나무 중 일반인이 살 수 있는 곳은?")
with q2.container(border=True):
    st.page_link("pages/risk_tax.py", label="🚨 권유 문자 자가진단", help="받은 권유 문자를 붙여 넣으면 사기 신호를 찾아요")
    st.caption("'상장 확정', '재매입 보장' 같은 사기 신호 확인")
with q3.container(border=True):
    st.page_link("pages/trust.py", label="🧪 AI 신뢰도", help="일반 AI와 비교한 평가 결과")
    st.caption("근거 없이 물은 일반 AI와 정확도 비교")

# ① 검색창 → 기업명을 공시 브리핑 페이지로 넘김 (DART 실제 조회)
with st.form("search_form", border=False):
    col_input, col_btn = st.columns([5, 1], vertical_alignment="bottom")
    company_name = col_input.text_input(
        "기업 이름",
        placeholder="기업 이름을 입력하면 DART 공시를 브리핑해 드려요 (예: 컬리)",
        label_visibility="collapsed",
    )
    submitted = col_btn.form_submit_button("공시 브리핑", use_container_width=True)
st.caption("🔗 DART 연동 · 실시간 연결이 안 되면 🟡 저장 데이터(기준 시각 표시)로 대체해요" if DART_KEY else "⚪ DART API 키를 설정하면 실제 공시가 조회돼요")
if submitted and company_name.strip():
    st.session_state["pending_company"] = company_name.strip()
    st.switch_page("pages/dart_briefing.py")

# ② 거래·정보 플랫폼 바로가기 (카드 전체가 링크)
st.subheader("거래·정보 플랫폼 바로가기")
cols = st.columns(4)
for col, p in zip(cols, PLATFORMS):
    names = " · ".join(m[0] for m in p.get("menus", [])[:3])
    menu_line = f"<div style='font-size:12px; margin-top:8px;'>⭐ 추천 메뉴: {names}</div>" if names else ""
    col.markdown(
        f"""
<a href="{p['url']}" target="_blank" style="text-decoration:none; color:inherit;">
  <div style="border:1px solid rgba(128,128,128,0.25); border-radius:12px; padding:16px; min-height:200px; box-sizing:border-box;">
    <div style="font-size:28px;">{p['icon']}</div>
    <div style="font-weight:600; font-size:17px; margin:4px 0;">{p['name']} ↗</div>
    <span style="background:{p['badge_color']}; color:{p['badge_text']}; font-size:12px;
                 padding:2px 8px; border-radius:6px;">{p['badge']}</span>
    <div style="font-size:13px; opacity:0.75; margin-top:8px;">{p['desc']}</div>
    {menu_line}
  </div>
</a>
""",
        unsafe_allow_html=True,
    )

st.caption(f"⭐ 추천 메뉴는 각 플랫폼에서 투자 판단에 도움이 되는 메뉴예요. 설명과 바로가기는 📚 투자 가이드 맨 아래에 있어요. "
           f"(메뉴 위치 확인일 {MENUS_CHECKED})")

# ③ IPO 일정 / ④ 주목 종목·거래 TOP 5
left, right = st.columns(2)

with left:
    with st.container(border=True):
        offerings, src = [], {"type": "live"}
        if DART_KEY:
            try:
                offerings, src = fetch_offerings(DART_KEY, 30)
            except dart.DartError:
                offerings = []
        if offerings:
            st.markdown("#### 🚀 최근 증권신고서(지분증권) 제출")
            st.caption("공모주 청약이나 유상증자를 준비하는 기업이에요. (최근 30일, DART)")
            for d in offerings[:4]:
                market = dart.CORP_CLS.get(d.get("corp_cls", ""), "")
                url = dart.VIEWER_URL.format(rcept_no=d.get("rcept_no", ""))
                st.markdown(f"**{dart.fmt_date(d.get('rcept_dt', ''))}** · [{d.get('corp_name', '')}]({url}) — {market}")
            st.caption({"live": "🟢 DART 자동 조회", "db": f"🔵 DART 수집 데이터 ({src.get('collected', '')} 수집)"}.get(
                src["type"], f"🟡 저장된 DART 데이터 ({src.get('created', '')} 기준)")
                       + (f" · {min(4, len(offerings))}건 표시 / 총 {len(offerings)}건" if len(offerings) > 4 else f" · 총 {len(offerings)}건"))
        else:
            st.markdown("#### 🚀 상장 예비심사 청구 기업")
            ipo = load_csv("stocks.csv")
            for _, row in ipo[ipo["그룹"] == "상장 절차 진행"].head(4).iterrows():
                st.markdown(f"**{row['기업']}** · {row['섹터']} — {row['단계']}")
            st.caption("✋ 언론 보도 기준 · 확인일 2026-11-29")
        st.page_link("pages/ipo.py", label="IPO 일정 전체 보기 →")

with right:
    with st.container(border=True):
        view = st.segmented_control(
            "보기", ["주목 종목", "거래 TOP 5"], default="주목 종목",
            label_visibility="collapsed",
        )
        if view == "거래 TOP 5":
            st.markdown("#### 📊 Npay 비상장 거래 TOP 5")
            rank = load_csv("market_manual.csv").fillna("")
            rank = rank[rank["플랫폼"] == "Npay 비상장"].sort_values("순위").head(5)
            for _, row in rank.iterrows():
                st.markdown(f"**{row['순위']}위** · {row['기업']} — {md.fmt_value(row['값'], row['단위'])}")
            if len(rank):
                st.caption(f"✋ 수동 데이터 · {rank.iloc[0]['지표']} · 출처 {rank.iloc[0]['출처']} · "
                           f"{freshness_badge(rank['확인일'].min())}")
            st.caption("거래 순위이며 투자 추천이 아닙니다.")
            st.page_link("pages/market.py", label="시장 현황 보기 →")
        else:
            st.markdown("#### 🗂️ 주목 종목")
            stocks = load_csv("stocks.csv")
            # 세 구분에서 골고루 보여줌 (구분별 앞쪽 기업)
            picks = stocks.groupby("그룹", sort=False).head(2).head(5)
            for _, row in picks.iterrows():
                st.markdown(f"**{row['기업']}** · {row['섹터']} · {row['단계']}")
            st.caption(f"총 {len(stocks)}개 기업 · 언론 보도·플랫폼 직접 확인 기준 · 투자 추천이 아닙니다.")
            st.page_link("pages/stock_cards.py", label=f"종목 카드 {len(stocks)}개 보기 →")

# ④-2 관심 기업 새 공시 (수집기가 적재한 DB에서 한 번에 조회)
render_watch_recent()

# ⑤ 비상장 뉴스 — 기사를 수집하지 않고 네이버 뉴스 검색 결과로 연결 (약관상 AI 활용 제한)
with st.container(border=True):
    st.markdown("#### 📰 비상장 뉴스 바로가기")
    keywords = {"비상장주식": "비상장주식", "IPO·공모주": "공모주 청약", "장외주식": "장외주식",
                "K-OTC": "K-OTC", "상장 예비심사": "상장 예비심사"}
    cols = st.columns(len(keywords))
    for col, (label, q) in zip(cols, keywords.items()):
        col.link_button(label, f"https://search.naver.com/search.naver?where=news&sort=1&query={q}",
                        use_container_width=True)
    st.caption("🔗 버튼을 누르면 네이버 뉴스 최신순 검색 결과가 새 창으로 열려요. "
               "이 서비스는 뉴스를 수집하거나 AI 요약에 쓰지 않아요.")

# ⑥ 사기 주의 배너
st.warning(
    "전화·문자·리딩방에서 권유하는 장외주식은 사기일 수 있어요. "
    "거래 전 기업 실체와 정식 플랫폼 등록 여부를 꼭 확인하세요.",
    icon="🚨",
)

show_disclaimer()
