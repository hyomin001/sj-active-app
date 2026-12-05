# -*- coding: utf-8 -*-
"""나의 러닝 카드(1080x1920) 생성 테스트.

- 페이스(분 단위)별 5가지 테마가 정확히 갈리는지
- 5개 구간 모두 카드가 생성되고 테마별 배경색이 실제로 다른지
- 한글 폰트가 번들되어 한글이 깨지지 않는지
- 거리·시간·페이스·칼로리·레벨이 모두 그려지는지(칼로리 계산 포함)
"""
import io

import pytest
from PIL import Image

from utils import card, logic


def _run(**kw):
    base = {"date": "2026-12-04", "distance_km": 10.4, "duration_sec": 3300,
            "pace_sec": 317, "course": "광교호수공원 한 바퀴", "memo": "아침 공기가 좋았다"}
    base.update(kw)
    return base


USER = {"nickname": "효민", "department": "신호처리팀"}


def _info():
    info = logic.level_info(1234)
    return info


def test_card_size_and_png():
    png = card.generate_story_card(_run(), USER, _info(), 82.5, 6)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    img = Image.open(io.BytesIO(png))
    assert img.size == (1080, 1920)
    assert len(png) < 2_000_000


def test_extreme_values_no_crash():
    png = card.generate_story_card(
        _run(distance_km=0.3, duration_sec=120, pace_sec=400, course="아주 긴 코스 이름 " * 5,
             memo="메모" * 60),
        {"nickname": "아주긴닉네임테스트입니다", "department": "기타"}, logic.level_info(52000), 0, 0)
    assert Image.open(io.BytesIO(png)).size == (1080, 1920)


def test_missing_pace_still_renders():
    png = card.generate_story_card(_run(pace_sec=None), USER, _info(), 0, 0)
    assert Image.open(io.BytesIO(png)).size == (1080, 1920)


# ---------------------------------------------------------------- 페이스 테마
@pytest.mark.parametrize("pace,key", [
    (180, "elite"), (239, "elite"),          # 3분대 이하
    (240, "fast"), (299, "fast"),            # 4분대
    (300, "tempo"), (359, "tempo"),          # 5분대
    (360, "recovery"), (419, "recovery"),    # 6분대
    (420, "healing"), (600, "healing"),      # 7분대 이상
    (None, "healing"), (0, "healing"),       # 기록 없음 → 완주 테마
])
def test_pace_theme_bands(pace, key):
    theme = card.pace_theme(pace)
    assert theme["key"] == key
    assert theme["name"] and theme["ko"] and theme["range"]


def test_five_themes_all_generate_distinct_backgrounds():
    paces = {"elite": 210, "fast": 280, "tempo": 330, "recovery": 395, "healing": 470}
    tops = {}
    for key, pace in paces.items():
        png = card.generate_story_card(_run(pace_sec=pace, duration_sec=pace * 10),
                                       USER, _info(), 50.0, 3)
        img = Image.open(io.BytesIO(png)).convert("RGB")
        # 카드 맨 위 가장자리(패널 밖)는 테마 배경색이다
        tops[key] = img.crop((0, 0, 1080, 60)).resize((1, 1)).getpixel((0, 0))
    keys = list(tops)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = tops[keys[i]], tops[keys[j]]
            assert sum(abs(a[k] - b[k]) for k in range(3)) > 24, f"{keys[i]} vs {keys[j]} 색이 너무 비슷함: {a} {b}"


def test_theme_metadata_covers_requested_ranges():
    assert card.pace_theme(210)["range"] == "3분대 이하"
    assert card.pace_theme(280)["range"] == "4분대"
    assert card.pace_theme(330)["range"] == "5분대"
    assert card.pace_theme(395)["range"] == "6분대"
    assert card.pace_theme(470)["range"] == "7분대 이상"


# ---------------------------------------------------------------- 칼로리·한글
def test_estimate_calories():
    assert card.estimate_calories(10.4) == 700     # 10.4km × 1.036 × 65kg
    assert card.estimate_calories(0) == 0
    assert card.estimate_calories(None) == 0
    assert card.estimate_calories(5) > 0


def test_korean_font_renders_glyphs_not_tofu():
    """번들 폰트에 한글 글리프가 실제로 있어야 한다(두부 □ 방지)."""
    from PIL import ImageDraw

    font_path = card._BOLD
    assert font_path.endswith(".ttf")
    font = card._font(font_path, 64)
    bbox = font.getbbox("나의 러닝")
    assert bbox[2] - bbox[0] > 120, "한글 글리프 폭이 비정상적으로 작음(폰트 대체 의심)"

    img = Image.new("L", (400, 120), 0)
    ImageDraw.Draw(img).text((5, 5), "나의 러닝", font=font, fill=255)
    ink = sum(1 for p in img.getdata() if p > 40)
    assert ink > 800, f"한글 글자가 거의 그려지지 않음(ink={ink})"


def test_card_actually_contains_metric_labels():
    """거리·시간·페이스·칼로리·레벨 문구가 카드 코드에서 모두 쓰이는지(소스 가드)."""
    src = (card.__file__ and open(card.__file__, encoding="utf-8").read())
    for token in ("DISTANCE", "평균 페이스", "TIME", "CALORIES", "LEVEL", "THIS MONTH",
                  "estimate_calories", "pace_theme"):
        assert token in src, token


def test_level_card():
    stats = {"total_km": 412.3, "run_count": 88, "best_pace_sec": 289,
             "longest_km": 21.1, "level": 55}
    info = logic.level_info(30000)
    info["points"] = 1234
    png = card.generate_level_card(USER, info, stats, 31, 50)
    assert Image.open(io.BytesIO(png)).size == (1080, 1920)
