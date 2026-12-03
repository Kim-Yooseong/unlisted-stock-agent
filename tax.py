"""
비상장주식 세금 참고 계산기 (2026년 세법 기준, 참고용)

근거 (확인일 2026-12-03, 출처는 data/guide_faq.csv R4·R5)
- 양도소득세: 비상장주식은 대주주·소액주주 모두 과세
    소액주주: 중소기업 10%, 그 외(중견·대기업) 20%
    대주주: 과세표준 3억 원 이하 20%, 초과분 25% / 중소기업 외 주식을 1년 미만 보유하면 30%
  지방소득세: 양도소득세의 10% / 기본공제: 연 250만 원
- K-OTC: 소액주주가 중소·중견기업 주식을 팔면 양도소득세 비과세
- 증권거래세: 비상장 0.35%, K-OTC 0.20% (2026.1.1~)
"""
from __future__ import annotations

BASIS_DATE = "2026-12-03"
BASIC_DEDUCTION = 2_500_000
TRANSACTION_TAX = {"kotc": 0.0020, "other": 0.0035}
SIZES = ["중소기업", "중견기업", "그 외(대기업 등)"]


def calc(buy_price: float, sell_price: float, qty: int, size: str, major: bool,
         venue: str = "other", held_over_1y: bool = True) -> dict:
    """
    한 번의 매도에 대한 세금을 계산합니다. (그해 다른 양도 거래는 없다고 가정)
    venue: 'kotc'(K-OTC) 또는 'other'(Npay·서울거래·직거래 등)
    """
    if qty <= 0 or buy_price < 0 or sell_price < 0:
        raise ValueError("가격과 수량을 확인해 주세요.")
    if size not in SIZES:
        raise ValueError("회사 규모를 골라 주세요.")

    sell_amount = sell_price * qty
    buy_amount = buy_price * qty
    tx_rate = TRANSACTION_TAX["kotc" if venue == "kotc" else "other"]
    transaction_tax = round(sell_amount * tx_rate)

    # 양도차익 = 양도가액 - 취득가액 - 필요경비(증권거래세)
    gain = sell_amount - buy_amount - transaction_tax
    notes = []

    exempt = venue == "kotc" and not major and size in ("중소기업", "중견기업")
    if exempt:
        income_tax, taxable, rate_text = 0, 0, "비과세 (K-OTC·소액주주·중소/중견기업)"
        notes.append("K-OTC에서 소액주주가 중소·중견기업 주식을 팔면 양도소득세가 없어요.")
    else:
        taxable = max(0, gain - BASIC_DEDUCTION)
        if not major:
            rate = 0.10 if size == "중소기업" else 0.20
            income_tax = round(taxable * rate)
            rate_text = f"{rate:.0%} (소액주주 · {size})"
        elif size != "중소기업" and not held_over_1y:
            income_tax = round(taxable * 0.30)
            rate_text = "30% (대주주 · 중소기업 외 · 1년 미만 보유)"
        else:
            base = min(taxable, 300_000_000)
            income_tax = round(base * 0.20 + max(0, taxable - 300_000_000) * 0.25)
            rate_text = "3억 원 이하 20%, 초과분 25% (대주주)"
    local_tax = round(income_tax * 0.10)

    if gain <= 0:
        notes.append("손실이거나 이익이 없어도 양도소득세 신고 대상일 수 있어요. (K-OTC 비과세 제외)")
    elif not exempt and gain <= BASIC_DEDUCTION:
        notes.append("이익이 기본공제(연 250만 원) 이하라 양도소득세는 0원이지만, 신고는 해야 할 수 있어요.")
    notes.append("양도일이 속한 반기의 말일부터 2개월 안에 홈택스에서 예정신고해요.")

    total = transaction_tax + income_tax + local_tax
    return {
        "매도금액": sell_amount, "매수금액": buy_amount, "양도차익": gain,
        "과세표준": taxable, "적용세율": rate_text,
        "증권거래세": transaction_tax, "증권거래세율": f"{tx_rate * 100:.2f}%",
        "양도소득세": income_tax, "지방소득세": local_tax, "세금합계": total,
        "세후이익": sell_amount - buy_amount - total, "참고": notes, "기준일": BASIS_DATE,
    }
