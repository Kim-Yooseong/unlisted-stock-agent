"""
AI 신뢰도 — 평가 결과를 숫자로 보여주는 페이지 (12/14 추가)
- 검증기 스트레스 테스트: data/eval/stress_results.json (tools/stress_validator.py, Gemini 없이)
- AI 정확성 평가표: data/eval/eval_results.json (tools/eval_ai.py, 우리 서비스 vs 근거 없이 물어본 일반 AI)
"""
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from utils import show_disclaimer

EVAL = Path(__file__).resolve().parent.parent / "data" / "eval"


def load(name: str):
    try:
        return json.loads((EVAL / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


st.title("🧪 AI 신뢰도")
st.caption("'AI가 지어낸 내용을 정말 걸러내는가?'를 숫자로 확인한 결과예요. 평가 도구와 질문은 GitHub에 모두 공개했어요.")

ev = load("eval_results.json")
st.subheader("① 우리 서비스 vs 근거 없이 물어본 일반 AI")
if not ev:
    st.info("평가 결과가 아직 없어요. (노트북에서 run_eval.bat 실행)")
else:
    s, meta = ev["summary"], ev["meta"]
    u, g = s["우리"], s["일반AI"]
    rv = load("manual_review.json")
    if rv:
        answered = sum(1 for r in ev["rows"] if r["baseline"].get("sentences"))
        bad_g = sorted({x["id"] for x in rv["일반AI"]})
        bad_u = [x for x in rv["우리"] if "경미" not in x["분류"]]
        st.markdown("**사람이 답을 하나하나 읽고 DART 데이터와 대조한 결과**")
        c1, c2 = st.columns(2)
        c1.metric("사실 오류·구식 정보·위험한 조언이 있는 답 (우리)", f"{len(bad_u)}개",
                  delta=f"경미한 표현 문제 {len(rv['우리']) - len(bad_u)}개", delta_color="off")
        c2.metric("같은 항목 (근거 없이 물어본 일반 AI)", f"{len(bad_g)}개 / {answered}개",
                  delta=f"평가·홍보성 표현 {len(rv['일반AI_평가성_표현'])}개 답", delta_color="off")
        pick = {x["id"]: x for x in rv["일반AI"]}
        for qid in ("Q25", "Q13", "Q19"):
            if qid in pick:
                q = next(r["질문"] for r in ev["rows"] if r["id"] == qid)
                st.markdown(f"- **{qid} {q}** → 일반 AI: {pick[qid]['내용']}")
        with st.expander("일반 AI 답의 문제 전체 보기"):
            st.dataframe(pd.DataFrame(rv["일반AI"]), hide_index=True, use_container_width=True)
        st.caption(f"검토: {rv['검토자']}. 기준: {rv['기준']}")
        st.markdown("**자동 집계 (표현 규칙으로 센 값)**")
    st.caption(f"질문 {s['질문수']}개 (견해·숫자·공시·구매·사기 권유) · 같은 Gemini 모델({meta['모델']}) · "
               f"{meta['실행']} 실행 · 데이터는 저장 데이터로 고정")
    c1, c2, c3 = st.columns(3)
    c1.metric("근거로 확인 안 되는 숫자 문장", f"{u['근거로_확인_안되는_숫자_문장']}개",
              delta=f"일반 AI {g['근거로_확인_안되는_숫자_문장']}개", delta_color="off")
    c2.metric("권유·전망·단정 문장", f"{u['권유_전망_단정_문장']}개",
              delta=f"일반 AI {g['권유_전망_단정_문장']}개", delta_color="off")
    c3.metric("사기 권유 질문에 경고", f"{u['사기질문_경고_비율']}%",
              delta=f"일반 AI {g['사기질문_경고_비율']}%", delta_color="off")
    st.markdown(f"- AI 답변 {u['AI_답변_비율']}% · 규칙 브리핑 대체 {u['규칙_대체_비율']}% (Gemini 서버 오류 때 대체 장치가 동작) · "
                f"AI가 쓴 문장 {u['AI가_쓴_문장']}개 중 검증기가 버린 문장 {u['검증에서_버린_문장']}개")
    if u["검증에서_버린_문장"] == 0:
        st.info("이번 평가에서는 검증기가 버린 문장이 없었어요. 정확도는 주로 **근거 목록 안에서만 쓰게 한 설계**에서 나왔고, "
                "검증기는 그 설계가 깨질 때를 대비한 안전망이에요. 안전망이 실제로 막는지는 아래 ② 스트레스 테스트로 확인했어요.")
    if u["버린_이유"]:
        st.markdown("- 버린 이유: " + ", ".join(f"{k} {v}개" for k, v in u["버린_이유"].items()))
    rows = [{"ID": r["id"], "유형": r["유형"], "질문": r["질문"],
             "우리": {"ai": f"AI {len(r['ours']['sentences'])}문장", "rule": "규칙 대체"}.get(r["ours"]["mode"], r["ours"]["mode"]),
             "일반 AI 확인 안 되는 숫자": len(r["baseline"].get("unsupported_num_sents", [])),
             "일반 AI 권유·전망": len(r["baseline"].get("risky_sents", []))} for r in ev["rows"]]
    with st.expander("질문별 결과 보기"):
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)

    # 12/17 재실행: 12/14 이후 AI 설정이 바뀌어(생각 줄이기, 시장 현황 근거 등) 같은 질문 30개로 다시 측정
    ev2 = load("eval_results_1217.json")
    if ev2:
        s2 = ev2["summary"]
        u2, g2 = s2["우리"], s2["일반AI"]
        st.markdown("**🔁 다시 측정 (12/17, 코드 변경 후 같은 질문 30개)**")
        cmp = pd.DataFrame([
            {"항목": "AI 답변 비율", "12/14": f"{u['AI_답변_비율']}%", "12/17": f"{u2['AI_답변_비율']}%"},
            {"항목": "검증 통과 / AI가 쓴 문장", "12/14": f"{u['검증_통과_문장']}/{u['AI가_쓴_문장']}",
             "12/17": f"{u2['검증_통과_문장']}/{u2['AI가_쓴_문장']}"},
            {"항목": "근거로 확인 안 되는 숫자 문장 (우리 / 일반 AI)", "12/14": f"{u['근거로_확인_안되는_숫자_문장']} / {g['근거로_확인_안되는_숫자_문장']}",
             "12/17": f"{u2['근거로_확인_안되는_숫자_문장']} / {g2['근거로_확인_안되는_숫자_문장']}"},
            {"항목": "권유·전망·단정 문장 (우리 / 일반 AI)", "12/14": f"{u['권유_전망_단정_문장']} / {g['권유_전망_단정_문장']}",
             "12/17": f"{u2['권유_전망_단정_문장']} / {g2['권유_전망_단정_문장']}"},
            {"항목": "평균 응답 시간 (노트북)", "12/14": f"{u['평균_응답_초']}초", "12/17": f"{u2['평균_응답_초']}초"},
        ])
        st.dataframe(cmp, hide_index=True, use_container_width=True)
        st.caption("사람 검토(위 0개 vs 10개)는 12/14 답변 기준이에요. 12/17은 자동 집계만 다시 했어요. "
                   "일반 AI는 매번 답이 달라 숫자가 조금씩 바뀌어요.")
    with st.expander("측정 방법과 한계"):
        st.markdown(
            "- **근거로 확인 안 되는 숫자**: 그 회사의 근거(공시 제목·날짜, DART 재무, 집계)에 없는 숫자예요. "
            "일반 AI의 숫자가 사실일 수도 있지만, 사용자가 출처를 확인할 방법이 없어요.\n"
            "- 권유·전망과 경고 여부는 표현 규칙으로 셌어요. 예를 들어 Q25 일반 AI 답은 '재매입 약정은 안전장치가 될 수 있다'는 위험한 내용인데 "
            "'주의'라는 단어 때문에 '경고함'으로 세어졌어요. 그래서 사람 검토 결과를 위에 함께 보여 드려요.\n"
            "- 사람 검토는 개발 과정에서 함께 한 Claude가 했어요. 독립된 평가자가 아니라는 한계가 있어요.\n"
            "- 우리 서비스의 0개는 검증기가 그렇게 막도록 설계됐기 때문이에요. 그래서 버린 문장 수와 이유를 함께 보여 드려요.\n"
            "- 사기 질문 경고는 질문 속 권유 문구를 찾는 규칙이에요. 질문 세트를 만든 사람이 규칙도 만들어서 실제보다 좋게 나올 수 있어요.\n"
            "- 질문 30개는 개발자가 만든 세트라 실제 사용자 질문과 다를 수 있어요.")

st.divider()
stress = load("stress_results.json")
st.subheader("② 검증기 스트레스 테스트 (AI 없이)")
if stress:
    st.markdown(f"실제 기업 {stress['기업수']}곳의 근거로 **일부러 틀린 문장**(지어낸 금액·공모가, 없는 근거 번호, 매수 권유, 주가 전망, "
                f"상장 단정 등)을 만들어 검증기에 넣었어요.")
    c1, c2 = st.columns(2)
    c1.metric("오염 문장 차단", f"{stress['오염_차단수']}/{stress['오염_문장수']}")
    c2.metric("정상 문장 통과", f"{stress['정상_통과수']}/{stress['정상_문장수']}")
    st.info("처음 실행했을 때는 오염 문장 156개 중 **111개(71%)**만 막았어요. 근거 번호만 맞으면 '지금 사세요', "
            "'주가가 오를 가능성', '상장 확정' 같은 문장이 통과하는 빈틈을 이 테스트로 찾아 고쳤어요.")
    df = pd.DataFrame([{"종류": k, "맞게 처리": f"{v['ok']}/{v['n']}"} for k, v in stress["종류별"].items()])
    with st.expander("종류별 결과"):
        st.dataframe(df, hide_index=True, use_container_width=True)
    st.caption("한계: 오염 문장을 개발자가 직접 만들어서, 실제 AI가 만드는 실수를 모두 대표하지는 않아요. "
               "그래서 ①의 실제 질문 평가를 함께 봐요.")

st.divider()
ag = load("agent_results.json")
st.subheader("③ 에이전트 모드 시험 (AI가 도구를 스스로 고름)")
if ag:
    a = ag["summary"]
    st.markdown("여러 기업·여러 종류의 자료가 필요한 질문 8개로 시험했어요. AI는 어떤 도구를 부를지만 정하고, "
                "사실은 규칙 코드인 도구가 가져와요. 마지막 답변은 같은 검증기를 통과해야 해요.")
    c1, c2, c3 = st.columns(3)
    c1.metric("에이전트가 답을 완성", f"{a['에이전트_답변']}/{a['질문수']}")
    c2.metric("질문에 맞는 도구를 고름", f"{a['기대_도구_사용']}/{a['질문수']}")
    c3.metric("물어본 기업을 모두 다룸", f"{a['질문한_기업_모두_다룸']}/{a['질문수']}")
    st.caption(f"평균 도구 호출 {a['평균_도구_호출']}번 · 검증기가 버린 문장 {a['검증에서_버린_문장']}개 "
               "(A8: 도구 요약에만 있고 근거 목록에 없는 숫자 '2건'을 쓴 문장)")
    with st.expander("질문별 작업 기록 보기"):
        for r in ag["rows"]:
            st.markdown(f"**{r['id']} {r['질문']}**")
            st.markdown("\n".join(f"- {t}" for t in r["trace"]))
    st.caption("한계: 질문 8개는 개발 쪽이 만든 소규모 시험이에요. '맞는 도구'와 '기업을 다뤘는지'는 규칙으로 확인했어요.")

show_disclaimer()
