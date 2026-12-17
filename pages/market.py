"""
시장 현황 - 플랫폼별 거래 순위 (수동 데이터)
공개 API가 없어 크롤링하지 않고, 출처·확인일·확인 방법과 함께 직접 입력합니다.
확인일이 오래되면 자동으로 '오래된 정보'로 표시합니다.
"""
import pandas as pd
import streamlit as st

import manual_data as md
from utils import freshness_badge, load_csv, show_data_sources, show_disclaimer

st.title("📊 시장 현황")
st.caption("장외 거래 플랫폼별로 많이 거래된 종목이에요. ✋ **수동 데이터**라서 값마다 출처와 확인일이 붙고, "
           "확인한 지 30일이 지나면 🔴 오래된 정보로 표시돼요. 거래 순위이며 투자 추천이 아닙니다.")

# 기본 데이터 + 이번 접속에서 입력한 데이터
base = load_csv("market_manual.csv").fillna("").astype(str).to_dict("records")
rows = md.merge(base, st.session_state.get("manual_rows", []))

tab_view, tab_about = st.tabs(["📊 순위 보기", "ℹ️ 데이터 출처 안내"])
# 12/17: 방문자에게 관리자 화면처럼 보여 '데이터 입력' 탭은 숨김. 갱신은 data/market_manual.csv를 직접 고쳐 GitHub에 반영

# ----- 순위 보기 -----
with tab_view:
    platform = st.segmented_control("플랫폼", md.PLATFORMS, default="Npay 비상장") or "Npay 비상장"
    sel = [r for r in rows if r["플랫폼"] == platform]
    if not sel:
        st.info(f"{platform}은(는) 아직 확인된 데이터가 없어요. 직접 확인한 값이 생기면 반영할게요.")
    else:
        f = md.freshness(min(r["확인일"] for r in sel))
        msg = f"{sel[0]['지표']} · {f['icon']} {f['label']}"
        (st.error if f["level"] == "stale" else st.warning if f["level"] == "check" else st.success)(msg)
        table = pd.DataFrame([{
            "순위": int(r["순위"]),
            "기업": r["기업"],
            "값": md.fmt_value(r["값"], r["단위"]),
            "상태": freshness_badge(r["확인일"]),
            "확인일": r["확인일"],
            "확인 방법": "✋ " + r["확인방법"],
            "출처": r["출처URL"] or None,
        } for r in sel])
        st.dataframe(table, hide_index=True, use_container_width=True,
                     column_config={"출처": st.column_config.LinkColumn("출처", display_text=sel[0]["출처"] + " ↗")})
        st.caption("38커뮤니케이션은 게시판 형태라 순위에서 제외했어요.")

# ----- 데이터 출처 안내 -----
with tab_about:
    st.markdown("이 서비스의 데이터는 **자동(API)** 으로 가져오는 것과 **수동(직접 확인)** 으로 넣는 것이 나뉘어 있어요.")
    show_data_sources()
    st.download_button("📥 현재 순위 데이터 CSV로 내려받기", md.to_csv(rows).encode("utf-8-sig"),
                       file_name="market_manual.csv", mime="text/csv")

show_disclaimer()
