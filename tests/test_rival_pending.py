# -*- coding: utf-8 -*-
"""라이벌 '수락 대기' UI 구분과 상단 알림 배지 검증(데스크핑 #4294 후속)."""
from __future__ import annotations

import mongomock
import pytest
import streamlit as st

from utils import db, logic, ui
from utils.constants import SECURITY_QUESTIONS

USER = {"nickname": "효민", "department": "신호처리팀"}
LEVEL = {"level": 7, "grade": {"icon": "🏃", "name": "러너"},
         "exp_in_level": 30, "exp_needed": 120, "progress": 0.25,
         "total_exp": 950, "points": 120, "is_max": False}


def _pending_rival(is_challenger=True, result="win"):
    return {
        "mine": {"km": 12.0, "best_pace": 300},
        "other": {"km": 9.5, "best_pace": 310},
        "other_nickname": "동료",
        "result": result,
        "doc": {"status": "수락대기"},
        "is_challenger": is_challenger,
    }


# ---------------------------------------------------------------- 순수 HTML 조각
def test_pending_duel_card_shows_waiting_not_winning():
    out = ui.clean_html(ui.duel_card(_pending_rival(), "효민"))
    assert "⏳ 수락 대기 중" in out
    assert "우세" not in out and "열세" not in out, "수락 전에는 승부 배지를 붙이지 않는다"
    assert "sj-duelbar" not in out, "수락 전에는 승부 게이지를 그리지 않는다"
    assert "상대 수락 후 집계 시작" in out


def test_pending_duel_card_receiver_copy():
    out = ui.clean_html(ui.duel_card(_pending_rival(is_challenger=False), "효민"))
    assert "내가 수락하면 집계 시작" in out


def test_accepted_duel_card_keeps_result_badge():
    rival = _pending_rival()
    rival["doc"] = {"status": "진행중"}
    out = ui.clean_html(ui.duel_card(rival, "효민"))
    assert "우세 🔥" in out and "sj-duelbar" in out
    assert "수락 대기" not in out


def test_duel_card_without_doc_still_renders():
    rival = _pending_rival()
    rival.pop("doc")
    out = ui.clean_html(ui.duel_card(rival, "효민"))
    assert "sj-duelbar" in out


def test_appbar_shows_rival_alert_badge():
    out = ui.clean_html(ui.appbar(USER, LEVEL, 0, 3))
    assert "🔔 라이벌 신청 3건" in out and "sj-alert" in out
    plain = ui.clean_html(ui.appbar(USER, LEVEL, 0, 0))
    assert "라이벌 신청" not in plain
    # 알림 배지가 있어도 한 줄이 들여쓰기/빈 줄로 끊기지 않는다(HTML 코드블록 방지)
    for line in out.splitlines():
        assert line.strip() and line == line.lstrip()


# ---------------------------------------------------------------- AppTest
class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


@pytest.fixture(scope="module")
def seeded():
    st.secrets = _FakeSecrets()
    fake = mongomock.MongoClient()["sj_active_test"]
    db.set_db_for_test(fake)
    db.init_indexes()
    ok, msg = db.create_user("admin", "pw123456", "관리자", "신호처리팀",
                             SECURITY_QUESTIONS[0], "답", db.invite_code())
    assert ok, msg
    ok, msg = db.create_user("runner2", "pw123456", "동료러너", "품질팀",
                             SECURITY_QUESTIONS[0], "답", db.invite_code())
    assert ok, msg
    admin = db.get_user_row(db.get_db().users.find_one({"username": "admin"}))
    mate = db.get_user_row(db.get_db().users.find_one({"username": "runner2"}))
    assert db.save_run(admin, logic.date_kst(-1), 6.0, 0, 32, 0)[0]
    assert db.save_run(mate, logic.today_kst(), 5.0, 0, 30, 0)[0]
    assert db.send_message("전체톡", mate, "안녕하세요")[0]
    # 동료가 관리자에게 정식 라이벌 신청 → 관리자에게 수락 대기 1건
    ok, msg = db.pick_rival(mate, admin["id"], immediate=False)
    assert ok, msg
    return admin, mate


def _html_markdowns(at):
    out = []
    for m in at.markdown:
        value = m.value or ""
        if "<" in value and ("<div" in value or "<span" in value or "<style" in value):
            out.append(value)
    return out


def _run(at, user, page):
    from streamlit.testing.v1 import AppTest

    at.session_state["user"] = user
    at.session_state["page"] = page
    at.run()
    assert not at.exception, f"{page}: {at.exception}"
    assert not [e.value for e in at.error], f"{page} 화면 오류: {[e.value for e in at.error]}"
    joined = "\n".join(_html_markdowns(at))
    assert "<pre" not in joined.lower()
    return joined, at


def test_appbar_alert_and_club_pending_ui(seeded):
    from streamlit.testing.v1 import AppTest

    admin, _mate = seeded
    at = AppTest.from_file(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "app.py"),
                           default_timeout=90)
    joined_home, at = _run(at, admin, "home")
    assert "🔔 라이벌 신청 1건" in joined_home, "상단 앱바 알림 배지"
    assert any("받은 라이벌 신청 1건" in (w.value or "") for w in at.warning)
    assert any("수락하러 가기" in (b.label or "") for b in at.button), "알림에서 바로 수락 화면으로"
    assert "⏳ 수락 대기 중" in joined_home

    joined_club, at = _run(at, admin, "club")
    assert "⏳ 수락 대기 중" in joined_club
    assert "🔔 받은 라이벌 신청" in joined_club
    assert "우세 🔥" not in joined_club, "수락 전에는 우세 배지가 붙지 않는다"


def test_challenger_sees_waiting_copy(seeded):
    from streamlit.testing.v1 import AppTest

    _admin, mate = seeded
    at = AppTest.from_file(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "app.py"),
                           default_timeout=90)
    joined, _at = _run(at, mate, "club")
    assert "⏳ 수락 대기 중" in joined
    assert "상대 수락 후 집계 시작" in joined
    assert "우세 🔥" not in joined


def test_admin_and_chat_pages_render_manager_tools(seeded):
    from streamlit.testing.v1 import AppTest

    admin, _mate = seeded
    at = AppTest.from_file(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "app.py"),
                           default_timeout=120)
    for page in ["home", "runs", "events", "chat", "gallery", "plaza", "club", "my", "admin"]:
        _joined, at = _run(at, admin, page)

    joined_admin, at = _run(at, admin, "admin")
    for title in ["운동 기록 관리", "톡방 메시지 관리", "대나무숲 글·댓글 관리", "갤러리 사진 관리", "투표 관리"]:
        assert title in joined_admin, f"관리자 화면에 '{title}' 없음"
    assert "EXP · 포인트 수동 조정" in "\n".join(m.value or "" for m in at.markdown)
    limits = "\n".join(e.label or "" for e in at.expander)
    assert "km ·" in limits, "검색된 운동 기록이 펼침 목록에 보인다"

    joined_chat, at = _run(at, admin, "chat")
    assert "관리자 · 메시지 삭제" in "\n".join(e.label or "" for e in at.expander)
    options = [o for s in at.selectbox for o in (s.options or [])]
    assert any("안녕하세요" in str(o) for o in options), "관리자 메시지 목록에 회원 메시지"
