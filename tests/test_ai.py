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
