"""12/08: 수집(한국 수집기) → 적재(Supabase) → 조회(앱) 구조 테스트 (실제 DB·DART 없이)"""
import dart
import db as dbmod
import collector


def test_normalize_url_strips_rest_path():
    for u in ["https://abc.supabase.co", "https://abc.supabase.co/", "https://abc.supabase.co/rest/v1/",
              " https://abc.supabase.co/rest/v1 "]:
        assert dbmod.normalize_url(u) == "https://abc.supabase.co"


def test_key_headers():
    assert "Authorization" not in dbmod.DB("https://a.supabase.co", "sb_publishable_x").headers
    assert dbmod.DB("https://a.supabase.co", "eyJhbGc").headers["Authorization"] == "Bearer eyJhbGc"


def _fail():
    raise dart.DartError("timeout")


def test_fallback_order_live_db_snapshot(monkeypatch):
    monkeypatch.setattr(dart, "_down_until", 0.0)
    assert dart.with_fallback(lambda: "L", lambda: "S", lambda: ("D", "t"))[1]["type"] == "live"
    monkeypatch.setattr(dart, "_down_until", 0.0)
    data, src = dart.with_fallback(_fail, lambda: "S", lambda: ("D", "2026-12-08 16:30"))
    assert data == "D" and src["type"] == "db" and src["collected"] == "2026-12-08 16:30"
    monkeypatch.setattr(dart, "_down_until", 0.0)
    data, src = dart.with_fallback(_fail, lambda: "S", lambda: None)      # DB에 없음 → 저장 데이터
    assert data == "S" and src["type"] == "snapshot"
    monkeypatch.setattr(dart, "_down_until", 0.0)

    def broken_db():
        raise RuntimeError("db down")
    assert dart.with_fallback(_fail, lambda: "S", broken_db)[0] == "S"  # DB 오류여도 화면은 계속
    monkeypatch.setattr(dart, "_down_until", 0.0)
    try:
        dart.with_fallback(_fail, lambda: None, lambda: None)              # 어디에도 없음 → 요청 대기열로
        assert False
    except dart.DartError:
        pass


def test_pick_source_shows_oldest():
    assert dart.pick_source({"type": "live"}, {"type": "db"})["type"] == "db"
    assert dart.pick_source({"type": "db"}, {"type": "snapshot"})["type"] == "snapshot"
    assert "수집" in dart.source_label({"type": "db", "collected": "x"})


class FakeDB:
    def __init__(self, known):
        self.known, self.saved = known, {}

    def known_rcept_nos(self, code):
        return set(self.known)

    def insert(self, table, rows, upsert_on=None, returning=False):
        self.saved.setdefault(table, []).extend(rows if isinstance(rows, list) else [rows])
        return []


def _fake_dart(monkeypatch, items):
    monkeypatch.setattr(dart, "get_company_info", lambda k, c: {"corp_name": "테스트"})
    monkeypatch.setattr(dart, "get_disclosures", lambda k, c, d: items)
    monkeypatch.setattr(collector.financials, "get_financials", lambda *a: [])


def test_collector_detects_only_truly_new(monkeypatch):
    items = [{"rcept_no": "1", "report_nm": "A", "rcept_dt": "20261201"},
             {"rcept_no": "2", "report_nm": "B", "rcept_dt": "20261208"}]
    _fake_dart(monkeypatch, items)
    fake = FakeDB(known={"1"})
    new = collector.collect_company("key", fake, "00000001")
    assert [d["rcept_no"] for d in new] == ["2"]
    assert len(fake.saved["disclosures"]) == 2 and fake.saved["companies"][0]["corp_code"] == "00000001"


def test_collector_first_run_is_not_flooded_with_new(monkeypatch):
    _fake_dart(monkeypatch, [{"rcept_no": "1", "report_nm": "A", "rcept_dt": "20261201"}])
    assert collector.collect_company("key", FakeDB(known=set()), "00000001") == []


def test_watch_list_has_card_and_snapshot_codes():
    codes = collector.watch_list()
    assert "01753163" in codes and "01153956" in codes and all(len(c) == 8 for c in codes)


def test_recent_for_queries_many_companies_once(monkeypatch):
    """12/08: 관심 기업 새 공시는 DB 한 번 조회로 (기업별로 14번 부르지 않음)"""
    calls = []

    class R:
        status_code = 200

        def json(self):
            return [{"raw": {"rcept_no": "1"}}]

    monkeypatch.setattr(dbmod.requests, "get", lambda url, params, headers, timeout: (calls.append(params), R())[1])
    out = dbmod.DB("https://a.supabase.co", "sb_publishable_x").recent_for(["00000001", "00000002"], 7)
    assert out == [{"rcept_no": "1"}] and len(calls) == 1
    assert calls[0]["corp_code"] == "in.(00000001,00000002)" and calls[0]["rcept_dt"].startswith("gte.")


def test_html_error_page_is_summarized():
    import db
    page = "<!DOCTYPE html><html><head><title>example.supabase.co | 526: Invalid SSL certificate</title></head>" + "x" * 5000
    msg = db._brief(page)
    assert msg.startswith("HTML 오류 페이지") and "526" in msg and len(msg) < 120
    assert db._brief('{"message":"bad"}') == '{"message":"bad"}'
