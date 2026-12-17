"""
투자 가이드 - "왜 살 수 없는지, 그럼 어떻게 하는지"를 FAQ로 설명
내용은 data/guide_faq.csv (페이지=guide). 새 질문은 CSV에 한 줄 추가하면 됩니다.
"""
import streamlit as st

import faq
from utils import MENUS_CHECKED, PLATFORMS, load_csv, load_faq, render_faq, show_disclaimer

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

# ----- 더 알아보기: 플랫폼별 추천 메뉴 (12/17) -----
# 다른 서비스의 글은 옮기지 않고(저작권·약관) 어디에 무엇이 있는지 안내 + 링크. 공통 내용은 위 FAQ에 공식 출처로 직접 작성
st.subheader("🔗 더 알아보기 · 플랫폼별 추천 메뉴")
st.caption(f"이 서비스는 거래 플랫폼을 대신하지 않고, 판단에 필요한 정보를 모아 연결해요. 플랫폼마다 다른 절차(계좌·수수료·청약)는 "
           f"각 플랫폼 안내가 가장 정확해요. 메뉴 위치는 {MENUS_CHECKED}에 직접 확인했어요. (새 창)")
for p in [x for x in PLATFORMS if x.get("menus")]:
    with st.container(border=True):
        st.markdown(f"**{p['icon']} {p['name']}** · {p['badge']}")
        for label, url, where in p["menus"]:
            c1, c2 = st.columns([1, 2], vertical_alignment="center")
            c1.link_button(f"{label} ↗", url, use_container_width=True)
            c2.caption(where)
st.caption("Npay 비상장은 메뉴별 주소가 따로 없어 첫 화면으로 연결돼요. 위쪽 메뉴에서 골라 주세요.")
st.warning("⚠️ 38커뮤니케이션의 '팝니다·삽니다' 매매 게시판과 추천종목 게시판은 개인 간 직거래·권유가 오가는 곳이라 추천하지 않아요. "
           "증권사 계좌를 거치지 않는 직거래는 돈을 보내고 주식을 못 받는 피해가 생길 수 있어요.")

show_disclaimer()
