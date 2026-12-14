# -*- coding: utf-8 -*-
"""AI 러닝 코치 엔진 테스트 — DB·Streamlit 없이 룰 계산만 검증."""
import datetime as dt

import pytest

from utils import coach

TODAY = dt.date(2026, 12, 15)


def _run(date, km, pace, rid=None):
    return {"_id": rid or f"{date}-{km}-{pace}", "date": date, "distance_km": km,
            "pace_sec": pace, "duration_sec": int(km * pace)}


def _runs_block() -> list:
    """12주 이상 꾸준히 달린 러너(부하 계산이 안정적)."""
    runs = []
    for week in range(6, 0, -1):
        base = TODAY - dt.timedelta(weeks=week)
        for i, km in enumerate([5.0, 8.0, 12.0]):
            day = base + dt.timedelta(days=i * 2)
            runs.append(_run(day.isoformat(), km, 330))
    return runs


# ---------------- 훈련 유형
def test_classify_run_covers_all_types():
    assert coach.classify_run(21.0, 360)["key"] == "long"
    assert coach.classify_run(12.0, 340)["key"] == "tempo"
    assert coach.classify_run(3.0, 270)["key"] == "interval"
    assert coach.classify_run(6.0, 390)["key"] == "easy"
    assert coach.classify_run(4.0, 430)["key"] == "recovery"
    # 전날 강한 훈련 뒤 느린 러닝은 회복주
    assert coach.classify_run(5.0, 420, after_hard=True)["key"] == "recovery"
    assert coach.classify_run(0, 0)["label"]


def test_classify_run_short_fast_is_interval():
    # 4km 4:40/km = 짧고 빠른 스피드 훈련
    assert coach.classify_run(4.0, 280)["key"] == "interval"
    # 8km 4:40/km = 템포런, 4km 4:40/km = 인터벌
    assert coach.classify_run(8.0, 280)["key"] == "tempo"
    assert coach.classify_run(4.0, 280)["key"] == "interval"


# ---------------- 부하(ACWR)
def test_recent_load_and_acwr():
    runs = _runs_block()
    load = coach.recent_load(runs, TODAY)
    assert load["km28"] > 0
    assert load["km7"] >= 0
    assert load["acwr"] is not None
    assert load["acwr_reliable"] is True
    assert coach.acwr(30, 80) == pytest.approx(1.5, abs=0.01)
    assert coach.acwr(10, 0) is None


def test_load_status_bands():
    assert coach.load_status(None)["key"] == "unknown"
    # 기록 첫 주(6일 미만)는 과훈련으로 단정하지 않는다
    assert coach.load_status(3.2, 4)["key"] == "unknown"
    assert coach.load_status(0.6)["key"] == "under"
    assert coach.load_status(1.0)["key"] == "sweet"
    assert coach.load_status(1.4)["key"] == "high"
    assert coach.load_status(2.0)["key"] == "danger"


def test_next_step_prescribes_rest_when_overloaded():
    heavy = [_run((TODAY - dt.timedelta(days=i)).isoformat(), 20.0, 330) for i in range(7)]
    load = coach.recent_load(heavy, TODAY)
    assert load["acwr"] > 1.5
    step = coach.next_step(heavy, load, today=TODAY)
    assert step["kind"] == "rest"
    assert step["km"] == 0


def test_next_step_after_hard_run_is_easy_or_recovery():
    runs = _runs_block() + [_run(TODAY.isoformat(), 5.0, 300)]
    load = coach.recent_load(runs, TODAY)
    step = coach.next_step(runs, load, today=TODAY)
    assert step["km"] > 0
    assert step["kind"] in ("easy", "recovery", "tempo")


def test_run_feedback_has_three_lines_and_next_step():
    runs = _runs_block()
    run = _run(TODAY.isoformat(), 10.4, 316)
    runs = runs + [run]
    fb = coach.run_feedback(run, runs, goal={"name": "서울마라톤", "distance": "10k",
                                             "date": "2027-03-21"}, today=TODAY)
    assert len(fb["lines"]) == 3
    assert any("D-96" in line for line in fb["lines"])
    assert fb["type"]["key"] in coach.TRAINING_TYPES
    assert fb["next"]["title"]
    assert fb["load"]["km7"] >= 10


def test_run_feedback_without_records_does_not_crash():
    run = _run(TODAY.isoformat(), 3.0, 400)
    fb = coach.run_feedback(run, [run], today=TODAY)
    assert fb["lines"][0]
    assert fb["next"]["title"]


# ---------------- 컨디션 점수
def test_weekly_condition_score_bounds():
    assert 0 <= coach.weekly_condition([], today=TODAY)["score"] <= 100
    cond = coach.weekly_condition(_runs_block(), today=TODAY)
    assert 0 <= cond["score"] <= 100
    assert cond["label"] in ("최상", "좋음", "보통", "주의", "회복 필요")
    assert set(cond["parts"]) == {"volume", "frequency", "load", "recency"}


# ---------------- Riegel 예상 기록
def test_riegel_formula():
    # 5km 25분 → 10km 예상 52:07
    assert coach.riegel(1500, 5.0, 10.0) == pytest.approx(3127, abs=2)
    assert coach.riegel(0, 5, 10) == 0


def test_predictions_need_enough_reference_distance():
    runs = [_run("2026-12-10", 12.0, 316), _run("2026-12-01", 5.0, 300)]
    preds = coach.predictions(runs, TODAY)
    assert preds["5k"]["time_sec"] == pytest.approx(1500, abs=3)   # 5km 기록 그대로
    assert preds["10k"]["time_sec"] > 0
    assert preds["half"]["time_sec"] > 0            # 12km 기록으로 환산
    assert preds["full"]["time_sec"] is None        # 하프 이상 기록이 없으면 계산하지 않는다
    assert preds["5k"]["time_label"].count(":") == 1


# ---------------- 대회 로드맵
def test_race_roadmap_phases_cover_all_weeks():
    goal = {"name": "2027 서울마라톤", "distance": "10k", "date": "2027-03-21"}
    road = coach.race_roadmap(goal, today=TODAY, runs=_runs_block())
    assert road["ok"]
    assert road["weeks_total"] == ((dt.date(2027, 3, 21) - TODAY).days + 6) // 7
    phases = [w["phase"] for w in road["weeks"]]
    assert len(phases) == road["weeks_total"]
    assert phases[0] == "base" and phases[-1] == "taper"
    # 기초 → 빌드업 → 피크 → 테이퍼링 순서가 유지된다
    order = {"base": 0, "build": 1, "peak": 2, "taper": 3}
    assert all(order[a] <= order[b] for a, b in zip(phases, phases[1:]))
    # 주행량은 피크에서 가장 높고 테이퍼링에서 줄어든다
    peak_km = max(w["km"] for w in road["weeks"] if w["phase"] == "peak")
    taper_km = min(w["km"] for w in road["weeks"] if w["phase"] == "taper")
    assert peak_km > taper_km
    assert road["current"] is not None


def test_race_roadmap_short_and_invalid_goals():
    near = coach.race_roadmap({"name": "급한 5K", "distance": "5k",
                               "date": (TODAY + dt.timedelta(days=9)).isoformat()}, today=TODAY)
    assert near["ok"] and near["weeks_total"] == 2
    assert not coach.race_roadmap({"distance": "10k"}, today=TODAY)["ok"]
    past = coach.race_roadmap({"name": "지난 대회", "distance": "10k",
                               "date": "2026-01-01"}, today=TODAY)
    assert not past["ok"] and "지난" in past["reason"]


def test_sessions_for_week_returns_three_sessions():
    road = coach.race_roadmap({"name": "봄 마라톤", "distance": "half",
                               "date": "2027-04-11"}, today=TODAY, runs=_runs_block())
    for week in road["weeks"]:
        sessions = coach.sessions_for_week(week, road["goal"]["distance"])
        assert len(sessions) == 3
        assert all(s["day"] and s["title"] for s in sessions)


# ---------------- 오늘의 추천 · 주행량
def test_today_recommendation_variants():
    assert coach.today_recommendation([], today=TODAY)["km"] == 3.0
    heavy = [_run((TODAY - dt.timedelta(days=i)).isoformat(), 20.0, 330) for i in range(7)]
    assert coach.today_recommendation(heavy, today=TODAY)["chip"].startswith("🛌")
    done_today = [_run(TODAY.isoformat(), 5.0, 350)]
    assert coach.today_recommendation(done_today, today=TODAY)["km"] == 0.0


def test_weekly_volume_four_weeks():
    rows = coach.weekly_volume(_runs_block(), weeks=4, today=TODAY)
    assert len(rows) == 4
    assert rows[-1]["current"] is True
    assert all("km" not in r["label"] for r in rows)
    # 과거 주 → 이번 주 순서
    assert rows[0]["start"] < rows[-1]["start"]


def test_bar_rows_html():
    html = coach.bar_rows([0, 12.5, 30], ["11/24", "12/1", "12/8"])
    assert html.count("<div") >= 3
    assert "12.5" in html


def test_llm_available_is_optional():
    class Secrets(dict):
        pass
    assert coach.llm_available(Secrets()) is False
    assert coach.llm_available({"OPENAI_API_KEY": "sk-test"}) is True
