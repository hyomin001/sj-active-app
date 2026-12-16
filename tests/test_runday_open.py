# -*- coding: utf-8 -*-
"""RunEveryDay v3.0.0 오픈 플랫폼 기능 테스트.

오픈 가입(초대코드 선택) · 지역/크루 · GPX 경로가 붙은 기록 · 지도 공개 ·
러닝 피드 응원/댓글 · 코스 공유/좋아요 · 오픈 레이스 순위표 · 목표 대회(AI 코치)를 검증한다.
"""
import mongomock
import pytest

from utils import db, logic
from utils.constants import SECURITY_QUESTIONS

ROUTE = [[37.2600, 127.0300], [37.2650, 127.0300], [37.2700, 127.0350]]


@pytest.fixture(autouse=True)
def fresh_db():
    client = mongomock.MongoClient()
    database = client["sj_active_test"]
    db.set_db_for_test(database)
    db.init_indexes()
    yield database
    db.set_db_for_test(None)


def make_user(username="hyomin", nickname="효민", region="수원 러너", code=""):
    ok, msg = db.create_user(username, "pw123456", nickname, region, SECURITY_QUESTIONS[0], "수원", code)
    assert ok, msg
    return db.get_user_row(db.authenticate(username, "pw123456"))


def add_run(user, km=5.0, date=None, pace_note="", **kwargs):
    h, m = 0, int(km * 6)
    ok, msg, rid = db.save_run(user, date or logic.today_kst(), km, h, m, 0, **kwargs)
    assert ok, msg
    return rid


# ============================================================
# 오픈 가입 · 지역/크루
# ============================================================
def test_open_signup_without_invite_code():
    ok, msg = db.create_user("newbie", "pw123456", "새내기", "개인 러너",
                             SECURITY_QUESTIONS[0], "수원", "")
    assert ok, msg
    user = db.get_user_row(db.authenticate("newbie", "pw123456"))
    assert user["department"] == "개인 러너"
    assert not user["is_admin"]


def test_invite_toggle_blocks_and_opens_signup():
    ok, msg = db.set_invite_required(True)
    assert ok and db.invite_required() is True
    assert not db.create_user("closed", "pw123456", "비공개", "수원 러너",
                              SECURITY_QUESTIONS[0], "수원", "nope")[0]
    assert db.create_user("closed", "pw123456", "비공개", "수원 러너",
                          SECURITY_QUESTIONS[0], "수원", db.invite_code())[0]
    db.set_invite_required(False)
    assert db.invite_required() is False
    assert db.create_user("openagain", "pw123456", "다시오픈", "수원 러너",
                          SECURITY_QUESTIONS[0], "수원", "")[0]


def test_admin_username_cannot_be_claimed_openly():
    """오픈 가입이어도 운영자 아이디는 초대코드 없이 선점할 수 없다."""
    assert not db.create_user("admin", "adminpw1", "가짜운영자", "개인 러너",
                              SECURITY_QUESTIONS[0], "답", "")[0]
    assert db.create_user("admin", "adminpw1", "운영자", "개인 러너",
                          SECURITY_QUESTIONS[0], "답", db.invite_code())[0]
    assert db.is_admin("admin")


def test_region_directory():
    make_user("runnerA", "러너A", "수원 러너")
    make_user("runnerB", "러너B", "수원 러너")
    make_user("runnerC", "러너C", "부산 러너")
    counts = db.region_members()
    assert counts["수원 러너"] == 2 and counts["부산 러너"] == 1
    assert "수원 러너" in db.region_list()
    assert db.normalize_region("") == "개인 러너"


def test_signup_rejects_empty_region_and_keeps_legacy_value():
    assert not db.create_user("noRegion", "pw123456", "무소속", "", SECURITY_QUESTIONS[0], "답", "")[0]
    # v2.x 동호회 부서로 저장된 기존 회원은 그대로 표시된다
    ok, msg = db.create_user("legacy", "pw123456", "옛회원", "신호처리팀", SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    user = db.get_user_row(db.authenticate("legacy", "pw123456"))
    assert user["department"] == "신호처리팀"


# ============================================================
# GPX가 붙은 러닝 기록 · 지도 공개
# ============================================================
def test_save_run_with_gpx_route_and_public_flag():
    user = make_user()
    rid = add_run(user, 5.0, route_points=ROUTE, elevation_gain=35, share_public=True,
                  source="gpx", gpx_name="수원천 아침", course="수원천 러닝코스")
    run = db.get_run(rid)
    assert run["public"] is True
    assert run["source"] == "gpx"
    assert run["elevation_gain"] == 35
    assert run["gpx_name"] == "수원천 아침"
    assert len(db.route_points_of(run)) == 3
    assert db.runs_with_route(public_only=True)[0]["_id"] == run["_id"]


def test_route_points_are_cleaned_and_limited():
    user = make_user()
    dirty = [[37.5, 127.0], ["bad", "point"], [999, 127.0], [37.51, 127.01]]
    rid = add_run(user, 3.0, route_points=dirty)
    run = db.get_run(rid)
    assert db.route_points_of(run) == [[37.5, 127.0], [37.51, 127.01]]
    many = [[37.0 + i * 0.0001, 127.0] for i in range(1500)]
    cleaned = db._clean_route_points(many)
    assert len(cleaned) == db.MAX_ROUTE_POINTS
    assert cleaned[0] == many[0] and cleaned[-1] == [round(many[-1][0], 6), 127.0]


def test_private_run_is_not_in_public_map():
    user = make_user()
    add_run(user, 5.0, route_points=ROUTE, share_public=False)
    assert db.runs_with_route(public_only=True) == []
    assert len(db.runs_with_route(public_only=False)) == 1


# ============================================================
# 러닝 피드 · 응원 · 댓글
# ============================================================
def test_feed_cheer_and_comment_flow():
    me = make_user()
    mate = make_user("mate", "동료러너", "서울 러너")
    rid = add_run(mate, 8.2, course="광교호수공원")
    feed = db.feed_runs(limit=10)
    assert feed and feed[0]["_id"].__str__() == rid

    ok, msg, count = db.toggle_run_cheer(rid, me)
    assert ok and count == 1
    assert db.run_cheer_counts([rid])[rid] == 1
    assert rid in db.run_cheers_by([rid], me["id"])
    # 같은 사람이 다시 누르면 취소
    ok, msg, count = db.toggle_run_cheer(rid, me)
    assert ok and count == 0
    # 서로 다른 사람이 누르면 누적
    db.toggle_run_cheer(rid, mate)
    assert db.run_cheer_counts([rid])[rid] == 1

    ok, msg = db.add_run_comment(rid, me, "페이스 미쳤다 🔥")
    assert ok, msg
    assert not db.add_run_comment(rid, me, "   ")[0]
    assert not db.add_run_comment("0" * 24, me, "없는 기록")[0]
    comments = db.list_run_comments(rid)
    assert len(comments) == 1 and comments[0]["text"] == "페이스 미쳤다 🔥"
    assert db.run_comment_counts([rid])[rid] == 1
    assert not db.delete_run_comment(str(comments[0]["_id"]), mate)[0]   # 남의 댓글은 삭제 불가
    assert db.delete_run_comment(str(comments[0]["_id"]), me)[0]


def test_feed_filter_by_area():
    user = make_user()
    add_run(user, 5.0, area="수원")
    add_run(user, 6.0, area="부산", date=logic.date_kst(-1))
    assert len(db.feed_runs(limit=10, area="수원")) == 1
    assert len(db.feed_runs(limit=10)) == 2


# ============================================================
# 코스 공유
# ============================================================
def test_course_share_like_and_delete():
    user = make_user()
    ok, msg, cid = db.create_course(user, "수원천 야간런", area="수원", start_note="매교동 입구",
                                    description="조명 밝은 평지", distance_km=5.2,
                                    route_points=ROUTE, elevation_gain=12, public=True)
    assert ok, msg
    course = db.get_course(cid)
    assert course["has_route"] is True and course["likes"] == []
    assert db.list_courses(public_only=True)[0]["_id"] == course["_id"]

    ok, msg, likes = db.toggle_course_like(cid, user)
    assert ok and likes == 1
    ok, msg, likes = db.toggle_course_like(cid, user)
    assert likes == 0

    other = make_user("other", "다른러너", "서울 러너")
    assert not db.delete_course(cid, other)[0]        # 남의 코스는 삭제 불가
    assert db.delete_course(cid, user)[0]
    assert db.get_course(cid) is None


def test_course_validation_and_distance_from_route():
    user = make_user()
    assert not db.create_course(user, "", distance_km=5)[0]
    assert not db.create_course(user, "이름만", distance_km=0)[0]
    ok, msg, cid = db.create_course(user, "경로만 있는 코스", route_points=ROUTE)
    assert ok, msg
    assert db.get_course(cid)["distance_km"] > 0      # 경로에서 거리 자동 계산


def test_private_course_hidden_from_map():
    user = make_user()
    db.create_course(user, "비공개 코스", distance_km=4, public=False)
    assert db.list_courses(public_only=True) == []
    assert len(db.list_courses(public_only=False)) == 1


def test_course_done_count():
    user = make_user()
    add_run(user, 5.0, course="수원천 야간런")
    add_run(user, 5.0, course="수원천 야간런", date=logic.date_kst(-1))
    assert db.course_done_count(user["id"], "수원천 야간런") == 2
    assert db.course_done_count(user["id"], "") == 0


# ============================================================
# 오픈 레이스
# ============================================================
def test_open_race_weekly_distance_leaderboard():
    me = make_user()
    mate = make_user("mate", "동료러너", "서울 러너")
    ok, msg, cid = db.create_challenge(me, "이번 주 30km 클럽", "weekly_km",
                                       starts=logic.date_kst(-6), ends=logic.date_kst(0))
    assert ok, msg
    ch = db.get_open_challenge(cid)
    assert ch["participants"] == [me["id"]]
    assert db.join_challenge(cid, mate)[0]
    assert not db.join_challenge(cid, mate)[0]        # 중복 참가 방지

    add_run(me, 10.0)
    add_run(me, 8.0, date=logic.date_kst(-1))
    add_run(mate, 20.0)
    ch = db.get_open_challenge(cid)
    rows = db.challenge_leaderboard(ch)
    assert [r["user_id"] for r in rows] == [mate["id"], me["id"]]
    assert rows[0]["value"] == 20.0 and rows[0]["rank"] == 1
    assert rows[1]["value"] == 18.0
    # 참가하지 않은 사람의 기록은 순위에 들어가지 않는다
    outsider = make_user("outsider", "밖에러너", "부산 러너")
    add_run(outsider, 99.0)
    assert len(db.challenge_leaderboard(db.get_open_challenge(cid))) == 2


def test_open_race_best_5k_and_course_time():
    me = make_user()
    mate = make_user("mate", "동료러너", "서울 러너")
    _, _, cid5 = db.create_challenge(me, "5K 기록전", "best5k", ends=logic.date_kst(14))
    db.join_challenge(cid5, mate)
    add_run(me, 5.0, minutes_hint=None) if False else None
    db.save_run(me, logic.today_kst(), 5.0, 0, 24, 0)      # 4:48/km
    db.save_run(mate, logic.today_kst(), 5.0, 0, 23, 0)    # 4:36/km
    rows = db.challenge_leaderboard(db.get_open_challenge(cid5))
    assert rows[0]["user_id"] == mate["id"]
    assert rows[0]["label"] == logic.fmt_record_time(23 * 60)

    _, _, cidet = db.create_challenge(me, "수원천 타임어택", "course_time", course_name="수원천 러닝코스",
                                      ends=logic.date_kst(14))
    db.join_challenge(cidet, mate)
    db.save_run(me, logic.today_kst(), 5.2, 0, 30, 0, course="수원천 러닝코스")
    db.save_run(mate, logic.today_kst(), 5.2, 0, 28, 0, course="수원천 러닝코스")
    db.save_run(mate, logic.today_kst(), 5.2, 0, 40, 0, course="다른 코스")   # 다른 코스는 제외
    rows = db.challenge_leaderboard(db.get_open_challenge(cidet))
    assert len(rows) == 2
    assert rows[0]["user_id"] == mate["id"] and rows[0]["value"] == 28 * 60


def test_open_race_period_filters_runs():
    me = make_user()
    _, _, cid = db.create_challenge(me, "지난주 대결", "weekly_km",
                                    starts=logic.date_kst(-14), ends=logic.date_kst(-8))
    add_run(me, 10.0)                         # 기간 밖
    add_run(me, 7.0, date=logic.date_kst(-10))  # 기간 안
    rows = db.challenge_leaderboard(db.get_open_challenge(cid))
    assert rows[0]["value"] == 7.0


def test_open_race_validation_and_closing():
    me = make_user()
    assert not db.create_challenge(me, "코스 없음", "course_time")[0]
    assert not db.create_challenge(me, "날짜 역전", "weekly_km",
                                   starts=logic.date_kst(5), ends=logic.date_kst(1))[0]
    ok, msg, cid = db.create_challenge(me, "마감 테스트", "weekly_km", ends=logic.date_kst(3))
    assert ok
    assert not db.close_challenge(cid, make_user("other", "다른러너", "부산 러너"))[0]
    assert db.close_challenge(cid, me)[0]
    ch = db.get_open_challenge(cid)
    assert ch["closed"] is True
    assert db.challenge_state(ch)["state"] == "closed"
    # 마감된 방에는 참가할 수 없다
    assert not db.join_challenge(cid, make_user("late", "늦은러너", "부산 러너"))[0]


def test_challenge_state_labels():
    me = make_user()
    _, _, cid = db.create_challenge(me, "이번 주", "weekly_km",
                                   starts=logic.today_kst(), ends=logic.date_kst(6))
    ch = db.get_open_challenge(cid)
    assert db.challenge_state(ch)["state"] == "live"
    _, _, future = db.create_challenge(me, "다음 주", "weekly_km",
                                      starts=logic.date_kst(3), ends=logic.date_kst(9))
    assert db.challenge_state(db.get_open_challenge(future))["state"] == "upcoming"


def test_list_challenges_by_participant():
    me = make_user()
    mate = make_user("mate", "동료러너", "서울 러너")
    _, _, a = db.create_challenge(me, "내 방", "weekly_km")
    _, _, b = db.create_challenge(mate, "남의 방", "weekly_km")
    mine = db.list_challenges(include_closed=True, user_id=me["id"])
    assert {str(c["_id"]) for c in mine} == {a}


# ============================================================
# 목표 대회 (AI 코치)
# ============================================================
def test_goal_set_get_and_clear():
    me = make_user()
    assert db.get_goal(me["id"]) is None
    future = logic.date_kst(70)
    ok, msg = db.set_goal(me["id"], "2027 서울마라톤", "10k", future)
    assert ok, msg
    goal = db.get_goal(me["id"])
    assert goal["distance"] == "10k" and goal["date"] == future
    assert not db.set_goal(me["id"], "지난 대회", "10k", logic.date_kst(-1))[0]
    assert not db.set_goal(me["id"], "이상한 종목", "100k", future)[0]
    assert db.clear_goal(me["id"])[0]
    assert db.get_goal(me["id"]) is None


def test_goal_defaults_to_distance_label_name():
    me = make_user()
    ok, _ = db.set_goal(me["id"], "", "half", logic.date_kst(28))
    assert ok
    assert db.get_goal(me["id"])["name"] == "Half"
