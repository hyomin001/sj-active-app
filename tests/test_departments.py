# -*- coding: utf-8 -*-
"""부서 목록(삼지전자 실제 조직도) 테스트.

2026-12-06 그룹웨어(gw.samji.com) 조직도를 그대로 반영했으므로,
① 목록에 실제 팀이 들어갔는지 ② 이모지·색이 빠짐없이 채워졌는지
③ 조직도 개편 전 이름(SW팀·HW팀·기구팀)으로 저장된 기존 회원이 깨지지 않는지를 본다.
"""
from pathlib import Path

import mongomock
import pytest
import streamlit as st

from utils import db
from utils.constants import (
    ALL_DEPARTMENTS,
    DEPARTMENTS,
    DEPT_COLORS,
    DEPT_ICONS,
    LEGACY_DEPARTMENTS,
    LEGACY_DEPT_RENAMES,
    SECURITY_QUESTIONS,
    dept_color,
    dept_icon,
)

ROOT = Path(__file__).resolve().parents[1]


class _FakeSecrets(dict):
    """secrets.toml이 없는 테스트 환경에서 st.secrets 접근 오류를 막는다(기본값 사용)."""

    def get(self, key, default=None):
        return default


@pytest.fixture(autouse=True)
def fresh_db():
    st.secrets = _FakeSecrets()
    client = mongomock.MongoClient()
    database = client["sj_active_test"]
    db.set_db_for_test(database)
    db.init_indexes()
    yield database
    db.set_db_for_test(None)


def test_departments_follow_real_org_chart():
    # 실제 조직도(연구소·통신사업부·제조부문·경영지원실)의 팀 이름이 모두 들어 있어야 한다.
    for team in [
        "신호처리팀", "S/W개발팀", "시스템개발팀",          # 연구소(R&D)
        "통신개발팀", "품질팀", "영업1팀", "영업2팀", "영업3팀", "국내영업팀", "해외영업팀",
        "생산기술팀", "제조팀", "구매/자재팀",                 # 제조부문
        "인사총무팀", "재경팀",                               # 경영지원실
        "임원실", "사업전략부문",
    ]:
        assert team in DEPARTMENTS, f"{team} 누락"
    # 맨 끝은 '기타', 중복 없음, UI 전용 값은 목록에 없음
    assert DEPARTMENTS[-1] == "기타"
    assert len(DEPARTMENTS) == len(set(DEPARTMENTS))
    assert "직접 입력" not in DEPARTMENTS
    # 옛 이름은 드롭다운에 노출하지 않는다
    for old in LEGACY_DEPARTMENTS:
        assert old not in DEPARTMENTS
        assert old in ALL_DEPARTMENTS
        assert old in LEGACY_DEPT_RENAMES


def test_every_department_has_icon_and_color():
    for dept in ALL_DEPARTMENTS:
        assert DEPT_ICONS.get(dept), f"{dept} 이모지 없음"
        assert DEPT_COLORS.get(dept, "").startswith("#"), f"{dept} 색상 없음"
        assert len(DEPT_COLORS[dept]) in (4, 7), f"{dept} 색상 형식 이상"


def test_icon_and_color_fallback_for_unknown_department():
    # DB에 예전/직접 입력 값이 남아 있어도 화면이 깨지지 않아야 한다.
    assert dept_icon("없는팀") == "🏃"
    assert dept_color("없는팀") == "#FF7A8A"


def test_change_department_accepts_new_and_legacy_names():
    ok, msg = db.create_user("hyomin", "pw123456", "효민", "시스템개발팀",
                             SECURITY_QUESTIONS[0], "수원", "SJACTIVE")
    assert ok, msg
    user = db.get_user_row(db.authenticate("hyomin", "pw123456"))

    # 새 조직도 이름으로 변경
    assert db.change_department(user["id"], "S/W개발팀")[0]
    assert db.users_map([user["id"]])[user["id"]]["department"] == "S/W개발팀"

    # 조직도 개편 전 이름도 기존 회원 저장값이므로 계속 허용
    assert db.change_department(user["id"], "HW팀")[0]
    assert db.users_map([user["id"]])[user["id"]]["department"] == "HW팀"

    # 목록에 없는 값은 거부
    assert not db.change_department(user["id"], "없는팀")[0]
    assert not db.change_department(user["id"], "")[0]


def test_signup_dropdown_lists_real_departments():
    """회원가입 화면의 소속팀 드롭다운이 조직도 목록 + '직접 입력'을 그대로 보여줘야 한다."""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    at.run()
    assert not at.exception, at.exception

    dept_boxes = [s for s in at.selectbox if "소속팀" in (s.label or "")]
    assert dept_boxes, "회원가입 소속팀 드롭다운을 찾지 못함"
    options = list(dept_boxes[0].options)
    assert options == DEPARTMENTS + ["직접 입력"]
    assert options[-2] == "기타" and options[-1] == "직접 입력"
    assert "신호처리팀" in options and "시스템개발팀" in options
    assert "SW팀" not in options and "HW팀" not in options


def test_my_page_guides_legacy_department():
    """옛 이름(SW팀)으로 저장된 회원은 MY 탭에서 새 팀 이름 안내를 받고, 화면이 깨지지 않아야 한다."""
    from streamlit.testing.v1 import AppTest

    ok, msg = db.create_user("olduser", "pw123456", "옛회원", "SW팀",
                             SECURITY_QUESTIONS[0], "수원", "SJACTIVE")
    assert ok, msg
    user = db.get_user_row(db.authenticate("olduser", "pw123456"))

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    at.session_state["user"] = user
    at.session_state["page"] = "my"
    at.run()
    assert not at.exception, at.exception
    assert not [e.value for e in at.error]

    captions = "\n".join(c.value or "" for c in at.caption)
    assert "S/W개발팀" in captions, "옛 부서 이름 안내가 없다"
    # 안내만 하고 저장값은 그대로 둔다(운영 DB/기존 회원 데이터 보존)
    assert db.users_map([user["id"]])[user["id"]]["department"] == "SW팀"
