# -*- coding: utf-8 -*-
"""🗺️ COURSE MAP 화면의 순수 도우미 — 시·도 필터 · 검색 · 지도에 그릴 항목 고르기.

Streamlit·DB에 의존하지 않아 테스트에서 그대로 import 해 검증할 수 있다.
화면(views/courses.py)은 여기서 고른 목록으로 카드와 지도를 그리기만 한다.
"""
from __future__ import annotations

from utils.constants import area_label, province_matches, province_of

# 코스 지도에서 보는 두 갈래 — 공유 코스(사람이 만든 코스) / 러너들의 GPX 기록(달린 경로)
SOURCE_COURSES = "📌 공유 코스"
SOURCE_RUNS = "🏃 러너들의 GPX 기록"
SOURCES = [SOURCE_COURSES, SOURCE_RUNS]

# 한 지도에 한꺼번에 그리는 경로 수(너무 많으면 선이 겹쳐 코스를 못 찾는다)
MAX_MAP_ROUTES = 8
ALL_PROVINCES = "전체"


def _norm(value) -> str:
    return str(value or "").strip().lower()


def matches_query(query, *values) -> bool:
    """검색어가 값들 중 어디에든 들어 있는지(공백으로 나눈 단어는 모두 만족해야 함)."""
    tokens = [token for token in _norm(query).split() if token]
    if not tokens:
        return True
    haystack = " ".join(_norm(value) for value in values)
    return all(token in haystack for token in tokens)


def course_matches(course: dict, province: str = "", query: str = "") -> bool:
    """공유 코스 한 건이 시·도 필터와 검색어에 맞는지."""
    course = course or {}
    area = course.get("area")
    if not province_matches(area, province):
        return False
    return matches_query(query, course.get("name"), area, province_of(area), area_label(area),
                         course.get("start_note"), course.get("description"), course.get("nickname"))


def run_matches(run: dict, province: str = "", query: str = "") -> bool:
    """공개 GPX 기록 한 건이 시·도 필터와 검색어에 맞는지(지역은 area → 소속 순)."""
    run = run or {}
    area = run.get("area") or run.get("department")
    if not province_matches(area, province):
        return False
    return matches_query(query, run.get("course"), area, province_of(area), area_label(area),
                         run.get("nickname"), run.get("memo"), run.get("date"))


def filter_courses(courses, province: str = "", query: str = "") -> list:
    return [course for course in (courses or []) if course_matches(course, province, query)]


def filter_runs(runs, province: str = "", query: str = "") -> list:
    return [run for run in (runs or []) if run_matches(run, province, query)]


def province_counts(items, area_of) -> dict:
    """{시·도: 개수} — 필터 드롭다운 옆에 '경기 3'처럼 보여 줄 때 쓴다."""
    counts: dict = {}
    for item in items or []:
        province = province_of(area_of(item))
        if province:
            counts[province] = counts.get(province, 0) + 1
    return counts


def route_entry(kind: str, item: dict, name: str, points, label: str, color: str = "") -> dict:
    """지도에 그릴 항목 하나. points가 2개 미만이면 None(핀 코스처럼 경로가 없는 항목)."""
    points = [point for point in (points or []) if len(point or []) >= 2]
    if len(points) < 2:
        return None
    return {
        "id": f'{kind}:{item.get("_id")}',
        "kind": kind,
        "item": item,
        "name": name or "코스",
        "points": points,
        "label": label or name or "코스",
        "color": color,
    }


def routes_of(entries, focus_id: str = "", limit: int = MAX_MAP_ROUTES) -> list:
    """지도에 그릴 경로 목록 — focus가 있으면 그 코스만(강조색), 없으면 앞에서 limit개."""
    entries = [entry for entry in (entries or []) if entry]
    target = next((entry for entry in entries if entry["id"] == focus_id), None)
    if target:
        return [{"points": target["points"], "label": target["label"],
                 "color": target.get("color") or "#FFC93A"}]
    return [{"points": entry["points"], "label": entry["label"], "color": entry.get("color") or ""}
            for entry in entries[:max(1, int(limit))]]


def find_entry(entries, focus_id: str):
    return next((entry for entry in (entries or []) if entry and entry["id"] == focus_id), None)


def progress_limits(total: int, shown: int, step: int = 12) -> int:
    """'더 보기'를 눌렀을 때 보여 줄 개수(남은 게 없으면 그대로)."""
    total, shown = int(total or 0), int(shown or 0)
    return min(total, max(shown, 0) + step) if shown < total else shown
