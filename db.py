"""
Supabase(데이터베이스) 연결 · 수집 → 적재 → 조회 구조의 '적재/조회' 부분

- 앱(Streamlit, 해외 서버): 공개용 키(anon)로 **읽기만** + 목록에 없는 기업은 요청 대기열에 요청 넣기
- 수집기(한국 PC): 비밀 키(service_role)로 DART에서 받은 데이터를 **넣기**
- 별도 라이브러리 없이 Supabase REST(PostgREST)를 requests로 호출합니다.
- 키는 Streamlit Secrets / .streamlit/secrets.toml 에만 둡니다. (GitHub에 올리지 않음)
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

import requests

TIMEOUT = 10  # 초


def _brief(text: str) -> str:
    """오류 응답 요약: Cloudflare 같은 HTML 오류 페이지는 통째로 기록하지 않고 제목만 남김"""
    if "<html" in text[:500].lower():
        m = re.search(r"<title>(.*?)</title>", text, re.S | re.I)
        return f"HTML 오류 페이지 ({m.group(1).strip()[:80] if m else '제목 없음'})"
    return text[:200]


class DBError(Exception):
    pass


def normalize_url(url: str) -> str:
    """'https://xxx.supabase.co/rest/v1/' 처럼 끝에 경로가 붙어 있어도 프로젝트 주소만 남김"""
    url = (url or "").strip().rstrip("/")
    for tail in ("/rest/v1", "/rest"):
        if url.endswith(tail):
            url = url[: -len(tail)]
    return url.rstrip("/")


class DB:
    def __init__(self, url: str, key: str):
        self.base = normalize_url(url) + "/rest/v1"
        self.headers = {"apikey": key, "Content-Type": "application/json"}
        if not key.startswith("sb_"):  # 예전 방식(JWT) 키는 Authorization 헤더도 필요
            self.headers["Authorization"] = f"Bearer {key}"

    # ----- 기본 동작 -----
    def select(self, table: str, params: dict) -> list[dict]:
        try:
            r = requests.get(f"{self.base}/{table}", params=params, headers=self.headers, timeout=TIMEOUT)
        except requests.RequestException as e:
            raise DBError(f"DB에 연결하지 못했어요 ({type(e).__name__})") from e
        if r.status_code != 200:
            raise DBError(f"DB 조회 오류 {r.status_code}: {_brief(r.text)}")
        return r.json()

    def insert(self, table: str, rows: list[dict] | dict, upsert_on: str | None = None,
               returning: bool = False) -> list[dict]:
        if not rows:
            return []
        prefer = ["return=representation" if returning else "return=minimal"]
        params = {}
        if upsert_on:
            prefer.append("resolution=merge-duplicates")
            params["on_conflict"] = upsert_on
        try:
            r = requests.post(f"{self.base}/{table}", params=params, json=rows, timeout=TIMEOUT * 3,
                              headers={**self.headers, "Prefer": ",".join(prefer)})
        except requests.RequestException as e:
            raise DBError(f"DB에 연결하지 못했어요 ({type(e).__name__})") from e
        if r.status_code not in (200, 201, 204):
            raise DBError(f"DB 저장 오류 {r.status_code}: {_brief(r.text)}")
        return r.json() if returning and r.text else []

    def update(self, table: str, match: dict, values: dict) -> None:
        params = {k: f"eq.{v}" for k, v in match.items()}
        try:
            r = requests.patch(f"{self.base}/{table}", params=params, json=values, timeout=TIMEOUT,
                               headers={**self.headers, "Prefer": "return=minimal"})
        except requests.RequestException as e:
            raise DBError(f"DB에 연결하지 못했어요 ({type(e).__name__})") from e
        if r.status_code not in (200, 204):
            raise DBError(f"DB 수정 오류 {r.status_code}: {_brief(r.text)}")

    # ----- 앱(조회)용 -----
    def company(self, corp_code: str) -> tuple[dict, str] | None:
        """(기업개황, 수집 시각) — 수집한 적 없는 기업이면 None"""
        rows = self.select("companies", {"corp_code": f"eq.{corp_code}", "select": "info,fetched_at"})
        return (rows[0]["info"], rows[0]["fetched_at"]) if rows else None

    def disclosures(self, corp_code: str, days: int) -> list[dict]:
        since = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
        rows = self.select("disclosures", {"corp_code": f"eq.{corp_code}", "rcept_dt": f"gte.{since}",
                                           "select": "raw", "order": "rcept_dt.desc", "limit": "1000"})
        return [r["raw"] for r in rows]

    def recent_for(self, corp_codes: list[str], days: int, limit: int = 100) -> list[dict]:
        """여러 기업의 최근 공시를 한 번에 (관심 기업 새 공시용)"""
        since = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
        rows = self.select("disclosures", {"corp_code": f"in.({','.join(corp_codes)})", "rcept_dt": f"gte.{since}",
                                           "select": "raw", "order": "rcept_dt.desc", "limit": str(limit)})
        return [r["raw"] for r in rows]

    def financial_rows(self, corp_code: str) -> list[dict]:
        return self.select("financials", {"corp_code": f"eq.{corp_code}",
                                          "select": "bsns_year,reprt_code,items"})

    def offerings(self, days: int) -> list[dict]:
        since = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
        rows = self.select("offerings", {"rcept_dt": f"gte.{since}", "select": "raw",
                                         "order": "rcept_dt.desc", "limit": "500"})
        return [r["raw"] for r in rows]

    def last_run(self) -> dict | None:
        rows = self.select("collector_runs", {"ok": "eq.true", "select": "finished_at,companies,new_disclosures",
                                              "order": "finished_at.desc", "limit": "1"})
        return rows[0] if rows else None

    def request_fetch(self, corp_code: str, corp_name: str) -> None:
        """목록에 없는 기업 → 요청 대기열에 넣기 (이미 대기 중이면 넣지 않음)"""
        pending = self.select("fetch_requests", {"corp_code": f"eq.{corp_code}", "status": "eq.pending",
                                                 "select": "id", "limit": "1"})
        if not pending:
            self.insert("fetch_requests", {"corp_code": corp_code, "corp_name": (corp_name or "")[:100]})

    def request_status(self, corp_code: str) -> dict | None:
        rows = self.select("fetch_requests", {"corp_code": f"eq.{corp_code}", "select": "status,error,requested_at",
                                              "order": "requested_at.desc", "limit": "1"})
        return rows[0] if rows else None

    # ----- 수집기(적재)용 -----
    def pending_requests(self, limit: int = 5) -> list[dict]:
        return self.select("fetch_requests", {"status": "eq.pending", "select": "id,corp_code,corp_name",
                                              "order": "requested_at.asc", "limit": str(limit)})

    def known_rcept_nos(self, corp_code: str) -> set[str]:
        rows = self.select("disclosures", {"corp_code": f"eq.{corp_code}", "select": "rcept_no", "limit": "5000"})
        return {r["rcept_no"] for r in rows}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def kst_label(iso: str) -> str:
    """'2026-12-08T07:30:00+00:00' → '2026-12-08 16:30' (한국 시간)"""
    try:
        t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return t.astimezone(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M")
    except (ValueError, AttributeError):
        return str(iso)[:16]
