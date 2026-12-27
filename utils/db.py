# -*- coding: utf-8 -*-
"""RunEveryDay MongoDB 데이터 계층.

- 연결 정보는 Streamlit secrets의 MONGO_URI / MONGO_DB_NAME 에서 읽는다.
- DB 이름 기본값은 "sj_active" (기존 hellini_routine 등 다른 앱과 완전 분리).
- 화면 코드는 이 모듈의 함수만 호출하고, pymongo를 직접 다루지 않는다.
- 테스트에서는 set_db_for_test(mongomock_db)로 실제 서버 없이 검증한다.
"""
from __future__ import annotations

import functools
import hashlib
import io
import random
import re
import secrets as _secrets
import string as _string
from datetime import datetime, timedelta
from typing import Iterable, Optional

import streamlit as st
from bson import ObjectId
from PIL import Image, ImageOps
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import DuplicateKeyError

from utils import logic, treadmill
from utils.auth import hash_password, verify_password
from utils.constants import (
    ALL_DEPARTMENTS,
    BADGE_BY_ID,
    CHALLENGE_MAX_PARTICIPANTS,
    CHALLENGE_TYPE_BY_KEY,
    CHAT_ROOMS,
    DEFAULT_CHALLENGE_TARGET_KM,
    DEFAULT_INVITE_CODE,
    DEFAULT_REGION,
    HOF_KM,
    HOF_LABELS,
    INVITE_REQUIRED_DEFAULT,
    LEGACY_INVITE_CODES,
    MISSION_BY_ID,
    MISSIONS,
    REGIONS,
    RUN_TYPE_OUTDOOR,
    RUN_TYPE_TREADMILL,
    SECURITY_QUESTIONS,
    normalize_run_type,
    run_type_of,
)

# ============================================================
# 정책 상수
# ============================================================
MIN_PACE_SEC = 120            # 2:00/km보다 빠른 기록은 비정상(자전거·차량 등)로 본다
DAILY_EXP_CAPS = {"run": 3, "photo": 3, "bamboo": 3, "comment": 10, "chat": 10}
LOCK_MAX_FAILS = 5            # 연속 실패 5회
LOCK_MINUTES = 15             # 15분 잠금
SESSION_COOKIE = "sj_session"
SESSION_DAYS = 30
DEFAULT_PHOTO_STORAGE_MB = 512
COMMON_PASSWORDS = {
    "123456", "1234567", "12345678", "123456789", "passwd", "password", "password1",
    "qwerty", "qwerty123", "qwertyuiop", "asdfgh", "asdf1234", "abc123", "abcd1234",
    "111111", "000000", "121212", "123123", "112233", "654321", "1q2w3e4r", "1q2w3e",
    "admin", "admin123", "administrator", "letmein", "iloveyou", "welcome", "monkey",
    "dragon", "football", "baseball", "sunshine", "princess", "kakao", "naver",
}
FEATURE_KEYS = {
    "ranking": "랭킹",
    "rival": "라이벌",
    "race": "이번 달 개인 레이스",
    "courses": "코스 지도",
    "coach": "AI 코치",
    "feed": "러닝 피드",
}
SETTING_INVITE_KEY = "invite_required"
MAX_RACE_NAME = 80            # 명예의 전당 — 공식 대회명 최대 길이

_TEST_DB = None


# ============================================================
# 읽기 캐시
# ============================================================
# 화면을 넘기거나 버튼을 누를 때마다 Streamlit이 스크립트를 처음부터 다시 실행하기 때문에,
# 같은 읽기 전용 조회(회원 목록·랭킹·기록 집계 등)를 한 번의 클릭에 20~30번씩 MongoDB Atlas로
# 다시 보내 네트워크 왕복이 쌓였다. 아래 캐시로 TTL 동안 결과를 재사용하고,
# 쓰기(write)가 일어나면 clear_read_cache()로 즉시 비워 방금 바꾼 값이 바로 보이게 한다.
# 정합성은 TTL이 아니라 '쓰기 시 무효화'가 책임진다 — TTL은 앱 밖에서 DB가 바뀌었을 때의 최대 지연일 뿐이다.
READ_CACHE_TTL = 600       # 초(10분). 목록·랭킹·집계처럼 무거운 조회
SETTING_CACHE_TTL = 300    # 초. 챌린지 목표·기능 ON/OFF 처럼 거의 안 바뀌는 설정
DAY_CACHE_TTL = 60         # 초. 함수 안에서 '오늘'을 계산하는 조회(자정이 지나면 곧 새 날짜로)
_CACHE_FORCE = False       # 테스트에서 캐시 경로 자체(적중·무효화)를 검증할 때만 True
_READ_CACHES: list = []    # clear_read_cache()가 비울 st.cache_data 래퍼 목록


def set_db_for_test(db):
    """단위 테스트에서 mongomock DB를 주입하기 위한 훅."""
    global _TEST_DB
    _TEST_DB = db
    return db


def set_cache_force_for_test(enabled: bool = True) -> None:
    """테스트에서 캐시 경로를 켜고 끄는 스위치(운영 코드는 호출하지 않는다)."""
    global _CACHE_FORCE
    _CACHE_FORCE = bool(enabled)
    clear_read_cache()


def read_cache_active() -> bool:
    """지금 읽기 캐시를 쓸 수 있는지.

    테스트용 DB(mongomock)가 주입된 동안에는 테스트끼리 데이터가 섞이지 않도록 캐시를
    건너뛴다. 테스트가 캐시 동작 자체를 확인할 때는 set_cache_force_for_test(True)를 쓴다.
    """
    return _TEST_DB is None or _CACHE_FORCE


def _read_cached(ttl: float = READ_CACHE_TTL, max_entries: int = 256):
    """읽기 전용 조회에 st.cache_data(ttl=…)를 붙이는 데코레이터.

    - 같은 인자로 다시 부르면 TTL 안에서는 MongoDB를 다시 조회하지 않는다.
    - Streamlit 런타임 밖(단위 테스트·스크립트)이나 캐시 오류가 나면 원본 함수로 폴백한다.
    - 쓰기 함수 끝의 clear_read_cache()가 이 캐시도 함께 비운다(정합성).
    """
    def deco(fn):
        cached = st.cache_data(ttl=ttl, max_entries=max_entries, show_spinner=False)(fn)
        _READ_CACHES.append(cached)

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            if not read_cache_active():
                return fn(*args, **kwargs)
            try:
                return cached(*args, **kwargs)
            except Exception:
                return fn(*args, **kwargs)

        wrapper.cache_backend = cached  # noqa: attr-defined  (테스트·디버깅에서 캐시 직접 비울 때)
        return wrapper
    return deco


def clear_read_cache() -> None:
    """읽기 조회 캐시를 모두 비운다. 모든 쓰기(write) 함수 끝에서 호출한다.

    st.cache_data.clear()를 그대로 쓰지 않는 이유: 사진 바이트 캐시(_photo_bytes_cached,
    1시간)와 로딩 관련 캐시까지 함께 지워져, 사진 좋아요 한 번에 갤러리 사진을 전부
    다시 받아오게 된다. 그래서 이 모듈의 읽기 조회 캐시만 골라서 비운다.
    (st.cache_data.clear() 자체는 테스트 환경에서도 안전하게 동작한다 — tests/test_cache.py)

    캐시를 비우지 않는 쓰기는 의도적이다: touch_presence(매 렌더 갱신 → 비우면 캐시가 의미 없음),
    create_session/revoke_session/revoke_all_sessions(세션은 캐시하지 않음),
    _record_auth_failure/clear_auth_failures(로그인 잠금은 항상 실제 DB를 읽어야 함).
    """
    for cached in _READ_CACHES:
        try:
            cached.clear()
        except Exception:
            pass


def _secret(key: str, default=None):
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


@st.cache_resource(show_spinner=False)
def get_client() -> MongoClient:
    """MongoDB 클라이언트(앱 실행 중 재사용)."""
    uri = _secret("MONGO_URI")
    if not uri:
        raise RuntimeError(
            "MONGO_URI가 설정되지 않았어요. Streamlit secrets에 MONGO_URI를 넣어주세요."
        )
    return MongoClient(uri, serverSelectionTimeoutMS=8000, appname="sj-active")


def get_db():
    if _TEST_DB is not None:
        return _TEST_DB
    return get_client()[_secret("MONGO_DB_NAME", "sj_active")]


def _now() -> datetime:
    """KST 기준 naive datetime (화면 표시·정렬 일관성용)."""
    return logic.now_kst().replace(tzinfo=None)


def _oid(value):
    try:
        return ObjectId(str(value))
    except Exception:
        return None


def init_indexes():
    """필요한 인덱스 생성. 이미 있으면 조용히 넘어간다."""
    db = get_db()
    db.users.create_index("username", unique=True)
    db.users.create_index("nickname", unique=True)
    db.runs.create_index([("user_id", ASCENDING), ("date", DESCENDING)])
    db.runs.create_index([("date", DESCENDING)])
    db.messages.create_index([("room", ASCENDING), ("created_at", DESCENDING)])
    db.events.create_index([("date", ASCENDING)])
    db.votes.create_index([("event_id", ASCENDING), ("user_id", ASCENDING)], unique=True)
    db.bamboo.create_index([("created_at", DESCENDING)])
    db.praise.create_index([("to_id", ASCENDING), ("created_at", DESCENDING)])
    db.missions.create_index([("user_id", ASCENDING), ("date", ASCENDING)], unique=True)
    db.attendance.create_index([("user_id", ASCENDING), ("date", ASCENDING)], unique=True)
    db.exp_log.create_index([("user_id", ASCENDING), ("dedupe", ASCENDING)], unique=True)
    db.exp_log.create_index([("user_id", ASCENDING), ("kind", ASCENDING), ("created_at", ASCENDING)])
    db.badges.create_index([("user_id", ASCENDING), ("badge_id", ASCENDING)], unique=True)
    db.badges.create_index([("user_id", ASCENDING), ("earned_at", DESCENDING)])
    db.photos.create_index([("created_at", DESCENDING)])
    db.photos.create_index([("date", DESCENDING)])
    db.run_photos.create_index("run_id", unique=True)
    db.rivals.create_index([("week", ASCENDING), ("a_id", ASCENDING)])
    db.rivals.create_index([("week", ASCENDING), ("b_id", ASCENDING)])
    db.rival_history.create_index([("week", ASCENDING), ("a_id", ASCENDING)])
    db.rival_history.create_index([("week", ASCENDING), ("b_id", ASCENDING)])
    db.notices.create_index([("created_at", DESCENDING)])
    db.reports.create_index([("created_at", DESCENDING)])
    db.presence.create_index("user_id", unique=True)
    db.events.create_index([("date", ASCENDING), ("type", ASCENDING)])
    # 로그인 유지(쿠키 세션) — 만료된 토큰은 MongoDB TTL이 알아서 지운다
    db.sessions.create_index("token_hash", unique=True)
    db.sessions.create_index([("user_id", ASCENDING)])
    db.sessions.create_index("expires_at", expireAfterSeconds=0)
    # 로그인 실패 기록 — 잠금이 풀린 뒤에도 하루가 지나면 사라진다(TTL)
    db.login_attempts.create_index("expires_at", expireAfterSeconds=0)
    # 일반 투표
    db.polls.create_index([("created_at", DESCENDING)])
    db.polls.create_index([("closes_at", ASCENDING)])
    # 대회(마라톤) 일정 — 상단 D-day 공지는 날짜 오름차순으로 읽는다
    db.marathons.create_index([("date", ASCENDING)])
    db.marathons.create_index([("created_at", DESCENDING)])
    # 명예의 전당 — 공식 대회 기록(종목·기록·대회일로 조회, 한 사람·한 대회 중복 방지)
    db.race_records.create_index([("event", ASCENDING), ("time_sec", ASCENDING)])
    db.race_records.create_index([("user_id", ASCENDING), ("race_date", DESCENDING)])
    db.race_records.create_index([("status", ASCENDING), ("created_at", DESCENDING)])
    # RunEveryDay v3: 코스 공유 · 오픈 레이스 · 기록 응원/댓글
    db.courses.create_index([("created_at", DESCENDING)])
    db.courses.create_index([("public", ASCENDING), ("created_at", DESCENDING)])
    db.courses.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
    db.challenges.create_index([("created_at", DESCENDING)])
    db.challenges.create_index([("ends", ASCENDING)])
    db.run_cheers.create_index([("run_id", ASCENDING), ("user_id", ASCENDING)], unique=True)
    db.run_comments.create_index([("run_id", ASCENDING), ("created_at", ASCENDING)])
    db.runs.create_index([("public", ASCENDING), ("created_at", DESCENDING)])


# ============================================================
# 설정 / 초대코드
# ============================================================
def invite_code() -> str:
    return str(_secret("CLUB_INVITE_CODE", DEFAULT_INVITE_CODE) or DEFAULT_INVITE_CODE)


def invite_code_ok(code: str) -> bool:
    """대소문자·공백 무관하게 초대코드를 검사한다.

    브랜드 변경 전 코드('RUNDAY')도 계속 통하게 LEGACY_INVITE_CODES를 함께 본다.
    """
    given = (code or "").strip().upper()
    if not given:
        return False
    accepted = {invite_code().strip().upper(), DEFAULT_INVITE_CODE.strip().upper()}
    accepted.update(c.strip().upper() for c in LEGACY_INVITE_CODES)
    return given in accepted


@_read_cached(SETTING_CACHE_TTL)
def invite_required() -> bool:
    """초대코드가 필요한지. v3.0.0 기본값은 '필요 없음'(오픈 가입)."""
    raw = get_setting(SETTING_INVITE_KEY, None)
    if raw is None:
        return bool(INVITE_REQUIRED_DEFAULT)
    return bool(raw)


def set_invite_required(required: bool):
    """관리자가 초대코드 필수 여부를 켜고 끈다."""
    set_setting(SETTING_INVITE_KEY, bool(required))
    return True, ("초대코드가 필요한 비공개 모드로 바꿨어요." if required
                  else "누구나 바로 가입할 수 있는 오픈 모드로 바꿨어요.")


def admin_usernames() -> set:
    raw = _secret("ADMIN_USERNAMES", "admin") or ""
    return {u.strip() for u in str(raw).split(",") if u.strip()}


def is_admin(username: str) -> bool:
    return username in admin_usernames()


@_read_cached(SETTING_CACHE_TTL)
def get_setting(key: str, default=None):
    doc = get_db().settings.find_one({"_id": key})
    return doc.get("value", default) if doc else default


def set_setting(key: str, value):
    get_db().settings.update_one({"_id": key}, {"$set": {"value": value}}, upsert=True)
    clear_read_cache()


@_read_cached(SETTING_CACHE_TTL)
def get_challenge() -> dict:
    raw = get_setting("challenge", {}) or {}
    return {
        "month": raw.get("month") or logic.month_key(),
        "target_km": float(raw.get("target_km") or DEFAULT_CHALLENGE_TARGET_KM),
    }


def set_challenge(target_km, month: Optional[str] = None):
    set_setting("challenge", {"month": month or logic.month_key(), "target_km": float(target_km)})


@_read_cached(SETTING_CACHE_TTL)
def get_features() -> dict:
    """관리자 ON/OFF 설정. 키가 없으면 기본값 ON(기존 화면 그대로)."""
    raw = get_setting("features", {}) or {}
    return {key: bool(raw.get(key, True)) for key in FEATURE_KEYS}


def set_feature(key: str, enabled: bool):
    if key not in FEATURE_KEYS:
        return False, "알 수 없는 설정이에요."
    current = get_setting("features", {}) or {}
    current[key] = bool(enabled)
    set_setting("features", current)
    return True, f"{FEATURE_KEYS[key]} 표시를 {'켜' if enabled else '껐'}어요."


# ============================================================
# 비밀번호 정책 / 로그인 잠금
# ============================================================
def _is_sequential_digits(text: str) -> bool:
    """123456 / 654321 / 135790 처럼 숫자가 일정 간격으로 이어지는지."""
    if not re.fullmatch(r"\d+", text or ""):
        return False
    diffs = {int(b) - int(a) for a, b in zip(text, text[1:])}
    return len(diffs) == 1 and next(iter(diffs)) in (1, -1)


def password_policy_error(password, username: str = "") -> Optional[str]:
    """가입·변경·재설정에 쓰는 비밀번호 정책. 통과하면 None."""
    pw = (password or "")
    low = pw.strip().lower()
    if len(pw) < 6:
        return "비밀번호는 6자 이상이어야 해요."
    if low in COMMON_PASSWORDS:
        return "너무 흔한 비밀번호예요. 다른 비밀번호를 사용해주세요."
    if username and low == str(username).strip().lower():
        return "아이디와 같은 비밀번호는 사용할 수 없어요."
    if _is_sequential_digits(pw):
        return "123456처럼 연속된 숫자만으로 된 비밀번호는 사용할 수 없어요."
    if len(set(pw)) == 1:
        return "같은 문자만 반복된 비밀번호는 사용할 수 없어요."
    return None


def _attempt_key(scope: str, username: str) -> str:
    return f"{scope}:{(username or '').strip().lower()}"


def locked_minutes(scope: str, username: str) -> int:
    """잠겨 있으면 남은 분(올림), 아니면 0."""
    doc = get_db().login_attempts.find_one({"_id": _attempt_key(scope, username)})
    if not doc or not doc.get("locked_until"):
        return 0
    until = doc["locked_until"]
    now = _now()
    if until <= now:
        return 0
    return max(1, int((until - now).total_seconds() // 60) + 1)


def _record_auth_failure(scope: str, username: str) -> None:
    now = _now()
    key = _attempt_key(scope, username)
    doc = get_db().login_attempts.find_one({"_id": key}) or {}
    locked_until = doc.get("locked_until")
    fails = int(doc.get("fails", 0) or 0) + 1
    if locked_until and locked_until <= now:
        fails = 1  # 이전 잠금은 풀렸으니 새로 센다
    upd = {"fails": fails, "last_at": now, "expires_at": now + timedelta(days=1)}
    if fails >= LOCK_MAX_FAILS:
        upd["locked_until"] = now + timedelta(minutes=LOCK_MINUTES)
        upd["fails"] = 0
    get_db().login_attempts.update_one({"_id": key}, {"$set": upd}, upsert=True)


def clear_auth_failures(scope: str, username: str) -> None:
    get_db().login_attempts.delete_one({"_id": _attempt_key(scope, username)})


# ============================================================
# 로그인 유지 세션(쿠키 토큰)
# ============================================================
def _token_hash(token: str) -> str:
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def create_session(user_id, days: int = SESSION_DAYS):
    """무작위 토큰을 발급하고 DB에는 SHA-256 해시 + 만료시각만 저장한다."""
    token = _secrets.token_urlsafe(32)
    expires_at = _now() + timedelta(days=days)
    get_db().sessions.insert_one({
        "token_hash": _token_hash(token), "user_id": str(user_id),
        "created_at": _now(), "expires_at": expires_at,
    })
    return token, expires_at


def user_by_session_token(token: str):
    """유효한 세션 토큰이면 해당 사용자 문서, 아니면 None."""
    if not token:
        return None
    doc = get_db().sessions.find_one({"token_hash": _token_hash(token),
                                      "expires_at": {"$gt": _now()}})
    if not doc:
        return None
    return get_user_by_id(doc.get("user_id"))


def revoke_session(token: str) -> None:
    if token:
        get_db().sessions.delete_one({"token_hash": _token_hash(token)})


def revoke_all_sessions(user_id, keep_token: str = "") -> int:
    """해당 회원의 세션을 모두 폐기(현재 토큰은 예외 가능)."""
    query = {"user_id": str(user_id)}
    if keep_token:
        query["token_hash"] = {"$ne": _token_hash(keep_token)}
    return get_db().sessions.delete_many(query).deleted_count


# ============================================================
# 회원
# ============================================================
def username_exists(username: str) -> bool:
    return get_db().users.find_one({"username": (username or "").strip()}) is not None


def nickname_exists(nickname: str) -> bool:
    return get_db().users.find_one({"nickname": (nickname or "").strip()}) is not None


def create_user(username, password, nickname, department, security_question, security_answer,
                code="", allow_admin=False):
    """회원가입. PBKDF2 해시 저장.

    v3.0.0부터 초대코드는 기본으로 필요 없다(오픈 가입). 관리자가 설정에서 켜면 그때만 검사한다.
    department는 지역/크루 이름 또는 직접 입력한 소속(최대 20자)이다.
    """
    username = (username or "").strip()
    nickname = (nickname or "").strip()
    department = (department or "").strip()[:20]
    if not username or not password or not nickname:
        return False, "아이디, 비밀번호, 닉네임을 모두 입력해주세요."
    if len(username) < 3:
        return False, "아이디는 3자 이상으로 만들어주세요."
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,24}", username):
        return False, "아이디는 영문·숫자·_ . - 만 사용해 3~24자로 입력해주세요."
    if len(password) < 6:
        return False, "비밀번호는 6자 이상이어야 해요."
    policy_error = password_policy_error(password, username)
    if policy_error:
        return False, policy_error
    if len(nickname) > 16:
        return False, "닉네임은 16자 이내로 입력해주세요."
    if any(ch in nickname for ch in "<>") or not nickname:
        return False, "닉네임에 사용할 수 없는 문자가 있어요."
    if not department:
        return False, "지역/크루를 선택하거나 입력해주세요."
    if len(department) > 20:
        return False, "지역/크루 이름은 20자 이내로 입력해주세요."
    if username_exists(username):
        return False, "이미 사용 중인 아이디예요."
    if nickname_exists(nickname):
        return False, "이미 사용 중인 닉네임이에요."
    # 오픈 가입이어도 운영자 아이디(ADMIN_USERNAMES)는 아무나 선점할 수 없다 — 초대코드가 있어야 한다.
    if is_admin(username) and not (allow_admin or invite_code_ok(code)):
        return False, "운영자 전용 아이디예요. 초대코드가 필요해요."
    if invite_required() and not invite_code_ok(code):
        return False, "초대코드가 올바르지 않아요. 운영진에게 문의해주세요."

    salt, pw_hash = hash_password(password)
    ans_salt = ans_hash = None
    if security_question and security_answer and security_answer.strip():
        ans_salt, ans_hash = hash_password(security_answer.strip().lower())
    doc = {
        "username": username,
        "salt": salt,
        "pw_hash": pw_hash,
        "nickname": nickname,
        "department": department,
        "exp": 0,
        "points": 0,
        "join_order": get_db().users.count_documents({}) + 1,
        "created_at": _now(),
    }
    if security_question:
        doc["security_question"] = security_question
        doc["security_answer_salt"] = ans_salt
        doc["security_answer_hash"] = ans_hash
    try:
        get_db().users.insert_one(doc)
    except DuplicateKeyError:
        return False, "이미 사용 중인 아이디 또는 닉네임이에요."
    clear_read_cache()
    return True, "회원가입 완료! 이제 로그인해주세요."


def authenticate(username, password):
    """아이디·비밀번호 확인. 5회 연속 실패하면 15분 동안 잠근다."""
    username = (username or "").strip()
    if not username:
        return None
    if locked_minutes("login", username):
        return None
    user = get_db().users.find_one({"username": username})
    if not user:
        _record_auth_failure("login", username)
        return None
    try:
        if verify_password(password, user["salt"], user["pw_hash"]):
            clear_auth_failures("login", username)
            return user
    except Exception:
        pass
    _record_auth_failure("login", username)
    return None


def get_user_by_id(user_id):
    oid = _oid(user_id)
    if not oid:
        return None
    return get_db().users.find_one({"_id": oid})


@_read_cached()
def user_profile(user_id) -> Optional[dict]:
    """화면 표시용 회원 문서. 비밀번호·보안질문 해시는 빼고 캐싱한다."""
    oid = _oid(user_id)
    if not oid:
        return None
    return get_db().users.find_one(
        {"_id": oid}, {"salt": 0, "pw_hash": 0, "security_answer_salt": 0, "security_answer_hash": 0})


def get_user_row(user: dict) -> dict:
    """세션에 넣을 최소 사용자 정보(닉네임/부서 포함)."""
    return {
        "id": str(user["_id"]),
        "username": user["username"],
        "nickname": user["nickname"],
        "department": user.get("department", "기타"),
        "is_admin": is_admin(user["username"]),
    }


def refresh_user_session(user: dict) -> dict:
    fresh = get_user_by_id(user["id"])
    return get_user_row(fresh) if fresh else user


def list_users(limit: int = 500) -> list:
    """전체 회원 문서(관리자 화면 전용). 비밀번호 해시까지 필요할 때만 쓴다."""
    return list(get_db().users.find().sort("join_order", ASCENDING).limit(limit))


@_read_cached()
def member_directory(limit: int = 500) -> list:
    """랭킹·라이벌·N빵·칭찬 화면이 쓰는 회원 목록(민감한 컬럼은 읽지 않는다).

    화면 전환·버튼 클릭 때마다 같은 목록을 다시 받아오게 되어 있어 캐진다.
    """
    return list(get_db().users.find(
        {}, {"nickname": 1, "department": 1, "exp": 1, "points": 1, "join_order": 1}
    ).sort("join_order", ASCENDING).limit(limit))


def users_map(user_ids: Iterable[str]) -> dict:
    """{id_str: {nickname, department, exp, points}}"""
    return _users_map_cached(tuple(sorted({str(i) for i in user_ids})))


@_read_cached()
def _users_map_cached(user_ids: tuple) -> dict:
    oids = [o for o in (_oid(i) for i in user_ids) if o]
    if not oids:
        return {}
    return {
        str(u["_id"]): {
            "nickname": u["nickname"],
            "department": u.get("department", "기타"),
            "exp": u.get("exp", 0),
            "points": u.get("points", 0),
        }
        for u in get_db().users.find({"_id": {"$in": oids}})
    }


def change_nickname(user_id, new_nickname):
    new_nickname = (new_nickname or "").strip()
    if not new_nickname or len(new_nickname) > 16:
        return False, "닉네임은 1~16자로 입력해주세요."
    other = get_db().users.find_one({"nickname": new_nickname})
    if other and str(other["_id"]) != str(user_id):
        return False, "이미 사용 중인 닉네임이에요."
    get_db().users.update_one({"_id": ObjectId(str(user_id))}, {"$set": {"nickname": new_nickname}})
    clear_read_cache()
    return True, "닉네임을 변경했어요."


def change_department(user_id, department):
    """소속(지역/크루) 변경.

    v3.0.0부터는 REGIONS 목록 + 직접 입력(최대 20자)을 모두 받는다.
    v2.x 삼지전자 동호회 시절 부서 이름(ALL_DEPARTMENTS)은 기존 회원 데이터라 그대로 허용한다.
    """
    department = (department or "").strip()
    if not department:
        return False, "지역/크루를 선택하거나 입력해주세요."
    if len(department) > 20:
        return False, "지역/크루 이름은 20자 이내로 입력해주세요."
    get_db().users.update_one({"_id": ObjectId(str(user_id))}, {"$set": {"department": department}})
    clear_read_cache()
    return True, "지역/크루를 변경했어요."


def normalize_region(value) -> str:
    """가입·프로필 입력값을 소속 문자열로 정리한다(빈 값은 기본 지역)."""
    text = (value or "").strip()[:20]
    return text or DEFAULT_REGION


def region_members() -> dict:
    """지역/크루별 인원수 {소속: 인원}."""
    counts: dict = {}
    for user in get_db().users.find({}, {"department": 1}):
        dept = user.get("department") or DEFAULT_REGION
        counts[dept] = counts.get(dept, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


def region_list() -> list:
    """화면 필터용 소속 목록(REGIONS + DB에 있는 직접 입력 값)."""
    known = list(REGIONS)
    for dept in region_members().keys():
        if dept not in known and dept not in ALL_DEPARTMENTS:
            known.append(dept)
    return known


def change_password(user_id, current_password, new_password):
    if len(new_password or "") < 6:
        return False, "새 비밀번호는 6자 이상이어야 해요."
    user = get_user_by_id(user_id)
    if not user or not verify_password(current_password, user["salt"], user["pw_hash"]):
        return False, "현재 비밀번호가 일치하지 않아요."
    policy_error = password_policy_error(new_password, user.get("username", ""))
    if policy_error:
        return False, policy_error
    salt, pw_hash = hash_password(new_password)
    get_db().users.update_one({"_id": user["_id"]}, {"$set": {"salt": salt, "pw_hash": pw_hash}})
    # 비밀번호가 바뀌면 저장된 로그인 세션은 모두 폐기한다
    revoke_all_sessions(user_id)
    clear_read_cache()
    return True, "비밀번호를 변경했어요. 보안을 위해 다시 로그인해주세요."


def get_security_question(username):
    user = get_db().users.find_one({"username": (username or "").strip()})
    if not user:
        return None
    return user.get("security_question")


def reset_password_with_security(username, answer, new_password):
    username = (username or "").strip()
    if locked_minutes("reset", username):
        return False, "비밀번호 재설정 시도가 너무 많아요. 잠시 후 다시 시도해주세요."
    user = get_db().users.find_one({"username": username})
    if not user or not user.get("security_answer_hash"):
        return False, "본인 확인 정보가 없는 계정이에요. 운영진에게 문의해주세요."
    if len(new_password or "") < 6:
        return False, "새 비밀번호는 6자 이상이어야 해요."
    policy_error = password_policy_error(new_password, user.get("username", ""))
    if policy_error:
        return False, policy_error
    if not verify_password((answer or "").strip().lower(),
                           user["security_answer_salt"], user["security_answer_hash"]):
        _record_auth_failure("reset", username)
        return False, "답변이 일치하지 않아요."
    clear_auth_failures("reset", username)
    salt, pw_hash = hash_password(new_password)
    get_db().users.update_one({"_id": user["_id"]}, {"$set": {"salt": salt, "pw_hash": pw_hash}})
    revoke_all_sessions(user["_id"])
    clear_read_cache()
    return True, "비밀번호를 재설정했어요. 새 비밀번호로 로그인해주세요."


def set_security_question(user_id, question, answer):
    """비밀번호 찾기 보안 질문·답변 저장(답변은 해시로만 남긴다)."""
    question = (question or "").strip()
    answer = (answer or "").strip()
    if not question or not answer:
        return False, "질문과 답변을 모두 입력해주세요."
    oid = _oid(user_id)
    if not oid:
        return False, "회원 정보를 찾을 수 없어요."
    salt, answer_hash = hash_password(answer.lower())
    get_db().users.update_one({"_id": oid}, {"$set": {
        "security_question": question,
        "security_answer_salt": salt,
        "security_answer_hash": answer_hash,
    }})
    clear_read_cache()
    return True, "보안 질문을 저장했어요."


def admin_reset_password(user_id):
    alphabet = _string.ascii_letters + _string.digits
    while True:
        temp = "".join(_secrets.choice(alphabet) for _ in range(12))
        if not password_policy_error(temp):
            break
    salt, pw_hash = hash_password(temp)
    get_db().users.update_one({"_id": ObjectId(str(user_id))},
                              {"$set": {"salt": salt, "pw_hash": pw_hash}})
    revoke_all_sessions(user_id)
    clear_read_cache()
    return temp


def delete_user(user_id):
    db = get_db()
    oid = ObjectId(str(user_id))
    uid = str(user_id)
    user = db.users.find_one({"_id": oid}) or {}
    db.users.delete_one({"_id": oid})
    for col in ("runs", "missions", "attendance", "exp_log", "badges", "praise", "presence"):
        key = "to_id" if col == "praise" else "user_id"
        db[col].delete_many({key: uid})
    db.votes.delete_many({"user_id": uid})
    db.messages.delete_many({"user_id": uid})
    db.photos.delete_many({"user_id": uid})
    db.run_photos.delete_many({"user_id": uid})
    db.bamboo.delete_many({"author_id": uid})
    db.rivals.delete_many({"$or": [{"a_id": uid}, {"b_id": uid}]})
    db.rival_history.delete_many({"$or": [{"a_id": uid}, {"b_id": uid}]})
    db.bamboo.update_many({}, {"$pull": {"comments": {"user_id": uid}}})
    db.marathons.update_many({}, {"$pull": {"participants": {"user_id": uid}}})
    db.sessions.delete_many({"user_id": uid})
    if user:
        db.notices.delete_many({"created_by": uid})
    clear_read_cache()
    return True


def delete_own_account(user_id, password):
    user = get_user_by_id(user_id)
    if not user or not verify_password(password, user["salt"], user["pw_hash"]):
        return False, "비밀번호가 일치하지 않아요."
    delete_user(user_id)
    return True, "계정을 삭제했어요. 그동안 함께 달려줘서 고마워요!"


def admin_adjust_user(user_id, admin: dict, exp: int = 0, point: int = 0, reason: str = ""):
    """관리자가 회원의 EXP·포인트를 수동으로 조정한다(조정 내역은 exp_log에 남긴다)."""
    if not (admin or {}).get("is_admin"):
        return False, "관리자만 EXP·포인트를 조정할 수 있어요."
    try:
        exp_delta, point_delta = int(exp or 0), int(point or 0)
    except (TypeError, ValueError):
        return False, "조정할 EXP·포인트는 숫자로 입력해주세요."
    if exp_delta == 0 and point_delta == 0:
        return False, "조정할 EXP나 포인트를 입력해주세요."
    user = get_user_by_id(user_id)
    if not user:
        return False, "회원을 찾을 수 없어요."
    new_exp = max(0, int(user.get("exp", 0) or 0) + exp_delta)
    new_point = max(0, int(user.get("points", 0) or 0) + point_delta)
    get_db().users.update_one({"_id": user["_id"]}, {"$set": {"exp": new_exp, "points": new_point}})
    get_db().exp_log.insert_one({
        "user_id": str(user_id), "kind": "admin_adjust",
        "exp": exp_delta, "point": point_delta,
        "dedupe": f"admin_adjust:{_secrets.token_hex(6)}",
        "reason": (reason or "").strip()[:120], "by": admin.get("nickname", ""),
        "created_at": _now(),
    })
    clear_read_cache()
    return True, f'EXP {exp_delta:+d} · 포인트 {point_delta:+d} 조정했어요.'


# ============================================================
# 접속 현황
# ============================================================
def touch_presence(user: dict):
    try:
        get_db().presence.update_one(
            {"user_id": user["id"]},
            {"$set": {"nickname": user["nickname"], "last_seen": _now()}},
            upsert=True,
        )
    except DuplicateKeyError:
        # 동시에 두 세션이 처음 접속할 때의 upsert 경합은 무시해도 된다
        pass


def active_user_count(minutes: int = 5) -> int:
    cutoff = _now() - timedelta(minutes=minutes)
    return get_db().presence.count_documents({"last_seen": {"$gte": cutoff}})


def total_user_count() -> int:
    """누적 가입자 수(탈퇴·삭제 계정은 users에서 지워지므로 사실상 현재 회원 수).

    헤더 표시용이라 DB가 잠깐 흔들려도 화면이 깨지지 않도록 0으로 넘긴다.
    """
    try:
        return int(get_db().users.count_documents({}))
    except Exception:
        return 0


def clear_presence(user_id) -> None:
    """접속 현황에서 그 회원을 즉시 지운다(로그아웃 시 5분을 기다리지 않게).

    접속 현황은 화면 표시용이라 실패해도 로그아웃·세션 정리를 막지 않는다.
    """
    uid = str(user_id or "").strip()
    if not uid:
        return
    try:
        get_db().presence.delete_one({"user_id": uid})
    except Exception:
        pass


# ============================================================
# EXP / 포인트 / 출석
# ============================================================
def add_exp(user_id, exp: int = 0, point: int = 0, kind: str = "", dedupe: str = ""):
    """EXP·포인트 적립. 같은 dedupe 키는 한 번만 지급(새로고침 중복 방지).

    반환: (지급여부, 새 레벨 정보)
    """
    uid = str(user_id)
    if exp <= 0 and point <= 0:
        return False, None
    dedupe_key = dedupe or f"{kind}:{_secrets.token_hex(6)}"
    try:
        get_db().exp_log.insert_one({
            "user_id": uid, "kind": kind, "exp": int(exp), "point": int(point),
            "dedupe": dedupe_key, "created_at": _now(),
        })
    except DuplicateKeyError:
        return False, None
    get_db().users.update_one({"_id": ObjectId(uid)}, {"$inc": {"exp": int(exp), "points": int(point)}})
    user = get_db().users.find_one({"_id": ObjectId(uid)}, {"exp": 1}) or {}
    clear_read_cache()
    return True, logic.level_info(user.get("exp", 0))


@_read_cached()
def daily_exp_count(user_id, kind: str) -> int:
    """오늘(KST) 해당 종류로 EXP를 받은 횟수."""
    since = datetime.fromisoformat(logic.today_kst() + "T00:00:00")
    return get_db().exp_log.count_documents(
        {"user_id": str(user_id), "kind": kind, "created_at": {"$gte": since}})


def _add_exp_capped(user_id, exp: int, point: int, kind: str, dedupe: str = ""):
    """종류별 하루 한도 안에서만 EXP를 지급한다. (한도 초과해도 데이터 저장은 그대로)"""
    cap = DAILY_EXP_CAPS.get(kind)
    if cap is not None and daily_exp_count(user_id, kind) >= cap:
        return False, None
    return add_exp(user_id, exp, point, kind=kind, dedupe=dedupe)


def _revoke_exp(user_id, dedupe: str) -> tuple[int, int]:
    """해당 지급 기록(exp_log.dedupe)이 있으면 EXP·포인트를 회수하고 기록을 지운다.

    기록·메시지·게시글을 삭제하거나 거리를 줄여 수정할 때, 부풀린 EXP가 남지 않도록 쓴다.
    잔액은 0 미만으로 내려가지 않는다. 반환: (회수 EXP, 회수 포인트)
    """
    if not dedupe:
        return 0, 0
    db = get_db()
    doc = db.exp_log.find_one({"user_id": str(user_id), "dedupe": dedupe})
    if not doc:
        return 0, 0
    exp_back = int(doc.get("exp", 0) or 0)
    point_back = int(doc.get("point", 0) or 0)
    oid = _oid(user_id)
    if oid:
        user = db.users.find_one({"_id": oid}) or {}
        new_exp = max(0, int(user.get("exp", 0) or 0) - exp_back)
        new_point = max(0, int(user.get("points", 0) or 0) - point_back)
        db.users.update_one({"_id": oid}, {"$set": {"exp": new_exp, "points": new_point}})
    db.exp_log.delete_one({"_id": doc["_id"]})
    clear_read_cache()
    return exp_back, point_back


def get_progress(user_id, user: Optional[dict] = None) -> dict:
    """레벨·EXP 진행도. 이미 읽어 둔 회원 문서가 있으면 넘겨서 중복 조회를 피한다."""
    doc = user if isinstance(user, dict) and "exp" in user else (get_user_by_id(user_id) or {})
    info = logic.level_info(doc.get("exp", 0))
    info["points"] = doc.get("points", 0)
    return info


@_read_cached()
def get_exp_history(user_id, limit: int = 30) -> list:
    return list(get_db().exp_log.find({"user_id": str(user_id)}).sort("created_at", DESCENDING).limit(limit))


def check_in(user_id) -> tuple[bool, str, int]:
    """오늘 출석 체크. 하루 1회, +15 EXP / +5P."""
    today = logic.today_kst()
    try:
        get_db().attendance.insert_one({
            "user_id": str(user_id), "date": today, "created_at": _now(),
        })
    except DuplicateKeyError:
        return False, "오늘은 이미 출석 체크를 했어요. 내일 또 만나요!", 0
    add_exp(user_id, 15, 5, kind="attendance", dedupe=f"attendance:{today}")
    dates = [a["date"] for a in get_db().attendance.find({"user_id": str(user_id)}, {"date": 1})]
    streak = logic.streak_from_dates(dates, today)
    clear_read_cache()
    return True, f"출석 체크 완료! +15 EXP (연속 {streak}일)", streak


@_read_cached(DAY_CACHE_TTL)
def has_checked_in(user_id, date: Optional[str] = None) -> bool:
    return get_db().attendance.find_one(
        {"user_id": str(user_id), "date": date or logic.today_kst()}
    ) is not None


@_read_cached()
def attendance_count(user_id) -> int:
    return get_db().attendance.count_documents({"user_id": str(user_id)})


# ============================================================
# 러닝 기록
# ============================================================
def _run_type_match_query(run_type_key: str) -> dict:
    """같은 러닝 유형의 기록만 찾는 MongoDB 조건(중복 저장 검사용).

    run_type 필드가 없는 기존 기록은 야외(outdoor)로 본다.
    """
    if run_type_key == RUN_TYPE_TREADMILL:
        return {"run_type": RUN_TYPE_TREADMILL}
    return {"$or": [{"run_type": RUN_TYPE_OUTDOOR}, {"run_type": {"$exists": False}},
                    {"run_type": None}, {"run_type": ""}]}


def save_run(user: dict, date_str, distance_km, hours, minutes, seconds, course="", memo="",
             run_time="", share_chat=False, room="전체톡", route_points=None,
             elevation_gain=0, area="", share_public=False, source="manual", gpx_name="",
             run_type=RUN_TYPE_OUTDOOR, treadmill_segments=None):
    """러닝 기록 저장.

    v3.0.0 확장: GPX 경로(route_points)·획득 고도·지역·지도 공개(share_public)를 함께 저장한다.
    v3.2.4 확장: run_type('outdoor' | 'treadmill'). 실내 · 러닝머신은 GPS·GPX 경로 없이
    거리·시간만으로 저장하며, 지도 공개(public)와 경로·고도는 저장하지 않는다.
    v3.3.0 확장: treadmill_segments(선택) — 실내 러닝머신 구간·인터벌 목록. 반복 블록은
    펼쳐서 treadmill_segments에, 압축 요약은 treadmill_summary에 함께 저장한다.
    기존 호출(위치 인자 7개 + course/memo/run_time/share_chat/room)은 그대로 동작한다.
    """
    run_type_key = normalize_run_type(run_type)
    indoor_run = run_type_key == RUN_TYPE_TREADMILL
    km = logic.to_float(distance_km, 0) or 0
    duration = logic.parse_hms(hours, minutes, seconds)
    if km <= 0:
        return False, "거리(km)를 0보다 크게 입력해주세요.", None
    if km > 200:
        return False, "거리는 200km 이하로 입력해주세요.", None
    if duration <= 0:
        return False, "시간(시/분/초)을 입력해주세요.", None
    try:
        date_str = logic.parse_date(date_str).isoformat()
    except Exception:
        return False, "날짜 형식이 올바르지 않아요.", None
    if logic.parse_date(date_str) > logic.now_kst().date():
        return False, "오늘 이후 날짜로는 기록할 수 없어요.", None
    pace = logic.calc_pace(duration, km)
    raw_pace = duration / km
    if raw_pace < MIN_PACE_SEC:
        return False, "페이스가 2분/km보다 빨라요. 거리와 시간을 다시 확인해주세요.", None
    dup = get_db().runs.find_one({"user_id": user["id"], "date": date_str,
                                 "distance_km": round(km, 3), "duration_sec": duration,
                                 **_run_type_match_query(run_type_key)})
    if dup:
        return False, "같은 날짜·거리·시간의 기록이 이미 있어요. 중복 저장은 막았어요.", None
    points = [] if indoor_run else _clean_route_points(route_points)
    doc = {
        "user_id": user["id"], "nickname": user["nickname"], "department": user["department"],
        "date": date_str, "distance_km": round(km, 3), "duration_sec": duration,
        "pace_sec": pace, "course": (course or "").strip()[:60], "memo": (memo or "").strip()[:300],
        "run_time": (run_time or "")[:5], "created_at": _now(),
        "area": (area or user.get("department") or "")[:20],
        "public": False if indoor_run else bool(share_public),
        "source": "manual" if indoor_run else ("gpx" if source == "gpx" else "manual"),
        "run_type": run_type_key,
    }
    if points:
        doc["route_points"] = points
        doc["gpx_name"] = (gpx_name or "")[:60]
    if not indoor_run:
        gain = logic.to_int(elevation_gain, 0) or 0
        if gain > 0:
            doc["elevation_gain"] = min(gain, 20000)
    # v3.3.0 — 러닝머신 구간·인터벌 (실내 기록에서만, 선택)
    if indoor_run and treadmill_segments:
        seg_errors = treadmill.validate_segments(treadmill_segments)
        if seg_errors:
            return False, "구간 기록을 확인해 주세요: " + seg_errors[0], None
        seg_doc = treadmill.storage_segments(treadmill_segments)
        if seg_doc:
            doc["treadmill_segments"] = seg_doc
            doc["treadmill_summary"] = treadmill.compress_summary(seg_doc, expanded=False)
    res = get_db().runs.insert_one(doc)
    rid = str(res.inserted_id)
    clear_read_cache()
    exp, point = logic.run_rewards(km)
    awarded, _lv = _add_exp_capped(user["id"], exp, point, kind="run", dedupe=f"run:{rid}")
    prefix = "🏠 러닝머신 " if indoor_run else ""
    if share_chat:
        chat_prefix = "🏠 실내 · 러닝머신 " if indoor_run else ""
        send_message(room, user,
                     f"{chat_prefix}{date_str[5:]} {logic.fmt_km(km)}km 완주! "
                     f"{logic.fmt_duration(duration)} · {logic.fmt_pace(pace)}/km",
                     kind="run", ref_id=rid, award=False)
    if awarded:
        return True, f"{prefix}{logic.fmt_km(km)}km 기록 완료! +{exp} EXP", rid
    return True, f"{prefix}{logic.fmt_km(km)}km 기록 완료! (오늘 러닝 EXP 한도 도달)", rid


# ---------------------------------------------------------------- 기록 계기판 인증 사진 (v3.2.4)
MAX_RUN_PHOTO_BYTES = 4_000_000


def add_run_photo(run_id, user: dict, raw: bytes) -> tuple[bool, str]:
    """러닝 기록(실내 · 러닝머신)의 계기판 인증 사진 1장을 첨부하거나 교체한다.

    사진 바이트는 runs 문서에 넣지 않고 run_photos 컬렉션(run_id당 1장)에 따로 보관해
    기록 목록 조회가 무거워지지 않게 한다. 기록 문서에는 has_proof_photo만 표시한다.
    """
    oid = _oid(run_id)
    if not oid:
        return False, "기록을 찾을 수 없어요."
    db = get_db()
    run = db.runs.find_one({"_id": oid})
    if not run:
        return False, "기록을 찾을 수 없어요."
    if not _is_run_owner(run, user):
        return False, "내 기록에만 사진을 첨부할 수 있어요."
    if not raw:
        return False, "사진 파일이 비어 있어요."
    try:
        data = process_image(raw)
    except Exception:
        return False, "이미지 파일을 읽을 수 없어요. JPG/PNG로 다시 시도해주세요."
    if len(data) > MAX_RUN_PHOTO_BYTES:
        return False, "사진 용량이 너무 커요. 다른 사진으로 시도해주세요."
    doc = {"run_id": str(oid), "user_id": run.get("user_id"), "data": data,
           "size_bytes": len(data), "created_at": _now()}
    db.run_photos.update_one({"run_id": str(oid)}, {"$set": doc}, upsert=True)
    db.runs.update_one({"_id": oid}, {"$set": {"has_proof_photo": True}})
    try:
        _run_photo_bytes_cached.clear()
    except Exception:
        pass
    clear_read_cache()
    return True, "📷 러닝머신 계기판 인증 사진을 첨부했어요."


def _run_photo_bytes_uncached(run_id: str):
    doc = get_db().run_photos.find_one({"run_id": str(run_id)}, {"data": 1})
    return doc.get("data") if doc else None


@st.cache_data(ttl=3600, max_entries=60, show_spinner=False)
def _run_photo_bytes_cached(run_id: str):
    return _run_photo_bytes_uncached(run_id)


def run_photo_bytes(run_id):
    """기록의 계기판 인증 사진 바이트(없으면 None)."""
    rid = str(run_id or "")
    if not rid:
        return None
    if not read_cache_active():
        return _run_photo_bytes_uncached(rid)
    try:
        return _run_photo_bytes_cached(rid)
    except Exception:
        return _run_photo_bytes_uncached(rid)


def delete_run(user_id, run_id):
    """기록 삭제 + 그 기록으로 받은 EXP·포인트 회수(0 미만으로 내려가지 않음)."""
    db = get_db()
    oid = _oid(run_id)
    if not oid:
        return False, "기록을 찾을 수 없어요."
    uid = str(user_id)
    run = db.runs.find_one({"_id": oid, "user_id": uid})
    if not run:
        return False, "기록을 찾을 수 없어요."
    res = db.runs.delete_one({"_id": oid, "user_id": uid})
    if not res.deleted_count:
        return False, "기록을 찾을 수 없어요."
    db.run_photos.delete_one({"run_id": str(oid)})
    try:
        _run_photo_bytes_cached.clear()
    except Exception:
        pass
    _revoke_exp(uid, f"run:{oid}")
    clear_read_cache()
    return True, "기록을 삭제했어요."


# ---------------------------------------------------------------- 관리자: 기록 관리
def admin_list_runs(admin: dict, keyword: str = "", user_id: str = "",
                    start: str = "", end: str = "", limit: int = 100) -> list:
    """관리자용 전체 기록 조회. 닉네임·아이디·코스·메모로 검색하고 기간으로 거른다."""
    if not (admin or {}).get("is_admin"):
        return []
    db = get_db()
    query: dict = {}
    kw = (keyword or "").strip()
    if user_id:
        query["user_id"] = str(user_id)
    if kw:
        pattern = re.compile(re.escape(kw), re.IGNORECASE)
        uids = [str(u["_id"]) for u in db.users.find(
            {"$or": [{"nickname": pattern}, {"username": pattern}]}, {"_id": 1})]
        ors = [{"nickname": pattern}, {"course": pattern}, {"memo": pattern}]
        if uids:
            ors.append({"user_id": {"$in": uids}})
        query["$or"] = ors
    date_query = {}
    if start:
        date_query["$gte"] = str(start)[:10]
    if end:
        date_query["$lte"] = str(end)[:10]
    if date_query:
        query["date"] = date_query
    try:
        rows = db.runs.find(query).sort("date", DESCENDING).limit(max(1, int(limit)))
        return list(rows)
    except Exception:
        return []


def _run_edit_core(run: dict, editor: dict, distance_km=None, duration_sec=None, new_date=None,
                   course=None, memo=None, run_time=None, public=None, area=None, run_type=None,
                   treadmill_segments=None):
    """기록 수정 공통 처리 — 본인/관리자 검증은 호출부에서 한다.

    거리·시간이 바뀌면 페이스를 다시 계산하고 그 기록으로 받은 EXP·포인트도 새 거리 기준으로
    맞춘다. 지도 공개(public)·지역(area)도 함께 바꿀 수 있다.
    v3.3.0: treadmill_segments — None이면 기존 구간 기록을 그대로 두고, 목록이면 검증 후
    펼쳐 저장, 빈 목록([])이면 구간 기록을 지운다. 야외로 바꾸면 구간 기록도 지운다.
    (ok, msg)를 돌려준다.
    """
    db = get_db()
    oid = run["_id"]

    km = logic.to_float(run.get("distance_km"), 0) or 0
    if distance_km is not None:
        km = logic.to_float(distance_km, 0) or 0
    dur = int(run.get("duration_sec", 0) or 0)
    if duration_sec is not None:
        dur = logic.to_int(duration_sec, 0) or 0
    if km <= 0:
        return False, "거리는 0보다 크게 입력해주세요."
    if km > 200:
        return False, "거리는 200km 이하로 입력해주세요."
    if dur <= 0:
        return False, "걸린 시간(시/분/초)을 입력해주세요."
    if dur / km < MIN_PACE_SEC:
        return False, "페이스가 2분/km보다 빨라요. 거리와 시간을 다시 확인해주세요."

    date_str = run.get("date")
    if new_date:
        try:
            date_str = logic.parse_date(new_date).isoformat()
        except Exception:
            return False, "날짜 형식이 올바르지 않아요."
        if logic.parse_date(date_str) > logic.now_kst().date():
            return False, "오늘 이후 날짜로는 수정할 수 없어요."

    cur_type = run_type_of(run)
    new_type = normalize_run_type(run_type) if run_type is not None else cur_type
    indoor_run = new_type == RUN_TYPE_TREADMILL
    dup = db.runs.find_one({"user_id": run["user_id"], "date": date_str,
                            "distance_km": round(km, 3), "duration_sec": dur,
                            "_id": {"$ne": oid}, **_run_type_match_query(new_type)})
    if dup:
        return False, "같은 회원의 같은 날짜·거리·시간 기록이 이미 있어요."

    pace = logic.calc_pace(dur, km)
    changes = {
        "date": date_str, "distance_km": round(km, 3), "duration_sec": dur, "pace_sec": pace,
        "edited_at": _now(), "edited_by": (editor or {}).get("nickname", ""),
        "run_type": new_type,
    }
    if course is not None:
        changes["course"] = str(course).strip()[:60]
    if memo is not None:
        changes["memo"] = str(memo).strip()[:300]
    if run_time is not None:
        changes["run_time"] = str(run_time)[:5]
    if public is not None:
        changes["public"] = bool(public) and not indoor_run
    if area is not None:
        changes["area"] = str(area).strip()[:20]
    unset_keys: dict = {}
    seg_note = ""
    if indoor_run:
        changes["public"] = False
        # 실내 러닝머신으로 바꾸면 지도 경로·고도·GPX 이름은 지운다(지도에 표시하지 않음)
        unset_keys.update({"route_points": "", "elevation_gain": "", "gpx_name": ""})
        if treadmill_segments is not None:
            seg_errors = treadmill.validate_segments(treadmill_segments) if treadmill_segments else []
            if seg_errors:
                return False, "구간 기록을 확인해 주세요: " + seg_errors[0]
            seg_doc = treadmill.storage_segments(treadmill_segments) if treadmill_segments else []
            if seg_doc:
                changes["treadmill_segments"] = seg_doc
                changes["treadmill_summary"] = treadmill.compress_summary(seg_doc, expanded=False)
                seg_note = f" · 구간 기록 {len(seg_doc)}개"
            else:
                unset_keys.update({"treadmill_segments": "", "treadmill_summary": ""})
                seg_note = " · 구간 기록 지움"
    else:
        # 야외 러닝으로 바꾸면 러닝머신 전용 구간 기록은 정리한다
        unset_keys.update({"treadmill_segments": "", "treadmill_summary": ""})
    update_doc = {"$set": changes}
    if unset_keys:
        update_doc["$unset"] = unset_keys
    db.runs.update_one({"_id": oid}, update_doc)

    # 거리가 바뀌면 그 기록으로 지급된 EXP·포인트를 새 거리 기준으로 다시 맞춘다
    exp_doc = db.exp_log.find_one({"user_id": run["user_id"], "dedupe": f"run:{oid}"})
    diff_exp = diff_point = 0
    if exp_doc:
        new_exp, new_point = logic.run_rewards(km)
        diff_exp = int(new_exp) - int(exp_doc.get("exp", 0) or 0)
        diff_point = int(new_point) - int(exp_doc.get("point", 0) or 0)
        db.exp_log.update_one({"_id": exp_doc["_id"]}, {"$set": {"exp": int(new_exp), "point": int(new_point)}})
        uoid = _oid(run["user_id"])
        if uoid and (diff_exp or diff_point):
            user = db.users.find_one({"_id": uoid}) or {}
            db.users.update_one({"_id": uoid}, {"$set": {
                "exp": max(0, int(user.get("exp", 0) or 0) + diff_exp),
                "points": max(0, int(user.get("points", 0) or 0) + diff_point),
            }})
    tail = f' · 페이스 {logic.fmt_pace(pace)}/km' + seg_note
    if run_type is not None:
        tail += " · 🏠 실내 · 러닝머신" if indoor_run else " · 🏃 야외 러닝"
    if public is not None:
        tail += " · 지도 공개 ON" if (public and not indoor_run) else " · 지도 비공개"
    clear_read_cache()
    if diff_exp or diff_point:
        tail += f" · EXP·포인트 {diff_exp:+d}/{diff_point:+d} 재정산"
    return True, "기록을 수정했어요" + tail


def update_run(run_id, user: dict, distance_km=None, duration_sec=None, new_date=None,
               course=None, memo=None, run_time=None, public=None, area=None, run_type=None,
               treadmill_segments=None):
    """내가 올린 러닝 기록을 직접 수정한다.

    본인 기록만 고칠 수 있다(username·user_id 일치 검증, 관리자는 예외).
    거리·시간을 바꾸면 페이스를 다시 계산하고 EXP·포인트를 재정산하며,
    메모·코스·출발 시각·지도 공개 여부도 함께 바꿀 수 있다.
    """
    oid = _oid(run_id)
    run = get_db().runs.find_one({"_id": oid}) if oid else None
    if not run:
        return False, "기록을 찾을 수 없어요."
    if not _is_run_owner(run, user):
        return False, "내가 올린 기록만 수정할 수 있어요."
    return _run_edit_core(run, user, distance_km=distance_km, duration_sec=duration_sec,
                          new_date=new_date, course=course, memo=memo, run_time=run_time,
                          public=public, area=area, run_type=run_type,
                          treadmill_segments=treadmill_segments)


def _is_run_owner(run: dict, user: dict) -> bool:
    """기록 작성자 본인인지(관리자는 예외). 남의 기록 수정·삭제를 막는 단일 검증 지점."""
    if not run or not user:
        return False
    if str(run.get("user_id") or "") == str(user.get("id") or ""):
        return True
    return bool((user or {}).get("is_admin"))


def admin_update_run(run_id, admin: dict, distance_km=None, duration_sec=None, new_date=None,
                     course=None, memo=None, run_time=None, public=None, area=None, run_type=None,
                     treadmill_segments=None):
    """관리자가 회원의 운동 기록을 수정한다. 페이스를 다시 계산하고 EXP·포인트도 재정산한다."""
    if not (admin or {}).get("is_admin"):
        return False, "관리자만 기록을 수정할 수 있어요."
    oid = _oid(run_id)
    run = get_db().runs.find_one({"_id": oid}) if oid else None
    if not run:
        return False, "기록을 찾을 수 없어요."
    return _run_edit_core(run, admin, distance_km=distance_km, duration_sec=duration_sec,
                          new_date=new_date, course=course, memo=memo, run_time=run_time,
                          public=public, area=area, run_type=run_type,
                          treadmill_segments=treadmill_segments)


def admin_delete_run(run_id, admin: dict):
    """관리자가 회원의 기록을 삭제한다(그 기록으로 받은 EXP·포인트 회수)."""
    if not (admin or {}).get("is_admin"):
        return False, "관리자만 기록을 삭제할 수 있어요."
    db = get_db()
    oid = _oid(run_id)
    run = db.runs.find_one({"_id": oid}) if oid else None
    if not run:
        return False, "기록을 찾을 수 없어요."
    res = db.runs.delete_one({"_id": oid})
    if not res.deleted_count:
        return False, "기록을 찾을 수 없어요."
    db.run_photos.delete_one({"run_id": str(oid)})
    try:
        _run_photo_bytes_cached.clear()
    except Exception:
        pass
    _revoke_exp(run["user_id"], f"run:{oid}")
    clear_read_cache()
    return True, f'{run.get("nickname", "회원")}님의 {logic.fmt_km(run.get("distance_km"))}km 기록을 삭제하고 EXP·포인트를 회수했어요.'


@_read_cached()
def my_runs(user_id, limit: int = 50) -> list:
    return list(get_db().runs.find({"user_id": str(user_id)}).sort("date", DESCENDING).limit(limit))


@_read_cached()
def all_runs(limit: int = 500) -> list:
    return list(get_db().runs.find().sort("date", DESCENDING).limit(limit))


def runs_between(start: str, end: str) -> list:
    return list(get_db().runs.find({"date": {"$gte": start, "$lte": end}}))


def run_dates(user_id) -> list:
    return [r["date"] for r in get_db().runs.find({"user_id": str(user_id)}, {"date": 1})]


@_read_cached()
def runs_snapshot() -> list:
    """랭킹·집계용 러닝 기록 요약(전체, 필요한 컬럼만).

    랭킹 6종이 같은 전체 기록을 각자 다시 스캔해 한 화면에 왕복이 10번 넘게 쌓이던 것을,
    스냅샷 1번 + 메모리 집계로 바꾼다. 쓰기가 있으면 보고 있는 값이 바로 갱신된다.
    """
    return list(get_db().runs.find(
        {}, {"user_id": 1, "date": 1, "distance_km": 1, "pace_sec": 1, "run_time": 1}))


@_read_cached()
def user_totals(user_id) -> dict:
    runs = [r for r in runs_snapshot() if r.get("user_id") == str(user_id)]
    total = sum(logic.to_float(r.get("distance_km"), 0) or 0 for r in runs)
    longest = max([logic.to_float(r.get("distance_km"), 0) or 0 for r in runs] + [0])
    paces = [logic.to_float(r.get("pace_sec")) for r in runs
             if (logic.to_float(r.get("distance_km"), 0) or 0) >= 3 and r.get("pace_sec")]
    return {
        "total_km": round(total, 1), "run_count": len(runs), "longest_km": round(longest, 2),
        "best_pace_sec": min(paces) if paces else None,
    }


@_read_cached()
def month_km_by_user(month: Optional[str] = None) -> dict:
    """{user_id: 이번 달 누적 km}"""
    key = month or logic.month_key()
    out = {}
    for r in runs_snapshot():
        if str(r.get("date", "")).startswith(key):
            out[r["user_id"]] = out.get(r["user_id"], 0.0) + (logic.to_float(r.get("distance_km"), 0) or 0)
    return out


@_read_cached()
def week_km_by_user(week_start: Optional[str] = None) -> dict:
    start = week_start or logic.week_key()
    monday = logic.parse_date(start)
    sunday = (monday + timedelta(days=6)).isoformat()
    out = {}
    for r in runs_snapshot():
        if monday.isoformat() <= str(r.get("date", "")) <= sunday:
            out[r["user_id"]] = out.get(r["user_id"], 0.0) + (logic.to_float(r.get("distance_km"), 0) or 0)
    return out


@_read_cached()
def week_best_pace(user_id, week_start: Optional[str] = None):
    monday = logic.parse_date(week_start or logic.week_key())
    sunday = (monday + timedelta(days=6)).isoformat()
    paces = [
        r["pace_sec"] for r in runs_snapshot()
        if r.get("user_id") == str(user_id) and r.get("pace_sec")
        and monday.isoformat() <= str(r.get("date", "")) <= sunday
        and (logic.to_float(r.get("distance_km"), 0) or 0) >= 1
    ]
    return min(paces) if paces else None


@_read_cached()
def ranking_month_distance(month: Optional[str] = None, limit: int = 100) -> list:
    km = month_km_by_user(month)
    users = users_map(km.keys())
    rows = [
        {"user_id": uid, "nickname": users.get(uid, {}).get("nickname", "알수없음"),
         "department": users.get(uid, {}).get("department", "기타"), "km": round(v, 1)}
        for uid, v in km.items()
    ]
    return logic.rank_rows(rows, "km")[:limit]


@_read_cached()
def ranking_month_count(month: Optional[str] = None, limit: int = 100) -> list:
    """이번 달 러닝 기록 횟수 랭킹."""
    key = month or logic.month_key()
    counts = {}
    for r in runs_snapshot():
        if str(r.get("date", "")).startswith(key):
            counts[r["user_id"]] = counts.get(r["user_id"], 0) + 1
    users = users_map(counts.keys())
    rows = [
        {"user_id": uid, "nickname": users.get(uid, {}).get("nickname", "알수없음"),
         "department": users.get(uid, {}).get("department", "기타"), "runs": c}
        for uid, c in counts.items()
    ]
    return logic.rank_rows(rows, "runs")[:limit]


@_read_cached()
def ranking_total_count(limit: int = 100) -> list:
    """전체 기간 러닝 기록 횟수 랭킹."""
    counts = {}
    for r in runs_snapshot():
        counts[r["user_id"]] = counts.get(r["user_id"], 0) + 1
    users = users_map(counts.keys())
    rows = [
        {"user_id": uid, "nickname": users.get(uid, {}).get("nickname", "알수없음"),
         "department": users.get(uid, {}).get("department", "기타"), "runs": c}
        for uid, c in counts.items()
    ]
    return logic.rank_rows(rows, "runs")[:limit]


@_read_cached()
def ranking_total_distance(limit: int = 100) -> list:
    totals = {}
    for r in runs_snapshot():
        totals[r["user_id"]] = totals.get(r["user_id"], 0.0) + (logic.to_float(r.get("distance_km"), 0) or 0)
    users = users_map(totals.keys())
    rows = [
        {"user_id": uid, "nickname": users.get(uid, {}).get("nickname", "알수없음"),
         "department": users.get(uid, {}).get("department", "기타"), "km": round(v, 1)}
        for uid, v in totals.items()
    ]
    return logic.rank_rows(rows, "km")[:limit]


@_read_cached()
def ranking_best_pace(min_km: float = 3.0, limit: int = 100) -> list:
    best = {}
    for r in runs_snapshot():
        if not (logic.to_float(r.get("pace_sec")) or 0) > 0:
            continue
        if (logic.to_float(r.get("distance_km"), 0) or 0) < min_km:
            continue
        uid = r["user_id"]
        if uid not in best or r["pace_sec"] < best[uid]["pace_sec"]:
            best[uid] = {"pace_sec": r["pace_sec"], "km": r["distance_km"], "date": r["date"]}
    users = users_map(best.keys())
    rows = [
        {"user_id": uid, "nickname": users.get(uid, {}).get("nickname", "알수없음"),
         "department": users.get(uid, {}).get("department", "기타"),
         "pace_sec": v["pace_sec"], "pace": logic.fmt_pace(v["pace_sec"]),
         "km": v["km"], "date": v["date"]}
        for uid, v in best.items()
    ]
    return logic.rank_rows(rows, "pace_sec", reverse=False)[:limit]


@_read_cached()
def ranking_levels(limit: int = 100) -> list:
    rows = []
    for u in get_db().users.find({}, {"nickname": 1, "department": 1, "exp": 1, "points": 1}):
        info = logic.level_info(u.get("exp", 0))
        rows.append({
            "user_id": str(u["_id"]), "nickname": u["nickname"],
            "department": u.get("department", "기타"), "exp": u.get("exp", 0),
            "points": u.get("points", 0), "level": info["level"],
            "grade": info["grade"]["name"], "grade_icon": info["grade"]["icon"],
        })
    rows.sort(key=lambda r: (-r["level"], -r["exp"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows[:limit]


@_read_cached()
def dept_month_stats(month: Optional[str] = None) -> list:
    km = month_km_by_user(month)
    users = users_map(km.keys())
    agg = {}
    for uid, v in km.items():
        dept = users.get(uid, {}).get("department", "기타")
        agg.setdefault(dept, {"km": 0.0, "members": 0})
        agg[dept]["km"] += v
        agg[dept]["members"] += 1
    rows = [{"department": d, **v} for d, v in agg.items()]
    rows.sort(key=lambda r: -r["km"])
    return rows


@_read_cached()
def weekly_mvp(week_start: Optional[str] = None) -> Optional[dict]:
    """이번 주 MVP: 거리(10점/km) + 기록 횟수(5점) + 참여(투표3·사진3·칭찬2)."""
    start = week_start or logic.week_key()
    monday = logic.parse_date(start)
    sunday = (monday + timedelta(days=6)).isoformat()
    runs = list(get_db().runs.find({"date": {"$gte": monday.isoformat(), "$lte": sunday}}))
    if not runs:
        return None
    scores = {}
    for r in runs:
        uid = r["user_id"]
        s = scores.setdefault(uid, {"score": 0.0, "km": 0.0, "runs": 0})
        s["km"] += logic.to_float(r.get("distance_km"), 0) or 0
        s["runs"] += 1
        s["score"] += (logic.to_float(r.get("distance_km"), 0) or 0) * 10 + 5
    for p in get_db().photos.find({"created_at": {"$gte": datetime.fromisoformat(start + "T00:00:00")}}):
        if p["user_id"] in scores:
            scores[p["user_id"]]["score"] += 3
    for m in get_db().messages.find({"created_at": {"$gte": datetime.fromisoformat(start + "T00:00:00")}}):
        if m["user_id"] in scores:
            scores[m["user_id"]]["score"] += 0.5
    best_uid, best = max(scores.items(), key=lambda kv: kv[1]["score"])
    users = users_map([best_uid])
    return {
        "user_id": best_uid,
        "nickname": users.get(best_uid, {}).get("nickname", "알수없음"),
        "department": users.get(best_uid, {}).get("department", "기타"),
        "km": round(best["km"], 1), "runs": best["runs"], "score": round(best["score"], 1),
        "week": start,
    }


@_read_cached()
def heatmap_days(user_id, weeks: int = 14) -> dict:
    """최근 N주 날짜별 km {YYYY-MM-DD: km} (14주 히트맵)."""
    today = logic.now_kst().date()
    monday, _ = logic.week_bounds(today)
    start = monday - timedelta(weeks=weeks - 1)
    out = {}
    for r in runs_snapshot():
        if r.get("user_id") == str(user_id) and str(r.get("date", "")) >= start.isoformat():
            out[r["date"]] = out.get(r["date"], 0.0) + (logic.to_float(r.get("distance_km"), 0) or 0)
    return out


# ============================================================
# 오늘의 미션 가챠
# ============================================================
@_read_cached(DAY_CACHE_TTL)
def get_daily_mission(user_id, date: Optional[str] = None):
    return get_db().missions.find_one({"user_id": str(user_id), "date": date or logic.today_kst()})


def draw_mission(user_id):
    """오늘의 미션 뽑기(1일 1회). 이미 뽑았으면 그 미션을 돌려준다."""
    today = logic.today_kst()
    existing = get_daily_mission(user_id, today)
    if existing:
        return False, "오늘 미션은 이미 뽑았어요! 내일 또 도전해요 🎰", existing
    mission = random.choice(MISSIONS)
    doc = {
        "user_id": str(user_id), "date": today, "mission_id": mission["id"],
        "drawn_at": _now(), "done_at": None, "rerolled": False,
    }
    try:
        get_db().missions.insert_one(doc)
    except DuplicateKeyError:
        return False, "오늘 미션은 이미 뽑았어요!", get_daily_mission(user_id, today)
    clear_read_cache()
    return True, f"오늘의 미션: {mission['emoji']} {mission['title']}", get_daily_mission(user_id, today)


@_read_cached(DAY_CACHE_TTL)
def _today_runs(user_id):
    return list(get_db().runs.find({"user_id": str(user_id), "date": logic.today_kst()}))


def verify_mission(user: dict, record: dict) -> tuple[bool, str]:
    """미션 조건 자동 확인. (수동 인증 미션은 (True, '직접 인증') 반환하지 않고 별도 처리)"""
    mission = MISSION_BY_ID.get(record.get("mission_id"))
    if not mission:
        return False, "미션 정보를 찾을 수 없어요."
    kind, value = logic.mission_requirement(mission.get("verify", "manual"))
    today = logic.today_kst()
    runs = _today_runs(user["id"])
    if kind == "run_km":
        got = max([logic.to_float(r.get("distance_km"), 0) or 0 for r in runs] + [0])
        return got >= (value or 0), f"오늘 최장 {logic.fmt_km(got)}km"
    if kind == "run_min":
        got = max([logic.to_float(r.get("duration_sec"), 0) or 0 for r in runs] + [0]) / 60
        return got >= (value or 0), f"오늘 {int(got)}분"
    if kind == "pace_max":
        paces = [r["pace_sec"] for r in runs if r.get("pace_sec")]
        if not paces:
            return False, "오늘 페이스 기록이 없어요"
        best = min(paces)
        return best <= (value or 0), f"오늘 최고 {logic.fmt_pace(best)}/km"
    if kind == "chat":
        ok = get_db().messages.find_one({"user_id": str(user["id"]), "room": "번개모집톡",
                                         "created_at": {"$gte": datetime.fromisoformat(today + "T00:00:00")}}) is not None
        return ok, "번개모집톡 메시지" if ok else "번개모집톡에 아직 메시지가 없어요"
    if kind == "praise":
        ok = get_db().praise.find_one({"from_id": str(user["id"]),
                                       "created_at": {"$gte": datetime.fromisoformat(today + "T00:00:00")}}) is not None
        return ok, "오늘 보낸 칭찬 쪽지" if ok else "아직 보낸 칭찬이 없어요"
    if kind == "photo":
        ok = get_db().photos.find_one({"user_id": str(user["id"]),
                                       "created_at": {"$gte": datetime.fromisoformat(today + "T00:00:00")}}) is not None
        return ok, "오늘 올린 사진" if ok else "아직 올린 사진이 없어요"
    if kind == "bamboo":
        ok = get_db().bamboo.find_one({"author_id": str(user["id"]),
                                       "created_at": {"$gte": datetime.fromisoformat(today + "T00:00:00")}}) is not None
        return ok, "오늘 쓴 대나무숲 글" if ok else "아직 쓴 글이 없어요"
    if kind == "comment":
        since = datetime.fromisoformat(today + "T00:00:00")
        ok = (get_db().photos.find_one({"comments": {"$elemMatch": {"user_id": str(user["id"]), "created_at": {"$gte": since}}}}) is not None
              or get_db().bamboo.find_one({"comments": {"$elemMatch": {"user_id": str(user["id"]), "created_at": {"$gte": since}}}}) is not None)
        return ok, "오늘 남긴 댓글" if ok else "아직 댓글이 없어요"
    if kind == "vote":
        since = datetime.fromisoformat(today + "T00:00:00")
        ok = get_db().votes.find_one({"user_id": str(user["id"]), "updated_at": {"$gte": since}}) is not None
        return ok, "오늘 투표 완료" if ok else "아직 오늘 투표가 없어요"
    if kind == "attendance":
        ok = has_checked_in(user["id"], today)
        return ok, "오늘 출석 완료" if ok else "출석 체크를 먼저 해주세요"
    return False, "직접 인증이 필요한 미션"


def complete_mission(user: dict, manual: bool = False):
    """미션 완료 처리. 자동 인증 미션은 조건 충족 시에만, 수동 미션은 직접 체크."""
    today = logic.today_kst()
    rec = get_daily_mission(user["id"], today)
    if not rec:
        return False, "먼저 오늘의 미션을 뽑아주세요."
    if rec.get("done_at"):
        return False, "이미 완료한 미션예요."
    mission = MISSION_BY_ID.get(rec["mission_id"])
    if not mission:
        return False, "미션 정보를 찾을 수 없어요."
    kind, _ = logic.mission_requirement(mission.get("verify", "manual"))
    if kind != "manual":
        # 자동 인증 미션은 버튼을 눌러도 조건을 실제로 확인한다(허위 완료 방지)
        ok, detail = verify_mission(user, rec)
        if not ok:
            return False, f"아직 조건을 채우지 못했어요 · {detail}"
    elif not manual:
        return False, "이 미션은 직접 인증이 필요해요."
    get_db().missions.update_one({"_id": rec["_id"]}, {"$set": {"done_at": _now(), "manual": manual}})
    add_exp(user["id"], mission["exp"], mission["point"], kind="mission",
            dedupe=f"mission:{user['id']}:{today}")
    clear_read_cache()
    return True, f"{mission['emoji']} 미션 완료! +{mission['exp']} EXP / +{mission['point']}P"


@_read_cached()
def mission_done_count(user_id) -> int:
    return get_db().missions.count_documents({"user_id": str(user_id), "done_at": {"$ne": None}})


# ============================================================
# 활동 사진 갤러리
# ============================================================
MAX_PHOTO_SIDE = 1080
PHOTO_JPEG_QUALITY = 75


def process_image(raw: bytes, max_side: int = MAX_PHOTO_SIDE, quality: int = PHOTO_JPEG_QUALITY) -> bytes:
    """업로드 사진을 EXIF 회전 보정 + 리사이즈 + JPEG 압축해 용량을 줄인다."""
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "P", "LA"):
        bg = Image.new("RGB", img.size, (255, 255, 255))
        img = img.convert("RGBA")
        bg.paste(img, mask=img.split()[-1])
        img = bg
    else:
        img = img.convert("RGB")
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=quality, optimize=True, progressive=True)
    return out.getvalue()


def add_photo(user: dict, raw: bytes, caption: str, meet_tag: str = "", date_str: str = ""):
    if not raw:
        return False, "사진 파일이 비어 있어요.", None
    try:
        data = process_image(raw)
    except Exception:
        return False, "이미지 파일을 읽을 수 없어요. JPG/PNG로 다시 시도해주세요.", None
    if len(data) > 4_000_000:
        return False, "사진 용량이 너무 커요. 다른 사진으로 시도해주세요.", None
    date_str = date_str or logic.today_kst()
    doc = {
        "user_id": user["id"], "nickname": user["nickname"], "department": user["department"],
        "caption": (caption or "").strip()[:300], "meet_tag": (meet_tag or "").strip()[:30],
        "date": date_str, "data": data, "size_bytes": len(data), "likes": [], "comments": [],
        "pinned": False, "created_at": _now(),
    }
    res = get_db().photos.insert_one(doc)
    clear_read_cache()
    awarded, _lv = _add_exp_capped(user["id"], 25, 10, kind="photo", dedupe=f"photo:{res.inserted_id}")
    # 저장 한도를 넘으면 오래된 사진부터 자동 정리(좋아요 많은·고정 사진은 보존)
    try:
        if photo_storage_stats()["over"]:
            cleanup_photos()
    except Exception:
        pass
    if awarded:
        return True, "사진을 올렸어요! +25 EXP", str(res.inserted_id)
    return True, "사진을 올렸어요! (오늘 사진 EXP 한도 도달)", str(res.inserted_id)


@_read_cached()
def list_photos(meet_tag: str = "", month: str = "", date_str: str = "", limit: int = 40) -> list:
    q = {}
    if meet_tag and meet_tag != "전체":
        q["meet_tag"] = meet_tag
    if date_str:
        q["date"] = date_str
    elif month:
        q["date"] = {"$regex": f"^{re.escape(month)}"}
    return list(get_db().photos.find(q, {"data": 0}).sort("created_at", DESCENDING).limit(limit))


def _photo_bytes_uncached(photo_id: str):
    oid = _oid(photo_id)
    if not oid:
        return None
    doc = get_db().photos.find_one({"_id": oid}, {"data": 1})
    return doc.get("data") if doc else None


@st.cache_data(ttl=3600, max_entries=60, show_spinner=False)
def _photo_bytes_cached(photo_id: str):
    """같은 사진을 다시 읽지 않도록 1시간 동안 캐싱(사진 ID 문자열로 키를 만든다)."""
    return _photo_bytes_uncached(photo_id)


def photo_bytes(photo_id):
    pid = str(photo_id or "")
    if not pid:
        return None
    try:
        return _photo_bytes_cached(pid)
    except Exception:
        # Streamlit 런타임 밖(단위 테스트 등)에서도 동작하게 폴백
        return _photo_bytes_uncached(pid)


@_read_cached()
def photo_tags() -> list:
    return sorted([t for t in get_db().photos.distinct("meet_tag") if t])


def toggle_photo_like(photo_id, user_id):
    oid = _oid(photo_id)
    if not oid:
        return False, 0
    doc = get_db().photos.find_one({"_id": oid}, {"likes": 1})
    if not doc:
        return False, 0
    likes = doc.get("likes", [])
    uid = str(user_id)
    if uid in likes:
        get_db().photos.update_one({"_id": oid}, {"$pull": {"likes": uid}})
        clear_read_cache()
        return False, len(likes) - 1
    get_db().photos.update_one({"_id": oid}, {"$addToSet": {"likes": uid}})
    clear_read_cache()
    return True, len(likes) + 1


def add_photo_comment(photo_id, user: dict, text: str):
    text = (text or "").strip()
    if not text:
        return False, "댓글 내용을 입력해주세요."
    oid = _oid(photo_id)
    if not oid:
        return False, "사진을 찾을 수 없어요."
    comment = {"_id": ObjectId(), "user_id": user["id"], "nickname": user["nickname"],
               "text": text[:300], "created_at": _now()}
    res = get_db().photos.update_one({"_id": oid}, {"$push": {"comments": comment}})
    if not res.modified_count:
        return False, "사진을 찾을 수 없어요."
    clear_read_cache()
    awarded, _lv = _add_exp_capped(user["id"], 5, 2, kind="comment",
                                   dedupe=f"pcomment:{comment['_id']}")
    return True, ("댓글을 남겼어요. +5 EXP" if awarded else "댓글을 남겼어요. (오늘 댓글 EXP 한도 도달)")


def set_photo_pinned(photo_id, user: dict, pinned: bool):
    """관리자가 사진을 고정하면 용량 자동 정리에서 제외된다."""
    if not user.get("is_admin"):
        return False, "관리자만 고정할 수 있어요."
    oid = _oid(photo_id)
    if not oid:
        return False, "사진을 찾을 수 없어요."
    res = get_db().photos.update_one({"_id": oid}, {"$set": {"pinned": bool(pinned)}})
    if not res.matched_count:
        return False, "사진을 찾을 수 없어요."
    clear_read_cache()
    return True, ("사진을 고정했어요. 용량 정리에서 제외됩니다." if pinned else "사진 고정을 해제했어요.")


def delete_photo(photo_id, user: dict):
    oid = _oid(photo_id)
    doc = get_db().photos.find_one({"_id": oid}) if oid else None
    if not doc:
        return False, "사진을 찾을 수 없어요."
    if doc["user_id"] != user["id"] and not user.get("is_admin"):
        return False, "내 사진만 삭제할 수 있어요."
    get_db().photos.delete_one({"_id": oid})
    _revoke_exp(doc["user_id"], f"photo:{oid}")
    clear_read_cache()
    try:
        _photo_bytes_cached.clear()
    except Exception:
        pass
    if doc["user_id"] != user["id"]:
        return True, f'{doc.get("nickname", "회원")}님의 사진을 삭제했어요. (관리자 권한)'
    return True, "사진을 삭제했어요."


def delete_photo_comment(photo_id, comment_id, user: dict):
    """사진 댓글 삭제(작성자 또는 관리자). 댓글로 받은 EXP도 회수한다."""
    oid = _oid(photo_id)
    cid = _oid(comment_id)
    doc = get_db().photos.find_one({"_id": oid}) if oid else None
    if not doc:
        return False, "사진을 찾을 수 없어요."
    comment = next((c for c in (doc.get("comments") or []) if str(c.get("_id")) == str(cid)), None)
    if not comment:
        return False, "댓글을 찾을 수 없어요."
    if comment.get("user_id") != user["id"] and not user.get("is_admin"):
        return False, "내 댓글 또는 관리자만 삭제할 수 있어요."
    get_db().photos.update_one({"_id": oid}, {"$pull": {"comments": {"_id": cid}}})
    _revoke_exp(comment.get("user_id"), f"pcomment:{cid}")
    clear_read_cache()
    return True, "댓글을 삭제했어요."


def photo_storage_limit_bytes() -> int:
    raw = _secret("PHOTO_STORAGE_LIMIT_MB", DEFAULT_PHOTO_STORAGE_MB)
    try:
        mb = float(raw)
    except (TypeError, ValueError):
        mb = DEFAULT_PHOTO_STORAGE_MB
    return int(max(1.0, mb) * 1024 * 1024)


def _photo_size(doc: dict) -> int:
    size = doc.get("size_bytes")
    if size is None:
        size = len(doc.get("data") or b"")
    return int(size or 0)


@_read_cached(SETTING_CACHE_TTL)
def photo_storage_stats() -> dict:
    """사진 총 용량과 한도 대바 사용률(관리자 게이지용)."""
    db = get_db()
    total = 0
    count = 0
    try:
        for row in db.photos.aggregate([{"$group": {"_id": None, "total": {"$sum": {"$ifNull": ["$size_bytes", 0]}},
                                                   "count": {"$sum": 1}}}]):
            total += int(row.get("total") or 0)
            count += int(row.get("count") or 0)
        # size_bytes가 없는 예전 사진은 실제 바이트로 한 번 더 합산
        for doc in db.photos.find({"size_bytes": {"$exists": False}}, {"data": 1}):
            total += len(doc.get("data") or b"")
    except Exception:
        total, count = 0, 0
        for doc in db.photos.find({}, {"data": 1, "size_bytes": 1}):
            total += _photo_size(doc)
            count += 1
    limit = photo_storage_limit_bytes()
    ratio = (total / limit) if limit else 0.0
    return {"count": count, "total_bytes": total, "limit_bytes": limit, "ratio": ratio,
            "pct": ratio * 100, "warn": ratio >= 0.8, "over": total > limit}


def cleanup_photos(target_bytes: Optional[int] = None, keep_likes: int = 3,
                   dry_run: bool = False) -> dict:
    """용량이 넘으면 오래된 사진부터 정리한다.

    좋아요가 keep_likes개 이상이거나 관리자가 고정(pinned)한 사진은 지우지 않는다.
    반환: {deleted, freed_bytes, skipped, total_after, target_bytes}
    """
    db = get_db()
    stats = photo_storage_stats()
    target = int(target_bytes if target_bytes is not None else stats["limit_bytes"] * 0.85)
    total = stats["total_bytes"]
    freed, deleted, skipped = 0, 0, 0
    if total <= target:
        return {"deleted": 0, "freed_bytes": 0, "skipped": 0, "total_after": total,
                "target_bytes": target}
    docs = db.photos.find({}, {"data": 1, "size_bytes": 1, "likes": 1, "pinned": 1, "created_at": 1})
    docs = docs.sort("created_at", ASCENDING)
    for doc in docs:
        if total - freed <= target:
            break
        if doc.get("pinned") or len(doc.get("likes") or []) >= keep_likes:
            skipped += 1
            continue
        size = _photo_size(doc)
        if not dry_run:
            db.photos.delete_one({"_id": doc["_id"]})
        freed += size
        deleted += 1
    if not dry_run and deleted:
        clear_read_cache()
        try:
            _photo_bytes_cached.clear()
        except Exception:
            pass
    return {"deleted": deleted, "freed_bytes": freed, "skipped": skipped,
            "total_after": total - freed, "target_bytes": target}


# ============================================================
# 일정 & 투표
# ============================================================
def create_event(user: dict, title, type_, date_str, time_str, place, description,
                 date_options=None, course_options=None, afterparty_options=None,
                 share_chat=True):
    title = (title or "").strip()
    if not title:
        return False, "일정 제목을 입력해주세요.", None
    try:
        date_str = logic.parse_date(date_str).isoformat()
    except Exception:
        return False, "날짜를 선택해주세요.", None
    doc = {
        "title": title[:60], "type": type_ if type_ in ("정기모임", "번개") else "번개",
        "date": date_str, "time": (time_str or "19:00")[:5], "place": (place or "").strip()[:80],
        "description": (description or "").strip()[:500],
        "date_options": [d for d in (date_options or []) if d],
        "course_options": [c for c in (course_options or []) if c],
        "afterparty_options": [a for a in (afterparty_options or []) if a],
        "created_by": user["id"], "created_by_name": user["nickname"],
        "created_at": _now(),
    }
    res = get_db().events.insert_one(doc)
    eid = str(res.inserted_id)
    clear_read_cache()
    if share_chat:
        send_message("번개모집톡", user,
                     f"새 일정 — {doc['type']} · {date_str[5:]} {doc['time']} · {title}"
                     + (f" ({doc['place']})" if doc["place"] else ""),
                     kind="event", ref_id=eid, award=False)
    return True, "일정을 등록했어요.", eid


@_read_cached()
def list_events(include_past: bool = True, limit: int = 50) -> list:
    q = {} if include_past else {"date": {"$gte": logic.today_kst()}}
    return list(get_db().events.find(q).sort("date", ASCENDING).limit(limit))


@_read_cached()
def upcoming_events(limit: int = 5) -> list:
    return list(get_db().events.find({"date": {"$gte": logic.today_kst()}}).sort("date", ASCENDING).limit(limit))


def get_event(event_id):
    oid = _oid(event_id)
    return get_db().events.find_one({"_id": oid}) if oid else None


def delete_event(event_id, user: dict):
    ev = get_event(event_id)
    if not ev:
        return False, "일정을 찾을 수 없어요."
    if ev["created_by"] != user["id"] and not user.get("is_admin"):
        return False, "만든 사람 또는 관리자만 삭제할 수 있어요."
    get_db().events.delete_one({"_id": ev["_id"]})
    get_db().votes.delete_many({"event_id": str(event_id)})
    clear_read_cache()
    return True, "일정을 삭제했어요."


def cast_vote(event_id, user: dict, picks: dict, rsvp: str):
    ev = get_event(event_id)
    if not ev:
        return False, "일정을 찾을 수 없어요."
    rsvp = rsvp if rsvp in ("참석", "미정", "불참") else "미정"
    doc = {
        "event_id": str(event_id), "user_id": user["id"], "nickname": user["nickname"],
        "picks": {k: [str(x) for x in v] for k, v in (picks or {}).items()},
        "rsvp": rsvp, "updated_at": _now(),
    }
    get_db().votes.update_one({"event_id": str(event_id), "user_id": user["id"]},
                              {"$set": doc, "$setOnInsert": {"created_at": _now()}}, upsert=True)
    add_exp(user["id"], 20, 10, kind="vote", dedupe=f"vote:{event_id}:{user['id']}")
    clear_read_cache()
    return True, "투표를 저장했어요! +20 EXP"


@_read_cached()
def get_my_vote(event_id, user_id):
    return get_db().votes.find_one({"event_id": str(event_id), "user_id": str(user_id)})


@_read_cached()
def event_votes(event_id) -> list:
    return list(get_db().votes.find({"event_id": str(event_id)}).sort("updated_at", DESCENDING))


@_read_cached()
def event_tally(event_id) -> dict:
    """{option_name: [닉네임...]} + RSVP별 명단."""
    votes = event_votes(event_id)
    tally = {}
    rsvp = {"참석": [], "미정": [], "불참": []}
    for v in votes:
        nick = v.get("nickname") or "알수없음"
        rsvp.setdefault(v.get("rsvp") or "미정", []).append(nick)
        for _, names in (v.get("picks") or {}).items():
            for n in names:
                tally.setdefault(n, []).append(nick)
    return {"tally": tally, "rsvp": rsvp, "votes": votes}


def check_event_attendance(event_id, user: dict):
    """모임 당일 이후 '참석 완료' 체크. 1회 +30 EXP."""
    ev = get_event(event_id)
    if not ev:
        return False, "일정을 찾을 수 없어요."
    if ev["date"] > logic.today_kst():
        return False, "모임 날짜가 지난 뒤에 체크할 수 있어요."
    get_db().votes.update_one(
        {"event_id": str(event_id), "user_id": user["id"]},
        {"$set": {"attended": True, "attended_at": _now()},
         "$setOnInsert": {"nickname": user["nickname"], "picks": {}, "rsvp": "참석",
                          "created_at": _now()}},
        upsert=True)
    added, _ = add_exp(user["id"], 30, 15, kind="attend", dedupe=f"attend:{event_id}:{user['id']}")
    clear_read_cache()
    return (True, "참석 체크 완료! +30 EXP") if added else (True, "이미 참석 체크를 했어요.")


@_read_cached()
def meet_attended_count(user_id) -> int:
    events = {str(e["_id"]): e for e in get_db().events.find({"type": "정기모임", "date": {"$lte": logic.today_kst()}})}
    cnt = 0
    for v in get_db().votes.find({"user_id": str(user_id)}):
        if v.get("attended") and v.get("event_id") in events:
            cnt += 1
    # 참석 체크를 안 했어도 '참석' 투표 + 지난 정모면 인정(운영 부담 완화)
    for v in get_db().votes.find({"user_id": str(user_id), "rsvp": "참석"}):
        ev = events.get(v.get("event_id"))
        if ev and not v.get("attended"):
            cnt += 1
    return cnt


@_read_cached()
def perfect_month_attendance(user_id) -> bool:
    """지난달 또는 이번 달 정기모임을 전부 '참석'으로 투표했는지."""
    months = {logic.month_key()}
    prev = logic.parse_date(logic.today_kst()).replace(day=1) - timedelta(days=1)
    months.add(prev.strftime("%Y-%m"))
    for m in months:
        meets = [e for e in get_db().events.find({"type": "정기모임", "date": {"$regex": f"^{m}"}})]
        if len(meets) < 2:
            continue
        mine = {v["event_id"]: v for v in get_db().votes.find({"user_id": str(user_id)})}
        if all(mine.get(str(e["_id"]), {}).get("rsvp") == "참석" for e in meets):
            return True
    return False


# ============================================================
# 일반 투표 (polls)
# ============================================================
SYSTEM_USER = {"id": "system", "nickname": "RunEveryDay 운영진", "department": "운영"}


def _poll_voter_hash(user_id) -> str:
    """익명 투표에서도 1인 1표를 지키기 위한 식별자(원래 user_id는 저장하지 않는다)."""
    return hashlib.sha256(f"poll:{user_id}".encode("utf-8")).hexdigest()


def _clean_options(options) -> list:
    out = []
    for raw in options or []:
        text = str(raw or "").strip()
        if text and text not in out:
            out.append(text[:40])
    return out[:10]


def create_poll(user: dict, title, options, multiple: bool = False, anonymous: bool = True,
                closes_at=None, description: str = "", share_chat: bool = True):
    """일반 투표 생성. closes_at은 KST naive datetime(없으면 마감 없음)."""
    title = (title or "").strip()
    if not title:
        return False, "투표 제목을 입력해주세요.", None
    opts = _clean_options(options)
    if len(opts) < 2:
        return False, "선택지를 2개 이상 입력해주세요.", None
    if closes_at is not None and closes_at <= _now():
        return False, "마감 시각은 현재보다 나중이어야 해요.", None
    doc = {
        "title": title[:80], "description": (description or "").strip()[:300],
        "options": opts, "counts": [0 for _ in opts],
        "multiple": bool(multiple), "anonymous": bool(anonymous),
        "closes_at": closes_at, "closed": False, "closed_at": None,
        "voters": [], "vote_records": [],
        "created_by": user["id"], "created_by_name": user["nickname"], "created_at": _now(),
    }
    res = get_db().polls.insert_one(doc)
    pid = str(res.inserted_id)
    clear_read_cache()
    if share_chat:
        deadline = closes_at.strftime("%m/%d %H:%M") if closes_at else "마감 없음"
        send_message("번개모집톡", user,
                     f"🗳️ 새 투표 — {doc['title']}\n· 선택지 {len(opts)}개 · "
                     f"{'복수 선택' if multiple else '택 1'} · 마감 {deadline}",
                     kind="poll", ref_id=pid, award=False)
    return True, "투표를 만들었어요.", pid


def get_poll(poll_id):
    oid = _oid(poll_id)
    return get_db().polls.find_one({"_id": oid}) if oid else None


def list_polls(include_closed: bool = True, limit: int = 30) -> list:
    auto_close_polls()
    return _list_polls_cached(include_closed, limit)


@_read_cached()
def _list_polls_cached(include_closed: bool, limit: int) -> list:
    q = {} if include_closed else {"closed": False}
    docs = list(get_db().polls.find(q).sort("created_at", DESCENDING).limit(limit))
    docs.sort(key=lambda d: (bool(d.get("closed")), -d["created_at"].timestamp()))
    return docs


def poll_closed(poll: dict) -> bool:
    if poll.get("closed"):
        return True
    closes = poll.get("closes_at")
    return bool(closes and closes <= _now())


def poll_voted(poll: dict, user_id) -> bool:
    return _poll_voter_hash(user_id) in (poll.get("voters") or [])


def vote_poll(poll_id, user: dict, choices):
    """1인 1표(복수 선택이면 1회에 여러 개). 익명이어도 voters 해시로 중복을 막는다."""
    poll = get_poll(poll_id)
    if not poll:
        return False, "투표를 찾을 수 없어요."
    if poll_closed(poll):
        auto_close_polls()
        return False, "마감된 투표예요."
    options = poll.get("options") or []
    picks = [str(c) for c in (choices or []) if str(c) in options]
    picks = list(dict.fromkeys(picks))
    if not picks:
        return False, "선택지를 골라주세요."
    if not poll.get("multiple") and len(picks) != 1:
        return False, "이 투표는 하나만 선택할 수 있어요."
    vh = _poll_voter_hash(user["id"])
    inc = {f"counts.{options.index(p)}": 1 for p in picks}
    res = get_db().polls.update_one(
        {"_id": poll["_id"], "closed": False, "voters": {"$ne": vh}},
        {"$addToSet": {"voters": vh}, "$inc": inc},
    )
    if not res.modified_count:
        return False, "이미 투표했어요."
    if not poll.get("anonymous"):
        get_db().polls.update_one({"_id": poll["_id"]}, {"$push": {"vote_records": {
            "user_id": user["id"], "nickname": user["nickname"],
            "choices": [options.index(p) for p in picks], "created_at": _now(),
        }}})
    clear_read_cache()
    return True, "투표했어요! " + ("(익명)" if poll.get("anonymous") else "")


def poll_results(poll: dict) -> dict:
    options = poll.get("options") or []
    counts = list(poll.get("counts") or [])
    counts += [0] * (len(options) - len(counts))
    total = sum(counts)
    voters = len(poll.get("voters") or [])
    rows = []
    for i, text in enumerate(options):
        c = counts[i] if i < len(counts) else 0
        rows.append({"text": text, "count": c,
                     "pct": (c / voters * 100) if voters else 0.0})
    return {"rows": rows, "total_votes": total, "voters": voters,
            "closed": poll_closed(poll)}


def poll_non_voters(poll: dict) -> list:
    """아직 투표하지 않은 회원 명단(익명 투표에서도 누가 안 했는지는 알 수 있다)."""
    voters = set(poll.get("voters") or [])
    out = []
    for u in member_directory():
        if _poll_voter_hash(str(u["_id"])) not in voters:
            out.append({"nickname": u["nickname"], "department": u.get("department", "기타")})
    return out


def _announce_poll_closed(poll: dict) -> None:
    result = poll_results(poll)
    lines = [f"🗳️ 투표 마감 — {poll.get('title','')}"]
    for row in result["rows"]:
        lines.append(f"· {row['text']} {row['count']}표")
    lines.append(f"참여 {result['voters']}명")
    send_message("번개모집톡", SYSTEM_USER, "\n".join(lines),
                 kind="poll", ref_id=str(poll.get("_id", "")), award=False)


def auto_close_polls() -> int:
    """마감 시각이 지난 투표를 닫고 번개모집톡에 결과를 남긴다(동시접속에도 한 번만)."""
    now = _now()
    closed = 0
    for poll in get_db().polls.find({"closed": False, "closes_at": {"$ne": None, "$lte": now}}):
        res = get_db().polls.update_one({"_id": poll["_id"], "closed": False},
                                        {"$set": {"closed": True, "closed_at": now}})
        if res.modified_count:
            _announce_poll_closed(poll)
            closed += 1
    if closed:
        clear_read_cache()
    return closed


def close_poll(poll_id, user: dict):
    poll = get_poll(poll_id)
    if not poll:
        return False, "투표를 찾을 수 없어요."
    if poll["created_by"] != user["id"] and not user.get("is_admin"):
        return False, "만든 사람 또는 관리자만 마감할 수 있어요."
    if poll.get("closed"):
        return False, "이미 마감된 투표예요."
    res = get_db().polls.update_one({"_id": poll["_id"], "closed": False},
                                    {"$set": {"closed": True, "closed_at": _now()}})
    if res.modified_count:
        _announce_poll_closed(poll)
    clear_read_cache()
    return True, "투표를 마감했어요."


def delete_poll(poll_id, user: dict):
    poll = get_poll(poll_id)
    if not poll:
        return False, "투표를 찾을 수 없어요."
    if poll["created_by"] != user["id"] and not user.get("is_admin"):
        return False, "만든 사람 또는 관리자만 삭제할 수 있어요."
    get_db().polls.delete_one({"_id": poll["_id"]})
    clear_read_cache()
    return True, "투표를 삭제했어요."


# ============================================================
# 대회(마라톤) 일정 & 참가 보드
# ============================================================
MAX_MARATHON_TITLE = 60
MAX_MARATHON_PARTICIPANTS = 300


def _clean_distances(distances) -> list:
    out = []
    for d in distances or []:
        text = str(d).strip()[:20]
        if text and text not in out:
            out.append(text)
    return out[:8]


def _clean_link(url) -> str:
    """http(s) 링크만 저장한다(javascript: 등은 버린다)."""
    text = (url or "").strip()
    if not text:
        return ""
    low = text.lower()
    if not (low.startswith("http://") or low.startswith("https://")):
        return ""
    return text[:300]


def create_marathon(user: dict, title, date_str, distances=None, deadline=None,
                    memo="", url="", share_chat=True):
    """동호회원이 다가오는 대회를 등록한다. 상단 D-day 공지에 자동으로 뜬다."""
    title = (title or "").strip()
    if not title:
        return False, "대회명을 입력해주세요.", None
    try:
        date_iso = logic.parse_date(date_str).isoformat()
    except Exception:
        return False, "대회 날짜를 선택해주세요.", None
    if date_iso < logic.today_kst():
        return False, "지난 날짜는 대회로 등록할 수 없어요.", None
    deadline_iso = ""
    if deadline:
        try:
            deadline_iso = logic.parse_date(deadline).isoformat()
        except Exception:
            deadline_iso = ""
    doc = {
        "title": title[:MAX_MARATHON_TITLE],
        "date": date_iso,
        "distances": _clean_distances(distances),
        "deadline": deadline_iso,
        "memo": (memo or "").strip()[:300],
        "url": _clean_link(url),
        "participants": [],
        "created_by": user["id"],
        "created_by_name": user["nickname"],
        "created_at": _now(),
    }
    res = get_db().marathons.insert_one(doc)
    mid = str(res.inserted_id)
    clear_read_cache()
    if share_chat:
        dist = ", ".join(doc["distances"]) if doc["distances"] else "종목 미정"
        send_message("번개모집톡", user,
                     f"새 대회 — {date_iso[5:]} {title} ({dist})",
                     kind="event", ref_id=mid, award=False)
    return True, "대회를 등록했어요. 상단 D-day 공지에 자동으로 떠요!", mid


@_read_cached()
def list_marathons(include_past: bool = True, limit: int = 100) -> list:
    q = {} if include_past else {"date": {"$gte": logic.today_kst()}}
    return list(get_db().marathons.find(q).sort("date", ASCENDING).limit(limit))


@_read_cached()
def upcoming_marathons(limit: int = 10) -> list:
    """오늘 이후(당일 포함) 대회를 가까운 순으로. 지난 대회는 자동 제외."""
    return list(get_db().marathons.find({"date": {"$gte": logic.today_kst()}})
                .sort("date", ASCENDING).limit(limit))


def get_marathon(marathon_id):
    oid = _oid(marathon_id)
    return get_db().marathons.find_one({"_id": oid}) if oid else None


def update_marathon(marathon_id, user: dict, title=None, date_str=None, distances=None,
                    deadline=None, memo=None, url=None):
    """작성자 본인 또는 관리자만 수정할 수 있다. 넘기지 않은 값은 그대로 둔다."""
    m = get_marathon(marathon_id)
    if not m:
        return False, "대회를 찾을 수 없어요."
    if m.get("created_by") != user["id"] and not user.get("is_admin"):
        return False, "등록한 사람 또는 관리자만 수정할 수 있어요."
    patch = {}
    if title is not None:
        title = (title or "").strip()
        if not title:
            return False, "대회명을 입력해주세요."
        patch["title"] = title[:MAX_MARATHON_TITLE]
    if date_str is not None:
        try:
            date_iso = logic.parse_date(date_str).isoformat()
        except Exception:
            return False, "대회 날짜를 선택해주세요."
        if date_iso < logic.today_kst():
            return False, "지난 날짜로는 바꿀 수 없어요."
        patch["date"] = date_iso
    if distances is not None:
        patch["distances"] = _clean_distances(distances)
    if deadline is not None:
        try:
            patch["deadline"] = logic.parse_date(deadline).isoformat() if deadline else ""
        except Exception:
            patch["deadline"] = ""
    if memo is not None:
        patch["memo"] = (memo or "").strip()[:300]
    if url is not None:
        patch["url"] = _clean_link(url)
    if not patch:
        return False, "바꿀 내용이 없어요."
    patch["updated_at"] = _now()
    get_db().marathons.update_one({"_id": m["_id"]}, {"$set": patch})
    clear_read_cache()
    return True, "대회 정보를 수정했어요."


def delete_marathon(marathon_id, user: dict):
    m = get_marathon(marathon_id)
    if not m:
        return False, "대회를 찾을 수 없어요."
    if m.get("created_by") != user["id"] and not user.get("is_admin"):
        return False, "등록한 사람 또는 관리자만 삭제할 수 있어요."
    get_db().marathons.delete_one({"_id": m["_id"]})
    clear_read_cache()
    return True, "대회를 삭제했어요."


def marathon_joined(marathon: dict, user_id) -> tuple[bool, int]:
    """(내가 참가 표시했는지, 참가자 수)"""
    people = marathon.get("participants") or []
    joined = any(str(p.get("user_id")) == str(user_id) for p in people)
    return joined, len(people)


def toggle_marathon_participant(marathon_id, user: dict):
    """'나도 참가 예정' 체크/해제. (성공, 안내문, 참가중 여부)"""
    m = get_marathon(marathon_id)
    if not m:
        return False, "대회를 찾을 수 없어요.", False
    people = list(m.get("participants") or [])
    mine = [p for p in people if str(p.get("user_id")) == str(user["id"])]
    if mine:
        people = [p for p in people if str(p.get("user_id")) != str(user["id"])]
        joined = False
        msg = "참가 표시를 취소했어요."
    else:
        if len(people) >= MAX_MARATHON_PARTICIPANTS:
            return False, "참가자가 너무 많아요.", False
        people.append({"user_id": user["id"], "nickname": user["nickname"], "joined_at": _now()})
        joined = True
        msg = "참가 예정으로 등록했어요! 함께 달려요 🏁"
    get_db().marathons.update_one({"_id": m["_id"]}, {"$set": {"participants": people}})
    clear_read_cache()
    return True, msg, joined


# ============================================================
# 명예의 전당 — 공식 마라톤 대회 기록 (race_records)
# ============================================================
# 개인 러닝(runs)과는 별도 컬렉션에 쌓는다. 기존 기록·사진·대회 데이터는 건드리지 않고,
# 공식 대회에서 나온 기록만 종목(5k/10k/half/full)별로 모아 1·2·3위를 보여준다.
#   · 회원이 직접 올리면 status="pending" → 운영진(관리자) 확인 후 "approved" → 전당 반영
#   · 관리자가 올리면 바로 "approved"(운영진이 확인한 기록이므로)
#   · 반려는 삭제하지 않고 status="rejected"로 남겨 회원에게 사유를 보여준다.
def _clean_race_name(name) -> str:
    return re.sub(r"\s+", " ", str(name or "").strip())[:MAX_RACE_NAME]


def add_race_record(user: dict, event, race_name, race_date, hours=0, minutes=0, seconds=0,
                    proof_url="", note="", marathon_id="", auto_approve=None):
    """공식 마라톤 대회 기록을 올린다. (성공, 안내문, id)

    auto_approve는 관리자만 쓸 수 있다(일반 회원이 True를 넘겨도 pending으로 저장된다).
    """
    key = logic.hof_event_key(event)
    if not key:
        return False, "종목(5KM · 10KM · Half · Full)을 선택해주세요.", None
    name = _clean_race_name(race_name)
    if not name:
        return False, "대회명을 입력해주세요.", None
    try:
        date_iso = logic.parse_date(race_date).isoformat()
    except Exception:
        return False, "대회 날짜를 선택해주세요.", None
    if date_iso > logic.today_kst():
        return False, "대회 날짜는 오늘 이후로는 등록할 수 없어요.", None
    duration = logic.parse_hms(hours, minutes, seconds)
    problem = logic.record_time_problem(key, duration)
    if problem:
        return False, problem, None
    db = get_db()
    dup = db.race_records.find_one({"user_id": user["id"], "event": key, "race_date": date_iso,
                                    "status": {"$ne": "rejected"}})
    if dup:
        return False, "같은 대회·종목으로 이미 등록한 기록이 있어요. 기존 기록을 수정하거나 삭제해주세요.", None
    is_admin = bool((user or {}).get("is_admin"))
    approved = is_admin if auto_approve is None else (bool(auto_approve) and is_admin)
    doc = {
        "user_id": user["id"], "nickname": user["nickname"],
        "department": user.get("department", ""),
        "event": key, "distance_km": HOF_KM[key], "time_sec": duration,
        "race_name": name, "race_date": date_iso,
        "proof_url": _clean_link(proof_url), "note": (note or "").strip()[:300],
        "marathon_id": str(marathon_id or "")[:40],
        "status": "approved" if approved else "pending",
        "source": "manual",
        "created_at": _now(), "updated_at": _now(),
    }
    if approved:
        doc["approved_by"] = user.get("nickname", "운영진")
        doc["approved_at"] = _now()
    res = db.race_records.insert_one(doc)
    rid = str(res.inserted_id)
    clear_read_cache()
    label = HOF_LABELS[key]
    stamp = logic.fmt_record_time(duration)
    if approved:
        return True, f"{label} {stamp} 공식 기록을 등록했어요! 명예의 전당에 올랐습니다 🏆", rid
    return True, f"{label} {stamp} 기록을 올렸어요. 운영진 확인 후 명예의 전당에 올라가요.", rid


def update_race_record(record_id, user: dict, event=None, race_name=None, race_date=None,
                       hours=None, minutes=None, seconds=None, proof_url=None, note=None):
    """공식 기록 수정. 일반 회원이 수정하면 다시 '확인 중'으로 돌아간다(관리자는 바로 인정)."""
    db = get_db()
    oid = _oid(record_id)
    rec = db.race_records.find_one({"_id": oid}) if oid else None
    if not rec:
        return False, "기록을 찾을 수 없어요."
    is_admin = bool((user or {}).get("is_admin"))
    if rec.get("user_id") != user["id"] and not is_admin:
        return False, "올린 사람 또는 관리자만 수정할 수 있어요."

    patch: dict = {}
    key = logic.hof_event_key(rec.get("event"))
    if event is not None:
        key = logic.hof_event_key(event)
        if not key:
            return False, "종목(5KM · 10KM · Half · Full)을 선택해주세요."
        patch["event"] = key
        patch["distance_km"] = HOF_KM[key]
    if race_name is not None:
        name = _clean_race_name(race_name)
        if not name:
            return False, "대회명을 입력해주세요."
        patch["race_name"] = name
    if race_date is not None:
        try:
            date_iso = logic.parse_date(race_date).isoformat()
        except Exception:
            return False, "대회 날짜를 선택해주세요."
        if date_iso > logic.today_kst():
            return False, "대회 날짜는 오늘 이후로는 등록할 수 없어요."
        patch["race_date"] = date_iso
    if hours is not None or minutes is not None or seconds is not None:
        patch["time_sec"] = logic.parse_hms(hours or 0, minutes or 0, seconds or 0)
    problem = logic.record_time_problem(key, patch.get("time_sec", rec.get("time_sec")))
    if problem:
        return False, problem
    if proof_url is not None:
        patch["proof_url"] = _clean_link(proof_url)
    if note is not None:
        patch["note"] = str(note).strip()[:300]
    if not patch:
        return False, "바꿀 내용이 없어요."

    dup = db.race_records.find_one({
        "user_id": rec.get("user_id"), "event": patch.get("event", key),
        "race_date": patch.get("race_date", rec.get("race_date")),
        "_id": {"$ne": rec["_id"]}, "status": {"$ne": "rejected"},
    })
    if dup:
        return False, "같은 대회·종목으로 이미 등록한 기록이 있어요."

    if is_admin:
        patch.update({"status": "approved", "approved_by": user.get("nickname", "운영진"),
                      "approved_at": _now()})
        db.race_records.update_one({"_id": rec["_id"]}, {"$unset": {"reject_reason": ""}})
    else:
        patch["status"] = "pending"
        db.race_records.update_one({"_id": rec["_id"]}, {"$unset": {
            "approved_by": "", "approved_at": "", "reject_reason": ""}})
    patch["updated_at"] = _now()
    db.race_records.update_one({"_id": rec["_id"]}, {"$set": patch})
    clear_read_cache()
    if is_admin:
        return True, "공식 기록을 수정했어요."
    return True, "수정했어요. 운영진 확인 후 다시 명예의 전당에 반영돼요."


def delete_race_record(record_id, user: dict):
    """공식 기록 삭제(올린 사람 본인 또는 관리자)."""
    db = get_db()
    oid = _oid(record_id)
    rec = db.race_records.find_one({"_id": oid}) if oid else None
    if not rec:
        return False, "기록을 찾을 수 없어요."
    if rec.get("user_id") != user["id"] and not (user or {}).get("is_admin"):
        return False, "올린 사람 또는 관리자만 삭제할 수 있어요."
    db.race_records.delete_one({"_id": rec["_id"]})
    clear_read_cache()
    return True, "공식 기록을 삭제했어요."


def approve_race_record(record_id, admin: dict):
    """관리자가 '확인 중' 기록을 승인해 명예의 전당에 올린다."""
    if not (admin or {}).get("is_admin"):
        return False, "관리자만 승인할 수 있어요."
    db = get_db()
    oid = _oid(record_id)
    rec = db.race_records.find_one({"_id": oid}) if oid else None
    if not rec:
        return False, "기록을 찾을 수 없어요."
    if rec.get("status") == "approved":
        return True, "이미 명예의 전당에 올라간 기록이에요."
    db.race_records.update_one({"_id": rec["_id"]}, {
        "$set": {"status": "approved", "approved_by": admin.get("nickname", "운영진"),
                 "approved_at": _now(), "updated_at": _now()},
        "$unset": {"reject_reason": ""},
    })
    clear_read_cache()
    label = HOF_LABELS.get(logic.hof_event_key(rec.get("event")) or "", "")
    return True, (f"{rec.get('nickname', '회원')}님의 {label} "
                  f"{logic.fmt_record_time(rec.get('time_sec'))} 기록을 승인했어요.")


def reject_race_record(record_id, admin: dict, reason: str = ""):
    """관리자가 기록을 반려한다(기록은 남겨 회원에게 사유를 보여준다)."""
    if not (admin or {}).get("is_admin"):
        return False, "관리자만 반려할 수 있어요."
    db = get_db()
    oid = _oid(record_id)
    rec = db.race_records.find_one({"_id": oid}) if oid else None
    if not rec:
        return False, "기록을 찾을 수 없어요."
    db.race_records.update_one({"_id": rec["_id"]}, {"$set": {
        "status": "rejected", "reject_reason": str(reason or "").strip()[:200],
        "rejected_by": admin.get("nickname", "운영진"), "updated_at": _now(),
    }})
    clear_read_cache()
    return True, f"{rec.get('nickname', '회원')}님의 기록을 반려했어요."


@_read_cached()
def list_race_records(status: Optional[str] = None, event=None, limit: int = 500) -> list:
    """공식 대회 기록 목록. status/event를 주면 그 값으로만 거른다."""
    query: dict = {}
    if status:
        query["status"] = status
    if event:
        key = logic.hof_event_key(event)
        if not key:
            return []
        query["event"] = key
    return list(get_db().race_records.find(query)
                .sort([("race_date", DESCENDING), ("time_sec", ASCENDING)])
                .limit(max(1, int(limit))))


@_read_cached()
def hall_of_fame(top: int = 3) -> dict:
    """종목별 1·2·3위(승인된 공식 기록만, 한 사람은 최고 기록 하나)."""
    return logic.hof_board(list_race_records(status="approved"), top=top)


@_read_cached()
def hall_of_fame_counts() -> dict:
    """종목별 공식 기록 보유 인원."""
    return logic.hof_participant_count(list_race_records(status="approved"))


@_read_cached()
def my_race_records(user_id) -> list:
    return list(get_db().race_records.find({"user_id": str(user_id)})
                .sort([("race_date", DESCENDING), ("created_at", DESCENDING)]))


@_read_cached()
def pending_race_records(limit: int = 60) -> list:
    """운영진 확인을 기다리는 공식 기록(오래된 신청부터)."""
    return list(get_db().race_records.find({"status": "pending"})
                .sort("created_at", ASCENDING).limit(max(1, int(limit))))


def pending_race_record_count() -> int:
    return get_db().race_records.count_documents({"status": "pending"})


# ---- 기존 데이터 호환: runs 안에 '공식 대회' 표시가 있는 기록을 전당으로 옮긴다
def legacy_official_runs(limit: int = 500) -> list:
    """runs 컬렉션에서 공식 대회 표시(official/race_name 등)가 있는 기록을 찾는다."""
    query = {"$or": [{"official": True}, {"is_official": True}, {"official_record": True},
                      {"race_name": {"$exists": True, "$nin": ["", None]}}]}
    return list(get_db().runs.find(query).sort("date", ASCENDING).limit(max(1, int(limit))))


def import_legacy_official_records(admin: dict, dry_run: bool = True) -> dict:
    """기존 러닝 기록 중 공식 대회 표시가 있는 것을 명예의 전당으로 옮긴다(중복은 건너뜀).

    dry_run=True면 무엇이 옮겨질지만 계산한다(저장 없음).
    """
    if not (admin or {}).get("is_admin"):
        return {"ok": False, "error": "관리자만 실행할 수 있어요.", "rows": []}
    found = legacy_official_runs()
    rows, imported, skipped = [], 0, 0
    db = get_db()
    for run in found:
        event = (logic.hof_event_key(run.get("event") or run.get("distance_type")
                                     or run.get("race_event"))
                 or logic.hof_event_from_km(run.get("distance_km")))
        name = _clean_race_name(run.get("race_name") or run.get("race")
                                or run.get("course") or "공식 대회")
        date_iso = str(run.get("date") or "")[:10]
        duration = int(run.get("duration_sec") or 0)
        label = HOF_LABELS.get(event or "", "?")
        row = {"nickname": str(run.get("nickname") or "회원"), "event": label,
               "time": logic.fmt_record_time(duration), "race_name": name, "race_date": date_iso,
               "status": "가져올 예정"}
        rows.append(row)
        if not event or logic.record_time_problem(event, duration):
            row["status"] = "건너뜀(종목·기록 확인 필요)"
            skipped += 1
            continue
        source = f"legacy_run:{run.get('_id')}"
        if db.race_records.find_one({"source": source}) or db.race_records.find_one({
                "user_id": str(run.get("user_id")), "event": event, "race_date": date_iso,
                "time_sec": duration}):
            row["status"] = "이미 있음"
            skipped += 1
            continue
        if dry_run:
            continue
        db.race_records.insert_one({
            "user_id": str(run.get("user_id")), "nickname": str(run.get("nickname") or "회원"),
            "department": str(run.get("department") or ""),
            "event": event, "distance_km": HOF_KM[event], "time_sec": duration,
            "race_name": name, "race_date": date_iso, "proof_url": "",
            "note": "기존 러닝 기록에서 가져옴", "marathon_id": "",
            "status": "approved", "source": source,
            "approved_by": admin.get("nickname", "운영진"), "approved_at": _now(),
            "created_at": _now(), "updated_at": _now(),
        })
        row["status"] = "가져옴"
        imported += 1
    if not dry_run:
        clear_read_cache()
    return {"ok": True, "found": len(found), "imported": imported, "skipped": skipped,
            "dry_run": dry_run, "rows": rows}


def mark_help_seen(user_id):
    """첫 로그인 웰컴 배너를 닫았음을 기록한다(다시 뜨지 않게)."""
    oid = _oid(user_id)
    if not oid:
        return False
    get_db().users.update_one({"_id": oid}, {"$set": {"help_seen_at": _now()}})
    clear_read_cache()
    return True


def help_seen(user_id, user: Optional[dict] = None) -> bool:
    doc = user if isinstance(user, dict) and "_id" in user else get_user_by_id(user_id)
    return bool(doc and doc.get("help_seen_at"))


# ============================================================
# 톡방
# ============================================================
def send_message(room, user: dict, text, kind="text", ref_id="", award=True):
    room = room if room in CHAT_ROOMS else "전체톡"
    text = (text or "").strip()
    if not text and kind == "text":
        return False, "메시지를 입력해주세요."
    doc = {
        "room": room, "user_id": user["id"], "nickname": user["nickname"],
        "department": user["department"], "text": text[:1000], "kind": kind,
        "ref_id": str(ref_id or ""), "created_at": _now(),
    }
    res = get_db().messages.insert_one(doc)
    clear_read_cache()
    if award:
        _add_exp_capped(user["id"], 2, 1, kind="chat", dedupe=f"chat:{res.inserted_id}")
    return True, ""


def list_messages(room, limit: int = 80) -> list:
    docs = list(get_db().messages.find({"room": room}).sort("created_at", DESCENDING).limit(limit))
    docs.reverse()
    return docs


def list_recent_messages(room: Optional[str] = None, limit: int = 60) -> list:
    """관리자용: 방을 지정하지 않으면 모든 톡방의 최근 메시지를 시간순으로 돌려준다."""
    return _recent_messages_cached(room or "", limit)


@_read_cached(ttl=30)
def _recent_messages_cached(room: str, limit: int) -> list:
    query = {"room": room} if room and room in CHAT_ROOMS else {}
    docs = list(get_db().messages.find(query).sort("created_at", DESCENDING).limit(limit))
    docs.reverse()
    return docs


def delete_message(msg_id, user: dict):
    oid = _oid(msg_id)
    doc = get_db().messages.find_one({"_id": oid}) if oid else None
    if not doc:
        return False, "메시지를 찾을 수 없어요."
    if doc["user_id"] != user["id"] and not user.get("is_admin"):
        return False, "내 메시지만 삭제할 수 있어요."
    get_db().messages.delete_one({"_id": oid})
    _revoke_exp(doc.get("user_id"), f"chat:{oid}")
    clear_read_cache()
    if doc["user_id"] != user["id"]:
        return True, f'{doc.get("nickname", "회원")}님의 메시지를 삭제했어요. (관리자 권한)'
    return True, "메시지를 삭제했어요."


@_read_cached(DAY_CACHE_TTL)
def chat_count(user_id) -> int:
    return get_db().messages.count_documents({"user_id": str(user_id)})


# ============================================================
# 대나무숲 & 익명 칭찬
# ============================================================
def _anon_alias(user_id, date_str) -> str:
    h = sum(ord(c) for c in f"{user_id}:{date_str}")
    return f"익명{10 + h % 89}"


def add_bamboo(user: dict, text: str):
    text = (text or "").strip()
    if len(text) < 2:
        return False, "두 글자 이상 적어주세요."
    today = logic.today_kst()
    doc = {
        "author_id": user["id"],  # 화면에는 절대 노출하지 않음(삭제 권한 판정용)
        "alias": _anon_alias(user["id"], today),
        "text": text[:1000], "likes": [], "comments": [], "created_at": _now(),
    }
    res = get_db().bamboo.insert_one(doc)
    clear_read_cache()
    awarded, _lv = _add_exp_capped(user["id"], 10, 5, kind="bamboo", dedupe=f"bamboo:{res.inserted_id}")
    return True, ("대나무숲에 남겼어요. +10 EXP" if awarded
                  else "대나무숲에 남겼어요. (오늘 대나무숲 EXP 한도 도달)")


@_read_cached()
def list_bamboo(limit: int = 50) -> list:
    return list(get_db().bamboo.find().sort("created_at", DESCENDING).limit(limit))


def toggle_bamboo_like(bamboo_id, user_id):
    oid = _oid(bamboo_id)
    doc = get_db().bamboo.find_one({"_id": oid}, {"likes": 1}) if oid else None
    if not doc:
        return False, 0
    likes = doc.get("likes", [])
    uid = str(user_id)
    if uid in likes:
        get_db().bamboo.update_one({"_id": oid}, {"$pull": {"likes": uid}})
        clear_read_cache()
        return False, len(likes) - 1
    get_db().bamboo.update_one({"_id": oid}, {"$addToSet": {"likes": uid}})
    clear_read_cache()
    return True, len(likes) + 1


def add_bamboo_comment(bamboo_id, user: dict, text: str, anonymous: bool = True):
    text = (text or "").strip()
    if not text:
        return False, "댓글을 입력해주세요."
    oid = _oid(bamboo_id)
    name = _anon_alias(user["id"], logic.today_kst()) if anonymous else user["nickname"]
    comment = {"_id": ObjectId(), "user_id": user["id"], "nickname": name, "text": text[:300],
               "created_at": _now()}
    res = get_db().bamboo.update_one({"_id": oid}, {"$push": {"comments": comment}})
    if not res.modified_count:
        return False, "글을 찾을 수 없어요."
    clear_read_cache()
    awarded, _lv = _add_exp_capped(user["id"], 5, 2, kind="comment",
                                   dedupe=f"bcomment:{comment['_id']}")
    return True, ("댓글을 남겼어요. +5 EXP" if awarded else "댓글을 남겼어요. (오늘 댓글 EXP 한도 도달)")


def delete_bamboo(bamboo_id, user: dict):
    oid = _oid(bamboo_id)
    doc = get_db().bamboo.find_one({"_id": oid}) if oid else None
    if not doc:
        return False, "글을 찾을 수 없어요."
    if doc.get("author_id") != user["id"] and not user.get("is_admin"):
        return False, "내 글 또는 관리자만 삭제할 수 있어요."
    get_db().bamboo.delete_one({"_id": oid})
    _revoke_exp(doc.get("author_id"), f"bamboo:{oid}")
    for c in doc.get("comments") or []:
        _revoke_exp(c.get("user_id"), f"bcomment:{c.get('_id')}")
    clear_read_cache()
    return True, "글을 삭제했어요."


def delete_bamboo_comment(bamboo_id, comment_id, user: dict):
    """대나무숲 댓글 삭제(댓글 작성자 또는 관리자). 댓글 EXP도 회수한다."""
    oid = _oid(bamboo_id)
    cid = _oid(comment_id)
    doc = get_db().bamboo.find_one({"_id": oid}) if oid else None
    if not doc:
        return False, "글을 찾을 수 없어요."
    comment = next((c for c in (doc.get("comments") or []) if str(c.get("_id")) == str(cid)), None)
    if not comment:
        return False, "댓글을 찾을 수 없어요."
    if comment.get("user_id") != user["id"] and not user.get("is_admin"):
        return False, "내 댓글 또는 관리자만 삭제할 수 있어요."
    get_db().bamboo.update_one({"_id": oid}, {"$pull": {"comments": {"_id": cid}}})
    _revoke_exp(comment.get("user_id"), f"bcomment:{cid}")
    clear_read_cache()
    return True, "댓글을 삭제했어요."


def send_praise(from_user: dict, to_user_id, text: str):
    text = (text or "").strip()
    if len(text) < 2:
        return False, "칭찬 내용을 두 글자 이상 적어주세요."
    target = get_user_by_id(to_user_id)
    if not target:
        return False, "받는 사람을 찾을 수 없어요."
    if str(target["_id"]) == from_user["id"]:
        return False, "자기 자신에게는 보낼 수 없어요."
    doc = {
        "from_id": from_user["id"], "to_id": str(target["_id"]),
        "to_nickname": target["nickname"], "text": text[:500],
        "created_at": _now(), "read_at": None,
    }
    res = get_db().praise.insert_one(doc)
    clear_read_cache()
    add_exp(from_user["id"], 15, 10, kind="praise_send", dedupe=f"praise_send:{res.inserted_id}")
    add_exp(str(target["_id"]), 10, 5, kind="praise_recv", dedupe=f"praise_recv:{res.inserted_id}")
    return True, f"{target['nickname']}님에게 익명 칭찬을 보냈어요. +15 EXP"


@_read_cached()
def praise_inbox(user_id, limit: int = 30) -> list:
    return list(get_db().praise.find({"to_id": str(user_id)}).sort("created_at", DESCENDING).limit(limit))


@_read_cached()
def praise_unread_count(user_id) -> int:
    return get_db().praise.count_documents({"to_id": str(user_id), "read_at": None})


def mark_praise_read(user_id):
    get_db().praise.update_many({"to_id": str(user_id), "read_at": None},
                                {"$set": {"read_at": _now()}})
    clear_read_cache()


@_read_cached()
def praise_sent_count(user_id) -> int:
    return get_db().praise.count_documents({"from_id": str(user_id)})


# ============================================================
# 신고 / 공지
# ============================================================
def add_report(reporter: dict, target_type: str, target_id: str, reason: str):
    get_db().reports.insert_one({
        "reporter_id": reporter["id"], "reporter_nickname": reporter["nickname"],
        "target_type": target_type, "target_id": str(target_id),
        "reason": (reason or "").strip()[:300], "status": "접수", "created_at": _now(),
    })
    clear_read_cache()
    return True, "신고가 접수됐어요. 운영진이 확인할게요."


@_read_cached(ttl=30)
def list_reports(limit: int = 100) -> list:
    return list(get_db().reports.find().sort("created_at", DESCENDING).limit(limit))


def resolve_report(report_id):
    get_db().reports.update_one({"_id": _oid(report_id)}, {"$set": {"status": "처리완료"}})
    clear_read_cache()


def add_notice(user: dict, title: str, body: str, pinned: bool = False):
    title = (title or "").strip()
    if not title:
        return False, "공지 제목을 입력해주세요."
    get_db().notices.insert_one({
        "title": title[:80], "body": (body or "").strip()[:2000],
        "pinned": bool(pinned), "created_by": user["id"], "created_by_name": user["nickname"],
        "created_at": _now(),
    })
    clear_read_cache()
    return True, "공지를 등록했어요."


@_read_cached()
def list_notices(limit: int = 20) -> list:
    docs = list(get_db().notices.find().sort("created_at", DESCENDING).limit(limit))
    docs.sort(key=lambda d: (not d.get("pinned"), -d["created_at"].timestamp()))
    return docs


def delete_notice(notice_id):
    get_db().notices.delete_one({"_id": _oid(notice_id)})
    clear_read_cache()


# ============================================================
# 라이벌 대결
# ============================================================
def pick_rival(challenger: dict, target_id, immediate: bool = False):
    target = get_user_by_id(target_id)
    if not target:
        return False, "상대를 찾을 수 없어요."
    if str(target["_id"]) == challenger["id"]:
        return False, "자기 자신과는 대결할 수 없어요."
    week = logic.week_key()
    existing = get_db().rivals.find_one({
        "week": week,
        "$or": [
            {"a_id": challenger["id"], "b_id": str(target["_id"]), "status": {"$in": ["진행중", "수락대기"]}},
            {"a_id": str(target["_id"]), "b_id": challenger["id"], "status": {"$in": ["진행중", "수락대기"]}},
        ],
    })
    if existing:
        return False, "이번 주에 이미 이 상대와 대결 중이에요."
    doc = {
        "week": week, "a_id": challenger["id"], "a_name": challenger["nickname"],
        "b_id": str(target["_id"]), "b_name": target["nickname"],
        "status": "진행중" if immediate else "수락대기",
        "created_at": _now(), "accepted_at": _now() if immediate else None,
        "settled": False,
    }
    res = get_db().rivals.insert_one(doc)
    clear_read_cache()
    send_message("전체톡", challenger,
                 f"⚔️ 라이벌 대결 신청! {target['nickname']}님, 이번 주({logic.week_label()}) 누적 거리로 붙어봐요!"
                 if not immediate else
                 f"⚔️ 라이벌 즉시 매칭! {challenger['nickname']} vs {target['nickname']} — 이번 주 승부 시작!",
                 kind="rival", ref_id=str(res.inserted_id), award=False)
    return True, ("즉시 매칭 완료! 이번 주 승부가 시작됐어요." if immediate
                  else "대결 신청을 보냈어요. 상대가 수락하면 시작!")


def respond_rival(rival_id, user: dict, accept: bool):
    oid = _oid(rival_id)
    doc = get_db().rivals.find_one({"_id": oid}) if oid else None
    if not doc:
        return False, "대결 신청을 찾을 수 없어요."
    if doc["b_id"] != user["id"]:
        return False, "내가 받은 신청만 응답할 수 있어요."
    if doc["status"] != "수락대기":
        return False, "이미 처리된 신청이에요."
    get_db().rivals.update_one({"_id": oid}, {"$set": {
        "status": "진행중" if accept else "거절",
        "accepted_at": _now() if accept else None,
    }})
    clear_read_cache()
    if accept:
        send_message("전체톡", user, f"⚔️ 라이벌 매칭 성사! {doc['a_name']} vs {doc['b_name']} — 이번 주 누가 이길까요?",
                     kind="rival", ref_id=str(rival_id), award=False)
    return True, ("수락했어요! 이번 주 승부 시작." if accept else "신청을 거절했어요.")


@_read_cached()
def rival_week_stats(user_id, week: Optional[str] = None) -> dict:
    monday = logic.parse_date(week or logic.week_key())
    sunday = (monday + timedelta(days=6)).isoformat()
    runs = list(get_db().runs.find({"user_id": str(user_id),
                                    "date": {"$gte": monday.isoformat(), "$lte": sunday}}))
    km = sum(logic.to_float(r.get("distance_km"), 0) or 0 for r in runs)
    # 페이스 타이브레이크는 1km 이상 기록만 (0.1km 스프린트로 이기는 것 방지)
    paces = [r["pace_sec"] for r in runs
             if r.get("pace_sec") and (logic.to_float(r.get("distance_km"), 0) or 0) >= 1]
    return {"km": round(km, 1), "runs": len(runs), "best_pace": min(paces) if paces else None}


@_read_cached()
def my_rivals(user_id, week: Optional[str] = None) -> list:
    """내가 참여한 이번 주 라이벌(수락대기 포함), 상대 정보·주간 기록 포함."""
    week = week or logic.week_key()
    docs = list(get_db().rivals.find({"week": week, "$or": [{"a_id": str(user_id)}, {"b_id": str(user_id)}]}))
    out = []
    for d in docs:
        other_id = d["b_id"] if d["a_id"] == str(user_id) else d["a_id"]
        other = get_user_by_id(other_id) or {}
        my = rival_week_stats(user_id, week)
        op = rival_week_stats(other_id, week)
        out.append({
            "doc": d, "other_id": other_id, "other_nickname": other.get("nickname", d.get("b_name", "?")),
            "other_dept": other.get("department", "기타"),
            "mine": my, "other": op,
            "result": logic.rival_result(my["km"], my["best_pace"], op["km"], op["best_pace"]),
            "is_challenger": d["a_id"] == str(user_id),
        })
    return out


def settle_past_rivals():
    """지난 주에 끝난 대결을 자동 정산해 전적(rival_history)에 남긴다."""
    current_week = logic.week_key()
    changed = False
    # 지난 주에 수락되지 않은 신청은 만료
    expired = get_db().rivals.update_many(
        {"week": {"$lt": current_week}, "status": "수락대기"},
        {"$set": {"status": "만료"}},
    )
    changed = changed or bool(expired.modified_count)
    docs = list(get_db().rivals.find({"settled": False, "week": {"$lt": current_week},
                                      "status": "진행중"}))
    for d in docs:
        a = rival_week_stats(d["a_id"], d["week"])
        b = rival_week_stats(d["b_id"], d["week"])
        result_a = logic.rival_result(a["km"], a["best_pace"], b["km"], b["best_pace"])
        winner = "a" if result_a == "win" else ("b" if result_a == "lose" else "draw")
        history = {
            "week": d["week"], "a_id": d["a_id"], "a_name": d["a_name"],
            "b_id": d["b_id"], "b_name": d["b_name"],
            "a_km": a["km"], "b_km": b["km"],
            "a_pace": a["best_pace"], "b_pace": b["best_pace"],
            "winner": winner, "settled_at": _now(), "rival_id": str(d["_id"]),
        }
        get_db().rival_history.insert_one(history)
        get_db().rivals.update_one({"_id": d["_id"]}, {"$set": {"settled": True, "winner": winner}})
        changed = True
        if winner == "a":
            add_exp(d["a_id"], 50, 20, kind="rival_win", dedupe=f"rival:{d['_id']}:win")
        elif winner == "b":
            add_exp(d["b_id"], 50, 20, kind="rival_win", dedupe=f"rival:{d['_id']}:win")
        else:
            add_exp(d["a_id"], 20, 5, kind="rival_draw", dedupe=f"rival:{d['_id']}:draw")
            add_exp(d["b_id"], 20, 5, kind="rival_draw", dedupe=f"rival:{d['_id']}:draw")
    if changed:
        clear_read_cache()


def force_rival_match(rival_id, user: dict):
    """(챌린저가) 수락 대기 중인 신청을 즉시 매칭으로 바꾼다. 본인 신청만 바꿀 수 있다."""
    oid = _oid(rival_id)
    doc = get_db().rivals.find_one({"_id": oid}) if oid else None
    if not doc:
        return False, "대결 신청을 찾을 수 없어요."
    if doc.get("a_id") != user["id"] and not user.get("is_admin"):
        return False, "내가 신청한 대결만 즉시 매칭할 수 있어요."
    if doc.get("status") != "수락대기":
        return False, "이미 처리된 신청이에요."
    get_db().rivals.update_one({"_id": oid}, {"$set": {"status": "진행중", "accepted_at": _now()}})
    clear_read_cache()
    return True, "즉시 매칭! 이번 주 승부가 시작됐어요."


@_read_cached()
def rival_history(user_id, limit: int = 30) -> list:
    docs = list(get_db().rival_history.find({"$or": [{"a_id": str(user_id)}, {"b_id": str(user_id)}]})
                .sort("settled_at", DESCENDING).limit(limit))
    out = []
    for d in docs:
        i_am_a = d["a_id"] == str(user_id)
        my_km, op_km = (d["a_km"], d["b_km"]) if i_am_a else (d["b_km"], d["a_km"])
        my_pace, op_pace = (d["a_pace"], d["b_pace"]) if i_am_a else (d["b_pace"], d["a_pace"])
        won = (d["winner"] == "a" and i_am_a) or (d["winner"] == "b" and not i_am_a)
        result = "win" if won else ("draw" if d["winner"] == "draw" else "lose")
        out.append({
            "week": d["week"], "opponent": d["b_name"] if i_am_a else d["a_name"],
            "my_km": my_km, "op_km": op_km, "my_pace": my_pace, "op_pace": op_pace,
            "result": result,
        })
    return out


@_read_cached()
def rival_record(user_id) -> dict:
    docs = list(get_db().rival_history.find({"$or": [{"a_id": str(user_id)}, {"b_id": str(user_id)}]}))
    w = l = d = 0
    for rec in docs:
        i_am_a = rec["a_id"] == str(user_id)
        if rec["winner"] == "draw":
            d += 1
        elif (rec["winner"] == "a" and i_am_a) or (rec["winner"] == "b" and not i_am_a):
            w += 1
        else:
            l += 1
    return {"win": w, "lose": l, "draw": d, "total": len(docs)}


@_read_cached()
def rival_wins(user_id) -> int:
    return rival_record(user_id)["win"]


@_read_cached()
def pending_rival_requests(user_id) -> list:
    return list(get_db().rivals.find({"b_id": str(user_id), "status": "수락대기"}))


# ============================================================
# 뱃지 / 종합 통계
# ============================================================
@_read_cached()
def owned_badge_ids(user_id) -> set:
    return {b["badge_id"] for b in get_db().badges.find({"user_id": str(user_id)}, {"badge_id": 1})}


@_read_cached()
def badge_list(user_id) -> list:
    """전체 뱃지 도감(획득 여부·획득일 포함)."""
    owned = {b["badge_id"]: b for b in get_db().badges.find({"user_id": str(user_id)})}
    out = []
    for badge in BADGE_BY_ID.values():
        out.append({**badge, "owned": badge["id"] in owned,
                    "earned_at": owned.get(badge["id"], {}).get("earned_at")})
    return out


def evaluate_user_badges(user: dict) -> list:
    """통계를 계산해 새로 얻은 뱃지를 저장하고 목록을 돌려준다."""
    uid = str(user.get("id") or user.get("_id"))
    stats = compute_user_stats(user)
    owned = owned_badge_ids(uid)
    gained = logic.evaluate_badges(stats, owned)
    for badge in gained:
        try:
            get_db().badges.insert_one({
                "user_id": uid, "badge_id": badge["id"], "earned_at": _now(),
            })
        except DuplicateKeyError:
            pass
    if gained:
        clear_read_cache()
    return gained


def compute_user_stats(user: dict) -> dict:
    """종합 통계(랭킹·뱃지·성장 화면 공용). 무거운 집계라 (회원, EXP) 기준으로 캐싱한다."""
    uid = str(user.get("id") or user.get("_id"))
    return _compute_user_stats_cached(uid, int(user.get("exp", 0) or 0),
                                      int(user.get("join_order", 999) or 999))


@_read_cached()
def _compute_user_stats_cached(uid: str, exp: int, join_order: int) -> dict:
    db = get_db()
    runs = [r for r in runs_snapshot() if r.get("user_id") == uid]
    total_km = sum(logic.to_float(r.get("distance_km"), 0) or 0 for r in runs)
    longest = max([logic.to_float(r.get("distance_km"), 0) or 0 for r in runs] + [0])
    paces = [r["pace_sec"] for r in runs if r.get("pace_sec") and (logic.to_float(r.get("distance_km")) or 0) >= 1]
    dawn = night = weekend = 0
    for r in runs:
        hh = logic.to_int((r.get("run_time") or "00:00")[:2], 0) or 0
        if 4 <= hh < 7:
            dawn += 1
        if hh >= 20:
            night += 1
        try:
            if logic.parse_date(r["date"]).weekday() >= 5:
                weekend += 1
        except Exception:
            pass
    attendance_dates = [a["date"] for a in db.attendance.find({"user_id": uid}, {"date": 1})]
    dates = set(r["date"] for r in runs) | set(attendance_dates)
    attendance_count_ = len(attendance_dates)
    comment_count = 0
    for p in db.photos.find({"comments.user_id": uid}, {"comments": 1}):
        comment_count += sum(1 for c in p.get("comments", []) if c.get("user_id") == uid)
    for b in db.bamboo.find({"comments.user_id": uid}, {"comments": 1}):
        comment_count += sum(1 for c in b.get("comments", []) if c.get("user_id") == uid)
    photo_count = db.photos.count_documents({"user_id": uid})
    # 보낸/받은 칭찬은 한 번의 조회로 함께 센다
    praise_sent = praise_received = 0
    for p in db.praise.find({"$or": [{"from_id": uid}, {"to_id": uid}]}, {"from_id": 1, "to_id": 1}):
        if p.get("from_id") == uid:
            praise_sent += 1
        if p.get("to_id") == uid:
            praise_received += 1
    chat_count_ = db.messages.count_documents({"user_id": uid})
    vote_count = db.votes.count_documents({"user_id": uid})
    level = logic.level_info(exp)["level"]
    return {
        "total_km": round(total_km, 1),
        "run_count": len(runs),
        "longest_km": round(longest, 3),
        "best_pace_sec": min(paces) if paces else None,
        "max_streak": logic.max_streak(dates),
        "current_streak": logic.streak_from_dates([r["date"] for r in runs]),
        "dawn_runs": dawn,
        "night_runs": night,
        "weekend_runs": weekend,
        "record_days": len(dates),
        "attendance_count": attendance_count_,
        "mission_done": mission_done_count(uid),
        "rival_wins": rival_wins(uid),
        "photo_count": photo_count,
        "praise_sent": praise_sent,
        "praise_received": praise_received,
        "chat_count": chat_count_,
        "vote_count": vote_count,
        "comment_count": comment_count,
        "meet_attended": meet_attended_count(uid),
        "perfect_month": 1 if perfect_month_attendance(uid) else 0,
        "level": level,
        "join_order": join_order,
        "allrounder": 1 if (photo_count and chat_count_ and praise_sent and vote_count) else 0,
    }


@_read_cached()
def growth_series(user_id, days: int = 30) -> list:
    """최근 N일 일별 EXP 획득량 (성장 그래프용)."""
    start = (logic.now_kst().date() - timedelta(days=days - 1))
    buckets = {}
    for e in get_db().exp_log.find({"user_id": str(user_id),
                                    "created_at": {"$gte": datetime.fromisoformat(start.isoformat() + "T00:00:00")}}):
        key = e["created_at"].date().isoformat()
        buckets[key] = buckets.get(key, 0) + (e.get("exp", 0) or 0)
    return [{"date": (start + timedelta(days=i)).isoformat(),
             "exp": buckets.get((start + timedelta(days=i)).isoformat(), 0)} for i in range(days)]


# ============================================================
# 홈 요약
# ============================================================
@_read_cached()
def club_summary() -> dict:
    db = get_db()
    month = logic.month_key()
    km_map = month_km_by_user(month)
    total_month = sum(km_map.values())
    challenge = get_challenge()
    members = db.users.count_documents({})
    return {
        "members": members,
        "active": active_user_count(),
        "month": month,
        "total_month_km": round(total_month, 1),
        "challenge": challenge,
        "challenge_progress": logic.challenge_progress(total_month, challenge["target_km"]),
        "depts": dept_month_stats(month),
        "mvp": weekly_mvp(),
        "run_count_month": db.runs.count_documents({"date": {"$regex": f"^{month}"}}),
    }


@_read_cached()
def recent_activity(limit: int = 8) -> list:
    """홈 피드: 최근 러닝 + 일정 + 칭찬을 시간순으로."""
    items = []
    for r in get_db().runs.find().sort("created_at", DESCENDING).limit(limit):
        items.append({"type": "run", "nickname": r["nickname"], "at": r["created_at"],
                      "text": f"{logic.fmt_km(r['distance_km'])}km · {logic.fmt_pace(r.get('pace_sec'))}/km",
                      "date": r["date"]})
    for e in get_db().events.find().sort("created_at", DESCENDING).limit(3):
        items.append({"type": "event", "nickname": e.get("created_by_name", ""), "at": e["created_at"],
                      "text": f"{e['type']} '{e['title']}' 등록", "date": e["date"]})
    items.sort(key=lambda x: x["at"], reverse=True)
    return items[:limit]


# ============================================================
# RunEveryDay v3.0.0 — 러닝 지도 · 코스 공유 · 피드 응원 · 오픈 레이스 · 목표 대회
# ============================================================
MAX_ROUTE_POINTS = 600


def _clean_route_points(points) -> list:
    """GPX/지도에서 온 좌표를 [lat, lon] 목록으로 정리한다(최대 600개)."""
    out = []
    for point in points or []:
        try:
            lat, lon = float(point[0]), float(point[1])
        except (TypeError, ValueError, IndexError):
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            out.append([round(lat, 6), round(lon, 6)])
    if len(out) > MAX_ROUTE_POINTS:
        step = (len(out) - 1) / float(MAX_ROUTE_POINTS - 1)
        out = [out[int(round(i * step))] for i in range(MAX_ROUTE_POINTS)]
    return out


def route_points_of(run: dict) -> list:
    """기록 문서에 저장된 지도 경로(없으면 빈 목록)."""
    return _clean_route_points((run or {}).get("route_points") or [])


# ---------------------------------------------------------------- 피드
@_read_cached()
def feed_runs(limit: int = 30, area: str = "", public_only: bool = False) -> list:
    """전체 러닝 피드 — 최근 기록을 날짜·저장 시각 역순으로."""
    query: dict = {}
    if area:
        query["area"] = area
    if public_only:
        query["public"] = True
    return list(get_db().runs.find(query).sort([("date", DESCENDING), ("created_at", DESCENDING)])
                .limit(max(1, int(limit))))


def get_run(run_id):
    oid = _oid(run_id)
    return get_db().runs.find_one({"_id": oid}) if oid else None


def toggle_run_cheer(run_id, user: dict) -> tuple:
    """기록에 응원(🔥/👍)을 누르거나 취소한다. (ok, msg, 총 응원 수)"""
    oid = _oid(run_id)
    if not oid:
        return False, "기록을 찾을 수 없어요.", 0
    collection = get_db().run_cheers
    existing = collection.find_one({"run_id": str(oid), "user_id": user["id"]})
    if existing:
        collection.delete_one({"_id": existing["_id"]})
        msg = "응원을 취소했어요."
    else:
        try:
            collection.insert_one({"run_id": str(oid), "user_id": user["id"],
                                   "nickname": user.get("nickname", ""), "created_at": _now()})
        except DuplicateKeyError:
            pass
        msg = "응원을 보냈어요! 🔥"
    clear_read_cache()
    return True, msg, collection.count_documents({"run_id": str(oid)})


def run_cheer_counts(run_ids: Iterable[str]) -> dict:
    """{run_id: 응원 수}"""
    ids = [str(i) for i in run_ids]
    if not ids:
        return {}
    rows = get_db().run_cheers.aggregate([
        {"$match": {"run_id": {"$in": ids}}},
        {"$group": {"_id": "$run_id", "n": {"$sum": 1}}},
    ])
    return {row["_id"]: int(row["n"]) for row in rows}


def run_cheers_by(run_ids: Iterable[str], user_id: str) -> set:
    """내가 응원한 기록 id 집합."""
    ids = [str(i) for i in run_ids]
    if not ids:
        return set()
    return {row["run_id"] for row in get_db().run_cheers.find(
        {"run_id": {"$in": ids}, "user_id": str(user_id)}, {"run_id": 1})}


def add_run_comment(run_id, user: dict, text: str) -> tuple:
    text = (text or "").strip()[:300]
    oid = _oid(run_id)
    if not oid:
        return False, "기록을 찾을 수 없어요."
    if not text:
        return False, "댓글 내용을 입력해주세요."
    if not get_db().runs.find_one({"_id": oid}, {"_id": 1}):
        return False, "기록을 찾을 수 없어요."
    get_db().run_comments.insert_one({
        "run_id": str(oid), "user_id": user["id"], "nickname": user.get("nickname", ""),
        "text": text, "created_at": _now(),
    })
    clear_read_cache()
    return True, "댓글을 남겼어요."


def list_run_comments(run_id, limit: int = 30) -> list:
    oid = _oid(run_id)
    if not oid:
        return []
    return list(get_db().run_comments.find({"run_id": str(oid)})
                .sort("created_at", ASCENDING).limit(limit))


def run_comment_counts(run_ids: Iterable[str]) -> dict:
    ids = [str(i) for i in run_ids]
    if not ids:
        return {}
    rows = get_db().run_comments.aggregate([
        {"$match": {"run_id": {"$in": ids}}},
        {"$group": {"_id": "$run_id", "n": {"$sum": 1}}},
    ])
    return {row["_id"]: int(row["n"]) for row in rows}


def delete_run_comment(comment_id, user: dict) -> tuple:
    oid = _oid(comment_id)
    if not oid:
        return False, "댓글을 찾을 수 없어요."
    row = get_db().run_comments.find_one({"_id": oid})
    if not row:
        return False, "댓글을 찾을 수 없어요."
    if row.get("user_id") != user["id"] and not user.get("is_admin"):
        return False, "내 댓글만 삭제할 수 있어요."
    get_db().run_comments.delete_one({"_id": oid})
    clear_read_cache()
    return True, "댓글을 삭제했어요."


@_read_cached()
def runs_with_route(limit: int = 30, public_only: bool = True, user_id: str = "") -> list:
    """지도에 그릴 수 있는(경로가 저장된) 기록만."""
    query: dict = {"route_points": {"$exists": True, "$ne": []}}
    if public_only:
        query["public"] = True
    if user_id:
        query["user_id"] = str(user_id)
    return list(get_db().runs.find(query).sort("date", DESCENDING).limit(max(1, int(limit))))


# ---------------------------------------------------------------- 코스 공유
def create_course(user: dict, name, area="", start_note="", description="", distance_km=None,
                  route_points=None, elevation_gain=0, public=True, run_id="", source="manual"):
    """코스 공유(핀 코스 또는 GPX 경로)."""
    name = (name or "").strip()[:60]
    if not name:
        return False, "코스 이름을 입력해주세요.", None
    points = _clean_route_points(route_points)
    km = logic.to_float(distance_km, 0) or 0
    if points:
        km = km or round(logic.to_float(_route_km(points), 0) or 0, 2)
    if km <= 0:
        return False, "코스 거리(km)를 입력해주세요.", None
    doc = {
        "user_id": user["id"], "nickname": user.get("nickname", ""),
        "name": name, "area": (area or user.get("department") or "")[:20],
        "start_note": (start_note or "").strip()[:120],
        "description": (description or "").strip()[:400],
        "distance_km": round(min(float(km), 300.0), 2),
        "elevation_gain": min(logic.to_int(elevation_gain, 0) or 0, 20000),
        "route_points": points,
        "has_route": bool(points),
        "public": bool(public),
        "run_id": str(run_id or ""),
        "source": "gpx" if source == "gpx" else "manual",
        "likes": [], "created_at": _now(),
    }
    res = get_db().courses.insert_one(doc)
    clear_read_cache()
    return True, f"코스 '{name}'을(를) 공유했어요.", str(res.inserted_id)


def _route_km(points: list) -> float:
    """좌표 목록의 총 거리(km) — GPX를 거치지 않은 핀 코스도 거리 계산에 쓴다."""
    try:
        from utils.gpx import track_distance_km
        return track_distance_km(points)
    except Exception:
        return 0.0


@_read_cached()
def list_courses(public_only: bool = True, area: str = "", user_id: str = "", limit: int = 60) -> list:
    query: dict = {}
    if public_only:
        query["public"] = True
    if area:
        query["area"] = area
    if user_id:
        query["user_id"] = str(user_id)
    return list(get_db().courses.find(query).sort("created_at", DESCENDING).limit(max(1, int(limit))))


def get_course(course_id):
    oid = _oid(course_id)
    return get_db().courses.find_one({"_id": oid}) if oid else None


def toggle_course_like(course_id, user: dict) -> tuple:
    oid = _oid(course_id)
    if not oid:
        return False, "코스를 찾을 수 없어요.", 0
    course = get_db().courses.find_one({"_id": oid})
    if not course:
        return False, "코스를 찾을 수 없어요.", 0
    likes = list(course.get("likes") or [])
    if user["id"] in likes:
        likes.remove(user["id"])
        msg = "좋아요를 취소했어요."
    else:
        likes.append(user["id"])
        msg = "코스에 🔥를 남겼어요!"
    get_db().courses.update_one({"_id": oid}, {"$set": {"likes": likes}})
    clear_read_cache()
    return True, msg, len(likes)


def delete_course(course_id, user: dict) -> tuple:
    oid = _oid(course_id)
    course = get_db().courses.find_one({"_id": oid}) if oid else None
    if not course:
        return False, "코스를 찾을 수 없어요."
    if course.get("user_id") != user["id"] and not user.get("is_admin"):
        return False, "내가 올린 코스만 삭제할 수 있어요."
    get_db().courses.delete_one({"_id": oid})
    clear_read_cache()
    return True, "코스를 삭제했어요."


def course_done_count(user_id, course_name: str) -> int:
    """그 코스로 달린 내 기록 수('이 코스 도전' 진행도)."""
    if not course_name:
        return 0
    return get_db().runs.count_documents({"user_id": str(user_id), "course": course_name})


# ---------------------------------------------------------------- 오픈 레이스 / 챌린지
def create_challenge(user: dict, title: str, type_key: str, starts: str = "", ends: str = "",
                     course_name: str = "", target_km=None) -> tuple:
    """누구나 참가할 수 있는 오픈 레이스/챌린지 방 만들기."""
    meta = CHALLENGE_TYPE_BY_KEY.get(type_key)
    if not meta:
        return False, "챌린지 종류를 골라주세요.", None
    title = (title or "").strip()[:60] or f"{meta['label']} · {logic.week_label()}"
    today = logic.now_kst().date()
    try:
        start_date = logic.parse_date(starts) if starts else today
    except Exception:
        return False, "시작일 형식이 올바르지 않아요.", None
    try:
        end_date = logic.parse_date(ends) if ends else start_date + timedelta(days=meta["days"] - 1)
    except Exception:
        return False, "종료일 형식이 올바르지 않아요.", None
    if end_date < start_date:
        return False, "종료일이 시작일보다 빨라요.", None
    if (end_date - start_date).days > 120:
        return False, "챌린지 기간은 120일 이내로 정해주세요.", None
    if type_key == "course_time" and not (course_name or "").strip():
        return False, "코스 타임어택은 코스 이름이 필요해요.", None
    doc = {
        "title": title, "type": type_key, "label": meta["label"], "emoji": meta["emoji"],
        "starts": start_date.isoformat(), "ends": end_date.isoformat(),
        "course_name": (course_name or "").strip()[:60],
        "target_km": float(target_km) if target_km else 0.0,
        "creator_id": user["id"], "creator_name": user.get("nickname", ""),
        "participants": [user["id"]], "closed": False, "created_at": _now(),
    }
    res = get_db().challenges.insert_one(doc)
    clear_read_cache()
    return True, f"오픈 레이스 '{title}'을(를) 열었어요. 친구들에게 알려보세요!", str(res.inserted_id)


def get_open_challenge(challenge_id):
    """오픈 레이스 한 건(월간 동호회 챌린지 get_challenge 와 다른 함수)."""
    oid = _oid(challenge_id)
    return get_db().challenges.find_one({"_id": oid}) if oid else None


@_read_cached()
def list_challenges(include_closed: bool = True, limit: int = 30, user_id: str = "") -> list:
    today = logic.today_kst()
    query: dict = {}
    if not include_closed:
        query["ends"] = {"$gte": today}
    if user_id:
        query["participants"] = str(user_id)
    return list(get_db().challenges.find(query).sort("created_at", DESCENDING).limit(max(1, int(limit))))


def join_challenge(challenge_id, user: dict) -> tuple:
    oid = _oid(challenge_id)
    ch = get_db().challenges.find_one({"_id": oid}) if oid else None
    if not ch:
        return False, "챌린지를 찾을 수 없어요."
    participants = list(ch.get("participants") or [])
    if user["id"] in participants:
        return False, "이미 참가 중이에요."
    if len(participants) >= CHALLENGE_MAX_PARTICIPANTS:
        return False, "참가 인원이 가득 찼어요."
    if ch.get("closed"):
        return False, "이미 끝난 챌린지예요."
    participants.append(user["id"])
    get_db().challenges.update_one({"_id": oid}, {"$set": {"participants": participants}})
    clear_read_cache()
    return True, f"'{ch['title']}'에 참가했어요! 기록이 자동으로 집계돼요."


def leave_challenge(challenge_id, user: dict) -> tuple:
    oid = _oid(challenge_id)
    ch = get_db().challenges.find_one({"_id": oid}) if oid else None
    if not ch:
        return False, "챌린지를 찾을 수 없어요."
    participants = [p for p in (ch.get("participants") or []) if p != user["id"]]
    get_db().challenges.update_one({"_id": oid}, {"$set": {"participants": participants}})
    clear_read_cache()
    return True, "챌린지에서 나왔어요."


def close_challenge(challenge_id, user: dict) -> tuple:
    oid = _oid(challenge_id)
    ch = get_db().challenges.find_one({"_id": oid}) if oid else None
    if not ch:
        return False, "챌린지를 찾을 수 없어요."
    if ch.get("creator_id") != user["id"] and not user.get("is_admin"):
        return False, "방장만 마감할 수 있어요."
    get_db().challenges.update_one({"_id": oid}, {"$set": {"closed": True, "closed_at": _now()}})
    clear_read_cache()
    return True, "챌린지를 마감했어요."


def delete_challenge(challenge_id, user: dict) -> tuple:
    oid = _oid(challenge_id)
    ch = get_db().challenges.find_one({"_id": oid}) if oid else None
    if not ch:
        return False, "챌린지를 찾을 수 없어요."
    if ch.get("creator_id") != user["id"] and not user.get("is_admin"):
        return False, "방장만 삭제할 수 있어요."
    get_db().challenges.delete_one({"_id": oid})
    clear_read_cache()
    return True, "챌린지를 삭제했어요."


def challenge_state(ch: dict) -> dict:
    """진행 상태(예정/진행중/마감)와 남은 날."""
    today = logic.today_kst()
    starts, ends = ch.get("starts", ""), ch.get("ends", "")
    if ch.get("closed"):
        state, label = "closed", "마감"
    elif starts and today < starts:
        state, label = "upcoming", "시작 전"
    elif ends and today > ends:
        state, label = "ended", "종료"
    else:
        state, label = "live", "진행 중"
    days_left = logic.dday_days(ends) if ends else None
    return {"state": state, "label": label, "days_left": days_left}


def challenge_leaderboard(ch: dict, limit: int = 50) -> list:
    """기간 안 기록으로 실시간 순위표를 만든다.

    - 거리 대결: 기간 내 누적 km (많을수록 상위)
    - 5K/10K 기록 대결: 기간 내 해당 거리 이상 기록의 페이스로 환산한 기록(빠를수록 상위)
    - 코스 타임어택: 같은 코스 기록의 소요 시간(빠를수록 상위)
    """
    if not ch:
        return []
    type_key = ch.get("type", "weekly_km")
    participants = [str(p) for p in (ch.get("participants") or [])]
    if not participants:
        return []
    starts, ends = ch.get("starts", ""), ch.get("ends", "")
    query = {"user_id": {"$in": participants}}
    if starts or ends:
        query["date"] = {}
        if starts:
            query["date"]["$gte"] = starts
        if ends:
            query["date"]["$lte"] = ends
    runs = list(get_db().runs.find(query))
    people = list(get_db().users.find(
        {"_id": {"$in": [o for o in (_oid(p) for p in participants) if o]}},
        {"nickname": 1, "department": 1}))
    names = {str(u["_id"]): u.get("nickname", "") for u in people}
    depts = {str(u["_id"]): u.get("department", "") for u in people}

    rows: dict = {}
    for run in runs:
        uid = str(run.get("user_id"))
        km = logic.to_float(run.get("distance_km"), 0) or 0
        pace = logic.to_float(run.get("pace_sec"))
        dur = logic.to_int(run.get("duration_sec"), 0) or 0
        row = rows.setdefault(uid, {"user_id": uid, "nickname": names.get(uid, run.get("nickname", "")),
                                    "department": depts.get(uid, run.get("department", "")),
                                    "km": 0.0, "runs": 0, "time_sec": None, "label": ""})
        row["km"] += km
        row["runs"] += 1
        if type_key in ("best5k", "best10k"):
            need = 4.5 if type_key == "best5k" else 9.0
            target = 5.0 if type_key == "best5k" else 10.0
            if km >= need and pace:
                est = int(round(pace * target))
                if row["time_sec"] is None or est < row["time_sec"]:
                    row["time_sec"] = est
        elif type_key == "course_time":
            if (run.get("course") or "").strip() != ch.get("course_name"):
                continue
            if dur > 0 and (row["time_sec"] is None or dur < row["time_sec"]):
                row["time_sec"] = dur

    out = []
    for row in rows.values():
        row["km"] = round(row["km"], 1)
        if type_key in ("weekly_km", "monthly_km"):
            row["value"] = row["km"]
            row["label"] = f"{logic.fmt_km(row['km'])}km"
        else:
            if row["time_sec"] is None:
                continue
            row["value"] = row["time_sec"]
            row["label"] = logic.fmt_record_time(row["time_sec"])
        out.append(row)
    if type_key in ("weekly_km", "monthly_km"):
        out.sort(key=lambda r: (-r["value"], -r["runs"]))
    else:
        out.sort(key=lambda r: (r["value"], r["km"] * -1))
    for idx, row in enumerate(out, start=1):
        row["rank"] = idx
        if type_key == "course_time" and row.get("time_sec"):
            row["sub"] = logic.fmt_pace(int(row["time_sec"] / max(0.1, ch.get("target_km") or 1)))
        else:
            row["sub"] = f"{row['runs']}회"
    return out[:max(1, int(limit))]


# ---------------------------------------------------------------- 목표 대회 (AI 코치)
def get_goal(user_id) -> Optional[dict]:
    """회원이 정한 목표 대회 {name, distance, date}."""
    oid = _oid(user_id)
    if not oid:
        return None
    user = get_db().users.find_one({"_id": oid}, {"goal": 1})
    goal = (user or {}).get("goal") or None
    if not goal or not goal.get("date") or not goal.get("distance"):
        return None
    return goal


def set_goal(user_id, name: str, distance: str, date_str: str) -> tuple:
    if distance not in HOF_KM:
        return False, "종목(5K/10K/하프/풀)을 골라주세요."
    try:
        day = logic.parse_date(date_str)
    except Exception:
        return False, "대회 날짜 형식이 올바르지 않아요."
    if day < logic.now_kst().date():
        return False, "지난 날짜는 목표로 정할 수 없어요."
    oid = _oid(user_id)
    if not oid:
        return False, "회원을 찾을 수 없어요."
    get_db().users.update_one({"_id": oid}, {"$set": {
        "goal": {"name": (name or HOF_LABELS[distance]).strip()[:60],
                 "distance": distance, "date": day.isoformat(), "set_at": _now()}}})
    clear_read_cache()
    return True, f"목표를 '{name or HOF_LABELS[distance]}'({day.isoformat()})로 잡았어요. 로드맵을 만들었어요."


def clear_goal(user_id) -> tuple:
    oid = _oid(user_id)
    if not oid:
        return False, "회원을 찾을 수 없어요."
    get_db().users.update_one({"_id": oid}, {"$unset": {"goal": ""}})
    clear_read_cache()
    return True, "목표 대회를 지웠어요."


def joined_goal_candidates(user_id) -> list:
    """대회 일정에서 '참가'한 다가오는 대회 — AI 코치 목표 후보."""
    try:
        upcoming = upcoming_marathons(limit=20)
    except Exception:
        return []
    out = []
    for marathon in upcoming:
        joined, _count = marathon_joined(marathon, user_id)
        if joined:
            out.append(marathon)
    return out
