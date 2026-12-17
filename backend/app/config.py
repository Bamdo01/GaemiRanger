"""설정. 모든 비밀 값은 backend/.env 에서만 읽는다 (git 에 올리지 않음)."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent.parent
# GR_ENV_FILE 로 다른 설정 파일을 줄 수 있다 (시험용). 기본은 backend/.env
load_dotenv(os.getenv("GR_ENV_FILE") or BASE / ".env")

# 토큰 캐시, 주문 기록. .gitignore 에 들어 있다. GR_DATA_DIR 로 다른 폴더를 줄 수 있다 (자동 시험은 임시 폴더를 쓴다)
DATA = Path(os.getenv("GR_DATA_DIR") or BASE / "data")
DATA.mkdir(parents=True, exist_ok=True)

# mock(모의투자) 또는 real(실전). 2026-11-23 사용자 결정: 실전으로 완전히 바꾼다 (주문 포함)
KIS_MODE = os.getenv("KIS_MODE", "mock").strip()
if KIS_MODE not in ("mock", "real"):
    raise SystemExit("KIS_MODE 는 mock 또는 real 입니다.")
REAL = KIS_MODE == "real"
KIS_BASE = "https://openapi.koreainvestment.com:9443" if REAL else "https://openapivts.koreainvestment.com:29443"
KIS_WS = "ws://ops.koreainvestment.com:21000" if REAL else "ws://ops.koreainvestment.com:31000"


# V→T 규칙에 안 맞는 실전 TR (2026-12-01 확인: 해외주식 체결기준현재잔고는 실전 CTRP6504R. TTRP6504R 로 보내면 "없는 서비스 코드")
# 해외주식 매도는 모의 VTTT1001U 인데 실전은 TTTT1006U (V→T 로 하면 TTTT1001U 가 되어 틀림. 공식 예제 overseas_stock/order 로 확인, 2026-12-03)
_REAL_TR = {"VTRP6504R": "CTRP6504R", "VTTT1001U": "TTTT1006U"}


def tr(mock_id: str) -> str:
    """계좌·주문 TR ID: 모의는 V 로, 실전은 T 로 시작 (예: VTTC8434R → TTTC8434R). 시세 TR 은 같다. 예외는 _REAL_TR"""
    if REAL and mock_id in _REAL_TR:
        return _REAL_TR[mock_id]
    return "T" + mock_id[1:] if REAL and mock_id.startswith("V") else mock_id
KIS_APP_KEY = os.getenv("KIS_APP_KEY", "").strip()
KIS_APP_SECRET = os.getenv("KIS_APP_SECRET", "").strip()
_acct = os.getenv("KIS_ACCOUNT", "").strip().replace(" ", "")
KIS_CANO, _, KIS_ACNT_PRDT_CD = _acct.partition("-")
if not KIS_ACNT_PRDT_CD and _acct.isdigit():
    # 국내주식 모의투자 계좌는 뒤 2자리가 01 → 8자리만 쓰면 01 을 붙인다. 10자리면 8+2 로 나눈다
    if len(_acct) == 8:
        KIS_CANO, KIS_ACNT_PRDT_CD = _acct, "01"
    elif len(_acct) == 10:
        KIS_CANO, KIS_ACNT_PRDT_CD = _acct[:8], _acct[8:]
KIS_RPS = max(0.5, float(os.getenv("KIS_RPS", "5" if REAL else "1")))  # 실전 한도는 초당 약 20건, 모의는 2건 아래

# 로그인 비밀번호: .env 에 APP_PASSWORD 를 그냥 쓰면 된다. 서버가 켜질 때 해시로 바꿔 메모리에만 둔다.
# (APP_PASSWORD_HASH 를 쓰면 그쪽이 먼저)
APP_PASSWORD_HASH = os.getenv("APP_PASSWORD_HASH", "").strip()
_plain = os.getenv("APP_PASSWORD", "").strip()
# 비밀번호가 바뀌면 예전 로그인(쿠키)이 모두 풀리게, 쿠키 서명에 비밀번호 지문을 섞는다
import hashlib as _hh

PASSWORD_FINGERPRINT = _hh.sha256((APP_PASSWORD_HASH or _plain).encode()).hexdigest()
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
if not APP_PASSWORD_HASH and _plain:
    if len(_plain) < 8:
        raise SystemExit(".env 의 APP_PASSWORD 는 8자 이상으로 정해 주세요.")
    # 인터넷에 여는 서버(HTTPS, COOKIE_SECURE=true)는 더 긴 비밀번호만 받는다
    if COOKIE_SECURE and len(_plain) < 12:
        raise SystemExit("인터넷에 여는 서버는 APP_PASSWORD 를 12자 이상(추천 16자)으로 정해 주세요.")
    import hashlib as _h, secrets as _s

    _salt = _s.token_bytes(16)
    APP_PASSWORD_HASH = f"scrypt$16384$8$1${_salt.hex()}${_h.scrypt(_plain.encode(), salt=_salt, n=2**14, r=8, p=1, dklen=32).hex()}"
del _plain

# 쿠키 서명 값: 안 쓰면 data/session_secret 에 한 번 만들어 두고 계속 쓴다
SESSION_SECRET = os.getenv("SESSION_SECRET", "").strip()
if len(SESSION_SECRET) < 32:
    _f = DATA / "session_secret"
    if not _f.exists():
        import secrets as _s2

        _f.write_text(_s2.token_hex(32), "utf-8")
    SESSION_SECRET = _f.read_text("utf-8").strip()
SESSION_HOURS = 12

# 가짜 거래(가상 팀 매매, 봇 '주문 멈춤') 켜기. 2026-12-17 사용자: 실전만 한다, 백테스트는 나중에 따로 → 기본 꺼짐. 시험은 켠다
PAPER = os.getenv("GR_PAPER", "").lower() in ("1", "true")
ORDER_LIMIT_WON = int(os.getenv("ORDER_LIMIT_WON", "3000000"))
KIS_ACCOUNT_NAME = "한투 실전" if REAL else "한투 모의"
import re as _re


def is_kr_code(c: str) -> bool:
    """국내 종목코드: 6자리 숫자, 또는 2024년부터 쓰는 영문 섞인 6자리 (예: 0098F0)"""
    return bool(_re.fullmatch(r"[0-9][0-9A-Z]{5}", c or ""))
  # 내 자산 화면에서 연동 계좌 이름

# 텔레그램 로그인 승인 (둘 다 있으면 비밀번호 다음에 텔레그램 승인이 필요)
# AI (Claude). 키가 없으면 AI 리뷰는 예시로 남는다
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
AI_MODEL = os.getenv("AI_MODEL", "claude-opus-5-5").strip()
# Claude Code (claude -p) 로 돌릴 때: 실행 파일 위치(비우면 PATH 에서 찾음)와 구독 토큰(claude setup-token)
CLAUDE_BIN = os.getenv("CLAUDE_BIN", "").strip()
CLAUDE_CODE_OAUTH_TOKEN = os.getenv("CLAUDE_CODE_OAUTH_TOKEN", "").strip()
AI_DAILY_LIMIT = int(os.getenv("AI_DAILY_LIMIT", "100"))
# Claude 5시간·주간 한도가 이 % 를 넘으면 실계좌 봇 말고는 AI 를 쉰다 (100 이면 막힐 때까지 계속 씀)
AI_PAUSE_PCT = float(os.getenv("AI_PAUSE_PCT", "95"))

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
# 텔레그램은 알림용. 로그인 승인(2차 인증)은 이 값을 on 으로 둘 때만 (기본 꺼짐)
# 공시 알림 (금감원 OpenDART 무료 키, opendart.fss.or.kr). 없으면 공시 알림만 빠진다
DART_API_KEY = os.getenv("DART_API_KEY", "").strip()
TELEGRAM_LOGIN_APPROVAL = os.getenv("TELEGRAM_LOGIN_APPROVAL", "").strip().lower() in ("1", "true", "on", "yes")


def kis_configured() -> bool:
    return bool(KIS_APP_KEY and KIS_APP_SECRET and len(KIS_CANO) == 8 and len(KIS_ACNT_PRDT_CD) == 2)


def login_configured() -> bool:
    return bool(APP_PASSWORD_HASH and len(SESSION_SECRET) >= 32)
