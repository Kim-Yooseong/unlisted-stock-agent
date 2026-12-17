"""에이전트: 가짜 Gemini로 도구 선택 → 실행 → 검증 흐름을 확인 (API 호출 없음)"""
import agent
import ai


def toolbox():
    companies = {"00000001": {"corp_name": "테스트토스", "corp_cls": "E", "est_dt": "20130423"},
                 "00000002": {"corp_name": "테스트두나무", "corp_cls": "E"}}
    stocks = {"00000001": {"기업": "테스트토스", "거래플랫폼": "Npay 비상장", "주권구분": "통일 주권",
                           "플랫폼비고": "Npay 전문종목", "플랫폼확인일": "2026-12-08", "플랫폼확인방법": "직접 확인"},
              "00000002": {"기업": "테스트두나무", "거래플랫폼": "Npay 비상장", "주권구분": "통일 주권",
                           "플랫폼비고": "Npay 일반 종목", "플랫폼확인일": "2026-12-08", "플랫폼확인방법": "직접 확인"}}
    return agent.Toolbox(
        search=lambda n: [{"corp_code": c, "corp_name": v["corp_name"]} for c, v in companies.items() if n in v["corp_name"]],
        company=lambda c: companies.get(c),
        disclosures=lambda c, d: [],
        financials=lambda c: [],
        stock=lambda c, n: (stocks.get(c), []),
        faqs=lambda: [])


def call(tool, **args):
    return {"role": "model", "parts": [{"functionCall": {"name": tool, "args": args}}]}


def answer(sentences):
    import json
    return {"role": "model", "parts": [{"text": json.dumps({"sentences": sentences}, ensure_ascii=False)}]}


def scripted(*steps):
    it = iter(steps)
    return lambda contents, tools=True: next(it)


def test_agent_chooses_tools_and_answers_with_validated_sources():
    steps = scripted(
        {"role": "model", "parts": [{"functionCall": {"name": "search_company", "args": {"name": "토스"}}},
                                    {"functionCall": {"name": "search_company", "args": {"name": "두나무"}}}]},
        {"role": "model", "parts": [{"functionCall": {"name": "get_platform_info", "args": {"corp_code": "00000001"}}},
                                    {"functionCall": {"name": "get_platform_info", "args": {"corp_code": "00000002"}}}]},
        answer([{"text": "테스트토스는 Npay에서 전문종목이에요.", "sources": ["P1"]},
                {"text": "테스트두나무는 Npay에서 일반 종목이에요.", "sources": ["P2"]},
                {"text": "지금 사세요.", "sources": ["P2"]}]))
    res = agent.run("토스랑 두나무 중 일반 투자자가 살 수 있는 곳은?", toolbox(), "key", step_fn=steps)
    assert res["mode"] == "agent"
    assert [t["tool"] for t in res["trace"]] == ["search_company", "search_company", "get_platform_info", "get_platform_info"]
    assert [e["id"] for e in res["evidence"]] == ["P1", "P2"]          # 회사가 달라도 번호가 겹치지 않음
    assert len(res["sentences"]) == 2 and res["dropped"]                # 권유 문장은 검증기가 버림
    assert agent.trace_lines(res["trace"])[0].startswith("1. 🔎 기업 검색")


def test_agent_unknown_citation_falls_back():
    steps = scripted(call("search_company", name="토스"),
                     answer([{"text": "상장이 내년이에요.", "sources": ["E9"]}]))
    res = agent.run("토스 상장 언제야?", toolbox(), "key", step_fn=steps)
    assert res["mode"] == "fail"


def test_agent_gemini_error_falls_back():
    def boom(contents, tools=True):
        raise ai.AIError("503")
    res = agent.run("토스 어때?", toolbox(), "key", step_fn=boom)
    assert res["mode"] == "fail" and "503" in res["reason"]


def test_agent_fraud_question_gets_rule_notice_first():
    steps = scripted(call("check_fraud_signals", text="상장 확정 재매입 보장"),
                     answer([{"text": "원금 보장·재매입 약정은 사기 신호예요.", "sources": ["F1"]}]))
    res = agent.run("토스 상장 확정이라며 재매입 보장해준대", toolbox(), "key", step_fn=steps)
    assert res["mode"] == "agent" and "1332" in res["notices"][0]


def test_agent_tool_bad_args_does_not_crash():
    steps = scripted(call("get_financials", wrong="x"), call("nonexistent_tool"),
                     answer([{"text": "자료가 부족해요.", "sources": ["GENERAL"]}]))
    res = agent.run("토스 실적?", toolbox(), "key", step_fn=steps)
    assert res["trace"][0]["result"].startswith("도구 인자") and "없는 도구" in res["trace"][1]["result"]


def test_companies_shows_only_researched_ones():
    """검색 결과에 비슷한 이름이 여러 개 나와도, 실제로 자료를 조회한 회사만 표시"""
    tb = toolbox()
    tb.search = lambda n: [{"corp_code": "00000002", "corp_name": "테스트두나무"},
                           {"corp_code": "00000009", "corp_name": "호두나무"}]
    steps = scripted(call("search_company", name="두나무"), call("get_platform_info", corp_code="00000002"),
                     answer([{"text": "테스트두나무는 Npay에서 일반 종목이에요.", "sources": ["P1"]}]))
    res = agent.run("두나무 살 수 있어?", tb, "key", step_fn=steps)
    assert res["companies"] == ["테스트두나무"]


def test_parallel_tools_keep_order_and_report_progress():
    """12/16: 같은 단계의 도구 여러 개는 동시에 실행, 작업 기록·근거 번호는 겹치지 않고 진행 알림이 옴"""
    events = []
    steps = scripted(
        {"role": "model", "parts": [{"functionCall": {"name": "get_platform_info", "args": {"corp_code": "00000001"}}},
                                    {"functionCall": {"name": "get_platform_info", "args": {"corp_code": "00000002"}}}]},
        answer([{"text": "두 회사의 거래 플랫폼 정보를 확인했어요.", "sources": ["P1", "P2"]}]))
    res = agent.run("토스랑 두나무", toolbox(), "key", step_fn=steps, on_event=lambda k, d=None: events.append(k))
    assert res["mode"] == "agent"
    assert [t["args"]["corp_code"] for t in res["trace"]] == ["00000001", "00000002"]
    assert sorted(e["id"] for e in res["evidence"]) == ["P1", "P2"]
    assert events[:4] == ["think", "tools", "done", "done"]


def test_gemini_step_drops_thinking_config_if_model_rejects_it(monkeypatch):
    """12/16: '생각 줄이기' 설정을 모르는 모델(400)이면 설정을 빼고 같은 모델로 다시 시도"""
    sent = []

    class R:
        def __init__(self, code):
            self.status_code = code

        def json(self):
            return {"candidates": [{"content": {"role": "model", "parts": [{"text": "{}"}]}}]}

    def fake_post(url, json, timeout, headers):
        sent.append("thinkingConfig" in json["generationConfig"])
        return R(400 if len(sent) == 1 else 200)

    monkeypatch.setattr(agent.requests, "post", fake_post)
    out = agent.gemini_step([{"role": "user", "parts": [{"text": "q"}]}], "key", ["m"])
    assert out["role"] == "model" and sent == [True, False]


def test_platform_info_uses_market_rank_when_no_stock_card():
    tb = toolbox()
    tb.search = lambda n: [{"corp_code": "00000009", "corp_name": "주식회사 셀메드"}]
    tb.company = lambda c: {"corp_name": "주식회사 셀메드"}
    tb.stock = lambda c, n: (None, [])
    run = agent.AgentRun(tb)
    run.call("search_company", {"name": "셀메드"})
    out = run.call("get_platform_info", {"corp_code": "00000009"})
    titles = " ".join(e["title"] for e in out["evidence"])
    assert "Npay 비상장" in titles and "9위" in titles and "확인하지 않았음" not in titles
