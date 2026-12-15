# -*- coding: utf-8 -*-
"""전국 시·도 지역 지원 검증.

① 지역 목록이 대한민국 17개 시·도 + 해외/기타를 모두 담는지
② 기존 값('수원', '동탄', '수원 러너')이 깨지지 않고 같은 시·도로 묶이는지
③ 가입·프로필·코스·레이스 화면의 지역 선택 UI가 같은 목록을 쓰는지
를 확인한다.
"""
from __future__ import annotations

import mongomock
import pytest
import streamlit as st

from utils import db, logic
from utils.constants import (
    COURSE_AREAS,
    DEFAULT_REGION,
    LEGACY_REGIONS,
    PROVINCES,
    REGIONS,
    SECURITY_QUESTIONS,
    area_label,
    dept_color,
    dept_icon,
    province_matches,
    province_of,
    region_choices,
)
from utils.coursemap import filter_courses

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]

EXPECTED_PROVINCES = [
    "서울", "경기", "인천", "강원", "충북", "충남", "대전", "세종",
    "전북", "전남", "광주", "경북", "경남", "대구", "울산", "부산",
    "제주", "해외/기타",
]


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


@pytest.fixture(autouse=True)
def fresh_db():
    db.set_db_for_test(mongomock.MongoClient()["sj_active_regions_test"])
    db.init_indexes()
    yield
    db.set_db_for_test(None)


def make_user(username="hyomin", nickname="효민", region="경기"):
    ok, msg = db.create_user(username, "pw123456", nickname, region,
                             SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    return db.get_user_row(db.authenticate(username, "pw123456"))


# ---------------------------------------------------------------- 목록
def test_provinces_cover_every_sido():
    assert PROVINCES == EXPECTED_PROVINCES
    assert len(PROVINCES) == len(set(PROVINCES)) == 18
    assert PROVINCES[-1] == "해외/기타"


def test_region_choices_put_provinces_first_and_keep_legacy_crews():
    choices = region_choices()
    assert choices == REGIONS + ["직접 입력"]
    assert choices[:len(PROVINCES)] == PROVINCES
    for crew in LEGACY_REGIONS:
        assert crew in choices, f"{crew} (기존 회원 호환) 누락"
    assert "수원 러너" in choices and "직장인 크루" in choices
    assert len(choices) == len(set(choices))
    assert DEFAULT_REGION in choices


def test_course_areas_are_provinces():
    assert COURSE_AREAS == PROVINCES


def test_every_province_has_icon_and_color():
    for province in PROVINCES:
        assert dept_icon(province) != "🏃"
        assert dept_color(province).startswith("#")


# ---------------------------------------------------------------- 기존 값 호환
def test_province_of_maps_legacy_city_and_crew_values():
    assert province_of("서울") == "서울"
    assert province_of("서울특별시") == "서울"
    assert province_of("경기도") == "경기"
    assert province_of("수원") == "경기"          # 기존 기록·코스의 시 이름
    assert province_of("동탄") == "경기"
    assert province_of("오산") == "경기"
    assert province_of("수원 러너") == "경기"      # v3.0.0 크루 이름
    assert province_of("안양 러너") == "경기"
    assert province_of("부산광역시 해운대구") == "부산"
    assert province_of("제주도") == "제주"
    assert province_of("개인 러너") == "해외/기타"
    assert province_of("화성시 매교동") == "경기"
    assert province_of("") == ""
    assert province_of("없는지역") == "해외/기타"


def test_province_matches():
    assert province_matches("수원", "경기")
    assert not province_matches("수원", "서울")
    assert province_matches("부산 러너", "부산")
    assert province_matches("아무값", "전체")
    assert province_matches("아무값", "")
    assert province_matches("이상한곳", "해외/기타")
    assert not province_matches("", "해외/기타")   # 빈 값은 '기타'에 넣지 않는다


def test_area_label_shows_province_and_original_name():
    assert area_label("수원") == "경기 · 수원"
    assert area_label("수원 러너") == "경기"
    assert area_label("부산") == "부산"
    assert area_label("") == "지역 미정"


def test_default_region_for_course_form():
    from utils.constants import default_region_for

    assert default_region_for("수원 러너") == "경기"     # 크루 이름도 시·도로
    assert default_region_for("부산") == "부산"
    assert default_region_for("해외/기타") == "해외/기타"  # 직접 고른 값은 존중
    assert default_region_for("신호처리팀") == "서울"       # 옛 부서·모르는 값은 첫 시·도
    assert default_region_for("") == "서울"


# ---------------------------------------------------------------- DB: 가입·프로필
def test_profile_accepts_every_province_and_keeps_legacy_display():
    user = make_user("runner", "러너", "수원 러너")
    assert db.users_map([user["id"]])[user["id"]]["department"] == "수원 러너"

    for province in PROVINCES:
        ok, msg = db.change_department(user["id"], province)
        assert ok, f"{province}: {msg}"
        assert db.users_map([user["id"]])[user["id"]]["department"] == province

    # 기존 자유 입력·크루 이름도 그대로 허용(기존 데이터 호환)
    assert db.change_department(user["id"], "화성 러너")[0]


def test_course_area_filter_matches_legacy_city_names():
    """기존 코스의 '수원'·'동탄'도 '경기' 필터에 잡혀야 한다."""
    courses = [
        {"_id": "a", "name": "수원천 야간런", "area": "수원"},
        {"_id": "b", "name": "동탄호수공원 7km", "area": "동탄"},
        {"_id": "c", "name": "해운대 러닝", "area": "부산"},
        {"_id": "d", "name": "지역 미정 코스", "area": ""},
    ]
    names = lambda rows: [c["name"] for c in rows]  # noqa: E731
    assert names(filter_courses(courses, "경기")) == ["수원천 야간런", "동탄호수공원 7km"]
    assert names(filter_courses(courses, "부산")) == ["해운대 러닝"]
    assert names(filter_courses(courses, "전체")) == [c["name"] for c in courses]


# ---------------------------------------------------------------- 화면
def _app():
    from streamlit.testing.v1 import AppTest
    st.secrets = _FakeSecrets()
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


def test_signup_and_my_page_offer_every_province():
    st.secrets = _FakeSecrets()
    make_user("screener", "가입확인", "경기")
    user = db.get_user_row(db.authenticate("screener", "pw123456"))

    at = _app()
    at.run()
    assert not at.exception, at.exception
    boxes = [s for s in at.selectbox if "지역" in (s.label or "")]
    assert boxes, "회원가입 지역 드롭다운을 찾지 못함"
    assert list(boxes[0].options) == region_choices()

    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "my"
    at.run()
    assert not at.exception, at.exception
    my_boxes = [s for s in at.selectbox if "지역" in (s.label or "")]
    assert my_boxes, "MY 화면 지역 드롭다운을 찾지 못함"
    options = list(my_boxes[0].options)
    for province in EXPECTED_PROVINCES:
        assert province in options, f"MY 화면에 {province} 없음"


def test_club_course_tab_uses_province_filter():
    st.secrets = _FakeSecrets()
    make_user("clubber", "클럽", "경기")
    user = db.get_user_row(db.authenticate("clubber", "pw123456"))
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "club"
    at.run()
    assert not at.exception, at.exception
    boxes = [s for s in at.selectbox if "지역" in (s.label or "")]
    assert boxes, "클럽 코스 탭 지역 필터를 찾지 못함"
    assert list(boxes[0].options) == ["전체"] + PROVINCES
