# -*- coding: utf-8 -*-
"""모바일 하단 내비게이션 바 회귀 테스트.

증상(2026-12-05 제보): 폭 390px 실기기에서 하단 바가 5개 탭만 보이고 나머지는 오른쪽
`< Manage app` 플로팅 버튼에 가려졌고, 손가락 좌우 드래그로도 뒤쪽 탭을 꺼낼 수 없었다.

원인은 두 가지였다.
  1) 탭 컬럼이 `flex: 1 1 0` + `min-width: 0` 으로 줄어들어 8개가 컨테이너 폭에 맞춰
     찌그러졌다 → `scrollWidth == clientWidth` 라 `overflow-x: auto` 가 아무 일도 하지
     않았다(스크롤할 내용 자체가 없음). `touch-action` 도 없었다.
  2) 내비 오른쪽 끝에 플로팅 버튼 자리가 없어 스크롤해도 마지막 탭(MY)이 덮였다.

이 테스트는 모바일 미디어쿼리 규칙이 그 두 원인을 다시 만들지 않게 지킨다.
"""
from __future__ import annotations

import re

import mongomock
import pytest
import streamlit as st

from utils import db, ui
from utils.constants import SECURITY_QUESTIONS

NAV = 'div[class*="st-key-mainnav"]'
BLOCK = NAV + ' div[data-testid="stHorizontalBlock"]'
COL = NAV + ' div[data-testid="stColumn"]'


def _brace_block(css: str, start: int) -> str:
    """`start` 위치의 `{`부터 짝이 맞는 `}`까지 안쪽 텍스트를 돌려준다."""
    assert css[start] == "{", css[start:start + 40]
    depth = 0
    for i in range(start, len(css)):
        if css[i] == "{":
            depth += 1
        elif css[i] == "}":
            depth -= 1
            if depth == 0:
                return css[start + 1:i]
    raise AssertionError("닫는 중괄호를 찾지 못함")


def _rule(css: str, selector: str) -> str:
    idx = css.find(selector)
    assert idx >= 0, f"셀렉터가 없음: {selector}"
    return _brace_block(css, css.index("{", idx))


def _mobile_css(css: str | None = None) -> str:
    css = ui.BASE_CSS if css is None else css
    idx = css.find("@media (max-width: 768px)")
    assert idx >= 0, "모바일(≤768px) 미디어쿼리가 없음"
    return _brace_block(css, css.index("{", idx))


def _px(value: str) -> int:
    return int(re.sub(r"[^0-9]", "", value))


def test_mobile_nav_block_scrolls_sideways_with_a_finger():
    rule = _rule(_mobile_css(), BLOCK)
    assert "overflow-x: auto !important" in rule          # 가로 스크롤 컨테이너
    assert "overflow-y: hidden !important" in rule        # 세로 스크롤바/줄바꿈 방지
    assert "flex-wrap: nowrap !important" in rule         # 8줄로 쌓이지 않게
    assert "touch-action: pan-x" in rule                  # 손가락 가로 드래그 허용
    assert "-webkit-overflow-scrolling: touch" in rule    # iOS 관성 스크롤
    assert "overscroll-behavior-x: contain" in rule       # 드래그가 페이지 뒤로가기로 새지 않게


def test_mobile_nav_tabs_keep_their_own_width():
    """탭이 줄어들면 스크롤할 내용이 사라진다(제보의 근본 원인)."""
    rule = _rule(_mobile_css(), COL)
    assert "flex: 0 0 60px !important" in rule
    assert "min-width: 60px !important" in rule
    assert "max-width: 60px !important" in rule
    assert "1 1 0" not in rule, "컬럼이 다시 줄어들면 overflow-x: auto 가 무력화된다"


def test_mobile_nav_tabs_do_not_wrap_their_label():
    mobile = _mobile_css()
    btn = _rule(mobile, NAV + " .stButton > button")
    label = _rule(mobile, NAV + " .stButton > button p")
    assert "white-space: nowrap !important" in btn
    assert "white-space: nowrap !important" in label


def test_mobile_nav_reserves_room_for_manage_app_button():
    """우측 하단 플로팅 `< Manage app`(약 140~160px)이 마지막 탭을 덮지 않게."""
    rule = _rule(_mobile_css(), BLOCK)
    pad = re.search(r"padding:\s*0\s+(\d+)px\s+0\s+0\s*!important", rule)
    assert pad, f"오른쪽 여백 규칙이 없음: {rule[:200]}"
    assert _px(pad.group(1)) >= 160, "플로팅 버튼 폭(140~160px)보다 작은 여백"


def test_desktop_nav_keeps_equal_width_tabs():
    """데스크톱(>768px)은 지금처럼 8탭이 같은 폭으로 한 줄에 들어간다."""
    rule = _rule(ui.BASE_CSS, COL)  # 미디어쿼리 밖(첫 번째) 규칙
    assert "flex: 1 1 0 !important" in rule
    assert "display: flex !important" in _rule(ui.BASE_CSS, BLOCK)


@pytest.fixture(scope="module")
def seeded_user():
    class _FakeSecrets(dict):
        def get(self, key, default=None):
            return default

    st.secrets = _FakeSecrets()
    fake = mongomock.MongoClient()["sj_active_nav_test"]
    db.set_db_for_test(fake)
    db.init_indexes()
    ok, msg = db.create_user("navadmin", "pw123456", "내비테스터", "신호처리팀",
                             SECURITY_QUESTIONS[0], "답", db.invite_code())
    assert ok, msg
    return db.get_user_row(db.get_db().users.find_one({"username": "navadmin"}))


def test_nav_renders_all_tabs_in_one_row(seeded_user):
    """v3.0.0에서 🗺️ 코스 · 🤖 AI 코치 탭이 늘어 11개가 됐다(모바일은 가로 스크롤로 모두 접근)."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(__file__).replace("tests/test_mobile_nav.py", "app.py"),
                           default_timeout=60)
    at.session_state["user"] = seeded_user
    at.session_state["page"] = "home"
    at.run()
    assert not at.exception
    keys = {b.key for b in at.button if (b.key or "").startswith("nav_")}
    assert keys == {"nav_home", "nav_runs", "nav_courses", "nav_coach", "nav_events", "nav_hall",
                    "nav_chat", "nav_gallery", "nav_plaza", "nav_club", "nav_my"}
