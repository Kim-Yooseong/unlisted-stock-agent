"""
DART 재무 정보 (단일회사 주요계정 API: fnlttSinglAcnt.json)

- 사업보고서·분기보고서를 내는 회사만 숫자를 받을 수 있어요. (감사보고서만 내는 회사는 API에 없음)
- 받은 숫자로 매출 성장률, 흑자/적자, 부채비율처럼 '계산만' 하고, 해석·추천은 하지 않아요.
- 금액 단위: 원 → 화면에서는 억원으로 표시
"""
from datetime import date

import dart

REPRT = {"11011": "사업보고서", "11012": "반기보고서", "11013": "1분기보고서", "11014": "3분기보고서"}

# 회사마다 계정 이름이 조금씩 달라서 후보를 여러 개 둠 (앞에 있을수록 우선)
ACCOUNTS = {
    "매출액": ["매출액", "수익(매출액)", "영업수익", "매출"],
    "영업이익": ["영업이익", "영업이익(손실)", "영업손실"],
    "당기순이익": ["당기순이익", "당기순이익(손실)", "당기순손실", "분기순이익", "분기순이익(손실)",
              "반기순이익", "반기순이익(손실)"],
    "자산총계": ["자산총계"],
    "부채총계": ["부채총계"],
    "자본총계": ["자본총계"],
}
INCOME = ("매출액", "영업이익", "당기순이익")


def get_financials(api_key: str, corp_code: str, year: int, reprt_code: str) -> list[dict]:
    """DART 주요계정 원본 목록 (없으면 빈 목록)"""
    data = dart._get_json("fnlttSinglAcnt.json", api_key, corp_code=corp_code,
                          bsns_year=str(year), reprt_code=reprt_code)
    return data.get("list", [])


def latest_targets(today: date | None = None) -> list[tuple[int, str]]:
    """받아 볼 보고서 (작년 사업보고서, 올해 가장 최근 분기보고서 후보)"""
    today = today or date.today()
    y = today.year
    return [(y - 1, "11011"), (y, "11014"), (y, "11012"), (y, "11013")]


def _amount(text) -> int | None:
    t = str(text or "").replace(",", "").strip()
    if t in ("", "-"):
        return None
    try:
        return int(float(t))
    except ValueError:
        return None


def parse(items: list[dict], reprt_code: str | None = None, year: str | int | None = None) -> dict | None:
    """
    원본 목록 → {"report", "basis", "this_label", "prev_label", "values": {계정: (당기, 전기)}, "url", "rcept_no"}
    연결재무제표(CFS)가 있으면 연결, 없으면 별도(OFS)를 씁니다.
    분기·반기 손익은 '누적' 금액(thstrm_add_amount)을 우선 씁니다.
    """
    if not items:
        return None
    divs = {i.get("fs_div") for i in items}
    div = "CFS" if "CFS" in divs else "OFS"
    rows = [i for i in items if i.get("fs_div", div) == div]
    first = rows[0]
    reprt = str(reprt_code or first.get("reprt_code", ""))
    quarterly = reprt != "11011"
    values = {}
    for key, names in ACCOUNTS.items():
        for name in names:
            row = next((r for r in rows if r.get("account_nm", "").replace(" ", "") == name), None)
            if row is None:
                continue
            if quarterly and key in INCOME:
                cur = _amount(row.get("thstrm_add_amount")) if _amount(row.get("thstrm_add_amount")) is not None \
                    else _amount(row.get("thstrm_amount"))
                prev = _amount(row.get("frmtrm_add_amount")) if _amount(row.get("frmtrm_add_amount")) is not None \
                    else _amount(row.get("frmtrm_q_amount")) if _amount(row.get("frmtrm_q_amount")) is not None \
                    else _amount(row.get("frmtrm_amount"))
            else:
                cur, prev = _amount(row.get("thstrm_amount")), _amount(row.get("frmtrm_amount"))
            if cur is not None:
                values[key] = (cur, prev)
                break
    if not values:
        return None
    year = str(year or first.get("bsns_year", ""))
    report = f"{year}년 {REPRT.get(reprt, '보고서')}"
    if quarterly:
        this_label, prev_label = f"{year}년 누적", "전년 같은 기간"
    else:
        this_label, prev_label = f"{year}년", f"{int(year) - 1}년" if str(year).isdigit() else "전년"
    return {"report": report, "reprt_code": reprt, "year": year, "basis": "연결" if div == "CFS" else "별도",
            "this_label": this_label, "prev_label": prev_label, "values": values,
            "rcept_no": first.get("rcept_no", ""), "url": dart.VIEWER_URL.format(rcept_no=first.get("rcept_no", ""))}


def eok(won: int | None) -> str:
    """원 → '1조 2,345억원' / '-123억원' / '5억원 미만'"""
    if won is None:
        return "-"
    sign = "-" if won < 0 else ""
    e = round(abs(won) / 1e8)
    if e == 0:
        return f"{sign}1억원 미만"
    jo, rest = divmod(e, 10000)
    if jo:
        return f"{sign}{jo}조 {rest:,}억원" if rest else f"{sign}{jo}조원"
    return f"{sign}{rest:,}억원"


def growth(cur: int | None, prev: int | None) -> float | None:
    if cur is None or not prev or prev <= 0:
        return None
    return round((cur - prev) / prev * 100, 1)


def profit_word(v: int | None) -> str:
    if v is None:
        return "정보 없음"
    return "흑자" if v > 0 else ("적자" if v < 0 else "0")


def facts(fin: dict) -> dict:
    """계산된 사실들 (규칙): 성장률, 흑자/적자와 전환 여부, 부채비율"""
    v = fin["values"]
    out = {}
    if "매출액" in v:
        cur, prev = v["매출액"]
        out["매출액"] = {"cur": cur, "prev": prev, "growth": growth(cur, prev)}
    for k in ("영업이익", "당기순이익"):
        if k in v:
            cur, prev = v[k]
            change = ""
            if prev is not None and cur is not None:
                if prev < 0 < cur:
                    change = "흑자 전환"
                elif cur < 0 < prev:
                    change = "적자 전환"
                elif cur < 0 and prev < 0:
                    change = "적자 축소" if cur > prev else "적자 확대"
            g = growth(cur, prev) if (cur or 0) > 0 and (prev or 0) > 0 else None  # 흑자끼리만 증감률
            out[k] = {"cur": cur, "prev": prev, "word": profit_word(cur), "change": change, "growth": g}
    if "부채총계" in v and "자본총계" in v and v["자본총계"][0]:
        debt, equity = v["부채총계"][0], v["자본총계"][0]
        out["부채비율"] = round(debt / equity * 100) if equity > 0 else None
        out["자본잠식"] = equity <= 0
    return out


def describe(fin: dict) -> str:
    """근거(evidence)로 넘길 한 줄. 숫자는 이 문자열에 있는 그대로만 AI가 쓸 수 있음."""
    f = facts(fin)
    parts = []
    if "매출액" in f:
        m = f["매출액"]
        g = f" ({'+' if m['growth'] >= 0 else ''}{m['growth']}%)" if m["growth"] is not None else ""
        parts.append(f"매출액 {eok(m['cur'])}, {fin['prev_label']} {eok(m['prev'])}{g}")
    for k in ("영업이익", "당기순이익"):
        if k in f:
            x = f[k]
            g = f" ({'+' if x['growth'] >= 0 else ''}{x['growth']}%)" if x["growth"] is not None else ""
            parts.append(f"{k} {eok(x['cur'])} {x['word']}" + (f"·{x['change']}" if x["change"] else "")
                         + f", {fin['prev_label']} {eok(x['prev'])}{g}")
    if "매출액" not in f:
        parts.insert(0, "매출액 항목 없음(DART 주요계정에 매출 계정이 없는 회사)")
    if f.get("자본잠식"):
        parts.append("자본총계가 0 이하(자본잠식)")
    elif f.get("부채비율") is not None:
        parts.append(f"부채비율 {f['부채비율']}%")
    return f"{fin['report']}({fin['basis']}) {fin['this_label']} 기준: " + " · ".join(parts)


def pick(reports: list[dict]) -> list[dict]:
    """파싱된 보고서들 중 '가장 최근 사업보고서'와 '그보다 최신인 분기·반기보고서' 하나씩"""
    annual = sorted([r for r in reports if r["reprt_code"] == "11011"], key=lambda r: r["year"], reverse=True)
    interim_order = {"11014": 3, "11012": 2, "11013": 1}
    interim = sorted([r for r in reports if r["reprt_code"] in interim_order],
                     key=lambda r: (r["year"], interim_order[r["reprt_code"]]), reverse=True)
    out = annual[:1]
    if interim and (not annual or interim[0]["year"] > annual[0]["year"]):
        out.append(interim[0])
    return out


def fetch_live(api_key: str, corp_code: str) -> list[dict]:
    """실시간: 작년 사업보고서 + 올해 최신 분기 (요청 최대 4번, 찾으면 멈춤)"""
    reports = []
    got_interim = False
    for year, code in latest_targets():
        if code != "11011" and got_interim:
            continue
        fin = parse(get_financials(api_key, corp_code, year, code), code, year)
        if fin:
            reports.append(fin)
            got_interim = got_interim or code != "11011"
    return pick(reports)
