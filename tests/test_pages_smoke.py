"""
12/17 페이지 스모크 테스트: 모든 페이지가 오류 없이 열리는지 (Streamlit AppTest)
- API 키 없이 실행 → DART는 저장 데이터, AI는 규칙 대체로 동작해야 함
- streamlit이 없는 환경에서는 건너뜀 (GitHub Actions에서 매번 실행)
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
testing = pytest.importorskip("streamlit.testing.v1")

PAGES = ["home", "dart_briefing", "ai_briefing", "stock_cards", "market", "ipo", "risk_tax", "guide", "trust"]


@pytest.mark.parametrize("page", PAGES)
def test_page_opens_without_error(page, monkeypatch):
    for key in ("DART_API_KEY", "GEMINI_API_KEY", "SUPABASE_URL", "SUPABASE_KEY", "SUPABASE_ANON_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(ROOT)
    at = testing.AppTest.from_file(str(ROOT / "pages" / f"{page}.py"), default_timeout=60)
    at.run()
    assert not at.exception, f"{page}: {[e.value for e in at.exception]}"
