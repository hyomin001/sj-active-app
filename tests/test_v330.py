# -*- coding: utf-8 -*-
"""RunEveryDay v3.3.0 — 러닝머신 구간·인터벌 상세 기록 검증.

· utils/treadmill.py: 반복 전개, 거리/시간/페이스 계산, 한 줄 파서(한국어·축약 수식·기호),
  압축 요약, 인라인 SVG 계단 그래프, 검증 오류
· utils/db.py: save_run / update_run / admin_update_run 의 treadmill_segments 저장·수정·정리
· utils/ui.py: 피드 카드·실내 배너·구간 카드 (구간 없는 기존 기록은 그대로)
· utils/coach.py: 구간 기록이 있으면 한 줄 언급
· AppTest: 기록 화면(한 줄 변환 → 요약 배지 → 거리·시간 적용 → 저장) · 구간표 프리셋 ·
  수정 화면(보기·지우기·바꾸기·야외 전환 시 정리)
"""
from __future__ import annotations

import pathlib

import mongomock
import pytest
import streamlit as st

from utils import coach, db, logic, treadmill, ui
from utils.constants import (
    APP_VERSION,
    RUN_TYPE_OPTIONS,
    RUN_TYPE_OUTDOOR,
    RUN_TYPE_TREADMILL,
    SECURITY_QUESTIONS,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]

CASE1 = ("처음 5분은 speed 4로 1분 4.5로 1분 5로 1분 5.5로 1분 6으로 1분 웜업하고 "
         "그 이후 6으로 2분 추가로 걷고  11로 1분 6으로 2분 걷기 3회 반복  "
         "그 이후 속도 12로 13분 뛰고 15로 1분뛰고 3분 걷기")
CASE2 = "4 1분, 4.5 1분, 5 1분, 5.5 1분, 6 1분, 6 2분, (11 1분 + 6 2분)x3, 12 13분, 15 1분, 5 3분"
CASE3 = "4x1, 4.5x1, 6/2m, (11 1m + 6 2m)*3, 12 13m, 15 1m, 6 3m"
CASE3_FULL = "4x1, 4.5x1, 5x1, 5.5x1, 6x1, 6/2m, (11 1m + 6 2m)*3, 12 13m, 15 1m, 6 3m"


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


@pytest.fixture(autouse=True)
def fresh_db():
    db.set_db_for_test(mongomock.MongoClient()["sj_active_v330_test"])
    db.init_indexes()
    yield
    db.set_db_for_test(None)


def make_user(username="tread330", nickname="트레드"):
    ok, msg = db.create_user(username, "pw123456", nickname, "경기",
                             SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    return db.get_user_row(db.authenticate(username, "pw123456"))


def _pairs(segments):
    return [(round(s["speed_kmh"], 2), round(s["duration_min"], 2)) for s in segments]


def _html_text(at) -> str:
    return "\n".join(m.value or "" for m in at.markdown)


def _click(at, text: str) -> bool:
    for button in at.button:
        if text in (button.label or ""):
            button.click()
            return True
    return False


def _app():
    st.secrets = _FakeSecrets()
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


# ================================================================ 파서 — 필수 예시 3종
def test_parse_natural_korean_example():
    res = treadmill.parse_treadmill_text(CASE1)
    assert res["ok"], res["errors"]
    segs = res["segments"]
    assert len(segs) == 15
    # 앞 5구간은 웜업(4→6), 그 다음 6×2 걷기, (11×1 + 6×2)×3, 12×13, 15×1, 마지막 3분 걷기(속도 생략)
    assert _pairs(segs[:8]) == [(4, 1), (4.5, 1), (5, 1), (5.5, 1), (6, 1), (6, 2), (11, 1), (6, 2)]
    assert _pairs(segs[8:12]) == [(11, 1), (6, 2), (11, 1), (6, 2)]      # 3회 반복이 펼쳐졌다
    assert _pairs(segs[12:]) == [(12, 13), (15, 1), (5, 3)]
    assert [s["label"] for s in segs[:5]] == ["웜업"] * 5
    assert segs[-1]["label"] == "걷기" and segs[-1].get("defaulted") is True

    stats = treadmill.segment_stats(segs)
    assert stats["ok"] and stats["total_min"] == 33.0 and stats["total_sec"] == 1980
    assert round(stats["total_km"], 2) == 4.87
    assert stats["avg_speed_kmh"] == 8.85
    assert round(stats["avg_pace_sec"]) == 407 and treadmill.fmt_pace(stats["avg_pace_sec"]) == "6'47\""
    assert stats["max_speed_kmh"] == 15.0 and stats["has_interval"] is True


def test_parse_omitted_speed_fills_default_and_warns():
    res = treadmill.parse_treadmill_text(CASE1)
    assert res["defaulted_count"] == 1
    assert res["warnings"] and "기본 5 km/h" in res["warnings"][0]
    assert "3분" in res["warnings"][0]
    # 기본값은 5.0 km/h — 6 km/h로 채웠다면 거리가 4.92km가 된다
    five = treadmill.segment_stats(res["segments"])
    assert round(five["total_km"], 2) == 4.87
    fixed = [dict(s) for s in res["segments"]]
    fixed[-1]["speed_kmh"] = 6.0
    assert round(treadmill.segment_stats(fixed)["total_km"], 2) == 4.92


def test_parse_compact_formula_example():
    res = treadmill.parse_treadmill_text(CASE2)
    assert res["ok"], res["errors"]
    assert res["warnings"] == [] and res["defaulted_count"] == 0
    segs = res["segments"]
    assert len(segs) == 15
    assert _pairs(segs[:6]) == [(4, 1), (4.5, 1), (5, 1), (5.5, 1), (6, 1), (6, 2)]
    assert _pairs(segs[6:12]) == [(11, 1), (6, 2)] * 3
    assert _pairs(segs[12:]) == [(12, 13), (15, 1), (5, 3)]
    stats = treadmill.segment_stats(segs)
    assert stats["total_min"] == 33.0
    assert round(stats["total_km"], 2) == 4.87
    assert stats["avg_speed_kmh"] == 8.85


def test_parse_symbol_formula_example_literal_and_full():
    # 적힌 그대로(5×1분·5.5×1분 웜업 두 칸이 빠져 있음): 30분 · 4.64km
    res = treadmill.parse_treadmill_text(CASE3)
    assert res["ok"], res["errors"]
    segs = res["segments"]
    assert len(segs) == 12
    assert _pairs(segs[:2]) == [(4, 1), (4.5, 1)]
    assert _pairs(segs[2:3]) == [(6, 2)]
    assert _pairs(segs[3:9]) == [(11, 1), (6, 2)] * 3
    assert _pairs(segs[9:]) == [(12, 13), (15, 1), (6, 3)]
    stats = treadmill.segment_stats(segs)
    assert stats["total_min"] == 30.0
    assert round(stats["total_km"], 2) == 4.64      # 278.5 ÷ 60 = 4.6417

    # 예시 2와 같은 순서로 5x1·5.5x1까지 넣으면 33분 · 6km/h 마무리 4.92km
    res_full = treadmill.parse_treadmill_text(CASE3_FULL)
    assert res_full["ok"], res_full["errors"]
    full = treadmill.segment_stats(res_full["segments"])
    assert full["total_min"] == 33.0 and full["total_sec"] == 1980
    assert round(full["total_km"], 2) == 4.92
    assert treadmill.fmt_pace(full["avg_pace_sec"]) == "6'43\""


# ================================================================ 파서 — 변형 · 엣지
def test_parse_seconds_units_and_symbol_variants():
    res = treadmill.parse_treadmill_text(
        "4×1분 30초, 30초 걷기, 6 / 2m, （11 1min + 6 2분）×3, 12 13분, 15로 1분 30초")
    assert res["ok"], res["errors"]
    assert _pairs(res["segments"][:2]) == [(4, 1.5), (5, 0.5)]
    assert res["defaulted_count"] == 1 and res["warnings"]     # '30초 걷기'는 속도 생략 → 5.0
    assert _pairs(res["segments"][2:3]) == [(6, 2)]
    assert _pairs(res["segments"][3:9]) == [(11, 1), (6, 2)] * 3
    assert _pairs(res["segments"][9:]) == [(12, 13), (15, 1.5)]
    stats = treadmill.segment_stats(res["segments"])
    assert stats["total_min"] == 1.5 + 0.5 + 2 + 9 + 13 + 1.5


def test_parse_garbage_and_out_of_range_are_rejected_cleanly():
    empty = treadmill.parse_treadmill_text("")
    assert empty["ok"] is False and empty["segments"] == [] and empty["errors"]
    junk = treadmill.parse_treadmill_text("그냥 달렸다")
    assert junk["ok"] is False and junk["errors"]

    fast = treadmill.parse_treadmill_text("4로 1분 99로 2분")
    assert fast["ok"] is False and "99" in fast["errors"][0] and "35" in fast["errors"][0]
    zero = treadmill.parse_treadmill_text("0으로 1분")
    assert zero["ok"] is False and "0보다" in zero["errors"][0]

    # 반복은 최대 20회로 잘리고, 총 시간 600분 초과는 오류
    long_run = treadmill.parse_treadmill_text("20 40분 50회 반복")
    assert long_run["ok"] is False
    assert any("10시간" in e for e in long_run["errors"])
    assert len(long_run["segments"]) == treadmill.MAX_REPEAT


def test_validate_segments_details():
    assert treadmill.validate_segments([]) == []
    assert treadmill.validate_segments([{"speed_kmh": 6, "duration_min": 5}]) == []
    errs = treadmill.validate_segments([{"speed_kmh": 6, "duration_min": 5, "incline_pct": 45}])
    assert errs and "경사도" in errs[0]
    assert treadmill.validate_segments([{"speed_kmh": -1, "duration_min": 1}])
    assert treadmill.validate_segments([{"speed_kmh": 6, "duration_min": 0}])
    assert treadmill.validate_segments([{"speed_kmh": None, "duration_min": 5}])


# ================================================================ 반복 전개 · 통계 · 요약
def test_repeat_block_expands_interleaved_and_storage_is_flat():
    rows = [
        {"label": "웜업", "speed_kmh": 5, "duration_min": 3, "repeat": 1},
        {"label": "질주", "speed_kmh": 11, "duration_min": 1, "repeat": 3},
        {"label": "회복", "speed_kmh": 6, "duration_min": 2, "repeat": 3},
        {"label": "쿨다운", "speed_kmh": 5, "duration_min": 3, "repeat": 1},
    ]
    expanded = treadmill.expand_segments(rows)
    assert _pairs(expanded) == [(5, 3), (11, 1), (6, 2), (11, 1), (6, 2), (11, 1), (6, 2), (5, 3)]
    assert all("repeat" not in s for s in expanded)

    stored = treadmill.storage_segments(rows)
    assert stored == expanded
    assert set(stored[0].keys()) == {"speed_kmh", "duration_min", "label", "incline_pct"}
    # defaulted 같은 임시 표시는 저장하지 않는다
    marked = [{"speed_kmh": 5, "duration_min": 3, "label": "걷기", "defaulted": True}]
    assert "defaulted" not in treadmill.storage_segments(marked)[0]

    stats = treadmill.segment_stats(rows)
    # 3 + 1+2 ×3 + 3 = 15분, 거리 = 5×3/60 + (11+12)×3/60 + 5×3/60 = 0.25 + 1.15 + 0.25 = 1.65km
    assert stats["total_min"] == 15.0 and round(stats["total_km"], 4) == 1.65
    assert round(stats["avg_speed_kmh"], 2) == 6.6
    assert stats["has_interval"] is True
    # 누적 거리·시간이 순서대로 쌓인다
    cums = [round(r["cum_km"], 3) for r in stats["rows"]]
    assert cums == sorted(cums) and cums[-1] == 1.65
    assert stats["rows"][1]["start_min"] == 3.0 and stats["rows"][1]["end_min"] == 4.0
    assert treadmill.segment_stats([{"speed_kmh": 10, "duration_min": 6}])["total_km"] == 1.0


def test_compress_summary_matches_plan_examples():
    res1 = treadmill.parse_treadmill_text(CASE1)
    assert treadmill.compress_summary(res1["segments"]) == (
        "4→6 웜업 · 6×2분 · (11×1분/6×2분)×3 · 12×13분 · 15×1분 · 5×3분")
    res2 = treadmill.parse_treadmill_text(CASE2)
    assert treadmill.compress_summary(res2["segments"]) == (
        "4×1분 · 4.5×1분 · 5×1분 · 5.5×1분 · 6×1분 · 6×2분 · (11×1분/6×2분)×3 · 12×13분 · 15×1분 · 5×3분")
    # 반복 행(repeat)에서도 펼쳐서 같은 요약이 나온다
    rows = [{"speed_kmh": 11, "duration_min": 1, "repeat": 3}, {"speed_kmh": 6, "duration_min": 2, "repeat": 3}]
    assert treadmill.compress_summary(rows) == "(11×1분/6×2분)×3"
    assert treadmill.compress_summary([]) == ""
    # 30초처럼 1분이 안 되는 구간
    assert treadmill.compress_summary([{"speed_kmh": 12, "duration_min": 0.5}]) == "12×30초"


def test_profile_svg_renders_step_chart_and_handles_empty():
    res = treadmill.parse_treadmill_text(CASE1)
    svg = treadmill.profile_svg(res["segments"])
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert "\n" not in svg                                   # clean_html로도 한 줄 유지
    assert 'viewBox="0 0 420 210"' in svg
    assert "최고 15 km/h" in svg and "평균 8.85" in svg
    assert "33:00" in svg and "4.87km" in svg
    assert svg.count("<rect") == 1 + 15                      # 배경 1 + 구간 막대 15
    # 걷기(시안)·빠름(주황)·질주(코랄) 색이 섞인다
    assert "#38E1FF" in svg and "#FFC93A" in svg and "#FF6B6B" in svg
    # compact: 더 낮고 구간 숫자 라벨 생략
    compact = treadmill.profile_svg(res["segments"], width=420, height=150, compact=True)
    assert 'viewBox="0 0 420 150"' in compact and compact.count("<rect") == 16
    assert treadmill.profile_svg([]) == ""
    assert treadmill.profile_svg([{"speed_kmh": 0, "duration_min": 0}]) == ""


# ================================================================ DB 저장 · 수정
def test_save_run_stores_expanded_segments_and_summary():
    me = make_user()
    res = treadmill.parse_treadmill_text(CASE1)
    ok, msg, rid = db.save_run(me, logic.today_kst(), 4.87, 0, 33, 0, course="헬스장 러닝머신",
                               run_type=RUN_TYPE_TREADMILL, treadmill_segments=res["segments"])
    assert ok, msg
    run = db.get_run(rid)
    assert len(run["treadmill_segments"]) == 15
    assert "defaulted" not in run["treadmill_segments"][-1]
    assert run["treadmill_summary"] == "4→6 웜업 · 6×2분 · (11×1분/6×2분)×3 · 12×13분 · 15×1분 · 5×3분"
    assert treadmill.segments_of(run) == run["treadmill_segments"]
    assert treadmill.has_segments(run) is True

    # 구간 없는 기존 방식 그대로 저장된다(선택 필드)
    ok2, _m2, rid2 = db.save_run(me, logic.date_kst(-1), 3.0, 0, 18, 0, run_type=RUN_TYPE_TREADMILL)
    assert ok2 and "treadmill_segments" not in db.get_run(rid2)
    # 야외 기록에는 구간을 저장하지 않는다
    ok3, _m3, rid3 = db.save_run(me, logic.date_kst(-2), 5.0, 0, 30, 0,
                                 treadmill_segments=res["segments"])
    assert ok3 and "treadmill_segments" not in db.get_run(rid3)


def test_save_run_rejects_invalid_segments_without_insert():
    me = make_user()
    ok, msg, rid = db.save_run(me, logic.today_kst(), 4.0, 0, 20, 0, run_type=RUN_TYPE_TREADMILL,
                               treadmill_segments=[{"speed_kmh": 99, "duration_min": 1}])
    assert not ok and "구간" in msg and rid is None
    assert db.get_db().runs.count_documents({}) == 0


def test_update_run_edits_clears_and_outdoor_unsets_segments():
    me = make_user()
    res = treadmill.parse_treadmill_text(CASE2)
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 4.87, 0, 33, 0, run_type=RUN_TYPE_TREADMILL,
                                 treadmill_segments=res["segments"])
    # 수정: 새 구간 목록으로 교체(반복 행이면 펼쳐 저장)
    new_rows = [{"label": "질주", "speed_kmh": 11, "duration_min": 1, "repeat": 3},
                {"label": "회복", "speed_kmh": 6, "duration_min": 2, "repeat": 3}]
    ok, msg = db.update_run(rid, me, treadmill_segments=new_rows)
    assert ok and "구간 기록 6개" in msg
    run = db.get_run(rid)
    assert len(run["treadmill_segments"]) == 6
    assert run["treadmill_summary"] == "(11×1분/6×2분)×3"

    # treadmill_segments=None(기본)이면 기존 구간을 건드리지 않는다
    assert db.update_run(rid, me, memo="메모만 수정")[0]
    assert len(db.get_run(rid)["treadmill_segments"]) == 6

    # 잘못된 구간은 수정을 거부하고 기존 기록 유지
    bad_ok, bad_msg = db.update_run(rid, me, treadmill_segments=[{"speed_kmh": -3, "duration_min": 1}])
    assert not bad_ok and "구간" in bad_msg
    assert len(db.get_run(rid)["treadmill_segments"]) == 6

    # 빈 목록([])이면 구간 기록만 지운다
    ok, msg = db.update_run(rid, me, treadmill_segments=[])
    assert ok and "구간 기록 지움" in msg
    run = db.get_run(rid)
    assert "treadmill_segments" not in run and "treadmill_summary" not in run
    assert run["run_type"] == "treadmill"

    # 다시 넣은 뒤 야외로 바꾸면 구간 기록은 정리된다
    assert db.update_run(rid, me, treadmill_segments=new_rows)[0]
    assert db.update_run(rid, me, run_type=RUN_TYPE_OUTDOOR)[0]
    run = db.get_run(rid)
    assert run["run_type"] == "outdoor"
    assert "treadmill_segments" not in run and "treadmill_summary" not in run


def test_admin_update_run_can_replace_segments():
    me = make_user()
    admin = dict(me, is_admin=True)
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 4.0, 0, 20, 0, run_type=RUN_TYPE_TREADMILL,
                                 treadmill_segments=[{"speed_kmh": 10, "duration_min": 20}])
    ok, _msg = db.admin_update_run(rid, admin, treadmill_segments=[
        {"speed_kmh": 11, "duration_min": 1}, {"speed_kmh": 6, "duration_min": 2}])
    assert ok
    run = db.get_run(rid)
    assert len(run["treadmill_segments"]) == 2
    assert run["treadmill_summary"] == "11×1분 · 6×2분"


# ================================================================ 카드 · 코치
def test_feed_card_and_banner_show_segments_but_legacy_stays_clean():
    base = {"nickname": "효민", "date": "2026-12-28", "distance_km": 4.87, "duration_sec": 1980,
            "pace_sec": 407, "course": "헬스장 러닝머신", "memo": "오늘 인터벌", "area": "경기",
            "run_type": "treadmill"}
    legacy_html = ui.run_feed_card(dict(base, _id="x1"))
    assert "🏠 실내 · 러닝머신" in legacy_html
    assert "<svg" not in legacy_html and "🧩" not in legacy_html
    no_seg_banner = ui.indoor_run_banner(dict(base, _id="x1"))
    assert "<svg" not in no_seg_banner
    assert ui.treadmill_summary_card([]) == ""

    res = treadmill.parse_treadmill_text(CASE1)
    run = dict(base, _id="x2", treadmill_segments=res["segments"])
    html = ui.run_feed_card(run)
    assert "<svg" in html and html.count("<svg") == 1
    assert "🧩 4→6 웜업 · 6×2분 · (11×1분/6×2분)×3 · 12×13분 · 15×1분 · 5×3분" in html
    assert "총 시간 33:00" in html and "계산 거리 4.87km" in html
    assert "최고 15km/h" in html and "인터벌 5구간" in html

    banner = ui.indoor_run_banner(run)
    assert "<svg" in banner and "총 시간 33:00" in banner and "계산 거리 4.87km" in banner

    card = ui.treadmill_summary_card(res["segments"])
    assert "평균 속도 8.85km/h" in card and "평균 페이스 6'47\"/km" in card
    for markup in (html, banner, card):
        cleaned = ui.clean_html(markup)
        for line in cleaned.splitlines():
            assert line.strip() and line == line.lstrip()


def test_coach_feedback_mentions_treadmill_segments_line():
    res = treadmill.parse_treadmill_text(CASE1)
    run = {"date": logic.today_kst(), "distance_km": 4.87, "pace_sec": 407, "duration_sec": 1980,
           "run_type": "treadmill", "treadmill_segments": res["segments"]}
    fb = coach.run_feedback(run, [run])
    assert len(fb["lines"]) == 4
    seg_line = fb["lines"][1]
    assert "🏠 러닝머신 구간 15개" in seg_line and "최고 15km/h" in seg_line and "인터벌 포함" in seg_line

    # 구간 기록이 없는 기존 러닝머신 기록은 3줄 그대로
    plain = {k: v for k, v in run.items() if k != "treadmill_segments"}
    fb2 = coach.run_feedback(plain, [plain])
    assert len(fb2["lines"]) == 3
    # 일정 속도 구간은 '인터벌 없음'으로 구분
    steady = {"date": logic.today_kst(), "distance_km": 5.0, "pace_sec": 360, "duration_sec": 1800,
              "run_type": "treadmill", "treadmill_segments": [{"speed_kmh": 10, "duration_min": 30}]}
    fb3 = coach.run_feedback(steady, [steady])
    assert "인터벌 없음" in fb3["lines"][1]


# ================================================================ AppTest — 기록 화면
def test_record_form_quick_parse_apply_save_flow():
    me = make_user()
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.session_state["record_run_type"] = RUN_TYPE_OPTIONS[1]
    at.run()
    assert not at.exception, at.exception
    html = _html_text(at)
    assert any("🧩 구간·인터벌 상세 기록 (선택)" in (e.label or "") for e in at.expander)
    mode_radio = next(r for r in at.radio if r.key == "tm_mode")
    assert list(mode_radio.options) == ["✍️ 한 줄로 빠른 입력", "📋 구간표 직접 편집"]

    # 1) 한 줄 빠른 입력 → 구간으로 변환
    ta = next(t for t in at.text_area if t.key == "tm_text")
    ta.set_value(CASE1)
    next(b for b in at.button if b.key == "tm_parse").click()
    at.run()
    assert not at.exception, at.exception
    html = _html_text(at)
    assert "총 시간 33:00" in html and "계산 거리 4.87km" in html
    assert "평균 속도 8.85km/h" in html and "평균 페이스 6'47\"/km" in html
    assert "(11×1분/6×2분)×3" in html and "<svg" in html
    assert any("기본 5 km/h" in (w.value or "") for w in at.warning)   # 속도 생략 안내
    assert len(at.session_state["tm_rows"]) == 15

    # 2) 📏 거리·시간 칸에 적용 → 저장 폼의 거리·분이 채워진다
    next(b for b in at.button if b.key == "tm_apply").click()
    at.run()
    nums = {n.label: n for n in at.number_input}
    assert nums["거리 (km)"].value == 4.87
    assert nums["시"].value == 0 and nums["분"].value == 33 and nums["초"].value == 0
    assert at.session_state["run_dist"] == 4.87 and at.session_state["run_m"] == 33

    # 3) 저장 → DB에 펼친 구간 15개 + 요약, 화면에 배너·피드 카드 그래프
    _click(at, "러닝머신 기록 저장")
    at.run()
    assert not at.exception, at.exception
    runs = db.my_runs(me["id"])
    assert len(runs) == 1
    run = runs[0]
    assert run["run_type"] == "treadmill" and run["distance_km"] == 4.87 and run["duration_sec"] == 1980
    assert len(run["treadmill_segments"]) == 15
    assert run["treadmill_summary"] == "4→6 웜업 · 6×2분 · (11×1분/6×2분)×3 · 12×13분 · 15×1분 · 5×3분"
    assert any("러닝머신 4.87km 기록 완료" in (s.value or "") for s in at.success)
    html = _html_text(at)
    # 저장 직후 실내 배너(+구간 그래프) + 피드 카드(+구간 그래프)
    assert html.count("<svg") >= 2
    assert "총 시간 33:00" in html and "GPS·GPX 없음" in html and "기본 5" not in html
    assert "(11×1분/6×2분)×3" in html
    assert "🏠 러닝머신 구간 15개" in html                                # AI 코치 한 줄 언급
    # 저장 후 구간 입력 상태는 정리돼 다음 기록은 새로 시작
    assert "tm_rows" not in at.session_state.filtered_state or not at.session_state["tm_rows"]
    assert at.session_state["run_dist"] == 5.0 and at.session_state["run_m"] == 30


def test_record_form_table_editor_presets_and_validation():
    me = make_user()
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.session_state["record_run_type"] = RUN_TYPE_OPTIONS[1]
    at.run()
    mode = next(r for r in at.radio if r.key == "tm_mode")
    mode.set_value("📋 구간표 직접 편집")
    at.run()
    assert not at.exception, at.exception

    # 한 번 눌러 인터벌 세트(×3) 추가 → (11×1분/6×2분)×3
    next(b for b in at.button if b.key == "tm_interval").click()
    at.run()
    rows = at.session_state["tm_rows"]
    assert [(r["speed_kmh"], r["duration_min"], r["repeat"]) for r in rows] == [(11.0, 1.0, 3), (6.0, 2.0, 3)]
    html = _html_text(at)
    assert "(11×1분/6×2분)×3" in html and "총 시간 9:00" in html and "계산 거리 1.15km" in html

    # 구간 추가 버튼 → 기본 행(6 km/h 1분) 추가
    next(b for b in at.button if b.key == "tm_add").click()
    at.run()
    assert len(at.session_state["tm_rows"]) == 3
    assert at.session_state["tm_rows"][-1]["speed_kmh"] == 6.0

    # 초기화 → 비워진다
    next(b for b in at.button if b.key == "tm_table_clear").click()
    at.run()
    assert at.session_state["tm_rows"] == []
    assert "<svg" not in _html_text(at)

    # 잘못된 속도가 들어 있으면 요약 오류를 보여 주고 저장을 막는다 (구간을 강제 주입)
    at.session_state["tm_rows"] = [{"label": "", "speed_kmh": 99.0, "duration_min": 1.0,
                                    "incline_pct": None, "repeat": 1}]
    at.run()
    assert any("35" in (e.value or "") for e in at.error)
    _click(at, "러닝머신 기록 저장")
    at.run()
    assert db.my_runs(me["id"]) == []
    assert any("구간 기록을 확인해 주세요" in (e.value or "") or "35" in (e.value or "") for e in at.error)


def test_record_form_outdoor_has_no_segment_builder():
    me = make_user()
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.run()
    assert not at.exception
    html = _html_text(at)
    assert not any("구간·인터벌" in (e.label or "") for e in at.expander)
    assert "🧩 구간·인터벌 상세 기록" not in html
    assert not [b for b in at.button if (b.key or "").startswith("tm_")]


# ================================================================ AppTest — 수정 화면
def _save_with_segments(me):
    res = treadmill.parse_treadmill_text(CASE2)
    ok, msg, rid = db.save_run(me, logic.today_kst(), 4.87, 0, 33, 0, course="헬스장 러닝머신",
                               run_type=RUN_TYPE_TREADMILL, treadmill_segments=res["segments"])
    assert ok, msg
    return rid


def test_edit_form_shows_and_clears_segments():
    me = make_user()
    rid = _save_with_segments(me)
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.session_state["runs_tab_pref"] = "mine"
    at.run()
    next(b for b in at.button if b.key == f"editm_{rid}").click()
    at.run()
    assert not at.exception, at.exception
    html = _html_text(at)
    assert "🧩 저장된 러닝머신 구간 · 인터벌" in html and "<svg" in html
    cb = next(c for c in at.checkbox if c.key == f"mine_clearseg_{rid}")
    assert "구간 기록 지우기" in cb.label

    cb.check()
    _click(at, "수정 저장")
    at.run()
    assert not at.exception, at.exception
    run = db.get_run(rid)
    assert "treadmill_segments" not in run and "treadmill_summary" not in run
    assert run["distance_km"] == 4.87 and run["duration_sec"] == 1980
    assert any("구간 기록 지움" in (s.value or "") for s in at.success)


def test_edit_form_can_replace_segments_via_text_and_switch_outdoor_clears_them():
    me = make_user()
    rid = _save_with_segments(me)
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.run()
    # 피드 탭의 내 기록 카드 → ✏️ 수정
    next(b for b in at.button if b.key == f"edit_toggle_{rid}").click()
    at.run()
    assert not at.exception, at.exception
    ta = next(t for t in at.text_area if t.key == f"tme_{rid}_text")
    ta.set_value("4 1분, (11 1분 + 6 2분)x3, 12 13분")
    next(b for b in at.button if b.key == f"tme_{rid}_parse").click()
    at.run()
    _click(at, "수정 저장")
    at.run()
    assert not at.exception, at.exception
    run = db.get_run(rid)
    assert len(run["treadmill_segments"]) == 8
    assert run["treadmill_summary"] == "4×1분 · (11×1분/6×2분)×3 · 12×13분"
    assert any("구간 기록 8개" in (s.value or "") for s in at.success)

    # 다시 열어 러닝 유형을 야외로 바꾸면 구간 기록이 정리된다
    next(b for b in at.button if b.key == f"edit_toggle_{rid}").click()
    at.run()
    rt = next(r for r in at.radio if r.key == f"feed_rtype_{rid}")
    rt.set_value(RUN_TYPE_OPTIONS[0])
    at.run()
    _click(at, "수정 저장")
    at.run()
    assert not at.exception, at.exception
    run = db.get_run(rid)
    assert run["run_type"] == RUN_TYPE_OUTDOOR
    assert "treadmill_segments" not in run and "treadmill_summary" not in run


def test_version_is_v330():
    # v3.3.1(PWA 설치·공유) → v3.4.0(경로 리플레이)이 이어져도 3.3.0 러닝머신 구간 기능은 그대로다
    assert APP_VERSION == "3.4.0"
