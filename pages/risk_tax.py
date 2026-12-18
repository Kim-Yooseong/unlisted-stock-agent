"""
리스크·세금
- 리스크 FAQ (사기, 보호예수, 유상증자·CB) / 세금 FAQ — data/guide_faq.csv (페이지=risk)
- 세금 참고 계산기 — tax.py (2026년 세법 기준)
"""
import streamlit as st

import ai
import tax
from utils import load_faq, render_faq, show_disclaimer

st.title("⚠️ 리스크·세금")
st.caption("비상장주식은 정보가 적고 거래가 어려워서 상장주식보다 위험이 커요. 사기 유형, 상장 후 위험, 세금을 정리했어요.")

# 12/17 해외 벤치마킹: 영국 FCA '2분 위험 요약', 호주 ASIC 위험 확인, 일본 주주 커뮤니티 위험 안내를 참고해 직접 작성
with st.container(border=True):
    st.markdown("#### ⏱️ 2분 위험 요약 · 비상장주식에 투자하기 전에")
    st.markdown(
        "1. **정보가 적어요.** 상장회사와 달리 사업보고서를 내지 않는 회사가 많고, 회계감사를 받지 않는 회사도 있어요.\n"
        "2. **원할 때 못 팔 수 있어요.** 사려는 사람이 없으면 오래 묶이고, 회사가 상장하지 못하면 팔 곳이 거의 없어요.\n"
        "3. **가격이 정해져 있지 않아요.** 플랫폼에 보이는 가격은 몇 건의 거래로 정해진 값이라, 실제로 그 값에 팔린다는 보장이 없어요.\n"
        "4. **지분이 희석될 수 있어요.** 회사가 새 주식이나 전환사채를 발행하면 내 주식의 몫이 줄어들어요.\n"
        "5. **사기 권유가 많아요.** '상장 확정', '원금 보장'을 말하며 증권사 계좌가 아닌 곳으로 돈을 보내라면 멈추세요."
    )
    st.caption("💡 해외 규제기관의 경험칙: 이런 고위험 투자에는 **전체 자산의 10% 넘게 넣지 않는 것**이 좋아요. "
               "· 참고: 영국 금융감독청(FCA) 고위험 투자 위험 요약 규정, 일본증권업협회 주주 커뮤니티 위험 안내, 금융감독원 소비자경보")
    # 영국 FCA 'Warning List'(무인가 업체 목록)처럼, 권유한 곳이 정식 업체인지 직접 확인하는 공식 도구로 연결
    st.markdown("**권유받았다면 공식 도구로 먼저 확인하세요**")
    l1, l2, l3 = st.columns(3)
    l1.link_button("🔍 파인 · 제도권 금융회사 조회 ↗", "https://fine.fss.or.kr", use_container_width=True)
    l2.link_button("📑 DART · 회사 공시 확인 ↗", "https://dart.fss.or.kr", use_container_width=True)
    l3.link_button("☎️ 금융감독원 · 상담·신고 1332 ↗", "https://www.fss.or.kr", use_container_width=True)
    # 호주 ASIC처럼 '읽고 이해했다'는 확인 (투자를 막지는 않고, 스스로 한 번 더 생각하게 함)
    if st.checkbox("위 5가지 위험을 읽고 이해했어요", key="risk_ack"):
        st.success("좋아요. 투자는 잃어도 괜찮은 돈으로, 한 회사에 몰지 말고 나눠서 하세요.")
    st.page_link("pages/guide.py", label="📚 투자 가이드에서 자세히 보기 →")

# 12/18 첫 실제 사용자 의견(운용사 리서치 1년차): "미시 수치뿐 아니라 금리 등 거시 환경도 종합해서 봐야 한다"
# → 전망·해석은 하지 않고(추천·전망 금지 원칙), 공식 수치와 확인일, 원문 링크만 보여 줌
BASE_RATE, BASE_RATE_DECIDED, MARKET_CHECKED = "연 3.25%", "2026-11-26", "2026-12-18"
with st.container(border=True):
    st.markdown("#### 🌐 시장 환경 참고 · 해석 없이 공식 수치와 링크만")
    st.markdown(f"🏦 **한국은행 기준금리 {BASE_RATE}** ({BASE_RATE_DECIDED} 금융통화위원회 결정 · 확인일 {MARKET_CHECKED})")
    st.caption("금리와 공모주 시장 분위기는 비상장 기업의 투자 유치·상장 일정의 배경이 되는 정보예요. "
               "이 숫자가 특정 기업에 좋다·나쁘다는 뜻은 아니고, 판단은 직접 하세요. "
               "기준금리는 금통위 결정 때마다 바뀌니 최신 값은 링크에서 확인하세요.")
    m1, m2, m3 = st.columns(3)
    m1.link_button("🏦 한국은행 · 기준금리 추이 ↗",
                   "https://www.bok.or.kr/portal/singl/baseRate/list.do?dataSeCd=01&menuNo=200643",
                   use_container_width=True)
    m2.link_button("📊 38 · 공모주 수요예측 결과 ↗", "https://www.38.co.kr/html/fund/?o=r1", use_container_width=True)
    m3.link_button("📝 38 · 예비심사 청구·승인 ↗", "https://www.38.co.kr/html/ipo/ipo.htm?key=2",
                   use_container_width=True)

faqs =[f for f in load_faq() if f["페이지"] == "risk"]
focus = st.session_state.pop("guide_focus", None)

tab_check, tab_risk, tab_calc, tab_tax = st.tabs(["🚨 권유 자가진단", "⚠️ 위험 요소", "🧮 세금 계산기 (참고용)", "📋 세금 Q&A"])

# 12/14 비상장 사기 사례 조사 + 금감원 소비자경보 반영: 권유를 받았을 때 스스로 확인하는 도구 (규칙, AI 판단 아님)
SELF_CHECK = [
    "'곧 상장한다', '상장 확정·임박'이라고 했다",
    "원금 보장이나 '상장 실패 시 재매입'을 약속했다 (약정서 포함)",
    "주식을 무료로 주거나, 첫 거래에서 수익을 맛보게 해 줬다",
    "'공모가보다 싸게', '몇 배 수익'을 말했다",
    "판매자를 금융소비자정보포털 '파인'에서 찾을 수 없거나, 증권사 계좌가 아닌 개인·법인 계좌로 입금하라고 했다",
]

with tab_check:
    st.markdown("비상장주식을 사라는 **문자·전화·리딩방 권유**를 받았다면 아래를 확인해 보세요. "
                "금융감독원이 경고한 투자사기 수법과 얼마나 겹치는지 보여 줘요.")
    hits = sum(st.checkbox(text, key=f"sc_{i}") for i, text in enumerate(SELF_CHECK))
    if hits >= 2:
        st.error(f"🚨 금감원이 경고한 전형적인 투자사기 수법과 **{hits}가지**가 겹쳐요. 돈을 보내기 전에 멈추고 "
                 "금감원 ☎1332에 상담하세요.")
    elif hits == 1:
        st.warning("⚠️ 사기 신호가 1가지 있어요. 아래 세 가지를 꼭 확인하세요.")
    else:
        st.info("체크한 신호가 없어요. 그래도 아래 세 가지는 확인하세요.")
    st.markdown("- 판매 업체가 **금융당국 인가·등록** 업체인가요? (금융소비자정보포털 '파인')\n"
                "- 그 회사가 **DART에 증권신고서**를 냈나요? (🔎 공시 브리핑 → 투자 전 체크리스트 '공모 서류')\n"
                "- 거래가 **내 증권사 계좌로 결제되는 플랫폼**(Npay 비상장·서울거래 비상장·K-OTC)에서 이뤄지나요?")

    st.divider()
    st.markdown("**받은 문자나 메시지를 붙여 넣어 보세요** — 규칙으로 사기 권유 신호를 찾아요. (AI 판단 아님, 내용은 저장하지 않아요)")
    msg = st.text_area("권유 메시지", placeholder="예: [OO인베스트먼트] 다음 달 상장 확정 종목, 지금 사면 3배! 상장 실패 시 전액 재매입 보장",
                       label_visibility="collapsed")
    if msg.strip():
        notice = ai.fraud_notice(msg, strict=False)
        if notice:
            st.error(notice)
        else:
            st.success("규칙에서 찾은 사기 신호는 없어요. 그래도 위의 세 가지는 꼭 확인하세요.")
    st.caption("출처: 금융감독원 소비자경보(비상장주식 '상장 임박' 투자사기, 2025-15호·2026-1호), 금감원 비상장주식 투자 유의 당부. "
               "자가진단은 투자 판단이 아니라 알려진 사기 수법과 비교하는 도구예요.")
    st.page_link("pages/dart_briefing.py", label="🔎 권유받은 기업, DART에서 확인하기 →")

with tab_risk:
    for item in [f for f in faqs if f["주제"] != "세금"]:
        render_faq(item, expanded=(item["id"] == focus))
    st.page_link("pages/dart_briefing.py", label="🔎 권유받은 기업, DART에서 확인하기 →")

with tab_tax:
    for item in [f for f in faqs if f["주제"] == "세금"]:
        render_faq(item, expanded=True)

with tab_calc:
    st.markdown("비상장주식을 한 번 팔았을 때 낼 세금을 **대략** 계산해요. "
                f"({tax.BASIS_DATE} 확인한 2026년 세법 기준, 그해 다른 매도는 없다고 가정)")
    with st.form("tax_form"):
        c1, c2, c3 = st.columns(3)
        buy = c1.number_input("산 가격 (1주, 원)", min_value=0, value=10_000, step=1_000)
        sell = c2.number_input("판 가격 (1주, 원)", min_value=0, value=15_000, step=1_000)
        qty = c3.number_input("수량 (주)", min_value=1, value=1_000, step=100)
        c4, c5, c6 = st.columns(3)
        size = c4.selectbox("회사 규모", tax.SIZES, help="세법상 중소기업인지는 회사 공시나 감사보고서로 확인해요.")
        venue = c5.radio("어디서 팔았나요?", ["Npay·서울거래·직거래 등", "K-OTC"])
        major = c6.checkbox("대주주예요", help="지분율이 높거나 보유 금액이 큰 경우예요. 대부분의 개인은 소액주주예요.")
        held = c6.checkbox("1년 이상 보유했어요", value=True)
        submitted = st.form_submit_button("계산하기", type="primary")
    if submitted:
        r = tax.calc(buy, sell, int(qty), size, major, "kotc" if venue == "K-OTC" else "other", held)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("양도차익", f"{r['양도차익']:,.0f}원")
        m2.metric("세금 합계", f"{r['세금합계']:,.0f}원")
        m3.metric("세후 이익", f"{r['세후이익']:,.0f}원")
        m4.metric("적용 세율", r["적용세율"].split(" (")[0])
        st.markdown(
            f"- 증권거래세 ({r['증권거래세율']}): **{r['증권거래세']:,.0f}원**\n"
            f"- 양도소득세 ({r['적용세율']}): **{r['양도소득세']:,.0f}원** · 과세표준 {r['과세표준']:,.0f}원 (기본공제 250만 원 차감)\n"
            f"- 지방소득세 (양도소득세의 10%): **{r['지방소득세']:,.0f}원**"
        )
        for n in r["참고"]:
            st.caption(f"ℹ️ {n}")
    st.warning("참고용 계산이에요. 실제 세금은 보유 기간, 다른 거래, 공제 등에 따라 달라지니 신고 전에 "
               "국세청 홈택스나 세무사에게 꼭 확인하세요.", icon="🧾")

show_disclaimer()
