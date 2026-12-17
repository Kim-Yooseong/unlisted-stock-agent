"""
수동 데이터 관리 (공개 API가 없는 시세·거래 정보)

설계 결정: Npay 비상장·서울거래 비상장 등은 공개 API가 없고 이용약관이 자동 수집(크롤링)을 제한하므로
크롤링하지 않는다. 대신 다음 세 가지로 신뢰도를 보완한다.
  1) 모든 값에 출처(플랫폼명·URL), 확인일, 확인 방법을 함께 저장하고 화면에 표시
  2) 확인일이 지나면 '오래된 정보'로 자동 표시 (7일·30일 기준)
  3) 사람이 입력·붙여넣는 화면을 두고 입력 형식을 검사
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime
from pathlib import Path

COLUMNS = ["플랫폼", "순위", "기업", "지표", "값", "단위", "출처", "출처URL", "확인일", "확인방법"]
PLATFORMS = ["K-OTC", "Npay 비상장", "서울거래 비상장"]
METHODS = ["직접 확인", "언론 보도 인용"]
FRESH_DAYS, STALE_DAYS = 7, 30


def freshness(checked: str, today: date | None = None) -> dict:
    """
    확인일로 신선도를 판단합니다.
      7일 이내  → 최신
      8~30일    → 확인 권장
      30일 초과 → 오래된 정보
    """
    today = today or date.today()
    try:
        d = datetime.strptime(str(checked).strip(), "%Y-%m-%d").date()
    except ValueError:
        return {"level": "unknown", "icon": "❔", "label": "확인일 없음", "days": None}
    days = (today - d).days
    if days <= FRESH_DAYS:
        return {"level": "fresh", "icon": "🟢", "label": "최신 (오늘 확인)" if days == 0 else f"최신 ({days}일 전 확인)", "days": days}
    if days <= STALE_DAYS:
        return {"level": "check", "icon": "🟡", "label": f"확인 권장 ({days}일 전 확인)", "days": days}
    return {"level": "stale", "icon": "🔴", "label": f"오래된 정보 ({days}일 전 확인)", "days": days}


def validate_text(text: str, today: date | None = None) -> tuple[list[dict], list[str]]:
    """
    붙여넣은 CSV 글을 검사합니다. 첫 줄은 머리글(COLUMNS)이어야 합니다.
    돌려주는 값: (올바른 행 목록, 오류 메시지 목록)
    """
    today = today or date.today()
    text = (text or "").strip()
    if not text:
        return [], ["입력된 내용이 없어요."]
    reader = csv.reader(io.StringIO(text))
    header = [h.strip() for h in next(reader, [])]
    if header != COLUMNS:
        return [], [f"첫 줄(머리글)은 다음과 같아야 해요: {','.join(COLUMNS)}"]

    rows, errors = [], []
    for line_no, raw in enumerate(reader, start=2):
        if not any(c.strip() for c in raw):
            continue
        if len(raw) != len(COLUMNS):
            errors.append(f"{line_no}번째 줄: 칸이 {len(COLUMNS)}개여야 하는데 {len(raw)}개예요. (쉼표 개수 확인)")
            continue
        r = {k: v.strip() for k, v in zip(COLUMNS, raw)}
        problems = []
        if r["플랫폼"] not in PLATFORMS:
            problems.append(f"플랫폼은 {', '.join(PLATFORMS)} 중 하나")
        if not r["순위"].isdigit() or not 1 <= int(r["순위"]) <= 50:
            problems.append("순위는 1~50 사이 숫자")
        if not r["기업"]:
            problems.append("기업 이름 필요")
        try:
            float(r["값"].replace(",", ""))
        except ValueError:
            problems.append("값은 숫자 (예: 23000 또는 456.7)")
        try:
            d = datetime.strptime(r["확인일"], "%Y-%m-%d").date()
            if d > today:
                problems.append("확인일이 미래 날짜")
        except ValueError:
            problems.append("확인일은 YYYY-MM-DD 형식 (예: 2026-12-02)")
        if r["확인방법"] not in METHODS:
            problems.append(f"확인방법은 {' 또는 '.join(METHODS)}")
        if not r["출처"]:
            problems.append("출처(플랫폼명 또는 매체명) 필요")
        if r["출처URL"] and not r["출처URL"].startswith(("http://", "https://")):
            problems.append("출처URL은 http:// 또는 https:// 로 시작")
        if problems:
            errors.append(f"{line_no}번째 줄({r['기업'] or '이름 없음'}): " + " / ".join(problems))
        else:
            r["값"] = r["값"].replace(",", "")
            rows.append(r)
    return rows, errors


def merge(existing: list[dict], new_rows: list[dict]) -> list[dict]:
    """같은 플랫폼·순위는 새 값으로 바꾸고, 플랫폼·순위 순으로 정렬합니다."""
    table = {(r["플랫폼"], int(r["순위"])): r for r in existing}
    for r in new_rows:
        table[(r["플랫폼"], int(r["순위"]))] = r
    return [table[k] for k in sorted(table, key=lambda k: (PLATFORMS.index(k[0]) if k[0] in PLATFORMS else 99, k[1]))]


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS)
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in COLUMNS})
    return buf.getvalue()


def fmt_value(value, unit: str) -> str:
    try:
        v = float(str(value).replace(",", ""))
    except ValueError:
        return f"{value}{unit}"
    return (f"{v:,.0f}" if v.is_integer() else f"{v:,.1f}") + unit


# ----- 플랫폼별 가격 참고 (12/17, 미국 Forge의 가격 투명성 참고) -----
# 사람이 플랫폼 화면을 보고 옮긴 값. 실제로 그 가격에 거래된다는 보장이 없고, 매일 바뀜
PRICE_CSV = Path(__file__).resolve().parent / "data" / "price_manual.csv"


def load_prices(path=PRICE_CSV) -> dict[str, list[dict]]:
    """기업 → [{플랫폼, 가격종류, 가격, 확인시각, ...}]"""
    out: dict[str, list[dict]] = {}
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                out.setdefault(r["기업"], []).append(r)
    except OSError:
        pass
    return out


def price_text(row: dict) -> str:
    """'Npay 비상장 체결평균가 21,700원' / '서울거래 비상장 가격 조회제한'"""
    v = row.get("가격", "").strip()
    if v.isdigit():
        orders = str(row.get("주문건수", "") or "").strip()
        # 12/17 스왑 거래소 관점 피드백: 유동성 참고로 그날 전체 주문 건수(Npay 화면 표기)
        return f"{row['플랫폼']} {row['가격종류']} {int(v):,}원" + (f" (전체 주문 {orders}건)" if orders else "")
    return f"{row['플랫폼']} {v}"


def price_gap(rows: list[dict]) -> str:
    """숫자 가격이 둘 이상이면 플랫폼 간 차이(%)를 한 줄로"""
    nums = [(r["플랫폼"], int(r["가격"])) for r in rows if r.get("가격", "").strip().isdigit()]
    if len(nums) < 2:
        return ""
    lo, hi = min(nums, key=lambda x: x[1]), max(nums, key=lambda x: x[1])
    pct = (hi[1] - lo[1]) / lo[1] * 100
    return f"플랫폼 사이 가격 차이 {pct:.1f}% (같은 회사라도 플랫폼·시점마다 값이 달라요)"


# ----- 검증 카드 밖의 순위·가격 기업 (12/17, 종목 카드 '간이 카드') -----
MARKET_CSV = Path(__file__).resolve().parent / "data" / "market_manual.csv"


def other_ranked_companies(card_names: set[str], prices: dict | None = None, path=MARKET_CSV) -> dict[str, dict]:
    """시장 현황(직접 확인한 순위)·가격 참고에 나오지만 종목 카드에 없는 기업 → {이름: {lines, pro, checked}}"""
    out: dict[str, dict] = {}

    def slot(name):
        return out.setdefault(name, {"lines": [], "pro": False, "checked": ""})

    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        rows = []
    for r in rows:
        name = r.get("기업", "").strip()
        if not name or name in card_names:
            continue
        info = slot(name)
        metric = r.get("지표", "").split(" (")[0]
        value = r.get("값", "")
        extra = f" {value}{r.get('단위', '')}" if r.get("단위") else ""
        info["lines"].append(f"{r['플랫폼']} {metric} {r['순위']}위{extra}")
        info["pro"] |= ("전문" in value) or ("조회제한" in value)
        info["checked"] = max(info["checked"], r.get("확인일", ""))
    for name, plist in (prices or {}).items():
        if name in card_names or name not in out:
            continue
        for p in plist:
            if p.get("가격", "").strip().isdigit():
                out[name]["lines"].append(price_text(p))
    return out
