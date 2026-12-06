# -*- coding: utf-8 -*-
"""읽기 캐시 회귀 테스트.

두 가지를 지킨다.
1) 캐시가 실제로 동작한다 — 같은 조회를 다시 하면 MongoDB를 다시 읽지 않는다.
2) 정합성 — 쓰기(기록·회원·출석·미션·라이벌·대회·톡방·대나무숲·투표·설정 등) 직후에는
   캐시가 비워져 방금 바꾼 값이 바로 보인다.

3) 실시간이 중요한 톡방 메시지와 로그인 잠금(locked_minutes)은 캐시하지 않는다.
"""
from __future__ import annotations

import io

import mongomock
import pytest
import streamlit as st
from PIL import Image

from utils import db, logic
from utils.constants import SECURITY_QUESTIONS


@pytest.fixture
def cached_db():
    """테스트 DB + 읽기 캐시 강제 ON (테스트가 캐시 경로 자체를 검증한다)."""
    client = mongomock.MongoClient()
    database = client["sj_active_cache_test"]
    db.set_db_for_test(database)
    db.init_indexes()
    db.set_cache_force_for_test(True)
    try:
        yield database
    finally:
        db.set_cache_force_for_test(False)
        db.set_db_for_test(None)


def make_user(username="hyomin", nickname="효민", dept="신호처리팀", pw="pw123456"):
    ok, msg = db.create_user(username, pw, nickname, dept, SECURITY_QUESTIONS[0], "수원",
                             db.invite_code())
    assert ok, msg
    return db.get_user_row(db.authenticate(username, pw))


def add_run(user, km=5.0, date=None, h=0, m=30, s=0, share=False):
    ok, msg, rid = db.save_run(user, date or logic.today_kst(), km, h, m, s,
                               course="수원천", memo="테스트", run_time="19:30",
                               share_chat=share)
    assert ok, msg
    return rid


def _photo_bytes(color=(120, 200, 60)):
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), color).save(buf, format="JPEG")
    return buf.getvalue()


# ---------------------------------------------------------------- 캐시가 실제로 동작하는가
def test_cache_reuses_result_within_ttl(cached_db):
    user = make_user()
    assert db.user_totals(user["id"])["run_count"] == 0

    # 캐시를 거치지 않고 DB를 직접 바꾼다 → TTL 안에서는 캐시된 예전 값이 나와야 한다(적중 증거)
    cached_db.runs.insert_one({
        "user_id": user["id"], "nickname": user["nickname"], "department": user["department"],
        "date": logic.today_kst(), "distance_km": 5.0, "duration_sec": 1800,
        "pace_sec": 360, "course": "", "memo": "", "run_time": "19:30",
        "created_at": db._now(),
    })
    assert db.user_totals(user["id"])["run_count"] == 0, "캐시가 동작하지 않았다"

    db.clear_read_cache()
    assert db.user_totals(user["id"])["run_count"] == 1


def test_cache_skipped_without_force_and_isolated_between_dbs():
    """테스트 DB가 주입된 동안(force 없이)에는 캐시를 쓰지 않아 테스트끼리 섞이지 않는다."""
    db.set_db_for_test(mongomock.MongoClient()["a"])
    db.init_indexes()
    user = make_user()
    assert db.list_notices() == []
    db.add_notice(user, "공지 A", "내용")
    assert len(db.list_notices()) == 1

    # 다른 DB로 바꿔도 이전 DB의 캐시가 새어나오면 안 된다
    db.set_db_for_test(mongomock.MongoClient()["b"])
    db.init_indexes()
    assert db.list_notices() == []
    db.set_db_for_test(None)


# ---------------------------------------------------------------- 쓰기 직후 즉시 반영
def test_run_writes_invalidate_run_reads(cached_db):
    user = make_user()
    today = logic.today_kst()
    assert db.user_totals(user["id"])["total_km"] == 0
    assert db.month_km_by_user() == {}
    assert db.my_runs(user["id"]) == []
    assert db.ranking_month_distance() == []
    assert db.compute_user_stats(user)["run_count"] == 0
    assert db.heatmap_days(user["id"]) == {}

    rid = add_run(user, 5.0, date=today)
    # 캐시가 비워져 새 기록이 즉시 보인다
    assert db.user_totals(user["id"])["total_km"] == 5.0
    assert db.month_km_by_user()[user["id"]] == 5.0
    assert len(db.my_runs(user["id"])) == 1
    assert db.ranking_month_distance()[0]["km"] == 5.0
    assert db.compute_user_stats(user)["run_count"] == 1
    assert db.heatmap_days(user["id"])[today] == 5.0

    # 삭제도 즉시 반영(EXP·포인트 회수 포함)
    ok, _ = db.delete_run(user["id"], rid)
    assert ok
    assert db.user_totals(user["id"])["total_km"] == 0
    assert db.my_runs(user["id"]) == []
    assert db.compute_user_stats(user)["run_count"] == 0


def test_admin_run_edit_and_delete_invalidate(cached_db):
    admin = make_user("admin", "관리자", "기타")
    mate = make_user("mate", "동료", "품질팀")
    rid = add_run(mate, 5.0)
    assert db.user_totals(mate["id"])["total_km"] == 5.0
    assert db.ranking_month_distance()[0]["km"] == 5.0

    ok, _ = db.admin_update_run(rid, admin, distance_km=10.0)
    assert ok
    assert db.user_totals(mate["id"])["total_km"] == 10.0
    assert db.month_km_by_user()[mate["id"]] == 10.0

    ok, _ = db.admin_delete_run(rid, admin)
    assert ok
    assert db.user_totals(mate["id"])["total_km"] == 0
    assert db.ranking_month_distance() == []


def test_attendance_mission_exp_and_badges_are_fresh(cached_db):
    user = make_user()
    assert db.has_checked_in(user["id"]) is False
    assert db.get_exp_history(user["id"]) == []
    assert db.badge_list(user["id"]) and db.owned_badge_ids(user["id"]) == set()

    ok, _msg, _streak = db.check_in(user["id"])
    assert ok
    assert db.has_checked_in(user["id"]) is True
    assert db.attendance_count(user["id"]) == 1
    assert len(db.get_exp_history(user["id"])) == 1
    assert db.user_profile(user["id"])["exp"] == 15

    ok, _msg, rec = db.draw_mission(user["id"])
    assert ok and rec
    assert db.get_daily_mission(user["id"])["mission_id"] == rec["mission_id"]

    # 첫 기록 → '첫 발걸음' 뱃지 자동 지급이 캐시에 가려지지 않는다
    add_run(user)
    assert db.owned_badge_ids(user["id"]) == set()
    gained = db.evaluate_user_badges(db.user_profile(user["id"]))
    assert gained
    owned = db.owned_badge_ids(user["id"])
    assert "first_run" in owned
    assert any(b["owned"] for b in db.badge_list(user["id"]))


def test_board_bamboo_and_praise_are_fresh(cached_db):
    user = make_user("hyomin", "효민")
    mate = make_user("mate", "동료", "품질팀")

    assert db.list_bamboo() == []
    assert db.add_bamboo(user, "첫 글입니다\n둘째 줄")[0]
    assert len(db.list_bamboo()) == 1
    post = db.list_bamboo()[0]
    db.toggle_bamboo_like(str(post["_id"]), mate["id"])
    assert db.list_bamboo()[0]["likes"] == [mate["id"]]
    db.add_bamboo_comment(str(post["_id"]), mate, "좋아요")
    assert len(db.list_bamboo()[0]["comments"]) == 1
    db.delete_bamboo(str(post["_id"]), user)
    assert db.list_bamboo() == []

    assert db.praise_unread_count(mate["id"]) == 0
    assert db.send_praise(user, mate["id"], "오늘 멋졌어요")[0]
    assert db.praise_unread_count(mate["id"]) == 1
    assert len(db.praise_inbox(mate["id"])) == 1
    assert db.praise_sent_count(user["id"]) == 1
    db.mark_praise_read(mate["id"])
    assert db.praise_unread_count(mate["id"]) == 0
    assert db.praise_inbox(mate["id"])[0]["read_at"] is not None


def test_photo_writes_are_fresh(cached_db):
    user = make_user()
    assert db.list_photos() == []
    assert db.photo_tags() == []
    assert db.photo_storage_stats()["count"] == 0

    ok, _msg, pid = db.add_photo(user, _photo_bytes(), "광교 아침런", "정기모임", logic.today_kst())
    assert ok and pid
    assert len(db.list_photos()) == 1
    assert db.photo_tags() == ["정기모임"]
    assert db.photo_storage_stats()["count"] == 1

    db.toggle_photo_like(pid, user["id"])
    assert db.list_photos()[0]["likes"] == [user["id"]]
    db.add_photo_comment(pid, user, "멋져요")
    assert len(db.list_photos()[0]["comments"]) == 1
    db.set_photo_pinned(pid, db.get_user_row(db.authenticate("hyomin", "pw123456")) | {"is_admin": True}, True)
    assert db.list_photos()[0]["pinned"] is True
    db.delete_photo(pid, user)
    assert db.list_photos() == []
    assert db.photo_storage_stats()["count"] == 0


def test_event_and_poll_writes_are_fresh(cached_db):
    user = make_user()
    assert db.list_events() == []
    assert db.upcoming_events() == []

    ok, _msg, eid = db.create_event(user, "12월 정기런", "정기모임", logic.today_kst(),
                                    "19:00", "광교호수공원", "평지 6km",
                                    date_options=[logic.today_kst()],
                                    course_options=["수원천 러닝코스"],
                                    afterparty_options=["치킨"], share_chat=False)
    assert ok and eid
    assert len(db.upcoming_events()) == 1
    assert db.get_my_vote(eid, user["id"]) is None
    assert db.event_tally(eid)["rsvp"]["참석"] == []

    ok, _ = db.cast_vote(eid, user, {"date_options": [logic.today_kst()]}, "참석")
    assert ok
    assert db.get_my_vote(eid, user["id"])["rsvp"] == "참석"
    assert db.event_tally(eid)["rsvp"]["참석"] == [user["nickname"]]
    assert db.event_votes(eid)[0]["user_id"] == user["id"]

    assert db.delete_event(eid, user)[0]
    assert db.list_events() == []

    assert db.list_polls() == []
    ok, _msg, pid = db.create_poll(user, "뒤풀이 메뉴", ["치킨", "피자"], share_chat=False)
    assert ok
    assert len(db.list_polls()) == 1
    assert db.vote_poll(pid, user, ["치킨"])[0]
    assert db.poll_results(db.get_poll(pid))["rows"][0]["count"] == 1
    # 마감·삭제도 즉시 반영
    assert db.close_poll(pid, user)[0]
    assert db.list_polls()[0]["closed"] is True
    assert db.delete_poll(pid, user)[0]
    assert db.list_polls() == []


def test_marathon_writes_are_fresh(cached_db):
    user = make_user()
    assert db.upcoming_marathons() == []
    assert db.list_marathons() == []

    ok, _msg, mid = db.create_marathon(user, "서울하프", "2027-03-01", distances=["21km"],
                                       share_chat=False)
    assert ok and mid
    assert len(db.upcoming_marathons()) == 1
    assert db.upcoming_marathons()[0]["participants"] == []

    ok, _msg, joined = db.toggle_marathon_participant(mid, user)
    assert ok and joined
    assert db.upcoming_marathons()[0]["participants"][0]["user_id"] == user["id"]

    ok, _ = db.update_marathon(mid, user, title="서울하프마라톤")
    assert ok
    assert db.list_marathons()[0]["title"] == "서울하프마라톤"

    assert db.delete_marathon(mid, user)[0]
    assert db.upcoming_marathons() == []


def test_rival_writes_are_fresh(cached_db):
    user = make_user()
    mate = make_user("mate", "동료", "품질팀")
    assert db.my_rivals(user["id"]) == []
    assert db.pending_rival_requests(mate["id"]) == []
    assert db.rival_record(user["id"])["total"] == 0

    assert db.pick_rival(user, mate["id"])[0]
    assert len(db.pending_rival_requests(mate["id"])) == 1
    pending = db.pending_rival_requests(mate["id"])[0]
    assert db.my_rivals(mate["id"])[0]["doc"]["status"] == "수락대기"

    assert db.respond_rival(str(pending["_id"]), mate, True)[0]
    assert db.pending_rival_requests(mate["id"]) == []
    assert db.my_rivals(mate["id"])[0]["doc"]["status"] == "진행중"

    # 챌린저의 즉시 매칭도 캐시를 비운다
    other = make_user("third", "셋째", "SW팀")
    assert db.pick_rival(user, other["id"])[0]
    req = db.pending_rival_requests(other["id"])[0]
    assert db.force_rival_match(str(req["_id"]), user)[0]
    assert db.my_rivals(user["id"])[0]["doc"]["status"] in ("진행중",)


def test_member_and_settings_writes_are_fresh(cached_db):
    user = make_user()
    assert len(db.member_directory()) == 1
    make_user("mate", "동료", "품질팀")
    assert len(db.member_directory()) == 2
    assert db.users_map([user["id"]])[user["id"]]["nickname"] == "효민"

    assert db.change_nickname(user["id"], "효민2")[0]
    assert db.users_map([user["id"]])[user["id"]]["nickname"] == "효민2"
    assert db.member_directory()[0]["nickname"] == "효민2"
    assert db.change_department(user["id"], "SW팀")[0]
    assert db.users_map([user["id"]])[user["id"]]["department"] == "SW팀"

    assert db.set_security_question(user["id"], SECURITY_QUESTIONS[1], "오산")[0]
    assert db.get_security_question("hyomin") == SECURITY_QUESTIONS[1]

    assert db.get_challenge()["target_km"] != 450.0
    db.set_challenge(450.0)
    assert db.get_challenge()["target_km"] == 450.0
    assert db.get_features()["rival"] is True
    db.set_feature("rival", False)
    assert db.get_features()["rival"] is False

    assert db.help_seen(user["id"]) is False
    db.mark_help_seen(user["id"])
    assert db.help_seen(user["id"]) is True

    # 회원 삭제도 목록에 즉시 반영
    assert db.delete_user(user["id"]) is True
    assert len(db.member_directory()) == 1


def test_chat_and_notice_writes_are_fresh(cached_db):
    user = make_user()
    assert db.list_messages("전체톡") == []
    assert db.list_recent_messages(None) == []
    assert db.send_message("전체톡", user, "안녕하세요")[0]
    assert len(db.list_messages("전체톡")) == 1
    assert len(db.list_recent_messages(None)) == 1
    msg_id = str(db.list_messages("전체톡")[0]["_id"])
    assert db.delete_message(msg_id, user)[0]
    assert db.list_recent_messages(None) == []

    assert db.list_notices() == []
    assert db.add_notice(user, "공지", "내용")[0]
    assert len(db.list_notices()) == 1
    db.delete_notice(str(db.list_notices()[0]["_id"]))
    assert db.list_notices() == []


# ---------------------------------------------------------------- 실시간/인증은 캐시하지 않는다
def test_chat_messages_are_never_cached(cached_db):
    """톡방은 5초마다 자동 새로고침되므로 캐시가 끼면 새 메시지가 늦게 뜬다."""
    user = make_user()
    assert db.list_messages("전체톡") == []
    db.send_message("전체톡", user, "첫 메시지")
    assert len(db.list_messages("전체톡")) == 1
    db.send_message("전체톡", user, "두 번째 메시지")
    assert len(db.list_messages("전체톡")) == 2


def test_login_lock_is_never_cached(cached_db):
    user = make_user()
    assert db.locked_minutes("login", "hyomin") == 0
    for _ in range(db.LOCK_MAX_FAILS):
        assert db.authenticate("hyomin", "wrong") is None
    assert db.locked_minutes("login", "hyomin") > 0
    # 잠긴 동안에는 올바른 비밀번호도 거부된다
    assert db.authenticate("hyomin", "pw123456") is None
    db.clear_auth_failures("login", "hyomin")
    assert db.locked_minutes("login", "hyomin") == 0
    assert db.authenticate("hyomin", "pw123456")["username"] == "hyomin"
    _ = user


def test_password_change_takes_effect_immediately(cached_db):
    user = make_user()
    assert db.authenticate("hyomin", "pw123456") is not None
    ok, _msg = db.change_password(user["id"], "pw123456", "newpw9876")
    assert ok
    assert db.authenticate("hyomin", "pw123456") is None
    assert db.authenticate("hyomin", "newpw9876") is not None


def test_st_cache_data_clear_is_safe_in_test_env():
    """st.cache_data.clear()는 Streamlit 런타임 밖(테스트)에서도 예외 없이 동작해야 한다."""
    st.cache_data.clear()
    st.cache_data.clear()


# ---------------------------------------------------------------- 앱 렌더(AppTest)에서도 정합성
def test_app_render_uses_cache_without_stale_data():
    from streamlit.testing.v1 import AppTest
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]

    class _FakeSecrets(dict):
        def get(self, key, default=None):
            return default

    st.secrets = _FakeSecrets()
    database = mongomock.MongoClient()["sj_active_app_cache"]
    db.set_db_for_test(database)
    db.init_indexes()
    db.set_cache_force_for_test(True)
    try:
        ok, msg = db.create_user("admin", "pw123456", "관리자", "신호처리팀",
                                 SECURITY_QUESTIONS[0], "답", db.invite_code())
        assert ok, msg
        admin = db.get_user_row(db.authenticate("admin", "pw123456"))

        at = AppTest.from_file(str(root / "app.py"), default_timeout=90)
        at.session_state["user"] = admin
        at.run()
        assert not at.exception, at.exception

        # 화면을 그린 뒤 기록을 저장해도 다음 렌더에 바로 반영된다(캐시 정합성)
        assert db.save_run(admin, logic.today_kst(), 12.3, 1, 5, 0, course="수원천",
                           run_time="19:00", share_chat=False)[0]
        at.run()
        assert not at.exception, at.exception
        joined = "\n".join((m.value or "") for m in at.markdown)
        assert "12.3" in joined, "새 기록이 캐시 때문에 화면에 반영되지 않았다"

        # 화면 전환도 캐시 적중 상태에서 문제 없이 그려진다
        for page in ["runs", "club", "gallery", "events", "my", "chat", "plaza", "admin"]:
            at.session_state["page"] = page
            at.run()
            assert not at.exception, f"{page}: {at.exception}"
            assert not [e.value for e in at.error], f"{page}: {[e.value for e in at.error]}"
    finally:
        db.set_cache_force_for_test(False)
        db.set_db_for_test(None)
