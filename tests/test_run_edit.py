# -*- coding: utf-8 -*-
"""내가 올린 러닝 기록 수정·삭제 검증.

· 본인 기록만 수정할 수 있다(username/user_id 일치, 관리자 예외) — 남의 기록은 절대 불가
· 거리·시간을 바꾸면 페이스가 다시 계산되고 EXP·포인트도 새 거리로 재정산된다
· 날짜·코스·메모·출발 시각·지도 공개 여부도 바꿀 수 있다
· 화면(피드 / 내 기록 목록)에서 ✏️ 수정 → 저장이 실제 DB까지 이어진다
"""
from __future__ import annotations

import pathlib

import mongomock
import pytest
import streamlit as st

from utils import db, logic
from utils.constants import SECURITY_QUESTIONS

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


@pytest.fixture(autouse=True)
def fresh_db():
    db.set_db_for_test(mongomock.MongoClient()["sj_active_runedit_test"])
    db.init_indexes()
    yield
    db.set_db_for_test(None)


def make_user(username="hyomin", nickname="효민", region="경기", admin=False):
    ok, msg = db.create_user(username, "pw123456", nickname, region,
                             SECURITY_QUESTIONS[0], "답", db.invite_code() if admin else "")
    assert ok, msg
    return db.get_user_row(db.authenticate(username, "pw123456"))


def _exp_of(uid):
    row = db.get_user_by_id(uid)
    return int(row.get("exp", 0) or 0), int(row.get("points", 0) or 0)


# ---------------------------------------------------------------- 권한
def test_only_owner_can_edit_and_delete_own_run():
    me = make_user()
    other = make_user("other", "남", "부산")
    ok, _msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0)
    assert ok

    # 남의 기록 수정·삭제는 DB 함수 레벨에서 막힌다
    ok, msg = db.update_run(rid, other, distance_km=6.0)
    assert not ok and "내가 올린 기록" in msg
    assert db.get_run(rid)["distance_km"] == 5.0
    assert not db.delete_run(other["id"], rid)[0]
    assert db.get_run(rid) is not None

    # 본인은 수정·삭제 모두 가능
    assert db.update_run(rid, me, distance_km=6.0)[0]
    assert db.get_run(rid)["distance_km"] == 6.0
    assert db.delete_run(me["id"], rid)[0]
    assert db.get_run(rid) is None


def test_admin_can_still_edit_member_run():
    admin = make_user("admin", "운영자", "경기", admin=True)
    assert admin.get("is_admin")
    runner = make_user("member", "회원", "부산")
    _ok, _msg, rid = db.save_run(runner, logic.today_kst(), 4.0, 0, 24, 0)
    ok, msg = db.update_run(rid, admin, distance_km=5.0)
    assert ok, msg
    assert db.get_run(rid)["distance_km"] == 5.0


def test_missing_run_is_reported():
    me = make_user()
    assert not db.update_run(str(db.ObjectId()), me, distance_km=3.0)[0]
    assert not db.update_run("not-an-id", me, distance_km=3.0)[0]


# ---------------------------------------------------------------- 내용·페이스·EXP
def test_edit_recalculates_pace_and_rewards():
    me = make_user()
    base_exp, base_point = _exp_of(me["id"])
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0)
    run = db.get_run(rid)
    assert run["pace_sec"] == 360
    after_save = _exp_of(me["id"])
    assert after_save[0] > base_exp

    ok, msg = db.update_run(rid, me, distance_km=10.0, duration_sec=50 * 60,
                            course="광교호수공원", memo="수정한 메모", run_time="06:30")
    assert ok, msg
    run = db.get_run(rid)
    assert run["distance_km"] == 10.0 and run["duration_sec"] == 3000
    assert run["pace_sec"] == 300, "페이스는 거리·시간으로 다시 계산"
    assert run["course"] == "광교호수공원" and run["memo"] == "수정한 메모"
    assert run["run_time"] == "06:30"
    assert run["edited_by"] == "효민"

    # 10km 보상(125 EXP / 25P)으로 재정산
    exp, point = _exp_of(me["id"])
    assert exp == base_exp + 125 and point == base_point + 25
    log = db.get_db().exp_log.find_one({"dedupe": f"run:{rid}"})
    assert log["exp"] == 125 and log["point"] == 25

    # 거리를 줄이면 EXP를 다시 회수한다
    assert db.update_run(rid, me, distance_km=3.0, duration_sec=18 * 60)[0]
    assert _exp_of(me["id"]) == (base_exp + 55, base_point + 11)


def test_edit_changes_date_and_map_visibility():
    me = make_user()
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 6.0, 0, 36, 0, share_public=False)
    assert db.get_run(rid)["public"] is False

    ok, msg = db.update_run(rid, me, new_date=logic.date_kst(-3), public=True,
                            area="부산")
    assert ok, msg
    run = db.get_run(rid)
    assert run["date"] == logic.date_kst(-3)
    assert run["public"] is True
    assert run["area"] == "부산"
    # 지도 공개로 바뀌면 '러너들의 GPX 기록' 대상이 된다(경로가 있을 때)
    assert "지도 공개 ON" in msg


def test_edit_validation_rules():
    me = make_user()
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0)
    assert not db.update_run(rid, me, distance_km=0)[0]
    assert not db.update_run(rid, me, distance_km=5.0, duration_sec=60)[0]      # 2분/km보다 빠름
    assert not db.update_run(rid, me, new_date="2099-01-01")[0]                 # 미래 날짜
    assert not db.update_run(rid, me, new_date="이상한날짜")[0]
    _ok, _msg, rid2 = db.save_run(me, logic.today_kst(), 7.0, 0, 40, 0)
    # 같은 날짜·거리·시간의 내 기록이 이미 있으면 중복 거절
    assert not db.update_run(rid2, me, distance_km=5.0, duration_sec=30 * 60)[0]
    # 정상 수정은 그대로 통과
    assert db.update_run(rid, me, distance_km=5.5, duration_sec=33 * 60)[0]


def test_edit_is_visible_in_feed_and_stats_immediately():
    me = make_user()
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0)
    assert db.user_totals(me["id"])["total_km"] == 5.0
    assert db.update_run(rid, me, distance_km=12.0, duration_sec=60 * 60)[0]
    # 통계·피드가 캐시에 남은 옛 값이 아니라 새 값을 바로 보여준다
    assert db.user_totals(me["id"])["total_km"] == 12.0
    feed = db.feed_runs(limit=10)
    assert [r["distance_km"] for r in feed] == [12.0]
    assert abs(sum(r["distance_km"] for r in db.my_runs(me["id"])) - 12.0) < 1e-6


# ---------------------------------------------------------------- 화면
def _app():
    st.secrets = _FakeSecrets()
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


def test_my_records_tab_offers_edit_and_delete():
    me = make_user()
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0, course="수원천")
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.run()
    assert not at.exception, at.exception
    labels = [b.label or "" for b in at.button]
    assert any("✏️ 수정" in label for label in labels), "내 기록에 수정 버튼이 없다"
    assert any("🗑 삭제" in label for label in labels), "내 기록에 삭제 버튼이 없다"


def test_feed_edit_form_updates_the_run_end_to_end():
    me = make_user()
    other = make_user("other", "남", "부산")
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0, course="수원천", memo="아침")
    _ok, _msg, rid2 = db.save_run(other, logic.today_kst(), 7.0, 0, 40, 0, course="해운대")

    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.run()
    feed_edits = [b for b in at.button if b.key == f"edit_toggle_{rid}"]
    assert feed_edits, "피드의 내 기록에 수정 버튼이 없다"
    # 남의 기록에는 수정 버튼이 절대 없다
    assert not [b for b in at.button if b.key == f"edit_toggle_{rid2}"]

    feed_edits[0].click()
    at.run()
    assert not at.exception, at.exception
    at.number_input(key=f"feed_km_{rid}").set_value(9.0)
    at.text_input(key=f"feed_memo_{rid}").set_value("저녁 러닝으로 정정")
    _click(at, "✏️ 수정 저장")
    at.run()
    assert not at.exception, at.exception
    run = db.get_run(rid)
    assert run["distance_km"] == 9.0
    assert run["pace_sec"] == int(round(1800 / 9.0))
    assert run["memo"] == "저녁 러닝으로 정정"
    assert any("기록을 수정했어요" in (s.value or "") for s in at.success)


def _click(at, text: str) -> bool:
    for button in at.button:
        if text in (button.label or ""):
            button.click()
            return True
    return False
