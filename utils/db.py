# -*- coding: utf-8 -*-
"""SJ Active MongoDB 데이터 계층.

- 연결 정보는 Streamlit secrets의 MONGO_URI / MONGO_DB_NAME 에서 읽는다.
- DB 이름 기본값은 "sj_active" (기존 hellini_routine 등 다른 앱과 완전 분리).
- 화면 코드는 이 모듈의 함수만 호출하고, pymongo를 직접 다루지 않는다.
- 테스트에서는 set_db_for_test(mongomock_db)로 실제 서버 없이 검증한다.
"""
from __future__ import annotations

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

from utils import logic
from utils.auth import hash_password, verify_password
from utils.constants import (
    BADGE_BY_ID,
    CHAT_ROOMS,
    DEFAULT_CHALLENGE_TARGET_KM,
    DEFAULT_INVITE_CODE,
    DEPARTMENTS,
    MISSION_BY_ID,
    MISSIONS,
    SECURITY_QUESTIONS,
)

_TEST_DB = None


def set_db_for_test(db):
    """단위 테스트에서 mongomock DB를 주입하기 위한 훅."""
    global _TEST_DB
    _TEST_DB = db
    return db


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
    db.badges.create_index([("user_id", ASCENDING), ("badge_id", ASCENDING)], unique=True)
    db.badges.create_index([("user_id", ASCENDING), ("earned_at", DESCENDING)])
    db.photos.create_index([("created_at", DESCENDING)])
    db.photos.create_index([("date", DESCENDING)])
    db.rivals.create_index([("week", ASCENDING), ("a_id", ASCENDING)])
    db.rivals.create_index([("week", ASCENDING), ("b_id", ASCENDING)])
    db.rival_history.create_index([("week", ASCENDING), ("a_id", ASCENDING)])
    db.rival_history.create_index([("week", ASCENDING), ("b_id", ASCENDING)])
    db.notices.create_index([("created_at", DESCENDING)])
    db.reports.create_index([("created_at", DESCENDING)])
    db.presence.create_index("user_id", unique=True)
    db.events.create_index([("date", ASCENDING), ("type", ASCENDING)])


# ============================================================
# 설정 / 초대코드
# ============================================================
def invite_code() -> str:
    return str(_secret("CLUB_INVITE_CODE", DEFAULT_INVITE_CODE) or DEFAULT_INVITE_CODE)


def invite_code_ok(code: str) -> bool:
    """대소문자·공백 무관하게 초대코드를 검사한다."""
    return (code or "").strip().upper() == invite_code().strip().upper()


def admin_usernames() -> set:
    raw = _secret("ADMIN_USERNAMES", "admin") or ""
    return {u.strip() for u in str(raw).split(",") if u.strip()}


def is_admin(username: str) -> bool:
    return username in admin_usernames()


def get_setting(key: str, default=None):
    doc = get_db().settings.find_one({"_id": key})
    return doc.get("value", default) if doc else default


def set_setting(key: str, value):
    get_db().settings.update_one({"_id": key}, {"$set": {"value": value}}, upsert=True)


def get_challenge() -> dict:
    raw = get_setting("challenge", {}) or {}
    return {
        "month": raw.get("month") or logic.month_key(),
        "target_km": float(raw.get("target_km") or DEFAULT_CHALLENGE_TARGET_KM),
    }


def set_challenge(target_km, month: Optional[str] = None):
    set_setting("challenge", {"month": month or logic.month_key(), "target_km": float(target_km)})


# ============================================================
# 회원
# ============================================================
def username_exists(username: str) -> bool:
    return get_db().users.find_one({"username": (username or "").strip()}) is not None


def nickname_exists(nickname: str) -> bool:
    return get_db().users.find_one({"nickname": (nickname or "").strip()}) is not None


def create_user(username, password, nickname, department, security_question, security_answer,
                code="", allow_admin=False):
    """회원가입. 초대코드 검증 + PBKDF2 해시 저장. 관리자 아이디는 코드 없이도 허용."""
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
    if len(nickname) > 16:
        return False, "닉네임은 16자 이내로 입력해주세요."
    if any(ch in nickname for ch in "<>") or not nickname:
        return False, "닉네임에 사용할 수 없는 문자가 있어요."
    if not department:
        return False, "소속팀/부서를 선택해주세요."
    if len(department) > 20:
        return False, "부서명은 20자 이내로 입력해주세요."
    if username_exists(username):
        return False, "이미 사용 중인 아이디예요."
    if nickname_exists(nickname):
        return False, "이미 사용 중인 닉네임이에요."
    if not invite_code_ok(code):
        return False, "초대코드가 올바르지 않아요. 동호회 운영진에게 문의해주세요."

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
    return True, "회원가입 완료! 이제 로그인해주세요."


def authenticate(username, password):
    user = get_db().users.find_one({"username": (username or "").strip()})
    if not user:
        return None
    try:
        if verify_password(password, user["salt"], user["pw_hash"]):
            return user
    except Exception:
        return None
    return None


def get_user_by_id(user_id):
    oid = _oid(user_id)
    if not oid:
        return None
    return get_db().users.find_one({"_id": oid})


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
    return list(get_db().users.find().sort("join_order", ASCENDING).limit(limit))


def users_map(user_ids: Iterable[str]) -> dict:
    """{id_str: {nickname, department, exp, points}}"""
    oids = [o for o in (_oid(i) for i in set(user_ids)) if o]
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
    return True, "닉네임을 변경했어요."


def change_department(user_id, department):
    if department not in DEPARTMENTS:
        return False, "올바른 부서를 선택해주세요."
    get_db().users.update_one({"_id": ObjectId(str(user_id))}, {"$set": {"department": department}})
    return True, "소속팀을 변경했어요."


def change_password(user_id, current_password, new_password):
    if len(new_password or "") < 6:
        return False, "새 비밀번호는 6자 이상이어야 해요."
    user = get_user_by_id(user_id)
    if not user or not verify_password(current_password, user["salt"], user["pw_hash"]):
        return False, "현재 비밀번호가 일치하지 않아요."
    salt, pw_hash = hash_password(new_password)
    get_db().users.update_one({"_id": user["_id"]}, {"$set": {"salt": salt, "pw_hash": pw_hash}})
    return True, "비밀번호를 변경했어요."


def get_security_question(username):
    user = get_db().users.find_one({"username": (username or "").strip()})
    if not user:
        return None
    return user.get("security_question")


def reset_password_with_security(username, answer, new_password):
    user = get_db().users.find_one({"username": (username or "").strip()})
    if not user or not user.get("security_answer_hash"):
        return False, "본인 확인 정보가 없는 계정이에요. 운영진에게 문의해주세요."
    if len(new_password or "") < 6:
        return False, "새 비밀번호는 6자 이상이어야 해요."
    if not verify_password((answer or "").strip().lower(),
                           user["security_answer_salt"], user["security_answer_hash"]):
        return False, "답변이 일치하지 않아요."
    salt, pw_hash = hash_password(new_password)
    get_db().users.update_one({"_id": user["_id"]}, {"$set": {"salt": salt, "pw_hash": pw_hash}})
    return True, "비밀번호를 재설정했어요. 새 비밀번호로 로그인해주세요."


def admin_reset_password(user_id):
    alphabet = _string.ascii_letters + _string.digits
    temp = "".join(_secrets.choice(alphabet) for _ in range(10))
    salt, pw_hash = hash_password(temp)
    get_db().users.update_one({"_id": ObjectId(str(user_id))},
                              {"$set": {"salt": salt, "pw_hash": pw_hash}})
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
    db.bamboo.delete_many({"author_id": uid})
    db.rivals.delete_many({"$or": [{"a_id": uid}, {"b_id": uid}]})
    db.rival_history.delete_many({"$or": [{"a_id": uid}, {"b_id": uid}]})
    db.bamboo.update_many({}, {"$pull": {"comments": {"user_id": uid}}})
    if user:
        db.notices.delete_many({"created_by": uid})
    return True


def delete_own_account(user_id, password):
    user = get_user_by_id(user_id)
    if not user or not verify_password(password, user["salt"], user["pw_hash"]):
        return False, "비밀번호가 일치하지 않아요."
    delete_user(user_id)
    return True, "계정을 삭제했어요. 그동안 함께 달려줘서 고마워요!"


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
    return True, logic.level_info(user.get("exp", 0))


def get_progress(user_id) -> dict:
    user = get_user_by_id(user_id) or {}
    info = logic.level_info(user.get("exp", 0))
    info["points"] = user.get("points", 0)
    return info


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
    return True, f"출석 체크 완료! +15 EXP (연속 {streak}일)", streak


def has_checked_in(user_id, date: Optional[str] = None) -> bool:
    return get_db().attendance.find_one(
        {"user_id": str(user_id), "date": date or logic.today_kst()}
    ) is not None


def attendance_count(user_id) -> int:
    return get_db().attendance.count_documents({"user_id": str(user_id)})


# ============================================================
# 러닝 기록
# ============================================================
def save_run(user: dict, date_str, distance_km, hours, minutes, seconds, course="", memo="",
             run_time="", share_chat=False, room="전체톡"):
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
    doc = {
        "user_id": user["id"], "nickname": user["nickname"], "department": user["department"],
        "date": date_str, "distance_km": round(km, 3), "duration_sec": duration,
        "pace_sec": pace, "course": (course or "").strip()[:60], "memo": (memo or "").strip()[:300],
        "run_time": (run_time or "")[:5], "created_at": _now(),
    }
    res = get_db().runs.insert_one(doc)
    rid = str(res.inserted_id)
    exp, point = logic.run_rewards(km)
    add_exp(user["id"], exp, point, kind="run", dedupe=f"run:{rid}")
    if share_chat:
        send_message(room, user,
                     f"🏃 {date_str[5:]} {logic.fmt_km(km)}km 완주! "
                     f"{logic.fmt_duration(duration)} · {logic.fmt_pace(pace)}/km",
                     kind="run", ref_id=rid, award=False)
    return True, f"{logic.fmt_km(km)}km 기록 완료! +{exp} EXP", rid


def delete_run(user_id, run_id):
    db = get_db()
    oid = _oid(run_id)
    if not oid:
        return False, "기록을 찾을 수 없어요."
    res = db.runs.delete_one({"_id": oid, "user_id": str(user_id)})
    return (True, "기록을 삭제했어요.") if res.deleted_count else (False, "기록을 찾을 수 없어요.")


def my_runs(user_id, limit: int = 50) -> list:
    return list(get_db().runs.find({"user_id": str(user_id)}).sort("date", DESCENDING).limit(limit))


def all_runs(limit: int = 500) -> list:
    return list(get_db().runs.find().sort("date", DESCENDING).limit(limit))


def runs_between(start: str, end: str) -> list:
    return list(get_db().runs.find({"date": {"$gte": start, "$lte": end}}))


def run_dates(user_id) -> list:
    return [r["date"] for r in get_db().runs.find({"user_id": str(user_id)}, {"date": 1})]


def user_totals(user_id) -> dict:
    runs = list(get_db().runs.find({"user_id": str(user_id)}))
    total = sum(logic.to_float(r.get("distance_km"), 0) or 0 for r in runs)
    longest = max([logic.to_float(r.get("distance_km"), 0) or 0 for r in runs] + [0])
    paces = [logic.to_float(r.get("pace_sec")) for r in runs
             if (logic.to_float(r.get("distance_km"), 0) or 0) >= 3 and r.get("pace_sec")]
    return {
        "total_km": round(total, 1), "run_count": len(runs), "longest_km": round(longest, 2),
        "best_pace_sec": min(paces) if paces else None,
    }


def month_km_by_user(month: Optional[str] = None) -> dict:
    """{user_id: 이번 달 누적 km}"""
    key = month or logic.month_key()
    out = {}
    for r in get_db().runs.find({"date": {"$regex": f"^{re.escape(key)}"}}):
        out[r["user_id"]] = out.get(r["user_id"], 0.0) + (logic.to_float(r.get("distance_km"), 0) or 0)
    return out


def week_km_by_user(week_start: Optional[str] = None) -> dict:
    start = week_start or logic.week_key()
    monday = logic.parse_date(start)
    sunday = (monday + timedelta(days=6)).isoformat()
    out = {}
    for r in get_db().runs.find({"date": {"$gte": monday.isoformat(), "$lte": sunday}}):
        out[r["user_id"]] = out.get(r["user_id"], 0.0) + (logic.to_float(r.get("distance_km"), 0) or 0)
    return out


def week_best_pace(user_id, week_start: Optional[str] = None):
    monday = logic.parse_date(week_start or logic.week_key())
    sunday = (monday + timedelta(days=6)).isoformat()
    paces = [
        r["pace_sec"] for r in get_db().runs.find({
            "user_id": str(user_id),
            "date": {"$gte": monday.isoformat(), "$lte": sunday},
            "pace_sec": {"$ne": None},
        })
        if (logic.to_float(r.get("distance_km"), 0) or 0) >= 1
    ]
    return min(paces) if paces else None


def ranking_month_distance(month: Optional[str] = None, limit: int = 100) -> list:
    km = month_km_by_user(month)
    users = users_map(km.keys())
    rows = [
        {"user_id": uid, "nickname": users.get(uid, {}).get("nickname", "알수없음"),
         "department": users.get(uid, {}).get("department", "기타"), "km": round(v, 1)}
        for uid, v in km.items()
    ]
    return logic.rank_rows(rows, "km")[:limit]


def ranking_month_count(month: Optional[str] = None, limit: int = 100) -> list:
    """이번 달 러닝 기록 횟수 랭킹."""
    key = month or logic.month_key()
    counts = {}
    for r in get_db().runs.find({"date": {"$regex": f"^{re.escape(key)}"}}, {"user_id": 1}):
        counts[r["user_id"]] = counts.get(r["user_id"], 0) + 1
    users = users_map(counts.keys())
    rows = [
        {"user_id": uid, "nickname": users.get(uid, {}).get("nickname", "알수없음"),
         "department": users.get(uid, {}).get("department", "기타"), "runs": c}
        for uid, c in counts.items()
    ]
    return logic.rank_rows(rows, "runs")[:limit]


def ranking_total_count(limit: int = 100) -> list:
    """전체 기간 러닝 기록 횟수 랭킹."""
    counts = {}
    for r in get_db().runs.find({}, {"user_id": 1}):
        counts[r["user_id"]] = counts.get(r["user_id"], 0) + 1
    users = users_map(counts.keys())
    rows = [
        {"user_id": uid, "nickname": users.get(uid, {}).get("nickname", "알수없음"),
         "department": users.get(uid, {}).get("department", "기타"), "runs": c}
        for uid, c in counts.items()
    ]
    return logic.rank_rows(rows, "runs")[:limit]


def ranking_total_distance(limit: int = 100) -> list:
    totals = {}
    for r in get_db().runs.find({}, {"user_id": 1, "distance_km": 1}):
        totals[r["user_id"]] = totals.get(r["user_id"], 0.0) + (logic.to_float(r.get("distance_km"), 0) or 0)
    users = users_map(totals.keys())
    rows = [
        {"user_id": uid, "nickname": users.get(uid, {}).get("nickname", "알수없음"),
         "department": users.get(uid, {}).get("department", "기타"), "km": round(v, 1)}
        for uid, v in totals.items()
    ]
    return logic.rank_rows(rows, "km")[:limit]


def ranking_best_pace(min_km: float = 3.0, limit: int = 100) -> list:
    best = {}
    for r in get_db().runs.find({"pace_sec": {"$ne": None}}):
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


def heatmap_days(user_id, weeks: int = 14) -> dict:
    """최근 N주 날짜별 km {YYYY-MM-DD: km} (14주 히트맵)."""
    today = logic.now_kst().date()
    monday, _ = logic.week_bounds(today)
    start = monday - timedelta(weeks=weeks - 1)
    out = {}
    for r in get_db().runs.find({"user_id": str(user_id), "date": {"$gte": start.isoformat()}}):
        out[r["date"]] = out.get(r["date"], 0.0) + (logic.to_float(r.get("distance_km"), 0) or 0)
    return out


# ============================================================
# 오늘의 미션 가챠
# ============================================================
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
    return True, f"오늘의 미션: {mission['emoji']} {mission['title']}", get_daily_mission(user_id, today)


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
    return True, f"{mission['emoji']} 미션 완료! +{mission['exp']} EXP / +{mission['point']}P"


def mission_done_count(user_id) -> int:
    return get_db().missions.count_documents({"user_id": str(user_id), "done_at": {"$ne": None}})


# ============================================================
# 활동 사진 갤러리
# ============================================================
MAX_PHOTO_SIDE = 1600


def process_image(raw: bytes, max_side: int = MAX_PHOTO_SIDE, quality: int = 82) -> bytes:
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
        "date": date_str, "data": data, "likes": [], "comments": [], "created_at": _now(),
    }
    res = get_db().photos.insert_one(doc)
    add_exp(user["id"], 25, 10, kind="photo", dedupe=f"photo:{res.inserted_id}")
    return True, "사진을 올렸어요! +25 EXP", str(res.inserted_id)


def list_photos(meet_tag: str = "", month: str = "", date_str: str = "", limit: int = 40) -> list:
    q = {}
    if meet_tag and meet_tag != "전체":
        q["meet_tag"] = meet_tag
    if date_str:
        q["date"] = date_str
    elif month:
        q["date"] = {"$regex": f"^{re.escape(month)}"}
    return list(get_db().photos.find(q, {"data": 0}).sort("created_at", DESCENDING).limit(limit))


def photo_bytes(photo_id):
    oid = _oid(photo_id)
    if not oid:
        return None
    doc = get_db().photos.find_one({"_id": oid}, {"data": 1})
    return doc.get("data") if doc else None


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
        return False, len(likes) - 1
    get_db().photos.update_one({"_id": oid}, {"$addToSet": {"likes": uid}})
    return True, len(likes) + 1


def add_photo_comment(photo_id, user: dict, text: str):
    text = (text or "").strip()
    if not text:
        return False, "댓글 내용을 입력해주세요."
    oid = _oid(photo_id)
    if not oid:
        return False, "사진을 찾을 수 없어요."
    comment = {"user_id": user["id"], "nickname": user["nickname"], "text": text[:300],
               "created_at": _now()}
    res = get_db().photos.update_one({"_id": oid}, {"$push": {"comments": comment}})
    if not res.modified_count:
        return False, "사진을 찾을 수 없어요."
    add_exp(user["id"], 5, 2, kind="comment",
            dedupe=f"pcomment:{oid}:{user['id']}:{int(_now().timestamp())}")
    return True, "댓글을 남겼어요."


def delete_photo(photo_id, user: dict):
    oid = _oid(photo_id)
    doc = get_db().photos.find_one({"_id": oid}) if oid else None
    if not doc:
        return False, "사진을 찾을 수 없어요."
    if doc["user_id"] != user["id"] and not user.get("is_admin"):
        return False, "내 사진만 삭제할 수 있어요."
    get_db().photos.delete_one({"_id": oid})
    return True, "사진을 삭제했어요."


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
    if share_chat:
        send_message("번개모집톡", user,
                     f"📅 새 일정 — {doc['type']} · {date_str[5:]} {doc['time']} · {title}"
                     + (f" ({doc['place']})" if doc["place"] else ""),
                     kind="event", ref_id=eid, award=False)
    return True, "일정을 등록했어요.", eid


def list_events(include_past: bool = True, limit: int = 50) -> list:
    q = {} if include_past else {"date": {"$gte": logic.today_kst()}}
    return list(get_db().events.find(q).sort("date", ASCENDING).limit(limit))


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
    return True, "투표를 저장했어요! +20 EXP"


def get_my_vote(event_id, user_id):
    return get_db().votes.find_one({"event_id": str(event_id), "user_id": str(user_id)})


def event_votes(event_id) -> list:
    return list(get_db().votes.find({"event_id": str(event_id)}).sort("updated_at", DESCENDING))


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
    return (True, "참석 체크 완료! +30 EXP") if added else (True, "이미 참석 체크를 했어요.")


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
    if award:
        today = logic.today_kst()
        count_today = get_db().exp_log.count_documents(
            {"user_id": user["id"], "kind": "chat", "created_at": {"$gte": datetime.fromisoformat(today + "T00:00:00")}}
        )
        if count_today < 10:
            add_exp(user["id"], 2, 1, kind="chat", dedupe=f"chat:{res.inserted_id}")
    return True, ""


def list_messages(room, limit: int = 80) -> list:
    docs = list(get_db().messages.find({"room": room}).sort("created_at", DESCENDING).limit(limit))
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
    return True, "메시지를 삭제했어요."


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
    add_exp(user["id"], 10, 5, kind="bamboo", dedupe=f"bamboo:{res.inserted_id}")
    return True, "대나무숲에 익명으로 남겼어요. +10 EXP"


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
        return False, len(likes) - 1
    get_db().bamboo.update_one({"_id": oid}, {"$addToSet": {"likes": uid}})
    return True, len(likes) + 1


def add_bamboo_comment(bamboo_id, user: dict, text: str, anonymous: bool = True):
    text = (text or "").strip()
    if not text:
        return False, "댓글을 입력해주세요."
    oid = _oid(bamboo_id)
    name = _anon_alias(user["id"], logic.today_kst()) if anonymous else user["nickname"]
    comment = {"user_id": user["id"], "nickname": name, "text": text[:300], "created_at": _now()}
    res = get_db().bamboo.update_one({"_id": oid}, {"$push": {"comments": comment}})
    if not res.modified_count:
        return False, "글을 찾을 수 없어요."
    add_exp(user["id"], 5, 2, kind="comment",
            dedupe=f"bcomment:{oid}:{user['id']}:{int(_now().timestamp())}")
    return True, "댓글을 남겼어요."


def delete_bamboo(bamboo_id, user: dict):
    oid = _oid(bamboo_id)
    doc = get_db().bamboo.find_one({"_id": oid}) if oid else None
    if not doc:
        return False, "글을 찾을 수 없어요."
    if doc.get("author_id") != user["id"] and not user.get("is_admin"):
        return False, "내 글 또는 관리자만 삭제할 수 있어요."
    get_db().bamboo.delete_one({"_id": oid})
    return True, "글을 삭제했어요."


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
    add_exp(from_user["id"], 15, 10, kind="praise_send", dedupe=f"praise_send:{res.inserted_id}")
    add_exp(str(target["_id"]), 10, 5, kind="praise_recv", dedupe=f"praise_recv:{res.inserted_id}")
    return True, f"{target['nickname']}님에게 익명 칭찬을 보냈어요. +15 EXP"


def praise_inbox(user_id, limit: int = 30) -> list:
    return list(get_db().praise.find({"to_id": str(user_id)}).sort("created_at", DESCENDING).limit(limit))


def praise_unread_count(user_id) -> int:
    return get_db().praise.count_documents({"to_id": str(user_id), "read_at": None})


def mark_praise_read(user_id):
    get_db().praise.update_many({"to_id": str(user_id), "read_at": None},
                                {"$set": {"read_at": _now()}})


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
    return True, "신고가 접수됐어요. 운영진이 확인할게요."


def list_reports(limit: int = 100) -> list:
    return list(get_db().reports.find().sort("created_at", DESCENDING).limit(limit))


def resolve_report(report_id):
    get_db().reports.update_one({"_id": _oid(report_id)}, {"$set": {"status": "처리완료"}})


def add_notice(user: dict, title: str, body: str, pinned: bool = False):
    title = (title or "").strip()
    if not title:
        return False, "공지 제목을 입력해주세요."
    get_db().notices.insert_one({
        "title": title[:80], "body": (body or "").strip()[:2000],
        "pinned": bool(pinned), "created_by": user["id"], "created_by_name": user["nickname"],
        "created_at": _now(),
    })
    return True, "공지를 등록했어요."


def list_notices(limit: int = 20) -> list:
    docs = list(get_db().notices.find().sort("created_at", DESCENDING).limit(limit))
    docs.sort(key=lambda d: (not d.get("pinned"), -d["created_at"].timestamp()))
    return docs


def delete_notice(notice_id):
    get_db().notices.delete_one({"_id": _oid(notice_id)})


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
    if accept:
        send_message("전체톡", user, f"⚔️ 라이벌 매칭 성사! {doc['a_name']} vs {doc['b_name']} — 이번 주 누가 이길까요?",
                     kind="rival", ref_id=str(rival_id), award=False)
    return True, ("수락했어요! 이번 주 승부 시작." if accept else "신청을 거절했어요.")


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
    # 지난 주에 수락되지 않은 신청은 만료
    get_db().rivals.update_many(
        {"week": {"$lt": current_week}, "status": "수락대기"},
        {"$set": {"status": "만료"}},
    )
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
        if winner == "a":
            add_exp(d["a_id"], 50, 20, kind="rival_win", dedupe=f"rival:{d['_id']}:win")
        elif winner == "b":
            add_exp(d["b_id"], 50, 20, kind="rival_win", dedupe=f"rival:{d['_id']}:win")
        else:
            add_exp(d["a_id"], 20, 5, kind="rival_draw", dedupe=f"rival:{d['_id']}:draw")
            add_exp(d["b_id"], 20, 5, kind="rival_draw", dedupe=f"rival:{d['_id']}:draw")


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


def rival_wins(user_id) -> int:
    return rival_record(user_id)["win"]


def pending_rival_requests(user_id) -> list:
    return list(get_db().rivals.find({"b_id": str(user_id), "status": "수락대기"}))


# ============================================================
# 뱃지 / 종합 통계
# ============================================================
def owned_badge_ids(user_id) -> set:
    return {b["badge_id"] for b in get_db().badges.find({"user_id": str(user_id)}, {"badge_id": 1})}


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
    stats = compute_user_stats(user)
    owned = owned_badge_ids(user["id"])
    gained = logic.evaluate_badges(stats, owned)
    for badge in gained:
        try:
            get_db().badges.insert_one({
                "user_id": user["id"], "badge_id": badge["id"], "earned_at": _now(),
            })
        except DuplicateKeyError:
            pass
    return gained


def compute_user_stats(user: dict) -> dict:
    uid = str(user.get("id") or user.get("_id"))
    db = get_db()
    runs = list(db.runs.find({"user_id": uid}))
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
    dates = set(r["date"] for r in runs)
    dates |= set(a["date"] for a in db.attendance.find({"user_id": uid}))
    attendance_count_ = db.attendance.count_documents({"user_id": uid})
    comment_count = 0
    for p in db.photos.find({"comments.user_id": uid}, {"comments": 1}):
        comment_count += sum(1 for c in p.get("comments", []) if c.get("user_id") == uid)
    for b in db.bamboo.find({"comments.user_id": uid}, {"comments": 1}):
        comment_count += sum(1 for c in b.get("comments", []) if c.get("user_id") == uid)
    photo_count = db.photos.count_documents({"user_id": uid})
    praise_sent = db.praise.count_documents({"from_id": uid})
    praise_received = db.praise.count_documents({"to_id": uid})
    chat_count_ = db.messages.count_documents({"user_id": uid})
    vote_count = db.votes.count_documents({"user_id": uid})
    level = logic.level_info(user.get("exp", 0))["level"]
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
        "join_order": user.get("join_order", 999),
        "allrounder": 1 if (photo_count and chat_count_ and praise_sent and vote_count) else 0,
    }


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
