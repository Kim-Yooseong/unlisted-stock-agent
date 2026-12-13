"""
저장 데이터(스냅샷) 갱신 — 한국 수집기가 DB에 쌓은 DART 데이터로 data/dart_snapshot.json.gz를 다시 만듭니다.
(12/14 추가: 예전에는 PowerShell 스크립트로 DART를 16곳 × 여러 번 다시 불러야 했음 → 이제 DB 한 번 읽기)

교수님 지시(12/07): 발표 직전에 저장 데이터 기준 시각을 갱신
실행: run_snapshot.bat 더블클릭 (노트북)
안전장치: 기업이 빠지거나 공시 수가 이전보다 크게 줄면(DB 문제 가능성) 저장하지 않음, 이전 파일은 _prev로 보관
"""
from __future__ import annotations

import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import collector  # noqa: E402
import dart  # noqa: E402
from db import DB  # noqa: E402

KST = timezone(timedelta(hours=9))


def build(db: DB, codes: list[str]) -> dict:
    snap = {"created": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "companies": {}, "offerings": [],
            "has_financials": True}
    for code in codes:
        r = db.company(code)
        if not r:
            continue
        snap["companies"][code] = {
            "company": r[0],
            "list": db.disclosures(code, 730),
            "financials": [{"year": str(x["bsns_year"]), "reprt": x["reprt_code"], "list": x["items"]}
                           for x in db.financial_rows(code) if x.get("items")],
        }
    snap["offerings"] = db.offerings(90)
    return snap


def count(snap: dict | None) -> tuple[int, int]:
    if not snap:
        return 0, 0
    return len(snap["companies"]), sum(len(v["list"]) for v in snap["companies"].values())


def main():
    keys = collector.load_keys()
    db = DB(keys["SUPABASE_URL"], keys.get("SUPABASE_ANON_KEY") or keys["SUPABASE_SERVICE_KEY"])
    codes = collector.watch_list()
    old = dart.load_snapshot()
    snap = build(db, codes)
    (oc, od), (nc, nd) = count(old), count(snap)
    print(f"이전 저장 데이터: {old.get('created') if old else '없음'} · 기업 {oc}곳 · 공시 {od}건")
    print(f"새 저장 데이터:   {snap['created']} · 기업 {nc}곳 · 공시 {nd}건 · 증권신고서 {len(snap['offerings'])}건")
    missing = [c for c in codes if c not in snap["companies"]]
    if missing or nc < oc or nd < od * 0.8:
        print(f"[중단] DB 데이터가 부족해 보여요 (빠진 기업 {missing}). 수집기를 실행한 뒤 다시 해 주세요. 파일은 바꾸지 않았어요.")
        sys.exit(1)
    if dart.SNAPSHOT_FILE.exists():
        shutil.copy(dart.SNAPSHOT_FILE, dart.SNAPSHOT_FILE.with_name("dart_snapshot_prev.json.gz"))
    dart.save_snapshot(snap)
    print(f"[완료] {dart.SNAPSHOT_FILE} 저장 (이전 파일은 dart_snapshot_prev.json.gz)")


if __name__ == "__main__":
    main()
