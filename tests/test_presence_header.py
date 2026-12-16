# -*- coding: utf-8 -*-
"""v3.1.2 헤더 접속자 표시 테스트.

- db.total_user_count(): 누적 가입자 수
- db.clear_presence(): 로그아웃한 회원을 접속 현황에서 즉시 제거
- ui.appbar(): '👥 가입 N명 · 지금 M명 접속' 배지가 로고와 유저칩 **가운데**에 렌더링
- app.py: 로그인 후 헤더, 로그인 전 화면 칩에도 같은 배지가 뜬다(AppTest)
"""
from __future__ import annotations

from pathlib import Path

import mongomock
import pytest
import streamlit as st

from utils import db, ui
from utils.constants import APP_VERSION, SECURITY_QUESTIONS

ROOT = Path(__file__).resolve().parents[1]


class _FakeSecrets(dict):
    """secrets.toml이 없는 테스트 환경에서 st.secrets 접근 오류를 막는다(모두 기본값 사용)."""

    def get(self, key, default=None):
        return default


@pytest.fixture(autouse=True)
def fresh_db():
    st.secrets = _FakeSecrets()
    database = mongomock.MongoClient()["sj_active_presence_test"]
    db.set_db_for_test(database)
    db.init_indexes()
    yield database
    db.set_db_for_test(None)


def make_user(username="hyomin", nickname="효민", dept="신호처리팀"):
    ok, msg = db.create_user(username, "pw123456", nickname, dept, SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    return db.get_user_row(db.get_db().users.find_one({"username": username}))


def _level():
    return {"level": 7, "grade": {"name": "5K 루키", "icon": "🐣"}}


# ---------------------------------------------------------------- db 계층
def test_total_user_count_counts_every_signup(fresh_db):
    assert db.total_user_count() == 0
    make_user("user1", "에이", "신호처리팀")
    make_user("user2", "비", "품질팀")
    make_user("user3", "씨", "영업1팀")
    assert db.total_user_count() == 3
    # 탈퇴·삭제 계정은 users에서 지워지므로 누적 수에서도 빠진다
    db.delete_user(str(db.get_db().users.find_one({"username": "user3"})["_id"]))
    assert db.total_user_count() == 2


def test_clear_presence_removes_only_that_user(fresh_db):
    a = make_user("user1", "에이", "신호처리팀")
    b = make_user("user2", "비", "품질팀")
    db.touch_presence(a)
    db.touch_presence(b)
    assert db.active_user_count() == 2
    db.clear_presence(a["id"])
    assert db.active_user_count() == 1
    assert fresh_db.presence.count_documents({"user_id": str(a["id"])}) == 0
    assert fresh_db.presence.count_documents({"user_id": str(b["id"])}) == 1


def test_clear_presence_is_safe_for_blank_or_unknown_id(fresh_db):
    make_user("user1", "에이")
    db.touch_presence(db.get_user_row(db.get_db().users.find_one({"username": "user1"})))
    assert db.active_user_count() == 1
    db.clear_presence(None)
    db.clear_presence("")
    db.clear_presence("없는아이디")
    assert db.active_user_count() == 1


# ---------------------------------------------------------------- ui.appbar
def test_appbar_renders_counts_between_brand_and_userchip():
    html = ui.appbar({"nickname": "효민", "department": "신호처리팀"}, _level(),
                     total_users=42, active_users=7)
    assert "👥 가입 42명 · 지금 7명 접속" in html
    i_brand = html.index('class="sj-brand"')
    i_live = html.index("가입 42명")
    i_chip = html.index('class="sj-userchip"')
    assert i_brand < i_live < i_chip, "접속자 배지는 로고와 유저칩 사이(가운데)에 있어야 한다"
    assert 'class="sj-live"' in html


def test_appbar_hides_badge_when_counts_are_unknown():
    html = ui.appbar({"nickname": "효민", "department": ""}, _level())
    assert "가입" not in html
    assert "접속" not in html


def test_appbar_keeps_existing_badges_with_counts():
    html = ui.appbar({"nickname": "효민", "department": "신호처리팀"}, _level(),
                     unread=3, rival_pending=2, total_users=10, active_users=2)
    assert "💌 3" in html
    assert "라이벌 신청 2건" in html
    assert "가입 10명 · 지금 2명 접속" in html


def test_presence_badge_helper():
    assert ui.presence_badge(0, 0) == ""
    assert "가입 5명 · 지금 1명 접속" in ui.presence_badge(5, 1)
    # 음수·문자열처럼 어긋난 값이 와도 화면을 깨뜨리지 않는다
    assert ui.presence_badge(-3, -1) == ""
    assert ui.presence_badge(5, "x") == ""


def test_header_css_has_center_badge_and_mobile_rule():
    css = ui.BASE_CSS
    assert ".sj-live-badge{" in css
    assert ".sj-live{" in css
    # 좁은 폭에서 배지가 둘째 줄 가운데로 내려가 겹치지 않게 한다
    assert "order:3" in css


# ---------------------------------------------------------------- 앱 화면
def _app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


def _html_text(at) -> str:
    return "\n".join(m.value or "" for m in at.markdown)


def test_auth_screen_shows_live_badge():
    make_user("user1", "에이", "신호처리팀")
    make_user("user2", "비", "품질팀")
    at = _app()
    at.run()
    assert not at.exception, at.exception
    text = _html_text(at)
    # 로그인 전 화면: 누적 2명, 아직 접속자 없음
    assert "👥 가입 2명 · 지금 0명 접속" in text


def test_logged_in_header_shows_self_in_active_count():
    admin = make_user("runner1", "관리자", "신호처리팀")
    make_user("user2", "비", "품질팀")
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "home"
    at.run()
    assert not at.exception, at.exception
    text = _html_text(at)
    # touch_presence가 appbar보다 먼저라 로그인한 본인이 최소 1명으로 잡힌다
    assert "👥 가입 2명 · 지금 1명 접속" in text
    assert f"v{APP_VERSION}" in text


def test_logout_clears_presence(monkeypatch):
    """세션 종료(로그아웃) 시 접속 현황에서 바로 빠진다."""
    user = make_user("user1", "에이")
    db.touch_presence(user)
    assert db.active_user_count() == 1

    from utils import session
    st.session_state["user"] = user
    st.session_state["session_token"] = "test-token"
    try:
        session.end()
    finally:
        st.session_state.pop("user", None)
        st.session_state.pop("session_token", None)
    assert db.active_user_count() == 0
