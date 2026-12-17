"""
비상장 주식투자 도움 에이전트 - 시작 파일
Streamlit 실행: streamlit run app.py
상단 메뉴(내비게이션)와 페이지 목록을 여기서 정합니다.
"""
import importlib
import os
import sys

import streamlit as st

# 12/17: 배포 서버가 코드를 새로 받아도 공용 모듈(utils 등)은 예전 것을 메모리에 들고 있는 일이 반복됨
# (12/08 캐시, 12/17 종목 카드 오류·면책 문구 미반영) → 파일이 바뀐 모듈만, 의존 순서대로 다시 불러옴
for _name in ("manual_data", "faq", "tax", "db", "dart", "financials", "checklist", "capital", "ai", "agent", "utils"):
    _mod = sys.modules.get(_name)
    _file = getattr(_mod, "__file__", None)
    if not _file or not os.path.exists(_file):
        continue
    _mtime = os.path.getmtime(_file)
    if getattr(_mod, "_loaded_mtime", None) != _mtime:   # 처음 보는 모듈도 한 번은 새로 불러옴
        _mod = importlib.reload(_mod)
    _mod._loaded_mtime = _mtime

st.set_page_config(
    page_title="비상장 주식투자 도움 에이전트",
    page_icon="📈",
    layout="wide",
)

# 상단 메뉴에 보일 페이지 목록 (순서대로 표시됨)
pages = [
    st.Page("pages/home.py", title="홈", icon="🏠", default=True),
    st.Page("pages/dart_briefing.py", title="공시 브리핑", icon="🔎"),
    st.Page("pages/ai_briefing.py", title="AI 브리핑", icon="💬"),
    st.Page("pages/stock_cards.py", title="종목 카드", icon="🗂️"),
    st.Page("pages/market.py", title="시장 현황", icon="📊"),
    st.Page("pages/ipo.py", title="IPO 일정", icon="📅"),
    st.Page("pages/risk_tax.py", title="리스크·세금", icon="⚠️"),
    st.Page("pages/guide.py", title="투자 가이드", icon="📚"),
    st.Page("pages/trust.py", title="AI 신뢰도", icon="🧪"),
]

nav = st.navigation(pages, position="top")
nav.run()
