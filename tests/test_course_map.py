# -*- coding: utf-8 -*-
"""COURSE MAP 개선 검증 — 시·도 필터 · 검색 · 공유 코스/GPX 기록 분리 · 지도에서 보기.

· 순수 함수(utils/coursemap.py, logic.difficulty_of)를 먼저 검증하고,
· 실제 앱 화면(AppTest)에서 필터·검색·탭 전환·지도 포커스가 동작하는지 확인한다.
"""
from __future__ import annotations

import pathlib

import mongomock
import pytest
import streamlit as st

from utils import db, logic, mapview
from utils.constants import PROVINCES, SECURITY_QUESTIONS
from utils.coursemap import (MAX_MAP_ROUTES, SOURCE_COURSES, SOURCE_RUNS, course_matches,
                             filter_runs, find_entry, matches_query, progress_limits,
                             route_entry, routes_of, run_matches)

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


# ---------------------------------------------------------------- 순수 함수
def test_matches_query_requires_every_token():
    assert matches_query("", "아무거나")
    assert matches_query("수원천", "수원천 야간런")
    assert matches_query("수원 천", "수원천 야간런")        # 띄어쓰기 무시
    assert matches_query("야간 수원", "수원천 야간런")      # 단어 순서 무관
    assert not matches_query("부산", "수원천 야간런")


def test_course_matches_by_province_and_search():
    course = {"name": "수원천 야간런", "area": "수원", "nickname": "효민",
              "start_note": "매교동 입구", "description": "조명 밝은 평지"}
    assert course_matches(course, "전체", "")
    assert course_matches(course, "경기", "")            # '수원' → 경기
    assert not course_matches(course, "부산", "")
    assert course_matches(course, "", "야간")
    assert course_matches(course, "", "경기")            # 시·도 이름으로도 검색
    assert course_matches(course, "", "효민")
    assert course_matches(course, "", "매교동")
    assert not course_matches(course, "", "해운대")


def test_run_matches_uses_area_or_department():
    run = {"course": "수원천", "area": "", "department": "수원 러너",
           "nickname": "효민", "memo": "아침 러닝", "date": "2026-12-16"}
    assert run_matches(run, "경기", "")
    assert not run_matches(run, "서울", "")
    assert run_matches(run, "", "아침")
    assert run_matches(run, "", "수원천")


def test_filter_helpers_keep_order():
    courses = [{"name": "A", "area": "부산"}, {"name": "B", "area": "수원"}]
    assert [c["name"] for c in filter_runs(courses, "", "")] == ["A", "B"]
    assert [c["name"] for c in filter_runs(courses, "경기", "")] == ["B"]


def test_route_entry_needs_two_points_and_routes_of_focus():
    short = route_entry("course", {"_id": "1"}, "핀", [[37.1, 127.0]], "핀")
    assert short is None
    one = route_entry("course", {"_id": "1"}, "수원천", [[37.1, 127.0], [37.2, 127.1]], "수원천 · 5km")
    two = route_entry("run", {"_id": "2"}, "해운대", [[35.1, 129.0], [35.2, 129.1]], "효민 · 7km")
    assert one["id"] == "course:1" and one["kind"] == "course"

    both = routes_of([one, two])
    assert len(both) == 2
    focused = routes_of([one, two], focus_id="run:2")
    assert len(focused) == 1 and focused[0]["label"] == "효민 · 7km"
    assert focused[0]["color"] == "#FFC93A"                  # 강조색
    assert len(routes_of([one, two], limit=1)) == 1
    assert find_entry([one, two], "course:1")["name"] == "수원천"
    assert find_entry([one, two], "course:9") is None
    assert len(routes_of([one], focus_id="none")) == 1


def test_map_limit_constant_is_reasonable():
    assert 3 <= MAX_MAP_ROUTES <= 20


def test_progress_limits():
    assert progress_limits(3, 12) == 12
    assert progress_limits(30, 12) == 24
    assert progress_limits(20, 18) == 20


def test_difficulty_from_elevation_per_km():
    assert logic.difficulty_of(5.0, 5)["key"] == "easy"        # 1m/km
    assert logic.difficulty_of(5.0, 50)["key"] == "normal"     # 10m/km
    assert logic.difficulty_of(5.0, 150)["key"] == "hard"      # 30m/km
    assert logic.difficulty_of(5.0, 0)["key"] == "unknown"     # 고도 정보 없음
    assert logic.difficulty_of(0, 0)["key"] == "unknown"
    assert logic.difficulty_of(10.0, 20)["label"] == "쉬움"     # 2m/km (평지)


def test_focused_map_renders_single_polyline():
    entry = route_entry("course", {"_id": "1"}, "수원천", [[37.26, 127.03], [37.27, 127.04]], "수원천")
    fmap = mapview.routes_map(routes_of([entry], focus_id=entry["id"]))
    assert fmap is not None and "polyline" in fmap.get_root().render().lower()


# ---------------------------------------------------------------- 화면
@pytest.fixture(scope="module")
def seeded():
    st.secrets = _FakeSecrets()
    db.set_db_for_test(mongomock.MongoClient()["sj_active_coursemap_test"])
    db.init_indexes()
    ok, msg = db.create_user("hyomin", "pw123456", "효민", "경기", SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    ok, msg = db.create_user("busan", "pw123456", "부산러너", "부산", SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    user = db.get_user_row(db.authenticate("hyomin", "pw123456"))
    mate = db.get_user_row(db.authenticate("busan", "pw123456"))
    db.create_course(user, "수원천 야간런", area="수원", start_note="매교동 입구",
                     description="조명 밝은 평지 5.2km", distance_km=5.2,
                     route_points=[[37.26, 127.03], [37.27, 127.04]], elevation_gain=32)
    db.create_course(mate, "해운대 바닷길", area="부산", distance_km=6.0,
                     route_points=[[35.16, 129.16], [35.17, 129.17]], elevation_gain=6)
    db.create_course(mate, "핀만 있는 코스", area="부산", distance_km=3.0)
    db.save_run(mate, logic.today_kst(), 8.4, 0, 45, 0, course="해운대 바닷길",
                route_points=[[35.16, 129.16], [35.165, 129.165]], elevation_gain=14,
                share_public=True, source="gpx")
    return user, mate


def _app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


def _open(user):
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "courses"
    at.run()
    return at


def _text(at) -> str:
    return ("\n".join(m.value or "" for m in at.markdown) + "\n"
            + "\n".join(c.value or "" for c in at.caption))


def test_course_page_has_province_filter_search_and_source_tabs(seeded):
    user, _mate = seeded
    at = _open(user)
    assert not at.exception, at.exception
    boxes = {b.key: b for b in at.selectbox}
    assert list(boxes["course_province_filter"].options) == ["전체"] + PROVINCES
    texts = {t.key: t for t in at.text_input}
    assert "course_query" in texts and "검색" in (texts["course_query"].label or "")
    radio = {r.key: r for r in at.radio}["course_source_v2"]
    assert list(radio.options) == [SOURCE_COURSES, SOURCE_RUNS]
    assert radio.value == SOURCE_COURSES


def test_course_cards_show_region_difficulty_author_and_map_button(seeded):
    user, _mate = seeded
    at = _open(user)
    text = _text(at)
    assert "수원천 야간런" in text
    assert "경기 · 수원" in text          # 지역 배지(시·도 + 시 이름)
    assert "⛰ +32m" in text              # 고도
    assert "보통" in text                 # 난이도(32m/5.2km ≈ 6m/km)
    assert "효민" in text                 # 작성자
    map_buttons = [b for b in at.button if "지도에서 보기" in (b.label or "")]
    assert map_buttons, "지도에서 보기 버튼이 없다"
    # 경로가 없는 핀 코스는 지도 버튼 대신 안내
    assert "핀 코스(경로 없음)" in text


def _course_list_ids(at) -> set:
    """코스 지도 '공유 코스' 목록에 그려진 코스 id 집합(좋아요 버튼 키)."""
    return {b.key[len("clike_"):] for b in at.button if (b.key or "").startswith("clike_")}


def test_province_filter_narrows_course_list(seeded):
    user, _mate = seeded
    suwon = str(db.get_db().courses.find_one({"name": "수원천 야간런"})["_id"])
    busan = str(db.get_db().courses.find_one({"name": "해운대 바닷길"})["_id"])
    at = _open(user)
    assert {suwon, busan} <= _course_list_ids(at)

    at.selectbox(key="course_province_filter").set_value("부산")
    at.run()
    assert not at.exception, at.exception
    shown = _course_list_ids(at)
    assert busan in shown and suwon not in shown
    assert any("· 부산" in (c.value or "") and "공유 코스" in (c.value or "")
               for c in at.caption)


def test_search_filters_courses_and_runs(seeded):
    user, _mate = seeded
    suwon = str(db.get_db().courses.find_one({"name": "수원천 야간런"})["_id"])
    busan = str(db.get_db().courses.find_one({"name": "해운대 바닷길"})["_id"])
    at = _open(user)
    at.text_input(key="course_query").set_value("해운대")
    at.run()
    shown = _course_list_ids(at)
    assert busan in shown and suwon not in shown
    assert any('"해운대" 검색' in (c.value or "") for c in at.caption)


def test_gpx_record_tab_separates_runner_routes(seeded):
    user, _mate = seeded
    at = _open(user)
    at.radio(key="course_source_v2").set_value(SOURCE_RUNS)
    at.run()
    assert not at.exception, at.exception
    text = _text(at)
    assert "러너들의 GPX 기록" in text
    assert "부산러너" in text              # 카드의 작성자
    assert "⛰ +14m" in text               # 고도 배지
    assert [b for b in at.button if "지도에서 보기" in (b.label or "")]
    # GPX 기록 탭에서는 공유 코스 목록을 그리지 않는다(두 갈래를 섞지 않음)
    assert _course_list_ids(at) == set()
    assert not [b for b in at.button if "이 코스 도전하기" in (b.label or "")]


def test_map_focus_from_card_moves_the_map(seeded):
    user, _mate = seeded
    at = _open(user)
    course = db.get_db().courses.find_one({"name": "수원천 야간런"})
    entry_key = f"course:{course['_id']}"
    button = next(b for b in at.button if b.key == f"cfocus_{course['_id']}")
    button.click()
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["course_focus"] == entry_key
    assert any("🎯" in (c.value or "") for c in at.caption)
    # 다시 누르면 포커스가 풀린다
    next(b for b in at.button if b.key == f"cfocus_{course['_id']}").click()
    at.run()
    assert at.session_state["course_focus"] in (None, "")


def test_map_focus_ignores_items_filtered_out(seeded):
    """포커스된 코스가 필터 밖으로 사라지면 지도는 필터 결과로 돌아간다."""
    user, _mate = seeded
    at = _open(user)
    course = db.get_db().courses.find_one({"name": "수원천 야간런"})
    at.session_state["course_focus"] = f"course:{course['_id']}"
    at.selectbox(key="course_province_filter").set_value("부산")
    at.run()
    assert not at.exception, at.exception
    assert not any("🎯" in (c.value or "") for c in at.caption)
