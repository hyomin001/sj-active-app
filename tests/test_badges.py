# -*- coding: utf-8 -*-
"""뱃지 도감/판정 테스트."""
from utils import logic
from utils.constants import BADGES, BADGE_BY_ID, BADGE_CATEGORIES


def test_badge_catalog_size_and_fields():
    assert len(BADGES) >= 30
    ids = [b["id"] for b in BADGES]
    assert len(ids) == len(set(ids)), "뱃지 id 중복"
    for b in BADGES:
        assert b["name"] and b["emoji"] and b["desc"]
        assert b["cat"] in BADGE_CATEGORIES
        assert b["op"] in ("gte", "lte", "bool")
    # 요구 기능(거리/최장/페이스/스트릭/미션/라이벌/레벨) 카테고리가 모두 존재
    cats = {b["cat"] for b in BADGES}
    for need in ["거리", "최장거리", "페이스", "스트릭", "미션", "라이벌", "레벨"]:
        assert need in cats


def test_distance_and_level_badges():
    stats = {"total_km": 120, "longest_km": 10, "run_count": 20, "level": 12,
             "join_order": 3, "best_pace_sec": None}
    gained = {b["id"] for b in logic.evaluate_badges(stats)}
    assert {"dist_10", "dist_50", "dist_100", "long_10", "long_5", "lv_10"} <= gained
    assert "dist_300" not in gained
    assert "long_half" not in gained
    # 페이스 기록이 없으면(None) 페이스 뱃지는 절대 지급되지 않는다
    assert not {"pace_4", "pace_5", "pace_6"} & gained


def test_pace_badges_lte():
    stats = {"best_pace_sec": 358}
    gained = {b["id"] for b in logic.evaluate_badges(stats)}
    assert {"pace_6", "pace_5"} <= gained
    assert "pace_4" not in gained
    stats = {"best_pace_sec": 299}
    assert "pace_4" in {b["id"] for b in logic.evaluate_badges(stats)}


def test_bool_badge_and_owned_skip():
    stats = {"allrounder": 1, "level": 25, "perfect_month": 0}
    gained = {b["id"] for b in logic.evaluate_badges(stats)}
    assert "allrounder" in gained and "lv_25" in gained
    assert "perfect_month" not in gained
    # 이미 가진 뱃지는 다시 지급 목록에 없음
    again = {b["id"] for b in logic.evaluate_badges(stats, owned_ids=["allrounder", "lv_25"])}
    assert "allrounder" not in again and "lv_25" not in again


def test_missing_stat_does_not_crash_or_award():
    assert logic.evaluate_badges({}) == []


def test_all_badges_have_unique_emoji_name_combo():
    names = [(b["name"], b["emoji"]) for b in BADGES]
    assert len(names) == len(set(names))


def test_badge_by_id_matches():
    for b in BADGES:
        assert BADGE_BY_ID[b["id"]]["name"] == b["name"]
