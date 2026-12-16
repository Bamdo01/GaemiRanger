"""전체 검사: 백엔드 자동 시험 + 화면 빌드(타입 검사). 루프와 사람이 같은 명령을 쓴다.

    python check.py          # 둘 다
    python check.py back     # 백엔드 시험만
    python check.py front    # 화면 빌드만

시험은 임시 폴더·가짜 설정·통신 차단으로 돈다 (backend/tests/conftest.py). 실주문·텔레그램·AI 호출 없음.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACK = ROOT / "backend"
FRONT = ROOT / "frontend"


def py() -> str:
    for p in (BACK / ".venv" / "Scripts" / "python.exe", BACK / ".venv" / "bin" / "python"):
        if p.exists():
            return str(p)
    return sys.executable


def step(name: str, cmd: list[str], cwd: Path) -> bool:
    print(f"\n=== {name}: {' '.join(cmd)}", flush=True)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    ok = subprocess.run(cmd, cwd=cwd, env=env).returncode == 0
    print(f"=== {name}: {'통과' if ok else '실패'}", flush=True)
    return ok


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # 윈도 콘솔(cp949)에서도 한글이 깨지지 않게
    except (AttributeError, ValueError):
        pass
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    results = []
    if what in ("all", "back"):
        results.append(("백엔드 시험", step("백엔드 시험", [py(), "-m", "pytest", "-q", "-p", "no:warnings", "tests"], BACK)))
    if what in ("all", "front"):
        npm = shutil.which("npm") or shutil.which("npm.cmd")
        if not npm:
            print("npm 이 없어 화면 빌드를 건너뜀")
            results.append(("화면 빌드", False))
        else:
            results.append(("화면 규칙 시험", step("화면 규칙 시험", ["node", "--test", *sorted(str(f.relative_to(FRONT)) for f in (FRONT / "tests").glob("*.test.*"))], FRONT)))
            results.append(("화면 빌드", step("화면 빌드", [npm, "run", "build:server"], FRONT)))
    print("\n결과: " + ", ".join(f"{n} {'통과' if ok else '실패'}" for n, ok in results))
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
