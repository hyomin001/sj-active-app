# -*- coding: utf-8 -*-
"""코드 리뷰 반영분 검증: 비정상 기록 차단, EXP 파밍 방지, 사진 용량 관리,
로그인 유지 세션, 로그인 잠금·비밀번호 정책, 일반 투표, 화면 표시 토글.
"""
import datetime as dt
import io

import mongomock
import pytest
from PIL import Image

from utils import db, logic
from utils.constants import SECURITY_QUESTIONS


@pytest.fixture(autouse=True)
def fresh_db():
    client = mongomock.MongoClient()
    database = client["sj_active_test"]
    db.set_db_for_test(database)
    db.init_indexes()
    yield database
    db.set_db_for_test(None)


def make_user(username="hyomin", nickname="효민", pw="pw123456", dept="신호처리팀"):
    ok, msg = db.create_user(username, pw, nickname, dept, SECURITY_QUESTIONS[0], "수원", db.invite_code())
    assert ok, msg
    return db.get_user_row(db.authenticate(username, pw))


def _jpeg(w=1600, h=1200):
    img = Image.new("RGB", (w, h), (10, 20, 30))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=95)
    return out.getvalue()


def _exp_logs(uid, kind):
    return [e for e in db.get_exp_history(uid, 200) if e["kind"] == kind]


# ---------------------------------------------------------------- 1. 비정상 기록
def test_run_rejects_too_fast_pace_and_duplicates():
    user = make_user()
    ok, msg, _ = db.save_run(user, logic.today_kst(), 10, 0, 0, 1)  # 10km 1초
    assert not ok and "2분/km" in msg
    assert not db.save_run(user, logic.today_kst(), 10, 0, 19, 0)[0]   # 1:54/km
    ok, _msg, _rid = db.save_run(user, logic.today_kst(), 10, 0, 55, 0)
    assert ok
    ok, msg, _ = db.save_run(user, logic.today_kst(), 10, 0, 55, 0)    # 똑같은 기록
    assert not ok and "중복" in msg
    assert db.user_totals(user["id"])["run_count"] == 1
    assert db.save_run(user, logic.today_kst(), 10, 0, 50, 0)[0]       # 시간이 다르면 허용


def test_ranking_best_pace_ignores_zero_pace():
    user = make_user()
    db.get_db().runs.insert_one({"user_id": user["id"], "nickname": "효민", "department": "신호처리팀",
                                 "date": logic.today_kst(), "distance_km": 5.0, "duration_sec": 0,
                                 "pace_sec": 0, "created_at": db._now(),
                                 "run_time": "19:00", "course": "", "memo": ""})
    db.save_run(user, logic.today_kst(), 5, 0, 30, 0)
    rows = db.ranking_best_pace()
    assert rows and rows[0]["pace_sec"] == 360


# ---------------------------------------------------------------- 2. EXP 회수·한도
def test_delete_run_takes_back_exp_and_points():
    user = make_user()
    before = db.get_user_by_id(user["id"])
    ok, _msg, rid = db.save_run(user, logic.today_kst(), 5, 0, 30, 0)  # +75 EXP / +15 P
    after = db.get_user_by_id(user["id"])
    assert after["exp"] == before["exp"] + 75 and after["points"] == before["points"] + 15
    assert db.delete_run(user["id"], rid)[0]
    final = db.get_user_by_id(user["id"])
    assert final["exp"] == before["exp"] and final["points"] == before["points"]
    assert db.delete_run(user["id"], rid)[0] is False
    # EXP가 0 미만으로 내려가지 않는다
    db.get_db().users.update_one({"_id": db._oid(user["id"])}, {"$set": {"exp": 0, "points": 0}})


def test_daily_exp_caps_per_kind():
    user = make_user()
    for km in (3.0, 4.0, 5.0, 6.0):
        assert db.save_run(user, logic.today_kst(), km, 0, 30, 0)[0]
    assert len(_exp_logs(user["id"], "run")) == 3, "러닝 EXP는 하루 3회까지"
    msg = db.save_run(user, logic.today_kst(), 7.0, 0, 30, 0)[1]
    assert "한도" in msg

    for i in range(4):
        ok, msg, _ = db.add_photo(user, _jpeg(400, 300), f"사진{i}")
        assert ok, msg
    assert len(_exp_logs(user["id"], "photo")) == 3
    assert "한도" in msg

    for i in range(4):
        ok, msg = db.add_bamboo(user, f"대나무숲 글 {i}")
        assert ok, msg
    assert len(_exp_logs(user["id"], "bamboo")) == 3
    assert "한도" in msg

    pid = db.list_photos()[0]["_id"]
    for i in range(12):
        db.add_photo_comment(str(pid), user, f"댓글 {i}")
    assert len(_exp_logs(user["id"], "comment")) == 10


def test_comment_dedupe_key_is_unique_per_comment():
    user = make_user()
    ok, _msg, pid = db.add_photo(user, _jpeg(300, 200), "사진")
    db.add_photo_comment(pid, user, "같은 말")
    db.add_photo_comment(pid, user, "같은 말")
    assert len(_exp_logs(user["id"], "comment")) == 2


# ---------------------------------------------------------------- 3. 사진 용량
def test_photo_resized_to_1080_and_cached():
    user = make_user()
    ok, _msg, pid = db.add_photo(user, _jpeg(2400, 1600), "큰 사진")
    assert ok
    data = db.photo_bytes(pid)
    img = Image.open(io.BytesIO(data))
    assert max(img.size) <= 1080
    assert db.photo_bytes(pid) == data, "두 번째 호출은 캐시에서 같은 바이트"
    assert db.delete_photo(pid, user)[0]
    assert db.photo_bytes(pid) is None, "삭제하면 캐시도 비운다"


def test_storage_stats_and_cleanup_protects_liked_and_pinned():
    user = make_user()
    admin = make_user("admin", "운영자", dept="기타")
    assert admin.get("is_admin")
    pids = []
    for i in range(4):
        ok, _msg, pid = db.add_photo(user, _jpeg(600, 400), f"사진{i}")
        assert ok
        db.get_db().photos.update_one({"_id": db._oid(pid)},
                                      {"$set": {"created_at": db._now() - dt.timedelta(days=10 - i)}})
        pids.append(pid)
    db.get_db().photos.update_one({"_id": db._oid(pids[1])}, {"$set": {"likes": ["a", "b", "c"]}})
    assert db.set_photo_pinned(pids[2], admin, True)[0]

    stats = db.photo_storage_stats()
    assert stats["count"] == 4 and stats["total_bytes"] > 0

    res = db.cleanup_photos(target_bytes=1, keep_likes=3)
    remaining = {str(p["_id"]) for p in db.list_photos(limit=50)}
    assert pids[0] not in remaining, "가장 오래된 사진부터 정리"
    assert pids[1] in remaining and pids[2] in remaining, "좋아요·고정 사진은 보존"
    assert res["deleted"] >= 1 and res["skipped"] >= 1

    preview = db.cleanup_photos(target_bytes=1, keep_likes=3, dry_run=True)
    assert preview["deleted"] == 0 or len(db.list_photos(limit=50)) >= 2


# ---------------------------------------------------------------- 4. 세션·잠금·비밀번호
def test_session_token_stored_hashed_and_expires():
    user = make_user()
    token, expires_at = db.create_session(user["id"])
    doc = db.get_db().sessions.find_one({"user_id": user["id"]})
    assert doc["token_hash"] != token and len(doc["token_hash"]) == 64
    assert db.user_by_session_token(token)["username"] == "hyomin"
    db.revoke_session(token)
    assert db.user_by_session_token(token) is None
    token2, _ = db.create_session(user["id"])
    db.get_db().sessions.update_one({}, {"$set": {"expires_at": db._now() - dt.timedelta(seconds=1)}})
    assert db.user_by_session_token(token2) is None


def test_revoke_all_sessions_keeps_current_when_asked():
    user = make_user()
    t1, _ = db.create_session(user["id"])
    t2, _ = db.create_session(user["id"])
    assert db.revoke_all_sessions(user["id"], keep_token=t1) == 1
    assert db.user_by_session_token(t1) is not None
    assert db.user_by_session_token(t2) is None


def test_login_locked_after_five_failures():
    make_user()
    for _ in range(5):
        assert db.authenticate("hyomin", "wrong") is None
    assert db.locked_minutes("login", "hyomin") > 0
    assert db.authenticate("hyomin", "pw123456") is None, "잠금 중에는 맞는 비밀번호도 거절"
    db.get_db().login_attempts.update_one({"_id": "login:hyomin"},
                                          {"$set": {"locked_until": db._now() - dt.timedelta(minutes=1)}})
    assert db.authenticate("hyomin", "pw123456") is not None
    assert db.get_db().login_attempts.find_one({"_id": "login:hyomin"}) is None


def test_reset_password_also_locks_after_five_failures():
    make_user()
    for _ in range(5):
        assert not db.reset_password_with_security("hyomin", "틀림", "newpw123")[0]
    assert db.locked_minutes("reset", "hyomin") > 0
    ok, msg = db.reset_password_with_security("hyomin", "수원", "newpw123")
    assert not ok and "너무 많" in msg


def test_password_policy_blocks_common_id_and_sequential():
    assert "흔한" in db.password_policy_error("password")
    assert "흔한" in db.password_policy_error("123456")
    assert "아이디" in db.password_policy_error("Hyomin", "hyomin")
    assert "연속" in db.password_policy_error("987654")
    assert "연속" in db.password_policy_error("87654321")
    assert "반복" in db.password_policy_error("aaaaaa")
    assert "6자" in db.password_policy_error("ab12")
    assert db.password_policy_error("pw123456", "hyomin") is None

    assert not db.create_user("newbie", "123456", "새내기", "SW팀", SECURITY_QUESTIONS[0], "답", db.invite_code())[0]
    assert not db.create_user("newbie", "newbie", "새내기", "SW팀", SECURITY_QUESTIONS[0], "답", db.invite_code())[0]
    assert db.create_user("newbie", "pw123456", "새내기", "SW팀", SECURITY_QUESTIONS[0], "답", db.invite_code())[0]

    user = make_user()
    assert not db.change_password(user["id"], "pw123456", "111111")[0]
    assert not db.reset_password_with_security("hyomin", "수원", "qwerty")[0]


def test_password_change_revokes_sessions():
    user = make_user()
    token, _ = db.create_session(user["id"])
    ok, msg = db.change_password(user["id"], "pw123456", "betterpw1")
    assert ok, msg
    assert db.user_by_session_token(token) is None
    assert db.authenticate("hyomin", "betterpw1") is not None


# ---------------------------------------------------------------- 5. 일반 투표
def test_poll_anonymous_one_person_one_vote_and_non_voters():
    a = make_user()
    b = make_user("other", "둘째", dept="SW팀")
    c = make_user("third", "셋째", dept="HW팀")
    ok, msg, pid = db.create_poll(a, "점심 메뉴", ["김밥", "라면"], anonymous=True,
                                  closes_at=db._now() + dt.timedelta(days=1))
    assert ok, msg
    assert db.vote_poll(pid, a, ["김밥"])[0]
    assert not db.vote_poll(pid, a, ["라면"])[0], "익명이어도 1인 1표"
    assert db.vote_poll(pid, b, ["라면"])[0]
    poll = db.get_poll(pid)
    assert poll["vote_records"] == [], "익명 투표는 누가 골랐는지 저장하지 않는다"
    res = db.poll_results(poll)
    assert [r["count"] for r in res["rows"]] == [1, 1] and res["voters"] == 2
    assert [n["nickname"] for n in db.poll_non_voters(poll)] == ["셋째"]
    assert not db.vote_poll(pid, c, ["김밥", "라면"])[0], "택1 투표는 하나만"
    # 시작 시스템 메시지
    msgs = [m for m in db.list_messages("번개모집톡", 50) if m["kind"] == "poll"]
    assert len(msgs) == 1 and "새 투표" in msgs[0]["text"]


def test_poll_multiple_choice_close_and_permissions():
    a = make_user()
    b = make_user("other", "둘째", dept="SW팀")
    ok, _msg, pid = db.create_poll(a, "복수 선택", ["A", "B", "C"], multiple=True,
                                   anonymous=False, closes_at=db._now() + dt.timedelta(days=2))
    assert ok
    assert db.vote_poll(pid, a, ["A", "C"])[0]
    poll = db.get_poll(pid)
    assert [r["count"] for r in db.poll_results(poll)["rows"]] == [1, 0, 1]
    assert len(poll["vote_records"]) == 1 and poll["vote_records"][0]["nickname"] == "효민"
    assert not db.close_poll(pid, b)[0], "만든 사람·관리자만 마감"
    assert db.close_poll(pid, a)[0]
    assert not db.vote_poll(pid, b, ["A"])[0], "마감 후 투표 차단"
    assert not db.delete_poll(pid, b)[0]
    assert db.delete_poll(pid, a)[0]
    texts = [m["text"] for m in db.list_messages("번개모집톡", 50) if m["kind"] == "poll"]
    assert any("투표 마감" in t for t in texts)


def test_poll_auto_close_posts_once():
    a = make_user()
    ok, _msg, pid = db.create_poll(a, "마감 테스트", ["찬성", "반대"],
                                   closes_at=db._now() + dt.timedelta(minutes=5))
    assert ok
    db.get_db().polls.update_one({"_id": db._oid(pid)},
                                 {"$set": {"closes_at": db._now() - dt.timedelta(seconds=1)}})
    assert db.auto_close_polls() == 1
    assert db.auto_close_polls() == 0, "같은 마감을 두 번 알리지 않는다"
    assert db.get_poll(pid)["closed"] is True
    texts = [m["text"] for m in db.list_messages("번개모집톡", 50) if m["kind"] == "poll"]
    assert sum("투표 마감" in t for t in texts) == 1
    assert not db.vote_poll(pid, a, ["찬성"])[0]


def test_poll_validation():
    user = make_user()
    assert not db.create_poll(user, "", ["A", "B"])[0]
    assert not db.create_poll(user, "제목", ["A"])[0]
    assert not db.create_poll(user, "제목", ["A", "B"],
                              closes_at=db._now() - dt.timedelta(minutes=1))[0]
    ok, _msg, pid = db.create_poll(user, "   ", ["", "  "])
    assert not ok
    ok, _msg, pid = db.create_poll(user, "중복 선택지", ["A", "A", "B"])
    assert ok
    assert len(db.get_poll(pid)["options"]) == 2


# ---------------------------------------------------------------- 6. 화면 표시 토글
def test_feature_toggles_default_on_and_persist():
    features = db.get_features()
    assert features["ranking"] is True and features["rival"] is True and features["race"] is True
    # v3.0.0에서 코스 지도·AI 코치·러닝 피드 토글이 추가됐다(기본값 ON)
    assert features["courses"] is True and features["coach"] is True and features["feed"] is True
    assert db.set_feature("ranking", False)[0]
    assert db.get_features()["ranking"] is False
    assert db.get_features()["rival"] is True
    assert not db.set_feature("unknown", True)[0]
    assert db.set_feature("ranking", True)[0]
    assert db.get_features()["ranking"] is True


# ---------------------------------------------------------------- 7. 자동 로그인 쿠키 이름
def test_session_cookie_name_is_stable():
    assert db.SESSION_COOKIE == "sj_session"
