"""
투자 가이드 - "왜 살 수 없는지, 그럼 어떻게 하는지"를 FAQ로 설명
내용은 data/guide_faq.csv (페이지=guide). 새 질문은 CSV에 한 줄 추가하면 됩니다.
"""
import streamlit as st

import faq
from utils import load_csv, load_faq, render_faq, show_disclaimer

st.title("📚 투자 가이드")
st.caption("비상장주식을 사기 전에 꼭 알아야 할 것들을 질문과 답으로 정리했어요. "
           "답마다 출처와 확인일이 붙어 있어요.")

faqs = load_faq()
focus = st.session_state.pop("guide_focus", None)  # 종목 카드의 '왜?' 버튼에서 넘어온 질문

# ----- 검색 -----
query = st.text_input("궁금한 점 검색", placeholder="비통일 주권, 전문종목, 공모주 청약…")
if query:
    hits = faq.search_faq(query, faqs, top=3)
    if hits:
        for item in hits:
            render_faq(item, expanded=True)
    else:
        st.info("관련된 답을 찾지 못했어요. 아래 목록을 살펴보거나 AI 브리핑에 물어보세요.")
    st.divider()

# ----- 주제별 FAQ -----
guide_items = [f for f in faqs if f["페이지"] == "guide"]
for topic in dict.fromkeys(f["주제"] for f in guide_items):
    st.subheader(topic)
    for item in guide_items:
        if item["주제"] == topic:
            render_faq(item, expanded=(item["id"] == focus))

# ----- 종목별 상황 -----
st.subheader("종목 카드 기업은 지금 살 수 있을까?")
st.caption("✋ 직접 확인한 정보예요. 날짜가 지나면 바뀌었을 수 있어요.")
stocks = load_csv("stocks.csv").fillna("")
st.dataframe(
    stocks[["기업", "주권구분", "거래플랫폼", "플랫폼비고", "플랫폼확인일"]].rename(
        columns={"주권구분": "주권", "거래플랫폼": "등록된 플랫폼", "플랫폼비고": "비고", "플랫폼확인일": "확인일"}),
    hide_index=True, use_container_width=True,
)

# ----- 더 알아보기: 플랫폼·공식 안내 바로가기 (12/17) -----
# 다른 서비스의 글은 옮기지 않고(저작권·약관) 링크로 연결. 공통 내용은 위 FAQ에 공식 출처로 직접 작성
st.subheader("🔗 더 알아보기 · 플랫폼과 공식 기관 안내")
st.caption("플랫폼마다 다른 절차(계좌·수수료·이벤트)는 각 플랫폼 안내가 가장 정확해요. 새 창으로 열려요.")
LINKS = [
    ("🏛️ K-OTC", [
        ("자주 묻는 질문", "https://www.k-otc.or.kr/public/board/faqList"),
        ("투자자 유의사항", "https://www.k-otc.or.kr/public/rule/investorNotice"),
        ("기업·기술 분석보고서", "https://www.k-otc.or.kr/public/invest/corpReport"),
        ("참여 증권사", "https://www.k-otc.or.kr/public/rule/tradeComp"),
    ]),
    ("🔵 서울거래 비상장", [
        ("자주 묻는 질문", "https://www.seoulexchange.kr/boards/faq/"),
        ("비상장 기업 백과사전 (노션)", "https://seoulex.notion.site/by-33d75704424e4087988f1d06fe62b626"),
        ("투자자 안내 사항", "https://www.seoulexchange.kr/info/invest"),
    ]),
    ("🟢 Npay 비상장", [
        ("첫 화면 (자주하는 질문·공지사항 메뉴)", "https://ustock.naver.com"),
    ]),
]
for title, items in LINKS:
    st.markdown(f"**{title}**")
    cols = st.columns(len(items))
    for col, (label, url) in zip(cols, items):
        col.link_button(f"{label} ↗", url, use_container_width=True)
st.caption("K-OTC 기업·기술 분석보고서는 금융투자협회가 공개하는 기업 분석 자료라, 종목 카드에 없는 기업을 살펴볼 때 도움이 돼요.")

show_disclaimer()
