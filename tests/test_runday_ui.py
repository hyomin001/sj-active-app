# -*- coding: utf-8 -*-
"""RunEveryDay v3.0.0 화면 테스트 — AppTest로 실제 앱을 그려 리브랜딩·새 탭·AI 코치 피드백을 확인한다."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import mongomock
import pytest
import streamlit as st

from utils import db, logic
from utils.constants import APP_NAME, APP_VERSION, SECURITY_QUESTIONS

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["home", "runs", "courses", "coach", "events", "hall", "chat", "gallery", "plaza", "club", "my"]


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


@pytest.fixture(scope="module")
def seeded():
    st.secrets = _FakeSecrets()
    fake = mongomock.MongoClient()["sj_active_test"]
    db.set_db_for_test(fake)
    db.init_indexes()
    ok, msg = db.create_user("admin", "pw123456", "관리자", "수원 러너",
                             SECURITY_QUESTIONS[0], "답", db.invite_code())
    assert ok, msg
    ok, msg = db.create_user("runner2", "pw123456", "동료러너", "서울 러너",
                             SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    admin = db.get_user_row(db.get_db().users.find_one({"username": "admin"}))
    mate = db.get_user_row(db.get_db().users.find_one({"username": "runner2"}))
    # GPX 경로가 붙은 공개 기록 + 코스 + 오픈 레이스 + 목표 대회
    today = logic.today_kst()
    db.save_run(mate, today, 8.4, 0, 45, 0, course="수원천 러닝코스", memo="아침 러닝",
                route_points=[[37.26, 127.03], [37.265, 127.03], [37.27, 127.035]],
                elevation_gain=24, share_public=True, source="gpx", gpx_name="아침.gpx")
    db.save_run(admin, logic.date_kst(-1), 10.4, 0, 55, 0, course="광교호수공원",
                memo="주말 롱런", run_time="07:00")
    db.create_course(admin, "수원천 야간런", area="수원", start_note="매교동 입구",
                     description="조명 밝은 평지 5.2km", distance_km=5.2,
                     route_points=[[37.26, 127.03], [37.27, 127.04]])
    db.create_challenge(admin, "이번 주 30km 클럽", "weekly_km")
    db.set_goal(admin["id"], "2027 서울마라톤", "10k", logic.date_kst(90))
    return admin, mate


def _app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


def _html_text(at) -> str:
    return "\n".join(m.value or "" for m in at.markdown)


def test_login_screen_is_rebranded_and_open_signup(seeded):
    at = _app()
    at.run()
    assert not at.exception, at.exception
    text = _html_text(at)
    assert "RUNEVERYDAY" in text
    assert "삼지전자" not in text
    assert "동호회" not in text
    # 오픈 가입: 초대코드가 기본으로 필요 없다 → 가입 폼에 초대코드 입력칸이 없다
    captions = "\n".join(c.value or "" for c in at.caption)
    assert "초대코드 없이 바로 가입" in captions
    invite_boxes = [t for t in at.text_input if "초대코드" in (t.label or "")]
    assert invite_boxes == []


def test_no_unrendered_placeholders_in_login(seeded):
    """f-string이 아닌 HTML에 {APP_NAME} 같은 자리표시자가 그대로 노출되면 안 된다(실서비스에서 발견된 버그)."""
    at = _app()
    at.run()
    text = _html_text(at)
    assert "{APP_" not in text
    assert "APP_TAGLINE" not in text
    assert "RUNEVERYDAY" in text


def test_brand_constants():
    assert APP_NAME == "RunEveryDay"
    assert APP_VERSION.startswith("3.")
    from utils.constants import APP_TAGLINE
    assert "러닝" in APP_TAGLINE


def test_every_page_renders_without_error(seeded):
    admin, _mate = seeded
    for page in PAGES:
        at = _app()
        at.session_state["user"] = admin
        at.session_state["page"] = page
        at.run()
        assert not at.exception, f"{page}: {at.exception}"
        assert not [e.value for e in at.error], f"{page}: {[e.value for e in at.error]}"


def test_footer_and_nav_carry_runday(seeded):
    admin, _mate = seeded
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "home"
    at.run()
    text = _html_text(at)
    assert "RUNEVERYDAY · 누구나 함께 뛰는 오픈 러닝 플랫폼" in text
    assert f"v{APP_VERSION}" in text
    keys = {b.key for b in at.button if (b.key or "").startswith("nav_")}
    assert {"nav_courses", "nav_coach"} <= keys


def test_home_shows_coach_and_open_race(seeded):
    admin, _mate = seeded
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "home"
    at.run()
    text = _html_text(at)
    assert "AI 코치" in text
    assert "진행 중인 오픈 레이스" in text
    assert "이번 주 30km 클럽" in text


def test_coach_page_shows_condition_predictions_and_roadmap(seeded):
    admin, _mate = seeded
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "coach"
    at.run()
    text = _html_text(at)
    assert "AI 러닝 코치" in text
    assert "이번 주 컨디션" in text
    assert "예상 완주 기록" in text
    assert "2027 서울마라톤" in text
    assert "로드맵" in text


def test_courses_page_shows_shared_course_and_map(seeded):
    admin, _mate = seeded
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "courses"
    at.run()
    text = _html_text(at)
    assert "수원천 야간런" in text
    assert "코스 지도" in text


def test_club_has_open_race_tab(seeded):
    admin, _mate = seeded
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "club"
    at.run()
    labels = [t.label for t in at.tabs]
    assert any("오픈 레이스" in (label or "") for label in labels)
    text = _html_text(at)
    assert "이번 주 30km 클럽" in text


def test_run_feed_shows_cheer_and_comment_buttons(seeded):
    admin, _mate = seeded
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "runs"
    at.run()
    assert not at.exception, at.exception
    keys = {b.key for b in at.button if b.key}
    assert any(k.startswith("cheer_") for k in keys)
    assert any(k.startswith("cmt_toggle_") for k in keys)


def test_immediate_coach_feedback_after_run(seeded):
    """기록 등록 직후 화면에 AI 코치 피드백 카드가 바로 나와야 한다."""
    admin, _mate = seeded
    ok, _msg, rid = db.save_run(admin, logic.today_kst(), 6.0, 0, 33, 0, course="자유 코스",
                                memo="즉시 피드백 테스트")
    assert ok
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "runs"
    at.session_state["last_run_id"] = rid
    at.run()
    assert "AI 코치 피드백" in _html_text(at)
    assert "다음 스텝" in _html_text(at)


def test_record_form_offers_gpx_and_public_share(seeded):
    admin, _mate = seeded
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "runs"
    at.run()
    labels = [c.label for c in at.checkbox]
    assert any("지도에 경로 공개" in (label or "") for label in labels)
    assert "GPX" in _html_text(at)


def test_my_page_lets_region_change(seeded):
    admin, _mate = seeded
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "my"
    at.run()
    boxes = [s for s in at.selectbox if "지역" in (s.label or "")]
    assert boxes
    from utils.constants import REGIONS
    assert list(boxes[0].options) == REGIONS + ["직접 입력"]
