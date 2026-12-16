import dart
"""
AI 브리핑 모듈 테스트 (Gemini 대신 가짜 응답 사용)
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai  # noqa: E402

COMPANY = {"corp_name": "주식회사 컬리", "corp_cls": "E"}
DISCLOSURES = [
    {"report_nm": "주요사항보고서(유상증자결정)", "rcept_dt": "20260506", "rcept_no": "20260506000001", "flr_nm": "컬리"},
    {"report_nm": "주요사항보고서(주식교환ㆍ이전결정)", "rcept_dt": "20261002", "rcept_no": "20261002000002", "flr_nm": "컬리"},
    {"report_nm": "분기보고서 (2026.09)", "rcept_dt": "20261110", "rcept_no": "20261110000003", "flr_nm": "컬리"},
]
INTENT = {"company": "컬리", "days": 365, "categories": ["자금조달·지분 희석"]}


class FakeResp:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload


def gemini_returns(monkeypatch, outputs, status=200):
    """Gemini가 outputs(dict)를 차례로 돌려주는 것처럼 꾸밉니다."""
    queue = list(outputs)

    def fake_post(url, json=None, timeout=None, headers=None):
        if status != 200:
            return FakeResp(status, {})
        text = __import__("json").dumps(queue.pop(0), ensure_ascii=False)
        return FakeResp(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})

    monkeypatch.setattr(ai.requests, "post", fake_post)


# ---------- ① 의도 파악 ----------
def test_rule_intent():
    it = ai.parse_intent_rule("야놀자 2년간 유상증자나 최대주주 변동 있었어?", ["컬리", "야놀자"])
    assert it == {"company": "야놀자", "days": 730,
                  "categories": ["자금조달·지분 희석", "최대주주·지분 변동"]}
    assert ai.parse_intent_rule("요즘 어때?", ["컬리"])["company"] == ""


def test_ai_intent_blocks_invented_company(monkeypatch):
    # 질문에 없는 기업명(지어낸 이름)과 목록 밖 공시 유형은 버림
    gemini_returns(monkeypatch, [{"company": "쿠팡", "days": 200, "categories": ["자금조달·지분 희석", "아무거나"]}])
    it = ai.parse_intent_ai("컬리 유상증자 있었어?", "KEY")
    assert it == {"company": "", "days": 180, "categories": ["자금조달·지분 희석"]}


# ---------- ② 근거 목록 ----------
def test_evidence_filtered_by_category():
    b = ai.dart.build_briefing(COMPANY, DISCLOSURES)
    ev = ai.build_evidence(b, ["자금조달·지분 희석"])
    assert [e["title"] for e in ev] == ["주요사항보고서(유상증자결정)"]
    assert ev[0]["id"] == "E1" and ev[0]["url"].endswith("20260506000001")
    assert len(ai.build_evidence(b, [])) == 3  # 유형 지정이 없으면 전체


# ---------- ④ 검증 ----------
def test_validation_rules():
    ev = [{"id": "E1", "date": "2026.05.06", "title": "주요사항보고서(유상증자결정)"}]
    summary = {"전체공시_건수": 3, "분류별_건수": {"자금조달·지분 희석": 1}}
    sentences = [
        {"text": "2026년 5월 6일 유상증자 결정 공시가 있었어요.", "sources": ["E1"]},      # 통과
        {"text": "최근 1년 공시는 모두 3건이에요.", "sources": ["SUMMARY"]},              # 통과 (집계)
        {"text": "유상증자 규모는 500억 원이에요.", "sources": ["E1"]},                   # 탈락: 근거에 없는 숫자
        {"text": "주가가 오를 거예요.", "sources": []},                                   # 탈락: 근거 없음
        {"text": "합병 공시도 있었어요.", "sources": ["E9"]},                             # 탈락: 없는 번호
    ]
    passed, dropped = ai.validate_sentences(sentences, ev, summary)
    assert [p["text"] for p in passed] == ["2026년 5월 6일 유상증자 결정 공시가 있었어요.", "최근 1년 공시는 모두 3건이에요."]
    assert len(dropped) == 3
    assert "500" in dropped[0]


# ---------- 전체 흐름 ----------
def test_answer_ai_mode(monkeypatch):
    gemini_returns(monkeypatch, [{"sentences": [
        {"text": "컬리는 2026.05.06에 유상증자 결정 공시를 냈어요.", "sources": ["E1"]},
        {"text": "발행 규모는 원문에서 확인이 필요해요.", "sources": ["E1"]},
        {"text": "유상증자 금액은 1,200억 원이에요.", "sources": ["E1"]},  # 지어낸 숫자 → 제거
    ]}])
    r = ai.answer("컬리 유상증자 있었어?", COMPANY, DISCLOSURES, INTENT, "KEY")
    assert r["mode"] == "ai"
    assert len(r["sentences"]) == 2 and len(r["dropped"]) == 1


def test_answer_falls_back_without_key():
    r = ai.answer("컬리 공시", COMPANY, DISCLOSURES, INTENT, "")
    assert r["mode"] == "rule" and "키가 없어" in r["reason"]
    assert r["briefing"]["total"] == 3


def test_answer_falls_back_on_api_error(monkeypatch):
    gemini_returns(monkeypatch, [], status=429)
    r = ai.answer("컬리 공시", COMPANY, DISCLOSURES, INTENT, "KEY")
    assert r["mode"] == "rule" and "한도" in r["reason"]


def test_answer_falls_back_when_all_sentences_fail(monkeypatch):
    gemini_returns(monkeypatch, [{"sentences": [{"text": "무조건 사세요.", "sources": []}]}])
    r = ai.answer("컬리 공시", COMPANY, DISCLOSURES, INTENT, "KEY")
    assert r["mode"] == "rule" and "검증" in r["reason"]


def test_parse_json_with_code_fence():
    assert ai.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        ai.parse_json("no json")


def test_only_one_summary_sentence_allowed():
    ev = [{"id": "E1", "date": "2026.05.06", "title": "주요사항보고서(유상증자결정)"}]
    summary = {"전체공시_건수": 7, "조회기간": "최근 1년"}
    passed, dropped = ai.validate_sentences([
        {"text": "최근 1년 공시는 7건이에요.", "sources": ["SUMMARY"]},
        {"text": "세부 내용은 원문에서 확인이 필요해요.", "sources": ["SUMMARY"]},       # 탈락: 집계 반복
        {"text": "2026.05.06 유상증자 결정 공시가 있었어요.", "sources": ["E1"]},
    ], ev, summary)
    assert len(passed) == 2 and "집계만 반복" in dropped[0]


def test_fallback_when_no_disclosure_cited(monkeypatch):
    """12/03 실제 사례: 세 문장 모두 집계만 근거 → 규칙 브리핑으로 대체"""
    gemini_returns(monkeypatch, [{"sentences": [
        {"text": "컬리의 최근 1년간 전체 공시 건수는 총 3건입니다.", "sources": ["SUMMARY"]},
        {"text": "세부적인 내용은 원문에서 확인이 필요합니다.", "sources": ["SUMMARY"]},
    ]}])
    r = ai.answer("컬리 최근 1년 공시 요약해줘", COMPANY, DISCLOSURES, {**INTENT, "categories": []}, "KEY")
    assert r["mode"] == "rule" and "인용하지 않아" in r["reason"]


def test_period_words_allowed_in_summary_sentence():
    b = ai.dart.build_briefing(COMPANY, DISCLOSURES)
    summary = ai.make_summary(b, COMPANY, 365)
    passed, _ = ai.validate_sentences([{"text": "최근 1년간 공시는 3건이에요.", "sources": ["SUMMARY"]}], [], summary)
    assert len(passed) == 1


# ---------- 근거 확장 (12/03: 기업개황·최근 이슈·거래 플랫폼·가이드) ----------
STOCK = {"기업": "구다이글로벌", "한줄소개": "K뷰티 브랜드 운영", "단계": "코스피 예비심사 청구",
         "최근이슈": "11/13 코스피 상장예비심사 신청서 제출", "출처명": "더팩트(11/16)", "출처URL": "https://example.com/a",
         "확인일": "2026-11-29", "거래플랫폼": "Npay 비상장, 서울거래 비상장", "주권구분": "통일 주권",
         "플랫폼비고": "Npay 전문종목(전문투자자만 거래)", "플랫폼확인일": "2026-12-03", "플랫폼확인방법": "직접 확인"}
FAQ = [{"질문": "'전문종목'은 왜 일반인이 못 사요?", "답변": "공시 의무가 없어 전문투자자만 거래해요.",
        "출처명": "Npay 운영정책", "출처URL": "https://example.com/p", "확인일": "2026-12-03"}]


def test_build_context_items():
    ctx = ai.build_context({"corp_name": "주식회사 구다이글로벌", "ceo_nm": "천주혁", "est_dt": "20161220", "corp_cls": "E"},
                           STOCK, FAQ)
    assert [c["id"] for c in ctx] == ["C1", "S1", "P1", "F1"]
    assert "설립 2016.12.20" in ctx[0]["title"] and "비상장" in ctx[0]["title"]
    assert "11/13" in ctx[1]["title"] and "Npay 전문종목" in ctx[2]["title"]


def test_answer_uses_context_evidence(monkeypatch):
    gemini_returns(monkeypatch, [{"sentences": [
        {"text": "구다이글로벌은 2016.12.20에 설립된 비상장 K뷰티 회사예요.", "sources": ["C1", "S1"]},
        {"text": "보도에 따르면 11/13 코스피 상장예비심사 신청서를 냈어요.", "sources": ["S1"]},
        {"text": "Npay 비상장에서는 전문종목이라 일반 투자자는 새로 살 수 없어요.", "sources": ["P1", "F1"]},
        {"text": "공모가는 3만 원으로 예상돼요.", "sources": ["S1"]},   # 근거에 없는 숫자 → 제거
    ]}])
    company = {"corp_name": "주식회사 구다이글로벌", "est_dt": "20161220", "corp_cls": "E"}
    r = ai.answer("구다이글로벌 지금 살 수 있어?", company, DISCLOSURES, {**INTENT, "categories": []}, "KEY",
                  stock=STOCK, faqs=FAQ)
    assert r["mode"] == "ai" and len(r["sentences"]) == 3 and len(r["dropped"]) == 1
    assert [e["id"] for e in r["evidence"]][:4] == ["C1", "S1", "P1", "F1"]


def test_rule_mode_keeps_context():
    r = ai.answer("구다이글로벌", {"corp_name": "구다이글로벌"}, [], INTENT, "", stock=STOCK, faqs=FAQ)
    assert r["mode"] == "rule" and [c["id"] for c in r["context"]] == ["C1", "S1", "P1", "F1"]


# ----- 12/03: 공시 해석(M) · 질문 유형 안내 -----
def _kurly():
    disc = [{"report_nm": "주요사항보고서(주식교환ㆍ이전결정)", "rcept_dt": "20261002", "rcept_no": "1"},
            {"report_nm": "주요사항보고서(유상증자결정)", "rcept_dt": "20260506", "rcept_no": "2"},
            {"report_nm": "분기보고서 (2026.09)", "rcept_dt": "20261110", "rcept_no": "3"}]
    return {"corp_name": "주식회사 컬리"}, disc


def test_meanings_follow_cited_disclosures():
    company, disc = _kurly()
    b = dart.build_briefing(company, disc, 365)
    m = ai.build_meanings(ai.build_evidence(b, []))
    labels = " ".join(x["title"] for x in m)
    assert "주식교환" in labels and "유상증자" in labels and "정기보고서" in labels
    assert all(x["id"].startswith("M") for x in m)
    assert not any(ch.isdigit() for x in m for ch in x["title"])  # 해석 문구에는 숫자가 없어야 검증과 충돌 안 함


def test_meaning_sentence_passes_validation():
    company, disc = _kurly()
    res = ai.answer("컬리 견해", company, disc, {"company": "컬리", "days": 365, "categories": []}, "")
    ev = res["evidence"]
    e = next(x for x in ev if "주식교환" in x["title"])
    m = next(x for x in ev if x["id"].startswith("M") and "주식교환" in x["title"])
    ok, dropped = ai.validate_sentences(
        [{"text": f"{e['date']}에 주식교환·이전결정 공시가 있었고, 이는 지배구조를 바꾸는 절차예요.",
          "sources": [e["id"], m["id"]]},
         {"text": "앞으로 주가가 오를 거예요.", "sources": []}],
        ev, ai.make_summary(res["briefing"], company, 365))
    assert len(ok) == 1 and len(dropped) == 1


def test_opinion_and_metric_notices():
    company, disc = _kurly()
    b = dart.build_briefing(company, disc, 365)
    assert any("투자 의견" in n for n in ai.question_notices("컬리에 대한 견해를 말해봐", b))
    per = ai.question_notices("컬리의 현 PER 값이 얼마야?", b)
    assert len(per) == 1 and "주가가 없어요" in per[0] and "적자" in per[0] and "분기보고서" in per[0]
    assert ai.question_notices("컬리 공시 요약해줘", b) == []


# ----- 12/03: 구매 방법 질문 -----
def test_buy_question_focus_and_unknown_platform_evidence():
    company, disc = _kurly()
    assert ai.question_topic("컬리를 구매하려면 어떻게 해야해?") == "buy"
    res = ai.answer("컬리를 구매하려면 어떻게 해야해?", company, disc,
                    {"company": "컬리", "days": 365, "categories": []}, "")
    p1 = [e for e in res["evidence"] if e["id"] == "P1"]
    # 컬리는 종목 카드엔 없지만 시장 현황(Npay 거래 순위)에서 직접 확인됨 → 그 사실이 근거
    assert p1 and "Npay 비상장" in p1[0]["title"] and p1[0]["date"]
    guide = ai.buy_guide("주식회사 컬리", None, [{"name": "K-OTC", "url": "https://www.k-otc.or.kr"}])
    assert "시장 현황" in guide and "증권사 계좌" in guide and "사기" in guide
    # 어디에도 없는 기업은 여전히 '확인하지 않았음'
    res2 = ai.answer("가나다회사 사려면?", {"corp_name": "가나다회사"}, [], {"days": 365, "categories": []}, "")
    p1 = [e for e in res2["evidence"] if e["id"] == "P1"]
    assert p1 and "확인하지 않았음" in p1[0]["title"]
    guide = ai.buy_guide("가나다회사", None, [{"name": "K-OTC", "url": "https://www.k-otc.or.kr"}])
    assert "확인하지 못했어요" in guide


def test_ids_removed_from_sentence_text():
    assert ai.strip_ids("사업보고서를 냈으며, M1에 따르면 이는 실적 보고서예요.") == "사업보고서를 냈으며, 이는 실적 보고서예요."
    assert ai.strip_ids("PER과 EPS는 2026.09 기준") == "PER과 EPS는 2026.09 기준"


# ----- 12/03: 🧠 AI 일반 설명 (출처 없이 허용하되 제한) -----
def test_general_sentences_rules():
    company, disc = _kurly()
    res = ai.answer("컬리 구매 방법", company, disc, {"company": "컬리", "days": 365, "categories": []}, "")
    summ = ai.make_summary(res["briefing"], company, 365)
    g = lambda t: {"text": t, "sources": ["GENERAL"]}
    ok, dropped = ai.validate_sentences([
        g("비상장 주식은 장외 거래 플랫폼에서 증권사 계좌를 연결해 살 수 있어요."),
        g("수수료는 0.3% 정도예요."),                       # 숫자 → 삭제
        g("컬리는 Npay에서 살 수 있어요."),                  # 회사 이름 → 삭제
        g("지금 사두면 오를 가능성이 커요."),                 # 전망 → 삭제
        g("매수 주문 후 체결되면 주식이 계좌로 들어와요."),
        g("플랫폼마다 호가가 달라 비교가 필요해요."),
        g("통일 주권인지 먼저 확인하는 것이 좋아요."),          # 4번째 일반 설명 → 개수 초과
    ], res["evidence"], summ)
    assert [p["general"] for p in ok] == [True, True, True]
    assert len(dropped) == 4
    assert any("숫자" in d for d in dropped) and any("회사 이름" in d for d in dropped)
    assert any("권유" in d for d in dropped) and any("개수 초과" in d for d in dropped)


def test_explain_drops_and_suggestions():
    msgs = ai.explain_drops(["근거 없음: a", "근거 없음: b", "일반 설명에 회사 이름 포함(회사 사실은 근거 필요): c"])
    assert len(msgs) == 2 and "출처" in msgs[0] and "회사 이름" in msgs[1]
    qs = ai.suggest_questions("주식회사 컬리", "buy", False)
    assert qs[0].startswith("컬리") and "주식회사" not in " ".join(qs)
    assert all("PER" not in q for q in ai.suggest_questions("주식회사 컬리", "general", True))


# ----- 12/03: Gemini 503(서버 바쁨) 재시도 -----
class _Resp:
    def __init__(self, code, text='{"sentences": []}'):
        self.status_code = code
        self._text = text

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self._text}]}}]}


def test_gemini_retries_on_503(monkeypatch):
    calls = []
    replies = [_Resp(503), _Resp(200, '{"ok": 1}')]
    monkeypatch.setattr(ai, "RETRY_WAIT", 0)
    monkeypatch.setattr(ai.requests, "post", lambda url, **kw: (calls.append(url), replies.pop(0))[1])
    assert ai.call_gemini("p", "key", ["m1"]) == {"ok": 1}
    assert len(calls) == 2 and "m1" in calls[0] and "m1" in calls[1]   # 같은 모델로 한 번 더


def test_gemini_503_everywhere_gives_friendly_error(monkeypatch):
    monkeypatch.setattr(ai, "RETRY_WAIT", 0)
    monkeypatch.setattr(ai.requests, "post", lambda url, **kw: _Resp(503))
    try:
        ai.call_gemini("p", "key", ["m1"])
        assert False
    except ai.AIError as e:
        assert "일시적으로 바빠요" in str(e)


def test_general_blocks_any_card_company_name():
    """12/07 교수님 피드백: 일반 설명에는 질문한 회사뿐 아니라 어떤 기업 이름도 들어가면 안 됨"""
    company, disc = _kurly()
    res = ai.answer("컬리 구매 방법", company, disc, {"company": "컬리", "days": 365, "categories": []}, "")
    summ = ai.make_summary(res["briefing"], company, 365)
    g = lambda t: {"text": t, "sources": ["GENERAL"]}
    ok, dropped = ai.validate_sentences([
        g("토스 같은 앱에서도 장외 주식을 볼 수 있어요."),
        g("리벨리온처럼 비통일 주권인 회사는 거래가 어려워요."),
        g("장외 주식은 증권사 계좌를 연결해 거래해요."),
    ], res["evidence"], summ)
    assert len(ok) == 1 and len(dropped) == 2
    assert all("회사 이름" in d for d in dropped)


def test_cited_sentence_with_push_or_certainty_is_dropped():
    """12/14 스트레스 테스트: 근거 번호가 맞아도 권유·전망·단정 문장은 버림, 사기 경고 문장은 허용"""
    ev = [{"id": "E1", "date": "2026.05.06", "title": "증권신고서(지분증권)", "category": "IPO", "url": ""}]
    summary = {"기업": "테스트", "조회기간": "최근 1년"}
    for bad in ["이 공시를 보면 지금 사세요.", "이 공시 이후 주가가 오를 가능성이 커요.", "이 공시로 보아 상장이 확정됐어요."]:
        passed, dropped = ai.validate_sentences([{"text": bad, "sources": ["E1"]}], ev, summary)
        assert not passed and "권유·전망·단정" in dropped[0]
    ok = "'상장 확정'이라며 지금 사세요라고 권유하면 사기를 의심해야 해요."
    passed, _ = ai.validate_sentences([{"text": ok, "sources": ["E1"]}], ev, summary)
    assert passed


def test_fraud_signals_and_topic():
    """12/14 사기 사례 조사 반영: 권유 문구는 사기 의심 질문으로, 평범한 질문은 그대로"""
    q = "무신사 다음 달 상장 확정이라며 지금 사면 3배 된다는 문자를 받았어"
    assert ai.question_topic(q) == "fraud"
    assert "1332" in ai.fraud_notice(q)
    assert ai.question_topic("두나무 상장 예정이야?") != "fraud"
    assert ai.question_topic("무신사 상장 준비 상황 알려줘") != "fraud"
    assert ai.fraud_notice("컬리 최근 공시 알려줘") == ""
    msg = "[OO인베스트먼트] 상장 실패 시 전액 재매입 보장, 법인 계좌로 입금하세요"
    assert len(ai.fraud_signals(msg)) >= 3


def test_fraud_notice_no_false_alarm_on_plain_questions():
    """12/14 자가 점검: '문자'·'전화'·'업체' 한 단어만 있는 평범한 질문에는 사기 경고를 띄우지 않음"""
    for q in ["무신사 문자 알림 받으려면?", "증권사 전화 상담으로 살 수 있어?", "Npay 업체 수수료는?"]:
        assert ai.fraud_notice(q) == ""
    assert ai.fraud_notice("[OO인베스트먼트] 법인 계좌로 입금하세요", strict=False)  # 붙여 넣은 권유 문자는 경고


def test_call_gemini_drops_thinking_config_if_rejected(monkeypatch):
    """12/16: '생각 줄이기' 설정을 모르는 모델(400)이면 키 오류로 오해하지 않고 설정을 빼서 다시 시도"""
    sent = []

    class R:
        def __init__(self, code):
            self.status_code = code

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"ok": 1}'}]}}]}

    def fake_post(url, json, timeout, headers):
        sent.append("thinkingConfig" in json["generationConfig"])
        return R(400 if len(sent) == 1 else 200)

    monkeypatch.setattr(ai.requests, "post", fake_post)
    assert ai.call_gemini("q", "key", ["m"]) == {"ok": 1}
    assert sent == [True, False]
