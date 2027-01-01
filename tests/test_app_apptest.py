# -*- coding: utf-8 -*-
"""AppTest로 실제 앱 화면을 그려서 HTML이 코드블록으로 깨지지 않는지 검증한다.

mongomock DB를 주입해 실제 MongoDB 없이 app.py를 끝까지 실행하고, 각 페이지의
st.markdown에 전달된 HTML(여러 줄)에 빈 줄/들여쓰기가 남아 있지 않은지 확인한다.
"""
from __future__ import annotations

import io
from pathlib import Path

import mongomock
import pytest
import streamlit as st
from PIL import Image

from utils import db, logic
from utils.constants import SECURITY_QUESTIONS

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["home", "runs", "events", "hall", "chat", "gallery", "plaza", "club", "my", "admin"]


class _FakeSecrets(dict):
    """secrets.toml이 없는 테스트 환경에서 st.secrets 접근 오류를 막는다(모두 기본값 사용)."""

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

    admin_doc = db.get_db().users.find_one({"username": "admin"})
    mate_doc = db.get_db().users.find_one({"username": "runner2"})
    admin = db.get_user_row(admin_doc)
    mate = db.get_user_row(mate_doc)

    # 날짜가 고정값이면 달이 바뀔 때 '이번 달 순위(경주 트랙)'에서 빠져 테스트가 깨진다 → 오늘 기준 상대 날짜
    # (1일에는 어제가 지난달이므로 그때는 같은 날 두 사람의 기록으로 둔다)
    today = logic.today_kst()
    mate_day = logic.date_kst(-1) if logic.date_kst(-1)[:7] == today[:7] else today
    assert db.save_run(admin, today, 10.4, 0, 55, 0, course="수원천 러닝코스",
                       memo="아침 공기 좋음", run_time="19:00", share_chat=True)[0]
    assert db.save_run(mate, mate_day, 8.2, 0, 48, 30, course="광교호수공원",
                       run_time="07:00", share_chat=False)[0]
    # 내가 쓴 메시지(= 말풍선이 깨지던 케이스)
    assert db.send_message("전체톡", admin, "TEST")[0]
    assert db.send_message("전체톡", mate, "안녕하세요\n두 줄 메시지")[0]
    # 여러 줄 본문(대나무숲/공지)
    assert db.add_bamboo(admin, "첫 줄입니다\n\n  들여쓰기한 둘째 줄")[0]
    assert db.send_praise(mate, admin["id"], "오늘 러닝 멋졌어요!")[0]

    # 날짜가 고정값이면 시간이 지나며 '다가오는 일정'에서 빠져 테스트가 깨진다 → 오늘 기준 상대 날짜
    soon = logic.date_kst(3)
    later = logic.date_kst(10)
    ok, _msg, _eid = db.create_event(
        admin, "주말 정기런 & 뒤풀이", "정기모임", soon, "19:00", "광교호수공원",
        "평지 6.4km 후 카페 뒷풀이",
        date_options=[soon, logic.date_kst(4)], course_options=["수원천 러닝코스"],
        afterparty_options=["치킨", "피자"], share_chat=False)
    assert ok
    ev = db.upcoming_events(limit=1)[0]
    assert db.cast_vote(str(ev["_id"]), admin, {"date_options": [soon]}, "참석")[0]
    assert db.create_event(admin, "다음 정기모임", "정기모임", later, "19:00", "",
                           "", share_chat=False)[0]

    buf = io.BytesIO()
    Image.new("RGB", (60, 40), (120, 200, 60)).save(buf, format="JPEG")
    assert db.add_photo(admin, buf.getvalue(), "광교 아침런", "정기모임", "2026-12-04")[0]

    db.draw_mission(admin["id"])
    db.check_in(admin["id"])
    # 명예의 전당: 관리자 기록은 바로 인정, 동료 기록은 운영진 확인 대기
    assert db.add_race_record(admin, "10km", "2026 서울하프마라톤", "2026-10-18", 0, 45, 12)[0]
    assert db.add_race_record(mate, "half", "2026 춘천마라톤", "2026-10-25", 1, 52, 30)[0]
    return admin, mate


def _html_markdowns(at):
    out = []
    for m in at.markdown:
        value = m.value or ""
        if "<" in value and ("<div" in value or "<span" in value or "<style" in value):
            out.append(value)
    return out


def _assert_no_code_block(value: str, where: str):
    assert "<pre" not in value.lower(), f"{where}: <pre> 코드블록으로 렌더됨"
    for i, line in enumerate(value.splitlines(), start=1):
        assert line.strip(), f"{where}: {i}번째 줄이 빈 줄 → HTML 블록이 끊김"
        assert line == line.lstrip(), f"{where}: {i}번째 줄 들여쓰기 → {line[:80]!r}"


def test_every_page_renders_clean_html(seeded):
    from streamlit.testing.v1 import AppTest

    admin, _mate = seeded
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    at.session_state["user"] = admin
    at.run()
    assert not at.exception, at.exception

    checked = 0
    for page in PAGES:
        at.session_state["page"] = page
        at.run()
        assert not at.exception, f"{page}: {at.exception}"
        errors = [e.value for e in at.error]
        assert not errors, f"{page} 화면 오류: {errors}"
        htmls = _html_markdowns(at)
        assert htmls, f"{page}: HTML 마크다운이 하나도 없음"
        for html in htmls:
            _assert_no_code_block(html, page)
            checked += 1
    assert checked >= 20


def test_chat_page_renders_bubble_without_leaking_tags(seeded):
    from streamlit.testing.v1 import AppTest

    admin, _mate = seeded
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    at.session_state["user"] = admin
    at.session_state["page"] = "chat"
    at.run()
    assert not at.exception, at.exception

    joined = "\n".join(_html_markdowns(at))
    assert 'sj-bubble">TEST</div>' in joined
    assert "안녕하세요<br>두 줄 메시지" in joined
    # 날 것의 태그가 본문 텍스트로 새어나오면 안 된다(줄 시작이 태그가 아닌 <span/div 텍스트)
    for line in joined.splitlines():
        assert not line.startswith("<div class=\"sj-bubble\"><span"), line


def test_home_and_club_show_individual_race_track(seeded):
    """부서 대항 대신 개인 레이스 트랙이 홈·클럽에 그려져야 한다."""
    from streamlit.testing.v1 import AppTest

    admin, _mate = seeded
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    at.session_state["user"] = admin
    for page in ["home", "club"]:
        at.session_state["page"] = page
        at.run()
        assert not at.exception, f"{page}: {at.exception}"
        joined = "\n".join(_html_markdowns(at))
        assert 'class="sj-race"' in joined, f"{page}: 레이스 트랙 없음"
        assert 'class="sj-lane' in joined
        assert "부서별" not in joined, f"{page}: 부서 대항전이 남아 있음"
        assert "<pre" not in joined.lower()
