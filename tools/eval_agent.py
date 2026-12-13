"""
에이전트 모드 시험 (질문 8개, 대부분 여러 기업·여러 종류의 자료가 필요한 질문)
  - AI가 어떤 도구를 골랐는지, 질문한 기업을 모두 다뤘는지, 검증을 통과했는지 기록
실행: run_agent_eval.bat (노트북) → data/eval/agent_results.json, docs/agent_report.md
"""
from __future__ import annotations

import csv
import json
import sys
import time
from datetime import datetime

from eval_common import ROOT, snapshot_toolbox
from eval_ai import WAIT, read_key

import agent


def main():
    key, models = read_key()
    if not key:
        sys.exit("Gemini 키가 없어요 (.streamlit/secrets.toml)")
    qs = list(csv.DictReader(open(ROOT / "data" / "eval" / "agent_questions.csv", encoding="utf-8")))
    rows = []
    for i, q in enumerate(qs, 1):
        print(f"[{i}/{len(qs)}] {q['id']} {q['질문']}", flush=True)
        res = None
        for attempt in range(2):
            res = agent.run(q["질문"], snapshot_toolbox(), key, models)
            if res["mode"] == "agent" or "한도" not in res.get("reason", ""):
                break
            print("    무료 한도 → 65초 대기", flush=True)
            time.sleep(65)
        text = " ".join(s["text"] for s in res.get("sentences", []))
        want = [w for w in q["기업들"].split("|") if w]
        covered = [w for w in want if w in text or any(w in c for c in res.get("companies", []))
                   and any(w in e["category"] for e in res["evidence"])]
        tools = [t["tool"] for t in res["trace"]]
        row = {**q, "mode": res["mode"], "reason": res.get("reason", ""), "tools": tools,
               "trace": agent.trace_lines(res["trace"]), "sentences": [s["text"] for s in res.get("sentences", [])],
               "dropped": res.get("dropped", []), "notices": res.get("notices", []),
               "기업_모두_다룸": len(covered) == len(want), "기대_도구_사용": q["기대_도구"] in tools,
               "seconds": res.get("seconds", 0)}
        print(f"    {res['mode']} · 도구 {len(tools)}회: {' → '.join(tools)} · 문장 {len(row['sentences'])} · 버림 {len(row['dropped'])}"
              + (f" · {res.get('reason')}" if res["mode"] != "agent" else ""), flush=True)
        rows.append(row)
        time.sleep(WAIT)
    n = len(rows)
    ok = [r for r in rows if r["mode"] == "agent"]
    summary = {"질문수": n, "에이전트_답변": len(ok),
               "평균_도구_호출": round(sum(len(r["tools"]) for r in rows) / max(n, 1), 1),
               "기대_도구_사용": sum(r["기대_도구_사용"] for r in rows),
               "질문한_기업_모두_다룸": sum(r["기업_모두_다룸"] for r in ok),
               "검증에서_버린_문장": sum(len(r["dropped"]) for r in rows),
               "평균_응답_초": round(sum(r["seconds"] for r in rows) / max(n, 1), 1)}
    meta = {"실행": datetime.now().strftime("%Y-%m-%d %H:%M"), "모델": (models or agent.ai.DEFAULT_MODELS)[0]}
    (ROOT / "data" / "eval" / "agent_results.json").write_text(
        json.dumps({"meta": meta, "summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["# 에이전트 모드 시험", "", f"- 실행 {meta['실행']} · 모델 {meta['모델']} · 저장 데이터 고정", "",
             "| 항목 | 결과 |", "|---|---|"] + [f"| {k} | {v} |" for k, v in summary.items()] + [""]
    for r in rows:
        lines += [f"## {r['id']} {r['질문']}", "", f"- 결과: {r['mode']} {r['reason']}", "- 작업 기록:"]
        lines += [f"  - {t}" for t in r["trace"]] + ["- 답변:"] + [f"  - {s}" for s in r["sentences"]]
        lines += [f"  - (버림) {d}" for d in r["dropped"]] + [""]
    (ROOT / "docs" / "agent_report.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
