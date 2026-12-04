# -*- coding: utf-8 -*-
"""관리자 권한 강화 검증: 기록 수정·삭제(EXP 재정산), 톡방 메시지·대나무숲 댓글·사진 댓글 삭제,
회원 EXP/포인트 수동 조정. 모든 함수가 서버(DB 함수) 레벨에서 관리자 여부를 검사해야 한다."""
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


def make_user(username="hyomin", nickname="효민", dept="신호처리팀", pw="pw123456"):
    ok, msg = db.create_user(username, pw, nickname, dept, SECURITY_QUESTIONS[0], "수원", db.invite_code())
    assert ok, msg
    return db.get_user_row(db.authenticate(username, pw))


def _jpeg(w=200, h=150):
    img = Image.new("RGB", (w, h), (10, 20, 30))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=90)
    return out.getvalue()


def _user(uid):
    return db.get_user_by_id(uid)


# ---------------------------------------------------------------- 기록 수정·삭제
def test_admin_update_run_recalculates_pace_and_exp():
    admin = make_user("admin", "운영자", dept="기타")
    assert admin.get("is_admin")
    runner = make_user()
    before = _user(runner["id"])
    ok, _msg, rid = db.save_run(runner, logic.today_kst(), 5.0, 0, 30, 0)
    assert ok
    run = db.get_db().runs.find_one({"_id": db._oid(rid)})
    assert run["pace_sec"] == 360

    ok, msg = db.admin_update_run(rid, admin, distance_km=10.0, duration_sec=50 * 60,
                                  course="수정 코스", memo="관리자 보정")
    assert ok, msg
    run = db.get_db().runs.find_one({"_id": db._oid(rid)})
    assert run["distance_km"] == 10.0 and run["duration_sec"] == 3000
    assert run["pace_sec"] == 300, "페이스는 거리·시간으로 다시 계산"
    assert run["course"] == "수정 코스" and run["memo"] == "관리자 보정"
    assert run["edited_by"] == "운영자"
    # 5km(75 EXP/15P) → 10km(125 EXP/25P)로 재정산
    after = _user(runner["id"])
    assert after["exp"] == before["exp"] + 125 and after["points"] == before["points"] + 25
    log = db.get_db().exp_log.find_one({"dedupe": f"run:{rid}"})
    assert log["exp"] == 125 and log["point"] == 25

    # 3km로 줄이면 EXP를 다시 회수한다
    ok, _msg = db.admin_update_run(rid, admin, distance_km=3.0, duration_sec=18 * 60)
    assert ok
    log = db.get_db().exp_log.find_one({"dedupe": f"run:{rid}"})
    assert log["exp"] == 55 and log["point"] == 11
    final = _user(runner["id"])
    assert final["exp"] == before["exp"] + 55 and final["points"] == before["points"] + 11


def test_admin_update_run_validates_input():
    admin = make_user("admin", "운영자", dept="기타")
    runner = make_user()
    _ok, _msg, rid = db.save_run(runner, logic.today_kst(), 5.0, 0, 30, 0)
    assert not db.admin_update_run(rid, admin, distance_km=0)[0]
    assert not db.admin_update_run(rid, admin, distance_km=5.0, duration_sec=60)[0], "2분/km보다 빠르면 거절"
    assert not db.admin_update_run(rid, admin, new_date="2099-01-01")[0]
    _ok, _msg, rid2 = db.save_run(runner, logic.today_kst(), 7.0, 0, 40, 0)
    # 같은 회원의 같은 날짜·거리·시간 기록이 이미 있으면 중복 거절
    assert not db.admin_update_run(rid2, admin, distance_km=5.0, duration_sec=30 * 60)[0]
    # 관리자가 아니면 거절
    assert not db.admin_update_run(rid, runner, distance_km=6.0)[0]
    assert not db.admin_delete_run(rid, runner)[0]
    assert not db.admin_list_runs(runner)


def test_admin_delete_run_revokes_exp():
    admin = make_user("admin", "운영자", dept="기타")
    runner = make_user()
    base = _user(runner["id"])
    _ok, _msg, rid = db.save_run(runner, logic.today_kst(), 4.0, 0, 30, 0)
    now = _user(runner["id"])
    assert now["exp"] > base["exp"]
    ok, msg = db.admin_delete_run(rid, admin)
    assert ok and "삭제" in msg
    assert db.get_db().runs.count_documents({}) == 0
    final = _user(runner["id"])
    assert final["exp"] == base["exp"] and final["points"] == base["points"]
    assert db.get_db().exp_log.find_one({"dedupe": f"run:{rid}"}) is None


def test_admin_list_runs_search_and_period():
    admin = make_user("admin", "운영자", dept="기타")
    a = make_user()
    b = make_user("other", "둘째", dept="SW팀")
    db.save_run(a, logic.today_kst(), 5.0, 0, 30, 0, course="수원천 러닝코스")
    db.save_run(b, logic.today_kst(), 8.0, 0, 45, 0, course="광교호수공원")
    assert len(db.admin_list_runs(admin)) == 2
    assert len(db.admin_list_runs(admin, keyword="둘째")) == 1
    assert len(db.admin_list_runs(admin, keyword="광교")) == 1
    assert len(db.admin_list_runs(admin, keyword="other")) == 1
    assert db.admin_list_runs(admin, keyword="없는사람") == []
    old = logic.date_kst(-40)
    db.get_db().runs.update_one({"nickname": "효민"}, {"$set": {"date": old}})
    assert len(db.admin_list_runs(admin, start=logic.date_kst(-7))) == 1
    assert len(db.admin_list_runs(admin, start=old, end=old)) == 1


# ---------------------------------------------------------------- 톡방
def test_admin_delete_message_and_exp_revoke():
    admin = make_user("admin", "운영자", dept="기타")
    runner = make_user()
    base = _user(runner["id"])
    ok, _msg = db.send_message("전체톡", runner, "안녕하세요")
    assert ok
    msg = db.list_messages("전체톡", 10)[-1]
    assert _user(runner["id"])["exp"] == base["exp"] + 2
    # 남의 메시지는 일반 회원이 삭제할 수 없다
    other = make_user("other", "둘째", dept="SW팀")
    assert not db.delete_message(str(msg["_id"]), other)[0]
    ok, msg_text = db.delete_message(str(msg["_id"]), admin)
    assert ok and "관리자" in msg_text
    assert db.list_messages("전체톡", 10) == []
    assert _user(runner["id"])["exp"] == base["exp"], "삭제한 메시지의 EXP 회수"


def test_list_recent_messages_across_rooms():
    admin = make_user("admin", "운영자", dept="기타")
    db.send_message("전체톡", admin, "전체 메시지", award=False)
    db.send_message("번개모집톡", admin, "번개 메시지", award=False)
    assert len(db.list_recent_messages(None, 10)) == 2
    assert len(db.list_recent_messages("번개모집톡", 10)) == 1
    assert not [m for m in db.list_recent_messages(room="없는방", limit=10) if m["room"] == "없는방"]


# ---------------------------------------------------------------- 대나무숲·사진 댓글
def test_delete_bamboo_comment_permission_and_exp():
    admin = make_user("admin", "운영자", dept="기타")
    author = make_user()
    commenter = make_user("other", "둘째", dept="SW팀")
    db.add_bamboo(author, "오늘 러닝 좋았다")
    post = db.list_bamboo()[0]
    pid = str(post["_id"])
    base = _user(commenter["id"])
    db.add_bamboo_comment(pid, commenter, "공감해요")
    cid = str(db.get_db().bamboo.find_one({"_id": db._oid(pid)})["comments"][0]["_id"])
    assert _user(commenter["id"])["exp"] == base["exp"] + 5
    assert not db.delete_bamboo_comment(pid, cid, author)[0], "남의 댓글은 삭제 불가"
    ok, _msg = db.delete_bamboo_comment(pid, cid, admin)
    assert ok
    assert db.get_db().bamboo.find_one({"_id": db._oid(pid)})["comments"] == []
    assert _user(commenter["id"])["exp"] == base["exp"], "댓글 EXP 회수"
    assert not db.delete_bamboo_comment(pid, cid, admin)[0]


def test_delete_photo_comment_and_photo_exp():
    admin = make_user("admin", "운영자", dept="기타")
    owner = make_user()
    commenter = make_user("other", "둘째", dept="SW팀")
    base_owner = _user(owner["id"])
    ok, _msg, pid = db.add_photo(owner, _jpeg(), "사진")
    assert ok and _user(owner["id"])["exp"] == base_owner["exp"] + 25
    db.add_photo_comment(pid, commenter, "멋져요")
    cid = str(db.get_db().photos.find_one({"_id": db._oid(pid)})["comments"][0]["_id"])
    assert not db.delete_photo_comment(pid, cid, owner)[0]
    assert db.delete_photo_comment(pid, cid, admin)[0]
    assert db.get_db().photos.find_one({"_id": db._oid(pid)})["comments"] == []
    ok, msg = db.delete_photo(pid, admin)
    assert ok and "관리자" in msg
    assert _user(owner["id"])["exp"] == base_owner["exp"], "사진 삭제 시 EXP 회수"


# ---------------------------------------------------------------- 회원 EXP/포인트 조정
def test_admin_adjust_user_exp_and_points():
    admin = make_user("admin", "운영자", dept="기타")
    runner = make_user()
    base = _user(runner["id"])
    ok, msg = db.admin_adjust_user(runner["id"], admin, 100, 20, "기록 오류 보정")
    assert ok, msg
    after = _user(runner["id"])
    assert after["exp"] == base["exp"] + 100 and after["points"] == base["points"] + 20
    log = db.get_db().exp_log.find_one({"kind": "admin_adjust"})
    assert log["exp"] == 100 and log["reason"] == "기록 오류 보정" and log["by"] == "운영자"
    # 0 미만으로는 내려가지 않는다
    ok, _msg = db.admin_adjust_user(runner["id"], admin, -10_000, -10_000, "회수")
    assert ok
    final = _user(runner["id"])
    assert final["exp"] == 0 and final["points"] == 0
    assert not db.admin_adjust_user(runner["id"], admin, 0, 0)[0]
    assert not db.admin_adjust_user(runner["id"], runner, 10, 0)[0], "관리자만 조정 가능"
    assert not db.admin_adjust_user(str(db.ObjectId()), admin, 10, 0)[0]


# ---------------------------------------------------------------- 기존 권한 회귀
def test_existing_admin_permissions_still_enforced():
    admin = make_user("admin", "운영자", dept="기타")
    a = make_user()
    ok_num, _msg, pid = db.create_poll(a, "점심", ["김밥", "라면"], closes_at=db._now() + dt.timedelta(days=1))
    assert ok_num
    assert db.close_poll(pid, admin)[0]
    assert db.delete_poll(pid, admin)[0]
    ok_ev, _msg, eid = db.create_event(a, "번개", "번개", logic.today_kst(), "20:00", "수원천", "")
    assert ok_ev
    assert db.delete_event(eid, admin)[0]
