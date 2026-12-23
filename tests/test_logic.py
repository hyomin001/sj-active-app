# -*- coding: utf-8 -*-
"""핵심 순수 로직 테스트: 페이스·레벨·스트릭·챌린지·정산·라이벌."""
import datetime as dt

import pytest

from utils import logic
from utils.constants import exp_to_next, grade_for_level, MAX_LEVEL


def test_pace_and_time_format():
    assert logic.calc_pace(1800, 5.0) == 360
    assert logic.calc_pace(0, 5.0) is None
    assert logic.calc_pace(1800, 0) is None
    assert logic.fmt_pace(332) == "5'32\""
    assert logic.fmt_pace(None) == "-"
    assert logic.fmt_pace(360) == "6'00\""
    assert logic.parse_hms(1, 2, 3) == 3723
    assert logic.parse_hms("", "", "") == 0
    assert logic.parse_mmss("5:32") == 332
    assert logic.parse_mmss("5:32/km") == 332
    assert logic.parse_mmss("abc") is None
    assert logic.parse_mmss("5:75") is None
    assert logic.fmt_duration(3725) == "1:02:05"
    assert logic.fmt_duration(372) == "06:12"
    assert logic.fmt_duration_ko(3725) == "1시간 2분 5초"
    assert logic.pace_grade(332) == "5분대"


def test_km_format():
    # v3.2.5 — 최대 소수 둘째 자리까지 표시(이전 %.1f 고정 포맷에서 바뀜)
    assert logic.fmt_km(12.345) == "12.35"
    assert logic.fmt_km(12.25) == "12.25"
    assert logic.fmt_km(12.2) == "12.2"
    assert logic.fmt_km(5.0) == "5.0"
    assert logic.fmt_km(12.20) == "12.2"
    assert logic.fmt_km(None) == "0.0"
    assert logic.fmt_km_trim(10.0) == "10"
    assert logic.fmt_km_trim(10.5) == "10.5"


def test_level_curve_total_and_boundaries():
    total_max = sum(exp_to_next(lv) for lv in range(1, MAX_LEVEL))
    assert total_max == 52470
    assert logic.exp_for_level_start(1) == 0
    assert logic.exp_for_level_start(2) == 40
    assert logic.level_from_exp(0) == 1
    assert logic.level_from_exp(39) == 1
    assert logic.level_from_exp(40) == 2
    assert logic.level_from_exp(total_max) == 100
    assert logic.level_from_exp(total_max + 99999) == 100

    info = logic.level_info(0)
    assert info["level"] == 1 and info["exp_needed"] == 40 and info["progress"] == 0
    info = logic.level_info(60)
    assert info["level"] == 2 and info["exp_in_level"] == 20
    info = logic.level_info(total_max)
    assert info["is_max"] and info["progress"] == 1.0
    # 레벨이 오를수록 필요한 EXP가 늘어난다
    assert exp_to_next(50) > exp_to_next(1)


def test_grade_bands():
    assert grade_for_level(1)["name"] == "워킹 새싹"
    assert grade_for_level(9)["name"] == "워킹 새싹"
    assert grade_for_level(10)["name"] == "5K 루키"
    assert grade_for_level(24)["name"] == "5K 루키"
    assert grade_for_level(25)["name"] == "페이스 메이커"
    assert grade_for_level(45)["name"] == "하프 정복자"
    assert grade_for_level(70)["name"] == "4분대 마스터"
    assert grade_for_level(90)["name"] == "삼지 레전드"
    assert grade_for_level(100)["name"] == "런에브리데이 그랜드마스터"
    assert grade_for_level(0)["name"] == "워킹 새싹"
    assert grade_for_level(999)["name"] == "런에브리데이 그랜드마스터"


def test_run_rewards():
    assert logic.run_rewards(10) == (125, 25)
    assert logic.run_rewards(0) == (0, 0)
    assert logic.run_rewards(3.2) == (57, 11)


def test_streak():
    today = "2026-12-04"
    dates = ["2026-12-04", "2026-12-03", "2026-12-02", "2026-11-30"]
    assert logic.streak_from_dates(dates, today) == 3
    # 오늘 기록이 없어도 어제까지 이어졌으면 유지
    assert logic.streak_from_dates(dates[1:], today) == 2
    assert logic.streak_from_dates([], today) == 0
    assert logic.max_streak(dates) == 3
    assert logic.max_streak(["2026-01-01", "2026-01-02", "2026-01-05"]) == 2


def test_challenge_progress():
    p = logic.challenge_progress(150, 300)
    assert p["pct"] == 50 and not p["done"] and p["remaining"] == 150
    p = logic.challenge_progress(320, 300)
    assert p["done"] and p["ratio"] == 1.0
    p = logic.challenge_progress("bad", None)
    assert p["total"] == 0 and p["target"] == 1


def test_week_and_month():
    d = dt.date(2026, 12, 4)  # 금요일
    monday, sunday = logic.week_bounds(d)
    assert monday == dt.date(2026, 11, 30)
    assert sunday == dt.date(2026, 12, 6)
    assert logic.week_key(d) == "2026-11-30"
    assert logic.month_key(d) == "2026-12"
    assert logic.month_label("2026-12") == "2026년 12월"
    assert logic.in_week("2026-12-01", d)
    assert not logic.in_week("2026-11-29", d)
    assert logic.in_month("2026-12-31", "2026-12")


def test_settlement():
    s = logic.settle(120000, 5, 100)
    assert s["per_person"] == 24000 and s["diff"] == 0
    s = logic.settle(100000, 3, 1000)
    assert s["per_person"] == 34000 and s["collected"] == 102000 and s["diff"] == 2000
    s = logic.settle(10000, 3, 1)
    assert s["per_person"] == 3334 and s["diff"] == 2
    assert logic.settle(0, 0, 100)["people"] == 1
    text = logic.settlement_text(120000, 5, 100, "12월 정기런", ["효민", "유림"], "카카오뱅크 3333")
    assert "1인당: 24,000원" in text
    assert "12월 정기런" in text
    assert "카카오뱅크 3333" in text


def test_rival_result():
    assert logic.rival_result(10, 300, 8, 290) == "win"
    assert logic.rival_result(8, 300, 10, 290) == "lose"
    # 거리가 같으면 페이스가 빠른 쪽 승
    assert logic.rival_result(10, 300, 10, 310) == "win"
    assert logic.rival_result(10, 310, 10, 300) == "lose"
    assert logic.rival_result(10, 300, 10, 300) == "draw"
    assert logic.rival_result(0, None, 0, None) == "draw"
    assert logic.rival_result(5, None, 5, 300) == "lose"


def test_rank_rows_ties():
    rows = [{"n": "a", "km": 10}, {"n": "b", "km": 10}, {"n": "c", "km": 7}]
    ranked = logic.rank_rows(rows, "km")
    assert [r["rank"] for r in ranked] == [1, 1, 3]
    paced = [{"n": "a", "p": 330}, {"n": "b", "p": 320}]
    ranked = logic.rank_rows(paced, "p", reverse=False)
    assert ranked[0]["n"] == "b" and ranked[0]["rank"] == 1


def test_mission_requirement():
    assert logic.mission_requirement("run_km:3") == ("run_km", 3.0)
    assert logic.mission_requirement("pace_max:419") == ("pace_max", 419.0)
    assert logic.mission_requirement("chat") == ("chat", None)
    assert logic.mission_requirement("") == ("manual", None)
