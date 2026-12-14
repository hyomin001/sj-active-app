# -*- coding: utf-8 -*-
"""일정 만들기 폼: 날짜 후보 누락 없음 + 코스/뒤풀이 직접 입력 병합 테스트."""
import datetime as dt

from utils import logic
from utils.constants import AFTERPARTY_OPTIONS, COURSES
from views.events import _date_options, _merge_options


def test_date_options_cover_every_day_without_gap():
    opts = _date_options()
    today = logic.now_kst().date()
    values = list(opts.values())
    assert len(values) == 57  # 오늘 포함 8주
    assert values[0] == today.isoformat()
    # 하루도 빠지지 않고 연속
    for i, v in enumerate(values):
        assert v == (today + dt.timedelta(days=i)).isoformat()
    # 요일 표기가 모든 요일에 대해 존재
    labels = " ".join(opts.keys())
    for wd in ["월", "화", "수", "목", "금", "토", "일"]:
        assert f"({wd})" in labels


def test_merge_options_keeps_picks_and_adds_typed():
    out = _merge_options(["수원천 러닝코스"], "동탄호수공원 10km, 우리 동네 3km 루프")
    assert out == ["수원천 러닝코스", "동탄호수공원 10km", "우리 동네 3km 루프"]


def test_merge_options_dedupes_and_ignores_blank():
    out = _merge_options(["치킨", " 소바 "], " 치킨 , ,고기，")
    assert out == ["치킨", "소바", "고기"]
    assert _merge_options([], "") == []


def test_known_course_and_afterparty_options_present():
    names = [c["name"] for c in COURSES]
    for wanted in ["동탄호수공원 7km", "동탄호수공원 10km", "오산천 억새밭", "오산 시내 1.3km 루프"]:
        assert wanted in names
    for wanted in ["치킨", "소바", "뼈해장국", "고기"]:
        assert wanted in AFTERPARTY_OPTIONS
