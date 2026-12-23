# -*- coding: utf-8 -*-
"""RunEveryDay v3.2.5 검증.

1) 실시간 측정 저장 시 '🌍 지도에 경로 공개' 선택(lrp) — 기본 공개(True), 끄면 비공개
2) 피드 카드 '🗺️ 지도 공개' 배지는 실제 public이 True일 때만 / 비공개면 '🔒 경로 비공개'
3) fmt_km: 최대 소수 둘째 자리까지 (12.25 → '12.25', 12.2 → '12.2', 5.0 → '5.0')
4) 🏃 러닝 화면은 ⚡ 피드 탭이 첫 탭(기본 열림), 기록하러 들어오면 ➕ 기록이 먼저
   홈에는 ⚡ 피드 미리보기 + '⚡ 전체 피드 보기 →' 버튼, 상단에 '⚡ 피드' 바로가기
5) 관리자 기록 수정에서 지도 공개(public) 토글
"""
from __future__ import annotations

import datetime as dt
import pathlib

import mongomock
import pytest
import streamlit as st

from utils import db, liverun, logic, ui
from utils.constants import SECURITY_QUESTIONS

ROOT = pathlib.Path(__file__).resolve().parents[1]
ROUTE = [[37.2600, 127.0300], [37.2650, 127.0300], [37.2700, 127.0350]]


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


@pytest.fixture(autouse=True)
def fresh_db():
    db.set_db_for_test(mongomock.MongoClient()["sj_active_v325_test"])
    db.init_indexes()
    yield
    db.set_db_for_test(None)


def make_user(username="runner", nickname="러너", region="경기", code=""):
    ok, msg = db.create_user(username, "pw123456", nickname, region,
                             SECURITY_QUESTIONS[0], "답", code)
    assert ok, msg
    return db.get_user_row(db.authenticate(username, "pw123456"))


def _app():
    st.secrets = _FakeSecrets()
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


def _html(at) -> str:
    return "\n".join(m.value or "" for m in at.markdown)


def _straight(n=41, step_m=4.0, dt_sec=1.0):
    pts = []
    for i in range(n):
        pts.append([37.26 + i * step_m / 111_000.0, 127.03, i * dt_sec])
    return pts


# ---------------------------------------------------------------- 1) 실시간 측정 공개 선택
def test_payload_params_roundtrip_public_flag():
    base = {"points": _straight(21), "started_ms": 1_766_000_000_000, "duration_sec": 40,
            "distance_m": 80, "course": "수원천 야간런", "share_chat": False}
    # 기본값: 공개(True)
    params = liverun.payload_to_params(dict(base))
    assert params[liverun.PARAM_PUBLIC] == "1"
    assert liverun.pending_from_query(params)["public"] is True
    # 끄면 비공개
    params = liverun.payload_to_params(dict(base, public=False))
    assert params[liverun.PARAM_PUBLIC] == "0"
    assert liverun.pending_from_query(params)["public"] is False
    # lrp가 없던 예전 링크는 기본 공개
    params.pop(liverun.PARAM_PUBLIC)
    assert liverun.pending_from_query(params)["public"] is True
    # 정리 대상 키에 lrp 포함
    assert liverun.PARAM_PUBLIC in liverun._param_keys()


def test_normalize_payload_public_default_and_false():
    now_ms = int(logic.now_kst().timestamp() * 1000)
    raw = {"started_ms": now_ms - 60_000, "duration_sec": 40, "points": []}
    assert liverun.normalize_payload(raw)["public"] is True
    assert liverun.normalize_payload(dict(raw, public=False))["public"] is False
    assert liverun.normalize_payload(dict(raw, public="0"))["public"] is False
    assert liverun.normalize_payload(dict(raw, public=True))["public"] is True


def test_save_payload_defaults_public_and_can_opt_out():
    user = make_user()
    started = logic.now_kst() - dt.timedelta(minutes=2)
    pts = [[p[0], p[1], p[2]] for p in _straight(41)]
    ok, msg, rid = liverun.save_payload(user, {
        "started_ms": int(started.timestamp() * 1000), "duration_sec": 40,
        "distance_m": 160, "points": pts, "course": "공개 테스트"})
    assert ok, msg
    run = db.get_run(rid)
    assert run["public"] is True
    assert run.get("route_points")
    assert [r["_id"] for r in db.runs_with_route(public_only=True)] == [run["_id"]]

    ok, msg, rid2 = liverun.save_payload(user, {
        "started_ms": int(started.timestamp() * 1000), "duration_sec": 50,
        "distance_m": 200, "points": pts, "course": "비공개 테스트", "public": False})
    assert ok, msg
    run2 = db.get_run(rid2)
    assert run2["public"] is False
    assert all(r["_id"] != run2["_id"] for r in db.runs_with_route(public_only=True))


def test_panel_html_has_public_checkbox_default_on():
    html = liverun.panel_html({"id": "u1"}, 7)
    assert '"pPublic": "lrp"' in html or 'pPublic' in html
    assert 'data-el=\\"public\\"' in html or 'data-el="public"' in html
    assert "지도에 경로 공개" in html
    assert "CONF.pPublic" in html
    # 체크박스는 기본 켜짐(checked)으로 그려진다
    idx = html.find('data-el=\\"public\\"')
    if idx < 0:
        idx = html.find('data-el="public"')
    assert idx > 0
    assert "checked" in html[idx:idx + 80]


def test_handle_return_respects_public_param():
    user = make_user()
    started = logic.now_kst() - dt.timedelta(minutes=5)
    params = liverun.payload_to_params({
        "points": _straight(61), "started_ms": int(started.timestamp() * 1000),
        "duration_sec": 60, "distance_m": 240, "course": "비공개 전환", "public": False})
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "home"
    for key, value in params.items():
        at.query_params[key] = value
    at.run()
    assert not at.exception, at.exception
    saved = list(db.my_runs(user["id"], limit=5))
    assert len(saved) == 1 and saved[0]["public"] is False
    assert not at.query_params          # lrp까지 지워 두 번 저장되지 않는다


# ---------------------------------------------------------------- 2) 피드 배지
def test_feed_card_badge_follows_public_flag():
    base = {"nickname": "효민", "date": "2026-12-23", "distance_km": 12.25,
            "duration_sec": 3920, "pace_sec": 320, "course": "수원천 야간런", "area": "경기"}
    open_html = ui.run_feed_card(dict(base, public=True), has_route=True)
    assert "🗺️ 지도 공개" in open_html and "🌍 전체 공개" in open_html
    assert "🔒 경로 비공개" not in open_html
    assert "12.25" in open_html

    closed_html = ui.run_feed_card(dict(base, public=False), has_route=True)
    assert "🗺️ 지도 공개" not in closed_html
    assert "🌍 전체 공개" not in closed_html
    assert "🔒 경로 비공개" in closed_html
    # 본인 기록이면 수정에서 공개 전환할 수 있다는 힌트
    mine = ui.run_feed_card(dict(base, public=False), has_route=True, is_me=True)
    assert "🔒 경로 비공개" in mine and "수정" in mine

    # 경로가 없으면 공개 배지 자체가 없다
    no_route = ui.run_feed_card(dict(base, public=True), has_route=False)
    assert "🗺️ 지도 공개" not in no_route


# ---------------------------------------------------------------- 3) 거리 표시
def test_fmt_km_two_decimals():
    assert logic.fmt_km(12.25) == "12.25"
    assert logic.fmt_km(12.245) == "12.25"     # 실수 이진 오차 없이 사람이 기대하는 반올림
    assert logic.fmt_km(5.0) == "5.0"
    assert logic.fmt_km(12.2) == "12.2"
    assert logic.fmt_km(12.20) == "12.2"
    assert logic.fmt_km(0) == "0.0"
    assert logic.fmt_km(None) == "0.0"


# ---------------------------------------------------------------- 4) 피드 우선 화면
def test_runs_page_opens_feed_tab_first(monkeypatch):
    me = make_user()
    mate = make_user("mate", "동료러너")
    ok, _msg, rid = db.save_run(mate, logic.today_kst(), 12.25, 1, 5, 20, course="수원천 야간런",
                                route_points=ROUTE, share_public=True, source="gpx")
    assert ok
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.run()
    assert not at.exception, at.exception
    labels = [t.label for t in at.tabs]
    assert labels[0] == "⚡ 피드", labels
    assert "➕ 기록" in labels
    text = _html(at)
    assert "12.25" in text and "🗺️ 지도 공개" in text and "🌍 전체 공개" in text
    # v3.2.5 — 실시간 측정 안내는 탭 아래로 내려가 ⚡ 피드가 첫 화면에 들어온다
    md = [m.value or "" for m in at.markdown]
    idx_feed = next(i for i, v in enumerate(md) if "전체 러닝 피드" in v)
    idx_live = next(i for i, v in enumerate(md) if "실시간 측정 — 시작 전" in v)
    assert idx_feed < idx_live

    # 기록하러 들어오면 ➕ 기록 탭이 먼저 열린다
    at.session_state["runs_open_tab"] = "record"
    at.run()
    assert not at.exception, at.exception
    assert at.tabs[0].label == "➕ 기록"
    # 이어서 리런(업로더/라디오 등)이 일어나도 기록 탭이 유지된다
    at.run()
    assert at.tabs[0].label == "➕ 기록"


def test_home_has_feed_preview_and_button_navigates_to_feed():
    me = make_user()
    mate = make_user("mate", "동료러너")
    started = logic.now_kst() - dt.timedelta(minutes=3)
    ok, _msg, rid = db.save_run(mate, logic.today_kst(), 12.25, 1, 5, 20, course="수원천 야간런",
                                route_points=ROUTE, share_public=True, source="gpx",
                                run_time=started.strftime("%H:%M"))
    assert ok
    db.toggle_run_cheer(rid, me)
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "home"
    at.run()
    assert not at.exception, at.exception
    text = _html(at)
    assert "⚡ 러닝 피드" in text and "전체 피드 보기" not in text  # 버튼은 위젯
    assert "12.25" in text and "동료러너" in text
    assert "🔥 1" in text
    btn = next(b for b in at.button if b.key == "home_feed_go")
    assert "전체 피드 보기" in btn.label and btn.label.endswith("→")
    # 상단 바로가기 ⚡ 피드 버튼
    assert any(b.key == "top_feed_go" for b in at.button)

    btn.click()
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["page"] == "runs"
    assert at.tabs[0].label == "⚡ 피드"


def test_home_record_buttons_open_record_tab():
    me = make_user()
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "home"
    at.run()
    at.button(key="home_run").click().run()
    assert not at.exception, at.exception
    assert at.session_state["page"] == "runs"
    assert at.tabs[0].label == "➕ 기록"


def test_nav_runs_opens_feed_tab():
    me = make_user()
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "home"
    at.session_state["runs_tab_pref"] = "record"
    at.run()
    at.button(key="nav_runs").click().run()
    assert not at.exception, at.exception
    assert at.session_state["page"] == "runs"
    assert at.tabs[0].label == "⚡ 피드"


# ---------------------------------------------------------------- 5) 관리자 공개 토글
def test_admin_run_form_can_toggle_public():
    admin = make_user("admin", "운영자", code=db.invite_code())
    assert admin.get("is_admin")
    runner = make_user("hyomin", "HyoMinKING")
    ok, _msg, rid = db.save_run(runner, logic.today_kst(), 12.25, 1, 5, 20,
                                course="수원천 야간런 클스마스 런", route_points=ROUTE,
                                share_public=False, source="gpx")
    assert ok and db.get_run(rid)["public"] is False

    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "admin"
    at.run()
    assert not at.exception, at.exception
    box = next(c for c in at.checkbox if c.key == f"rpub_{rid}")
    assert box.value is False
    box.set_value(True)
    save_btn = next(b for b in at.button if (b.label or "") == "수정 저장")
    save_btn.click()
    at.run()
    assert not at.exception, at.exception
    run = db.get_run(rid)
    assert run["public"] is True
    assert run["distance_km"] == 12.25 and run["course"] == "수원천 야간런 클스마스 런"
    assert len(run.get("route_points") or []) == len(ROUTE)
    assert [r["_id"] for r in db.runs_with_route(public_only=True)] == [run["_id"]]


def test_admin_public_toggle_disabled_for_treadmill():
    admin = make_user("admin", "운영자", code=db.invite_code())
    runner = make_user("runner2", "트레드")
    ok, _msg, rid = db.save_run(runner, logic.today_kst(), 5.0, 0, 30, 0,
                                course="러닝머신", run_type="treadmill")
    assert ok
    at = _app()
    at.session_state["user"] = admin
    at.session_state["page"] = "admin"
    at.run()
    assert not at.exception, at.exception
    box = next(c for c in at.checkbox if c.key == f"rpub_{rid}")
    assert box.disabled and box.value is False
    assert "실내 · 러닝머신 기록은 지도에 공개할 수 없어요" in "\n".join(c.value or "" for c in at.caption)
