"""
DART 저장 데이터(스냅샷) 만들기
1) 한국에 있는 컴퓨터에서 PowerShell 스크립트로 dart_snapshot.zip 받기 (개발일지 12/02 참고)
2) python tools/make_snapshot.py dart_snapshot.zip "2026-12-02 20:30"
→ data/dart_snapshot.json.gz 생성
"""
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dart  # noqa: E402

if __name__ == "__main__":
    zip_path, created = Path(sys.argv[1]), sys.argv[2]
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(zip_path) as z:
            for name in z.namelist():  # 파일 이름만 사용 (폴더 경로 무시)
                if name.endswith(".json"):
                    (Path(tmp) / Path(name).name).write_bytes(z.read(name))
        snap = dart.build_snapshot(Path(tmp), created)
    dart.save_snapshot(snap)
    n = sum(len(v["list"]) for v in snap["companies"].values())
    print(f"기업 {len(snap['companies'])}곳, 공시 {n}건, 증권신고서 {len(snap['offerings'])}건 → {dart.SNAPSHOT_FILE}")
    for code, v in snap["companies"].items():
        print(f"  {code} {v['company'].get('corp_name', '(개황 없음)')}: 공시 {len(v['list'])}건")
