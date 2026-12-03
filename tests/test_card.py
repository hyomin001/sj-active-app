# -*- coding: utf-8 -*-
"""인스타 스토리 카드(1080x1920) 생성 테스트."""
import io

from PIL import Image

from utils import card, logic


def _run(**kw):
    base = {"date": "2026-12-04", "distance_km": 10.4, "duration_sec": 3300,
            "pace_sec": 317, "course": "광교호수공원 한 바퀴", "memo": "아침 공기가 좋았다"}
    base.update(kw)
    return base


def test_story_card_size_and_png():
    user = {"nickname": "효민", "department": "신호처리팀"}
    png = card.generate_story_card(_run(), user, logic.level_info(1234), 82.5, 6)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    img = Image.open(io.BytesIO(png))
    assert img.size == (1080, 1920)
    assert len(png) < 2_000_000


def test_story_card_extreme_values_no_crash():
    user = {"nickname": "아주긴닉네임테스트입니다", "department": "기타"}
    png = card.generate_story_card(
        _run(distance_km=0.3, duration_sec=120, pace_sec=400, course="아주 긴 코스 이름 " * 5,
             memo="메모" * 60),
        user, logic.level_info(52000), 0, 0)
    assert Image.open(io.BytesIO(png)).size == (1080, 1920)


def test_level_card():
    user = {"nickname": "효민", "department": "신호처리팀"}
    stats = {"total_km": 412.3, "run_count": 88, "best_pace_sec": 289,
             "longest_km": 21.1, "level": 55}
    info = logic.level_info(30000)
    info["points"] = 1234
    png = card.generate_level_card(user, info, stats, 31, 50)
    assert Image.open(io.BytesIO(png)).size == (1080, 1920)
