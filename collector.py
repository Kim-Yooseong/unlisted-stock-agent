"""
수집기 (한국 PC에서 실행) · 수집 → 적재 → 조회 구조의 '수집' 부분

- DART에서 공시·기업개황·재무·증권신고서를 받아 Supabase에 적재합니다.
- 관심 기업(종목 카드 + 저장 데이터 기업)은 1시간마다 새로 받습니다.
- 앱에서 목록에 없는 기업을 검색하면 요청 대기열에 쌓이고, 수집기가 15초 안에 받아 적재합니다.
- DART 1분 100회 제한을 지키려고 요청마다 0.8초씩 쉽니다. (분당 최대 75회)
- 키는 .streamlit/secrets.toml 에서 읽습니다: DART_API_KEY, SUPABASE_URL, SUPABASE_SERVICE_KEY

실행: run_collector.bat 더블클릭 (창을 닫으면 멈춤)
한 번만 실행: python collector.py --once
"""
from __future__ import annotations

import csv
import sys
import time
import tomllib
from datetime import datetime
from pathlib import Path

import dart
import financials
from db import DB, DBError, now_iso

ROOT = Path(__file__).parent
LOG = ROOT / "collector_log.txt"
FULL_EVERY = 60 * 60      # 관심 기업 전체 갱신 주기 (초)
REQUEST_EVERY = 15        # 요청 대기열 확인 주기 (초)
DAYS = 730                # 공시 목록 기간 (2년)
DART_PAUSE = 0.8          # DART 요청 사이 쉬는 시간 (초)


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_keys() -> dict:
    path = ROOT / ".streamlit" / "secrets.toml"
    with path.open("rb") as f:
        s = tomllib.load(f)
    need = ["DART_API_KEY", "SUPABASE_URL", "SUPABASE_SERVICE_KEY"]
    missing = [k for k in need if not s.get(k)]
    if missing:
        raise SystemExit(f"secrets.toml 에 {', '.join(missing)} 이(가) 없어요.")
    return s


def watch_list() -> list[str]:
    """관심 기업: 종목 카드의 DART 고유번호 + 저장 데이터(스냅샷)에 있는 기업"""
    codes = set()
    with (ROOT / "data" / "stocks.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            code = (r.get("DART고유번호") or "").strip()
            if code:
                codes.add(code.zfill(8))
    snap = dart.load_snapshot() or {}
    codes.update(snap.get("companies", {}).keys())
    return sorted(codes)


def throttle_dart() -> None:
    """모든 DART 요청 앞에 쉬는 시간을 넣음 (1분 100회 제한 → IP 1시간 차단 방지)"""
    original = dart._get

    def slow_get(*args, **kwargs):
        time.sleep(DART_PAUSE)
        return original(*args, **kwargs)

    dart._get = slow_get


def collect_company(dart_key: str, db: DB, code: str) -> list[dict]:
    """기업 하나를 받아 적재하고, 새로 발견한 공시 목록을 돌려줌"""
    info = dart.get_company_info(dart_key, code)
    if not info:
        raise dart.DartError("DART에 기업개황이 없어요")
    known = db.known_rcept_nos(code)
    items = dart.get_disclosures(dart_key, code, DAYS)
    new = [d for d in items if d.get("rcept_no") not in known] if known else []

    db.insert("companies", {"corp_code": code, "corp_name": info.get("corp_name", ""), "info": info,
                            "fetched_at": now_iso()}, upsert_on="corp_code")
    rows = [{"rcept_no": d["rcept_no"], "corp_code": code, "corp_name": d.get("corp_name", ""),
             "report_nm": d.get("report_nm", ""), "rcept_dt": d.get("rcept_dt", ""), "raw": d,
             "fetched_at": now_iso()} for d in items if d.get("rcept_no")]
    for i in range(0, len(rows), 200):
        db.insert("disclosures", rows[i:i + 200], upsert_on="rcept_no")

    fin_rows = []
    for year, reprt in financials.latest_targets():
        lst = financials.get_financials(dart_key, code, year, reprt)
        if lst:
            fin_rows.append({"corp_code": code, "bsns_year": str(year), "reprt_code": reprt, "items": lst,
                             "fetched_at": now_iso()})
    db.insert("financials", fin_rows, upsert_on="corp_code,bsns_year,reprt_code")
    return new


def full_refresh(dart_key: str, db: DB) -> None:
    started = now_iso()
    codes = watch_list()
    log(f"관심 기업 {len(codes)}곳 갱신 시작")
    total_new, ok_count = 0, 0
    for code in codes:
        try:
            new = collect_company(dart_key, db, code)
            ok_count += 1
            total_new += len(new)
            for d in new:
                log(f"  🆕 새 공시: {d.get('corp_name')} · {d.get('report_nm', '').strip()} ({d.get('rcept_dt')})")
        except (dart.DartError, DBError) as e:
            log(f"  ⚠️ {code} 실패: {e}")
    try:
        offers = dart.get_recent_offerings(dart_key, 90)
        db.insert("offerings", [{"rcept_no": d["rcept_no"], "rcept_dt": d.get("rcept_dt", ""), "raw": d,
                                 "fetched_at": now_iso()} for d in offers], upsert_on="rcept_no")
        log(f"  증권신고서 {len(offers)}건")
    except (dart.DartError, DBError) as e:
        log(f"  ⚠️ 증권신고서 실패: {e}")
    db.insert("collector_runs", {"started_at": started, "finished_at": now_iso(), "companies": ok_count,
                                 "new_disclosures": total_new, "ok": ok_count > 0,
                                 "note": f"{ok_count}/{len(codes)}곳 성공"})
    log(f"갱신 끝: {ok_count}/{len(codes)}곳 성공, 새 공시 {total_new}건")


def process_requests(dart_key: str, db: DB) -> None:
    for req in db.pending_requests():
        code, name = req["corp_code"], req.get("corp_name") or req["corp_code"]
        try:
            collect_company(dart_key, db, code)
            db.update("fetch_requests", {"id": req["id"]}, {"status": "done", "done_at": now_iso()})
            log(f"요청 처리: {name} ({code}) 적재 완료")
        except (dart.DartError, DBError) as e:
            db.update("fetch_requests", {"id": req["id"]},
                      {"status": "error", "done_at": now_iso(), "error": str(e)[:300]})
            log(f"요청 실패: {name} ({code}) {e}")


def main() -> None:
    keys = load_keys()
    db = DB(keys["SUPABASE_URL"], keys["SUPABASE_SERVICE_KEY"])
    dart_key = keys["DART_API_KEY"]
    throttle_dart()
    log("수집기 시작 (창을 닫으면 멈춰요)")
    if "--once" in sys.argv:
        full_refresh(dart_key, db)
        process_requests(dart_key, db)
        return
    last_full = 0.0
    while True:
        try:
            if time.time() - last_full >= FULL_EVERY:
                full_refresh(dart_key, db)
                last_full = time.time()
            process_requests(dart_key, db)
        except DBError as e:
            log(f"⚠️ DB 연결 문제: {e} (잠시 후 다시 시도)")
        except Exception as e:  # 예상 못 한 오류도 기록만 하고 계속 돌기
            log(f"⚠️ 예상 못 한 오류: {type(e).__name__}: {e}")
        time.sleep(REQUEST_EVERY)


if __name__ == "__main__":
    main()
