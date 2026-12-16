# -*- coding: utf-8 -*-
"""MongoDB 데이터 계층 테스트 (mongomock, 실제 서버 불필요).

회원가입/초대코드, 러닝 기록·랭킹, 출석, 미션, 톡방 EXP 상한, 사진,
일정·투표, 대나무숲 익명성, 칭찬, 라이벌 정산, 뱃지, 관리자 기능을 검증한다.
"""
import io

import mongomock
import pytest
from PIL import Image

from utils import db, logic
from utils.constants import MISSION_BY_ID, SECURITY_QUESTIONS


@pytest.fixture(autouse=True)
def fresh_db():
    client = mongomock.MongoClient()
    database = client["sj_active_test"]
    db.set_db_for_test(database)
    db.init_indexes()
    yield database
    db.set_db_for_test(None)


def make_user(username="hyomin", nickname="효민", dept="신호처리팀", code="SJACTIVE", pw="pw123456"):
    ok, msg = db.create_user(username, pw, nickname, dept, SECURITY_QUESTIONS[0], "수원", code)
    assert ok, msg
    return db.get_user_row(db.authenticate(username, pw))


def add_run(user, km=5.0, date=None, h=0, m=30, s=0, course="수원천", time="19:30", share=False):
    ok, msg, rid = db.save_run(user, date or logic.today_kst(), km, h, m, s, course=course,
                               memo="테스트", run_time=time, share_chat=share)
    assert ok, msg
    return rid


def test_signup_invite_code_and_auth(fresh_db):
    # v3.0.0 RunEveryDay: 초대코드 없이 바로 가입(오픈 가입)된다
    assert db.invite_required() is False
    ok, _ = db.create_user("openuser", "pw123456", "오픈러너", "수원 러너",
                           SECURITY_QUESTIONS[0], "수원", "")
    assert ok, "오픈 가입에서는 초대코드 없이 가입돼야 한다"
    # 관리자가 비공개 모드로 바꾸면 그때부터 초대코드가 필요하다
    db.set_invite_required(True)
    assert db.invite_required() is True
    ok, _ = db.create_user("closeduser", "pw123456", "비공개러너", "수원 러너",
                           SECURITY_QUESTIONS[0], "수원", "WRONG")
    assert not ok, "비공개 모드에서 잘못된 초대코드는 가입 실패해야 한다"
    ok, msg = db.create_user("closeduser", "pw123456", "비공개러너", "수원 러너",
                             SECURITY_QUESTIONS[0], "수원", db.invite_code())
    assert ok, msg
    db.set_invite_required(False)
    user = make_user()
    assert user["nickname"] == "효민" and user["department"] == "신호처리팀"
    assert db.authenticate("hyomin", "pw123456") is not None
    assert db.authenticate("hyomin", "wrong") is None
    # 초대코드는 대소문자 무관
    ok, msg = db.create_user("second", "pw123456", "둘째", "SW팀",
                             SECURITY_QUESTIONS[0], "오산", "sjactive")
    assert ok, msg
    # 중복 아이디/닉네임
    ok, _ = db.create_user("hyomin", "pw123456", "다른닉", "SW팀", SECURITY_QUESTIONS[0], "답", "SJACTIVE")
    assert not ok
    ok, _ = db.create_user("third", "pw123456", "효민", "SW팀", SECURITY_QUESTIONS[0], "답", "SJACTIVE")
    assert not ok
    # 짧은 비밀번호 / 잘못된 아이디 형식
    assert not db.create_user("abcd", "123", "닉", "SW팀", SECURITY_QUESTIONS[0], "답", "SJACTIVE")[0]
    assert not db.create_user("한글아이디", "pw123456", "닉", "SW팀", SECURITY_QUESTIONS[0], "답", "SJACTIVE")[0]


def test_admin_requires_invite_code_but_gets_admin_role():
    # 오픈 가입이어도 'admin' 아이디는 아무나 선점하지 못한다(초대코드 필요)
    ok, _ = db.create_user("admin", "adminpw1", "운영자", "개인 러너", SECURITY_QUESTIONS[0], "답", "")
    assert not ok
    ok, msg = db.create_user("admin", "adminpw1", "운영자", "개인 러너",
                             SECURITY_QUESTIONS[0], "답", db.invite_code())
    assert ok, msg
    assert db.is_admin("admin")
    assert not db.is_admin("hyomin")


def test_run_save_totals_ranking_and_delete():
    user = make_user()
    assert db.user_totals(user["id"])["total_km"] == 0
    add_run(user, 5.0, h=0, m=30, s=0, time="19:30")
    add_run(user, 10.0, h=0, m=55, s=0, time="06:30")
    totals = db.user_totals(user["id"])
    assert totals["run_count"] == 2
    assert abs(totals["total_km"] - 15.0) < 0.01
    assert totals["longest_km"] == 10.0
    assert totals["best_pace_sec"] == 330  # 55분 / 10km
    assert abs(sum(db.month_km_by_user().values()) - 15.0) < 0.01
    rows = db.ranking_month_distance()
    assert rows[0]["nickname"] == "효민" and rows[0]["rank"] == 1
    assert db.dept_month_stats()[0]["department"] == "신호처리팀"
    # 페이스 랭킹은 3km 이상만
    pace_rows = db.ranking_best_pace()
    assert pace_rows[0]["pace_sec"] == 330
    runs = db.my_runs(user["id"])
    ok, _ = db.delete_run(user["id"], str(runs[0]["_id"]))
    assert ok and db.user_totals(user["id"])["run_count"] == 1
    # 미래 날짜/0km는 거부
    assert not db.save_run(user, "2099-01-01", 5, 0, 30, 0)[0]
    assert not db.save_run(user, logic.today_kst(), 0, 0, 30, 0)[0]
    assert not db.save_run(user, logic.today_kst(), 5, 0, 0, 0)[0]


def test_attendance_once_per_day():
    user = make_user()
    ok, msg, streak = db.check_in(user["id"])
    assert ok and streak == 1
    assert db.has_checked_in(user["id"])
    ok2, msg2, _ = db.check_in(user["id"])
    assert not ok2
    assert db.attendance_count(user["id"]) == 1
    # 출석 EXP는 정확히 한 번
    logs = [e for e in db.get_exp_history(user["id"]) if e["kind"] == "attendance"]
    assert len(logs) == 1 and logs[0]["exp"] == 15


def test_mission_gacha_and_verification():
    user = make_user()
    ok, msg, rec = db.draw_mission(user["id"])
    assert ok and rec and rec["mission_id"] in MISSION_BY_ID
    ok2, _, _ = db.draw_mission(user["id"])
    assert not ok2, "하루 1회만 뽑을 수 있어야 한다"

    # run5 미션을 직접 심어 조건 미충족 → 완료 실패
    fresh_db_db = db.get_db()
    fresh_db_db.missions.delete_many({})
    fresh_db_db.missions.insert_one({"user_id": user["id"], "date": logic.today_kst(),
                                     "mission_id": "run5", "drawn_at": db._now(), "done_at": None})
    ok, msg = db.complete_mission(user)
    assert not ok and "조건" in msg
    add_run(user, 6.0)
    ok, msg = db.complete_mission(user)
    assert ok, msg
    assert db.mission_done_count(user["id"]) == 1
    ok2, _ = db.complete_mission(user)
    assert not ok2, "같은 미션은 두 번 완료할 수 없다"
    # +60 EXP 는 한 번만
    mission_logs = [e for e in db.get_exp_history(user["id"]) if e["kind"] == "mission"]
    assert len(mission_logs) == 1 and mission_logs[0]["exp"] == 60


def test_chat_exp_daily_cap():
    user = make_user()
    for i in range(13):
        db.send_message("전체톡", user, f"메시지 {i}")
    assert db.chat_count(user["id"]) == 13
    chat_logs = [e for e in db.get_exp_history(user["id"], 100) if e["kind"] == "chat"]
    assert len(chat_logs) == 10, "톡 EXP는 하루 10개까지만"


def _jpeg_bytes(w=2000, h=1500):
    img = Image.new("RGB", (w, h), (30, 120, 200))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=95)
    return out.getvalue()


def test_photo_upload_resize_like_comment():
    user = make_user()
    raw = _jpeg_bytes()
    ok, msg, pid = db.add_photo(user, raw, "광교 아침런", "정기모임", logic.today_kst())
    assert ok, msg
    processed = db.photo_bytes(pid)
    assert processed
    img = Image.open(io.BytesIO(processed))
    assert max(img.size) <= 1600
    listed = db.list_photos()
    assert len(listed) == 1 and "data" not in listed[0]
    liked, cnt = db.toggle_photo_like(pid, user["id"])
    assert liked and cnt == 1
    liked, cnt = db.toggle_photo_like(pid, user["id"])
    assert not liked and cnt == 0
    ok, _ = db.add_photo_comment(pid, user, "멋져요!")
    assert ok
    p = db.get_db().photos.find_one({"_id": db._oid(pid)})
    assert len(p["comments"]) == 1
    assert db.photo_tags() == ["정기모임"]
    ok, _ = db.delete_photo(pid, user)
    assert ok and db.list_photos() == []


def test_event_vote_tally_and_attendance():
    user = make_user()
    other = make_user("other", "둘째", "SW팀")
    ok, msg, eid = db.create_event(
        user, "12월 정기런", "정기모임", logic.today_kst(), "19:00", "광교호수공원", "5km",
        date_options=[logic.today_kst()], course_options=["수원천 러닝코스", "광교호수공원 한 바퀴"],
        afterparty_options=["삼겹살", "치킨"])
    assert ok, msg
    ok, msg = db.cast_vote(eid, user, {"course_options": ["수원천 러닝코스"]}, "참석")
    assert ok
    db.cast_vote(eid, other, {"course_options": ["광교호수공원 한 바퀴"]}, "미정")
    tally = db.event_tally(eid)
    assert len(tally["rsvp"]["참석"]) == 1 and len(tally["rsvp"]["미정"]) == 1
    assert "수원천 러닝코스" in tally["tally"]
    # 투표 EXP는 event·user 당 1회
    db.cast_vote(eid, user, {}, "불참")
    vote_logs = [e for e in db.get_exp_history(user["id"]) if e["kind"] == "vote"]
    assert len(vote_logs) == 1
    # 당일 모임은 참석 체크 가능
    ok, msg = db.check_event_attendance(eid, user)
    assert ok
    ok2, _ = db.check_event_attendance(eid, user)
    assert ok2  # 중복 체크는 메시지만 다르고 실패는 아님
    assert db.meet_attended_count(user["id"]) == 1
    # 타인 일정 삭제 불가 / 관리자·작성자 가능
    assert not db.delete_event(eid, other)[0]
    assert db.delete_event(eid, user)[0]


def test_attendance_without_vote_does_not_break_tally():
    user = make_user()
    ok, _, eid = db.create_event(user, "참석만 체크", "번개", logic.today_kst(), "20:00", "수원천", "",
                                 course_options=["수원천 러닝코스"])
    assert ok
    ok, msg = db.check_event_attendance(eid, user)
    assert ok, msg
    tally = db.event_tally(eid)  # 과거 KeyError 회귀 방지
    assert tally["rsvp"]["참석"] == ["효민"]
    assert tally["tally"] == {}


def test_bamboo_anonymity_like_comment_delete():
    user = make_user()
    other = make_user("other", "둘째", "SW팀")
    ok, msg = db.add_bamboo(user, "오늘 러닝 너무 좋았다!")
    assert ok, msg
    post = db.list_bamboo()[0]
    assert post["alias"].startswith("익명")
    assert user["nickname"] not in post["alias"]
    assert post["author_id"] == user["id"]  # 저장은 하되 화면엔 노출하지 않음
    liked, cnt = db.toggle_bamboo_like(str(post["_id"]), other["id"])
    assert liked and cnt == 1
    ok, _ = db.add_bamboo_comment(str(post["_id"]), other, "공감해요", anonymous=True)
    assert ok
    p = db.get_db().bamboo.find_one({"_id": post["_id"]})
    assert p["comments"][0]["nickname"].startswith("익명")
    # 남의 글 삭제 불가, 본인은 가능
    assert not db.delete_bamboo(str(post["_id"]), other)[0]
    assert db.delete_bamboo(str(post["_id"]), user)[0]


def test_praise_anonymous_inbox():
    user = make_user()
    other = make_user("other", "둘째", "SW팀")
    assert not db.send_praise(user, user["id"], "자화자찬")[0]
    ok, msg = db.send_praise(user, other["id"], "오늘 페이스 미쳤어요!")
    assert ok, msg
    assert db.praise_unread_count(other["id"]) == 1
    inbox = db.praise_inbox(other["id"])
    assert len(inbox) == 1 and inbox[0]["text"].startswith("오늘 페이스")
    assert inbox[0]["from_id"] == user["id"]  # 저장은 하되 화면에 보내는 사람 노출 안 함
    assert db.praise_sent_count(user["id"]) == 1
    db.mark_praise_read(other["id"])
    assert db.praise_unread_count(other["id"]) == 0
    # 받은 칭찬 EXP
    recv = [e for e in db.get_exp_history(other["id"]) if e["kind"] == "praise_recv"]
    assert len(recv) == 1 and recv[0]["exp"] == 10


def test_rival_pick_week_stats_and_settlement():
    a = make_user()
    b = make_user("other", "둘째", "SW팀")
    ok, msg = db.pick_rival(a, b["id"], immediate=True)
    assert ok, msg
    assert not db.pick_rival(a, b["id"], immediate=True)[0], "같은 주 중복 대결 금지"
    rivals = db.my_rivals(a["id"])
    assert len(rivals) == 1 and rivals[0]["doc"]["status"] == "진행중"
    add_run(a, 8.0, time="19:00")
    add_run(b, 5.0, time="20:00")
    stats_a = db.rival_week_stats(a["id"])
    assert abs(stats_a["km"] - 8.0) < 0.01
    assert stats_a["best_pace"] == 225  # 30분 / 8km
    # 과거 주로 옮겨 정산 (양쪽 기록 심기)
    week = "2020-01-06"  # 월요일
    for uid, km in ((a["id"], 12.0), (b["id"], 7.0)):
        db.get_db().runs.insert_one({"user_id": uid, "date": week, "distance_km": km,
                                     "duration_sec": int(km * 330), "pace_sec": 330,
                                     "run_time": "19:00", "created_at": db._now(), "nickname": "",
                                     "department": "", "course": "", "memo": ""})
    db.get_db().rivals.update_many({}, {"$set": {"week": week, "settled": False}})
    db.settle_past_rivals()
    hist = db.rival_history(a["id"])
    assert len(hist) == 1 and hist[0]["result"] == "win"
    assert db.rival_record(a["id"])["win"] == 1
    assert db.rival_record(b["id"])["lose"] == 1
    # 승리 EXP
    wins = [e for e in db.get_exp_history(a["id"]) if e["kind"] == "rival_win"]
    assert len(wins) == 1


def test_rival_request_accept_flow():
    a = make_user()
    b = make_user("other", "둘째", "SW팀")
    ok, _ = db.pick_rival(a, b["id"], immediate=False)
    assert ok
    req = db.pending_rival_requests(b["id"])
    assert len(req) == 1
    ok, msg = db.respond_rival(str(req[0]["_id"]), b, True)
    assert ok
    assert db.pending_rival_requests(b["id"]) == []
    assert db.my_rivals(a["id"])[0]["doc"]["status"] == "진행중"


def test_badges_award_once_and_owned():
    user = make_user()
    add_run(user, 6.0, time="06:30")  # 새벽 러너 1회
    gained = db.evaluate_user_badges(user)
    ids = {b["id"] for b in gained}
    assert "first_run" in ids and "long_5" in ids
    assert db.evaluate_user_badges(user) == [], "이미 받은 뱃지는 다시 지급되지 않는다"
    owned = db.owned_badge_ids(user["id"])
    assert db.get_db().badges.count_documents({"user_id": user["id"]}) == len(owned)


def test_stats_and_level_ranking():
    user = make_user()
    add_run(user, 10.0)
    stats = db.compute_user_stats(db.get_user_by_id(user["id"]))
    assert stats["run_count"] == 1 and stats["total_km"] == 10.0
    assert stats["weekend_runs"] >= 0
    db.add_exp(user["id"], 500, 100, "test", f"test:{user['id']}")
    rows = db.ranking_levels()
    me = next(r for r in rows if r["user_id"] == user["id"])
    assert me["level"] >= 1 and me["points"] >= 100
    growth = db.growth_series(user["id"], 7)
    assert len(growth) == 7 and sum(d["exp"] for d in growth) >= 500


def test_challenge_and_club_summary():
    user = make_user()
    # 20km를 1시간 40분(6000초) = 5:00/km 현실적인 기록
    add_run(user, 20.0, h=1, m=40, s=0)
    db.set_challenge(500)
    ch = db.get_challenge()
    assert ch["target_km"] == 500
    summary = db.club_summary()
    assert summary["members"] == 1
    assert summary["challenge_progress"]["total"] >= 20
    assert summary["depts"][0]["department"] == "신호처리팀"


def test_admin_reset_and_delete_user_cascade():
    user = make_user()
    add_run(user, 5.0)
    db.add_bamboo(user, "지울 글")
    temp = db.admin_reset_password(user["id"])
    assert db.authenticate("hyomin", temp) is not None
    assert db.delete_user(user["id"])
    assert db.get_db().users.count_documents({}) == 0
    assert db.get_db().runs.count_documents({}) == 0
    assert db.get_db().bamboo.count_documents({}) == 0
    assert db.get_user_by_id(user["id"]) is None


def test_security_question_reset():
    user = make_user()
    q = db.get_security_question("hyomin")
    assert q == SECURITY_QUESTIONS[0]
    assert not db.reset_password_with_security("hyomin", "틀린답", "newpw123")[0]
    ok, msg = db.reset_password_with_security("hyomin", "수원", "newpw123")
    assert ok, msg
    assert db.authenticate("hyomin", "newpw123") is not None
