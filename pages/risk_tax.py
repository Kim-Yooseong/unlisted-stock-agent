"""
리스크·세금
- 리스크 FAQ (사기, 보호예수, 유상증자·CB) / 세금 FAQ — data/guide_faq.csv (페이지=risk)
- 세금 참고 계산기 — tax.py (2026년 세법 기준)
"""
import streamlit as st

import tax
from utils import load_faq, render_faq, show_disclaimer

st.title("⚠️ 리스크·세금")
st.caption("비상장주식은 정보가 적고 거래가 어려워서 상장주식보다 위험이 커요. 사기 유형, 상장 후 위험, 세금을 정리했어요.")

faqs = [f for f in load_faq() if f["페이지"] == "risk"]
focus = st.session_state.pop("guide_focus", None)

tab_risk, tab_calc, tab_tax = st.tabs(["⚠️ 위험 요소", "🧮 세금 계산기 (참고용)", "📋 세금 Q&A"])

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
