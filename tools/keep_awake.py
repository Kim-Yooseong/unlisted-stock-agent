"""
배포 사이트(Streamlit 무료)가 잠들지 않게 주기적으로 방문합니다.
잠든 경우 'Yes, get this app back up!' 버튼을 눌러 깨웁니다. (GitHub Actions에서 6시간마다 실행)
"""
import sys

from playwright.sync_api import sync_playwright

URL = "https://unlisted-stock-agent.streamlit.app"

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(8000)
    button = page.get_by_role("button", name="Yes, get this app back up")
    if button.count():
        print("잠들어 있어서 깨우는 중…")
        button.first.click()
        page.wait_for_timeout(90000)  # 다시 켜지는 시간
    else:
        print("깨어 있음")
    print("제목:", page.title())
    browser.close()
sys.exit(0)
