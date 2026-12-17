"""
종목 카드 - 주목 비상장 기업 15곳 (data/stocks.csv)
각 카드에서 'DART 공시 브리핑 보기'를 누르면 실제 DART 공시를 확인할 수 있습니다.
"""
import importlib
from urllib.parse import quote

import streamlit as st

import manual_data

from utils import PLATFORMS, WATCH_DAYS, freshness_badge, load_csv, show_disclaimer, watch_recent, why_faq

st.title("🗂️ 종목 카드")
st.caption("최근 상장 절차를 밟거나 투자 유치·장외 거래로 주목받는 비상장 기업이에요. "
           "뉴스를 바탕으로 정리했고, 카드마다 출처와 확인일을 적었어요. 투자 추천이 아닙니다.")

stocks = load_csv("stocks.csv").fillna("")
# 12/17: 배포 서버가 예전 manual_data 모듈을 메모리에 들고 있으면 새 함수가 없어 오류 → 그때만 다시 불러옴
if not hasattr(manual_data, "other_ranked_companies"):
    importlib.reload(manual_data)
PRICES = manual_data.load_prices()
PLATFORM_URL = {p["name"]: p["url"] for p in PLATFORMS}
GROUP_ICON = {"상장 절차 진행": "🚀", "상장 준비(Pre-IPO)": "🌱", "장외 거래 인기": "🔥"}

# 12/17 '기업이 너무 적다' 피드백: 검증 카드가 적은 이유를 밝히고, 다른 기업으로 가는 길을 바로 제공
st.markdown(f"**검증 카드 {len(stocks)}곳** · 카드마다 사람이 출처·확인일·거래 가능 여부를 직접 확인해 만들어서 수가 적어요. "
            "아래쪽 **📋 순위·가격 화면에 오른 다른 기업**과, 아래 검색으로 DART에 등록된 **모든 기업**을 볼 수 있어요.")
q1, q2 = st.columns([4, 1], vertical_alignment="bottom")
other = q1.text_input("찾는 기업이 없나요?", placeholder="기업 이름 (예: 빗썸, SK에코플랜트, 티맥스소프트)")
if q2.button("🔎 공시 브리핑", use_container_width=True, disabled=not other.strip()):
    st.session_state["pending_company"] = other.strip()
    st.switch_page("pages/dart_briefing.py")

# ----- 필터 -----
f1, f2 = st.columns([3, 2])
group = f1.segmented_control("구분", ["전체"] + list(GROUP_ICON), default="전체") or "전체"
sector = f2.selectbox("섹터", ["전체"] + sorted(stocks["섹터"].unique()))
view = stocks
if group != "전체":
    view = view[view["그룹"] == group]
if sector != "전체":
    view = view[view["섹터"] == sector]
st.caption(f"{len(view)}개 기업")


def platform_text(s) -> str:
    value = s["거래플랫폼"]
    if not value:
        return "✋ 등록 여부 확인 필요 · 비통일 주권이면 일반인 거래가 어려울 수 있어요"
    links = [f"[{name.strip()} ↗]({PLATFORM_URL.get(name.strip(), '#')})" for name in value.split(",")]
    checked = f" · ✋ {s['플랫폼확인방법']} · {freshness_badge(s['플랫폼확인일'])}" if s["플랫폼확인일"] else ""
    return " · ".join(links) + checked


# ----- 관심 기업 최근 공시 (DB 한 번 조회) -----
recent_items, recent_label = watch_recent()
recent_by_code = {}
for d in recent_items:
    recent_by_code.setdefault(d.get("corp_code", ""), []).append(d)

# ----- 카드 (한 줄에 2개) -----
rows = [view.iloc[i:i + 2] for i in range(0, len(view), 2)]
for pair in rows:
    cols = st.columns(2)
    for col, (_, s) in zip(cols, pair.iterrows()):
        with col.container(border=True):
            st.markdown(f"#### {s['기업']}")
            st.markdown(f"`{GROUP_ICON.get(s['그룹'], '')} {s['그룹']}` `{s['섹터']}` `{s['단계']}`")
            st.markdown(f"**{s['한줄소개']}**")
            st.markdown(f"📌 {s['최근이슈']}")
            st.markdown(f"🏦 거래 플랫폼: {platform_text(s)}")
            if s.get("플랫폼비고"):
                st.caption(f"ℹ️ {s['플랫폼비고']}")
            prices = PRICES.get(s["기업"], [])
            if prices:
                # 12/17: 미국 Forge처럼 플랫폼별 가격을 나란히 (사람이 화면을 보고 옮긴 값, 실제 체결 보장 아님)
                checked = prices[0]["확인시각"]
                st.markdown("💰 가격 참고: " + " · ".join(manual_data.price_text(r) for r in prices))
                gap = manual_data.price_gap(prices)
                st.caption(f"✋ {checked} 화면 기준 · {freshness_badge(checked[:10])} · 실제로 이 가격에 거래된다는 보장은 없어요"
                           + (f" · {gap}" if gap else ""))
            if s.get("주권구분") == "통일 주권":
                st.markdown("🔐 주권: **통일 주권** · 증권사 계좌로 장외 거래할 수 있는 형태예요")
            elif s.get("주권구분") == "비통일 주권":
                st.markdown("🔐 주권: **비통일 주권** · 플랫폼에서 가격 조회가 제한되고 일반 투자자 거래가 어려워요")
            why = why_faq(s)
            if why and st.button(f"❓ {why[1]}", key=f"why_{s['기업']}", use_container_width=True):
                st.session_state["guide_focus"] = why[0]
                st.switch_page("pages/guide.py")
            st.caption(f"✋ 출처: [{s['출처명']}]({s['출처URL']}) · 확인일 {s['확인일']} ({freshness_badge(s['확인일'])})")
            code = str(s.get("DART고유번호", "")).split(".")[0].zfill(8)
            new_items = recent_by_code.get(code, [])
            if new_items:
                latest = new_items[0]
                dt = latest.get("rcept_dt", "")
                st.markdown(f"🆕 **최근 {WATCH_DAYS}일 새 공시 {len(new_items)}건** · "
                            f"[{latest.get('report_nm', '').strip()}](https://dart.fss.or.kr/dsaf001/main.do?rcpNo={latest.get('rcept_no', '')}) "
                            f"({dt[4:6]}/{dt[6:]})")
            st.caption(f"🔔 새 공시 휴대폰 알림: DART 앱 → My공시설정에 '{s['DART검색어']}' 등록")
            b1, b2 = st.columns(2)
            if b1.button("🔎 DART 공시 브리핑", key=f"dart_{s['기업']}", use_container_width=True):
                st.session_state["pending_company"] = s["DART검색어"]
                st.switch_page("pages/dart_briefing.py")
            # 12/17: 기업별 최신 뉴스 — 기사를 수집하지 않고 네이버 뉴스 최신순 검색으로 연결
            b2.link_button("📰 최신 뉴스 ↗", f"https://search.naver.com/search.naver?where=news&sort=1&query={quote(s['기업'])}",
                           use_container_width=True)

# ----- 간이 카드: 시장 현황·가격 화면에 오른 다른 기업 (12/17) -----
# 직접 확인한 순위·가격 데이터만 모아 보여 줌. 회사 소개는 지어내지 않고 공시 브리핑·뉴스로 연결
others = manual_data.other_ranked_companies(set(stocks["기업"]), PRICES)
if others:
    st.subheader(f"📋 순위·가격 화면에 오른 다른 기업 ({len(others)}곳)")
    st.caption("시장 현황에서 직접 확인한 거래 순위·가격에 나온 기업이에요. 검증 카드처럼 회사 소개를 정리하지 않았으니, "
               "공시 브리핑과 뉴스로 확인하세요. 순위는 많이 거래된 순서일 뿐 추천이 아니에요.")
    grid = st.columns(3)
    for i, (name, info) in enumerate(others.items()):
        with grid[i % 3].container(border=True):
            st.markdown(f"**{name}**" + (" `전문종목`" if info["pro"] else ""))
            st.caption(" · ".join(info["lines"]))
            st.caption(f"✋ 직접 확인 · {freshness_badge(info['checked'])}")
            c1, c2 = st.columns(2)
            if c1.button("🔎 공시", key=f"o_dart_{name}", use_container_width=True):
                st.session_state["pending_company"] = name
                st.switch_page("pages/dart_briefing.py")
            c2.link_button("📰 뉴스 ↗", f"https://search.naver.com/search.naver?where=news&sort=1&query={quote(name)}",
                           use_container_width=True)

st.info("💡 비상장 기업 중 **통일주권**을 발행한 곳만 증권사 계좌로 사고팔 수 있어요. "
        "거래 플랫폼이 비어 있는 기업은 각 플랫폼에서 직접 검색해 등록 여부를 확인해 주세요.")
show_disclaimer()
