"""
DART 기업 목록 갱신 도구
1) 브라우저에서 https://opendart.fss.or.kr/api/corpCode.xml?crtfc_key=인증키 를 열어 corpCode.zip 내려받기
2) python tools/make_corp_codes.py corpCode.zip
→ data/corp_codes.csv.gz 생성 (GitHub에 올리면 홈페이지가 이 파일을 사용)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dart  # noqa: E402

if __name__ == "__main__":
    zip_path = Path(sys.argv[1])
    df = dart.parse_corp_code_zip(zip_path.read_bytes())
    dart.save_corp_codes(df)
    print(f"{len(df):,}개 기업 저장 → {dart.LOCAL_FILE} (최근 수정일 {df['modify_date'].max()})")
