# -*- coding: utf-8 -*-
"""RunEveryDay v3.4.0 — 경로 리플레이 애니메이션 · 동영상 저장 검증.

· 상수: APP_VERSION == "3.4.0", README 변경 이력
· utils/replay.py 순수 도우미: 파일명(runeveryday_YYYYMMDD_X.XXkm.(mp4|webm)), 페이스/시간 표기,
  MIME 우선순위(video/mp4 → vp9 → webm), 좌표 정규화·솎아내기, 누적 거리
· 독립 리플레이 HTML(저장된 기록용): 캔버스·컨트롤·엔진 API·스크립트 주입 방지·2점 미만 안내
· 실시간 측정 완료 화면(utils/liverun.py): 캔버스·컨트롤 DOM, finish() 자동 재생, 녹화 중 저장 시 취소,
  panel_html CONF에 REPLAY_JS 탑재
· views/runs.py: 저장된 기록의 접이식 '🎬 경로 리플레이' (피드 경로·저장 직후 상세·내 기록 목록)
· AppTest: 경로가 있는 기록으로 러닝 화면을 실제로 그려 오류 0건 확인

브라우저에서 실제로 도는 캔버스/MediaRecorder는 pytest 밖(Playwright)에서 확인했고,
여기서는 엔진 소스·연결 계약(문구·API·순서)을 촘촘히 검사한다.
"""
from __future__ import annotations

import json
import pathlib
import re

import mongomock
import pytest

from utils import db, liverun, logic, replay
from utils.constants import APP_VERSION, SECURITY_QUESTIONS

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


@pytest.fixture(autouse=True)
def fresh_db():
    client = mongomock.MongoClient()
    database = client["sj_active_v340_test"]
    db.set_db_for_test(database)
    db.init_indexes()
    yield database
    db.set_db_for_test(None)


def make_user(username="replay340", nickname="효민", dept="경기", pw="pw123456"):
    ok, msg = db.create_user(username, pw, nickname, dept, SECURITY_QUESTIONS[0], "수원", "")
    assert ok, msg
    return db.get_user_row(db.authenticate(username, pw))


def _app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


def _html_text(at) -> str:
    return "\n".join(m.value or "" for m in at.markdown)


def sample_points(n=41, step_m=4.0, lat0=37.2512, lon0=127.0432):
    """북쪽으로 4m씩, 1초 간격 — 약 160m 직선."""
    d_lat = step_m / 111195.0
    return [[lat0 + i * d_lat, lon0, i * 1.0] for i in range(n)]


# ============================================================================ 상수·문서
def test_version_is_v340_and_readme_lists_replay():
    # v3.4.0 리플레이 기능은 그대로 — 버전은 이어지는 v3.4.1(영상 길이 수정)
    assert APP_VERSION == "3.4.1"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "v3.4.0" in readme
    assert "v3.4.1" in readme
    assert "경로 리플레이" in readme
    assert "runeveryday_YYYYMMDD_X.XXkm" in readme
    assert "captureStream" in readme and "MediaRecorder" in readme
    const_src = (ROOT / "utils" / "constants.py").read_text(encoding="utf-8")
    assert "v3.4.0" in const_src and "v3.4.1" in const_src


def test_design_tokens_match_brand():
    assert replay.COLOR_MATTE == "#0A0D0E"
    assert replay.COLOR_VOLT == "#B6FF3B"
    assert replay.WATERMARK == "RUNEVERYDAY"
    assert replay.REPLAY_W == 720 and replay.REPLAY_H == 720
    assert replay.REPLAY_FPS == 30
    # 1회 완주는 6~8초
    assert 6000 <= replay.REPLAY_DURATION_MS <= 8000
    assert replay.REPLAY_SPEEDS == (1, 2)


# ============================================================================ 순수 도우미
def test_replay_filename_format():
    assert replay.replay_filename("2027-01-01", 5.234, "mp4") == "runeveryday_20270101_5.23km.mp4"
    assert replay.replay_filename("2027-01-01", 5.234, "webm") == "runeveryday_20270101_5.23km.webm"
    assert replay.replay_filename("2027-01-01T07:30:00", 12.0, ".mp4") == "runeveryday_20270101_12.00km.mp4"
    assert replay.replay_filename("2027-12-31", 0.1, "webm") == "runeveryday_20271231_0.10km.webm"
    # 날짜가 없으면 오늘 날짜로, 잘못된 거리는 0.00으로
    assert replay.replay_filename("", -3, "mp4").startswith("runeveryday_")
    assert replay.replay_filename("", "abc", "mp4").endswith("_0.00km.mp4")
    # 확장자는 mp4 아니면 webm만
    assert replay.replay_filename("2027-01-01", 3.2, "mov").endswith(".webm")


def test_ext_for_mime_and_pick_mime_order():
    assert replay.ext_for_mime("video/mp4;codecs=avc1.42E01E") == "mp4"
    assert replay.ext_for_mime("video/webm;codecs=vp9") == "webm"
    assert replay.ext_for_mime("") == "webm"
    # mp4 우선(iOS Safari 등) → vp9 → vp8 → webm
    assert replay.MIME_CANDIDATES[0] == "video/mp4"
    assert replay.MIME_CANDIDATES[1] == "video/webm;codecs=vp9"
    assert replay.MIME_CANDIDATES[-1] == "video/webm"
    assert replay.pick_mime(lambda m: True) == "video/mp4"
    assert replay.pick_mime(lambda m: m.startswith("video/webm")) == "video/webm;codecs=vp9"
    assert replay.pick_mime(lambda m: m == "video/webm") == "video/webm"
    assert replay.pick_mime(lambda m: False) == ""
    assert replay.pick_mime(lambda m: (_ for _ in ()).throw(RuntimeError("boom"))) == ""


def test_format_pace_and_clock():
    assert replay.format_pace(330) == "5'30\""
    assert replay.format_pace(300.4) == "5'00\""
    assert replay.format_pace(59) == "0'59\""
    assert replay.format_pace(None) == "--'--\""
    assert replay.format_pace(0) == "--'--\""
    assert replay.format_clock(0) == "00:00"
    assert replay.format_clock(65) == "01:05"
    assert replay.format_clock(1545) == "25:45"
    assert replay.format_clock(3725) == "1:02:05"
    assert replay.format_clock(-5) == "00:00"


def test_normalize_points_filters_and_decimates():
    raw = [[37.25, 127.04, 0.0], [37.251, 127.04, 5.2], ["bad", 127.0], [95.0, 127.0],
           [37.252, 127.04, "x"], None, [37.253, 127.04]]
    pts = replay.normalize_points(raw)
    assert len(pts) == 4
    assert pts[0] == [37.25, 127.04, 0.0]
    assert pts[1][2] == 5.2
    assert pts[2][2] is None            # 시각이 없으면 None
    assert pts[3] == [37.253, 127.04, None]

    # 점이 많으면 max_points개로 고르게 솎아 내고 첫 점·마지막 점은 반드시 남긴다
    many = sample_points(n=301)
    dec = replay.normalize_points(many, max_points=50)
    assert len(dec) == 50
    assert dec[0][:2] == [round(many[0][0], 6), round(many[0][1], 6)]
    assert dec[-1][:2] == [round(many[-1][0], 6), round(many[-1][1], 6)]
    assert replay.replay_ready(many) is True
    assert replay.replay_ready([[37.25, 127.04]]) is False
    assert replay.replay_ready([]) is False


def test_cumulative_distance_is_monotonic():
    pts = sample_points(n=41, step_m=4.0)
    cum = replay.cumulative_distances_m(pts)
    assert len(cum) == 41 and cum[0] == 0.0
    assert all(b >= a for a, b in zip(cum, cum[1:]))
    # 40구간 × 4m = 160m 언저리
    assert 155.0 <= cum[-1] <= 165.0
    assert replay.total_distance_m(pts) == pytest.approx(cum[-1])
    assert replay.cumulative_distances_m([]) == []


def test_build_replay_data_carries_stats():
    data = replay.build_replay_data(sample_points(), distance_km=5.234, duration_sec=1545,
                                    date_str="2027-01-01T07:30", course="  광교호수공원 한 바퀴  ",
                                    autoplay=True)
    assert data["distanceM"] == 5234.0
    assert data["durationSec"] == 1545.0
    assert data["date"] == "2027-01-01"
    assert data["course"] == "광교호수공원 한 바퀴"
    assert data["autoplay"] is True
    assert data["durationMs"] == replay.REPLAY_DURATION_MS
    assert len(data["points"]) == 41


# ============================================================================ 독립 리플레이 HTML (저장된 기록)
def test_replay_html_has_canvas_controls_and_engine():
    html = replay.replay_html(sample_points(), distance_km=0.16, duration_sec=40,
                              date_str="2027-01-01", course="수원천 야간런")
    assert html.startswith("<!DOCTYPE html>")
    # 캔버스 + 컨트롤 버튼 4개
    assert 'id="re-canvas"' in html and "<canvas" in html
    for label in ("▶ 재생", "🔁 처음부터", "1x", "🎬 영상으로 저장"):
        assert label in html, label
    # 엔진(REPLAY_JS)이 그대로 들어 있고 자리표시자가 남지 않는다
    assert "__REPLAY_JS__" not in html and "__OPTS__" not in html
    for needle in ("captureStream(FPS)", "MediaRecorder", "isTypeSupported", "requestAnimationFrame",
                   "video/mp4", "video/webm;codecs=vp9", "video/webm",
                   replay.COLOR_MATTE, replay.COLOR_VOLT, replay.WATERMARK,
                   "runeveryday_", "저장 중... ", "✅ 영상 저장 완료",
                   "pointerdown", "누적 거리", "경과 시간", "평균 페이스", "구간 ",
                   "화면 녹화(화면 기록)"):
        assert needle in html, needle
    # 넘긴 기록 정보가 OPTS로 들어간다
    assert '"date":"2027-01-01"' in html
    assert '"course":"수원천 야간런"' in html
    assert '"distanceM":160.0' in html
    assert '"durationSec":40.0' in html
    # 기본은 자동 재생 꺼짐(완성된 경로를 먼저 보여 주고 ▶ 재생을 누르면 다시 뛴다)
    assert '"autoplay":false' in html


def test_replay_html_autoplay_flag_and_short_route():
    html_auto = replay.replay_html(sample_points(), autoplay=True)
    assert '"autoplay":true' in html_auto
    # 좌표 2개 미만 → 캔버스 없이 안내 문구만
    short = replay.replay_html([[37.25, 127.04]], distance_km=0.05, duration_sec=5)
    assert "<canvas" not in short
    assert "경로가 너무 짧아 리플레이를 생략했어요" in short
    assert replay.replay_html([]) == short


def test_replay_html_escapes_script_injection_in_course():
    evil = "</script><script>alert('x')</script>"
    html = replay.replay_html(sample_points(), course=evil, date_str="2027-01-01")
    assert "</script><script>alert(" not in html
    assert "<\\/script>" in html


# ============================================================================ 실시간 측정 완료 화면 (utils/liverun.py)
def test_live_done_screen_has_replay_canvas_and_controls():
    tpl = liverun._TPL
    assert 'data-el="replaycanvas"' in tpl and "<canvas" in tpl
    assert 'data-el="replaymsg"' in tpl
    assert 'data-act="replaytoggle"' in tpl and 'data-el="replaytoggle"' in tpl
    assert 'data-act="replayrestart"' in tpl and "🔁 처음부터" in tpl
    assert 'data-act="replayspeed"' in tpl and 'data-el="replayspeed"' in tpl and "1x" in tpl
    assert 'data-act="replaysave"' in tpl and "🎬 영상으로 저장" in tpl
    assert 'data-el="replaystatus"' in tpl
    # 완료 화면(저장 버튼이 있는 화면) 안에 있어야 한다
    done_block = tpl.split('data-screen="done"')[1].split('data-screen="saving"')[0]
    for needle in ('data-el="replaycanvas"', 'data-act="replaysave"', 'data-act="save"'):
        assert needle in done_block, needle
    css = liverun._CSS
    for needle in (".sjlv-replaycanvas", ".sjlv-replayctl", ".sjlv-replaymsg", ".sjlv-replaystatus",
                   "aspect-ratio:1/1", "#B6FF3B"):
        assert needle in css, needle


def test_live_panel_carries_replay_engine_and_bumped_version():
    assert liverun.LIVE_VERSION == "6"
    html = liverun.panel_html({"id": "u1"}, 3)
    m = re.search(r"var CONF = (\{.*?\});\n", html)
    assert m, "CONF를 찾지 못함"
    conf = json.loads(m.group(1))
    assert conf["replayJs"] == replay.REPLAY_JS
    assert conf["v"] == liverun.LIVE_VERSION
    # 엔진이 그대로 실려 있어 부모 문서에서 new Function(conf.replayJs)로 만든다
    code = liverun._CONTROLLER
    assert "CONF.replayJs" in code and "RER.mount(cv" in code


def test_live_finish_and_draft_save_autoplay_replay():
    code = liverun._CONTROLLER
    # finish()와 임시기록 저장(draftSaveNow) 모두 완료 화면에서 리플레이를 붙인다
    assert code.count("mountReplay();") == 2
    finish_body = code.split("function finish(){")[1].split("function more(){")[0]
    assert "setScreen('done')" in finish_body and "mountReplay();" in finish_body
    draft_body = code.split("function draftSaveNow(){")[1].split("function onVis(){")[0]
    assert "setScreen('done')" in draft_body and "mountReplay();" in draft_body
    # 완료 화면 자동 재생 + 컨트롤 연결
    assert "autoplay: true" in code
    assert "state.replay.toggle()" in code and "state.replay.restart()" in code
    assert "state.replay.cycleSpeed()" in code and "state.replay.startRecording()" in code
    assert "state.replay.setMeta(" in code            # 코스 이름을 고치면 워터마크도 바뀐다
    # 좌표 2개 미만이면 안내 문구로 우아하게 생략
    assert "pts.length < 2" in code
    assert "경로가 너무 짧아 리플레이를 생략했어요" in code
    # 완료 화면 컨트롤 상태(재생/일시정지, 1x/2x, 저장 중 비활성화)
    assert "'⏸ 일시정지' : '▶ 재생'" in code
    assert "s.speed + 'x'" in code
    assert "'🎬 저장 중…'" in code


def test_live_save_during_recording_cancels_recording_then_saves_normally():
    code = liverun._CONTROLLER
    save_body = code.split("function save(){")[1].split("function queryWithinBudget(){")[0]
    # 저장을 누르면 가장 먼저 리플레이 녹화를 취소하고, 기존 저장 화면으로 넘어간다
    assert "replayCancel();" in save_body
    assert save_body.index("replayCancel();") < save_body.index("setScreen('saving')")
    # 기존 저장 흐름(임시 기록 보존·URL 이동)은 그대로
    assert "armSaveWatch();" in save_body and "goSave();" in save_body
    assert "state.saveUrl = location.origin + location.pathname + '?' + query;" in save_body
    # 다른 화면 전환에서도 리플레이를 멈춘다
    more_body = code.split("function more(){")[1].split("/* ---------- v3.4.0 완료 화면 경로 리플레이")[0]
    assert "replayCancel();" in more_body
    hide_body = code.split("function hide(){")[1].split("function ensure(){")[0]
    assert "replayCancel();" in hide_body
    destroy_body = code.split("function destroy(){")[1].split("buildStyle();")[0]
    assert "replayCancel();" in destroy_body and "state.replay.dispose()" in destroy_body


def test_live_replay_cancel_stops_recorder_without_download():
    js = replay.REPLAY_JS
    cancel_body = js.split("function cancel(){")[1].split("/* ---------- 스크러버 끌기")[0]
    assert "R.aborted = true;" in cancel_body
    assert "R.rec.stop()" in cancel_body
    assert "stopStream(R.stream)" in cancel_body
    onstop = js.split("rec.onstop = function(){")[1].split("S.speed = 1; S.p = 0;")[0]
    assert "if (wasAborted || !R.chunks.length)" in onstop
    # 녹화는 항상 1x로 처음부터 한 번 완주 · v3.4.1은 timeslice 없이 rec.start()
    rec_body = js.split("function startRecording(){")[1].split("function cancel(){")[0]
    assert "S.speed = 1; S.p = 0;" in rec_body
    assert "rec.start();" in rec_body
    assert "rec.start(200)" not in rec_body
    assert "status('저장 중... 0%')" in rec_body


def test_replay_engine_animation_and_hud_contract():
    js = replay.REPLAY_JS
    # 1→2배속, 일시정지·처음부터·스크러버 끌기
    assert "S.speed = (Number(v) === 2) ? 2 : 1;" in js
    assert "function cycleSpeed(){ setSpeed(S.speed === 1 ? 2 : 1); }" in js
    assert "function toggle(){ if (S.playing) pause(); else play(); }" in js
    assert "function restart(){" in js and "S.p = 0; S.playing = true;" in js
    assert "canvas.addEventListener('pointerdown', onDown)" in js
    # HUD 문구 · 워터마크 · 핀(S/F) · 볼트 네온 글로우
    for needle in ("누적 거리", "경과 시간", "평균 페이스", "구간 ", "RUNEVERYDAY", "'S'", "'F'",
                   "shadowColor = 'rgba(182,255,59,0.85)'", "createRadialGradient", "REPLAY"):
        assert needle in js, needle
    # 캔버스에는 외부 이미지를 그리지 않는다(오염 → captureStream 깨짐 방지)
    assert "drawImage" not in js and "new Image" not in js and "tile" not in js.lower()
    assert "videoBitsPerSecond: 4000000" in js


# ============================================================================ 저장된 기록 화면 (views/runs.py)
def test_runs_view_reuses_replay_for_saved_records():
    src = (ROOT / "views" / "runs.py").read_text(encoding="utf-8")
    assert "from utils import" in src and "replay" in src.split("from utils import")[1].split("\n")[0]
    assert "def _route_replay(run: dict)" in src
    assert "replay.replay_html(" in src and "components.html(html" in src
    assert src.count("🎬 경로 리플레이") >= 4      # 헬퍼 주석 + 저장 직후 상세 + 피드 경로 + 내 기록 버튼
    assert '"open_mine_replay"' in src


def test_saved_run_replay_html_from_db_route_points():
    """db에 저장된 경로([[lat,lon],...] — 시각 없음)로도 리플레이 HTML이 만들어진다."""
    user = make_user()
    pts = [[37.2512 + i * 0.000036, 127.0432] for i in range(40)]
    ok, msg, rid = db.save_run(user, logic.today_kst(), 1.5, 0, 9, 0, course="수원천 야간런",
                               route_points=pts, share_public=True, source="gpx")
    assert ok, msg
    run = db.get_run(rid)
    route = db.route_points_of(run)
    assert len(route) >= 2
    html = replay.replay_html(route, distance_km=run.get("distance_km"),
                              duration_sec=run.get("duration_sec"), date_str=run.get("date"),
                              course=run.get("course"), autoplay=False)
    assert "<canvas" in html
    assert '"distanceM":1500.0' in html
    assert '"durationSec":540.0' in html
    assert '"course":"수원천 야간런"' in html
    assert '"autoplay":false' in html


# ============================================================================ AppTest — 실제 러닝 화면
def test_apptest_feed_and_my_records_render_replay_without_error():
    import streamlit as st
    st.secrets = _FakeSecrets()
    user = make_user()
    pts = [[37.2512 + i * 0.000036, 127.0432] for i in range(40)]
    ok, msg, rid = db.save_run(user, logic.today_kst(), 1.5, 0, 9, 0, course="수원천 야간런",
                               route_points=pts, share_public=True, source="gpx")
    assert ok, msg

    # ① 피드에서 🗺️ 경로를 연 기록 — 접이식 🎬 경로 리플레이가 붙는다
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "runs"
    at.session_state["open_map"] = str(rid)
    at.run()
    assert not at.exception, at.exception
    labels = [e.label or "" for e in at.expander]
    assert any("🎬 경로 리플레이" in lb for lb in labels), labels
    text = _html_text(at)
    assert "수원천 야간런" in text

    # ② 내 기록 목록 — 🎬 경로 리플레이 버튼이 있다
    at2 = _app()
    at2.session_state["user"] = user
    at2.session_state["page"] = "runs"
    at2.run()
    assert not at2.exception, at2.exception
    keys = [b.key or "" for b in at2.button]
    assert f"mreplay_{rid}" in keys, keys

    # ③ 내 기록에서 리플레이를 연 상태 — 컴포넌트 렌더까지 오류 없이 통과
    at3 = _app()
    at3.session_state["user"] = user
    at3.session_state["page"] = "runs"
    at3.session_state["open_mine_replay"] = str(rid)
    at3.run()
    assert not at3.exception, at3.exception


def test_apptest_last_run_detail_has_replay_expander():
    """저장 직후 상세(_last_run_feedback)에 접이식 🎬 경로 리플레이가 붙는다."""
    import streamlit as st
    st.secrets = _FakeSecrets()
    user = make_user()
    pts = [[37.2512 + i * 0.000036, 127.0432] for i in range(40)]
    ok, msg, rid = db.save_run(user, logic.today_kst(), 1.5, 0, 9, 0, course="수원천 야간런",
                               route_points=pts, share_public=True, source="gpx")
    assert ok, msg
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "runs"
    at.session_state["last_run_id"] = rid
    at.run()
    assert not at.exception, at.exception
    labels = [e.label or "" for e in at.expander]
    assert any("🎬 경로 리플레이" in lb for lb in labels), labels
    assert "내가 달린 경로" in _html_text(at)


def test_apptest_live_finish_return_shows_replay_without_breaking_save():
    """실시간 측정 결과가 URL로 돌아와 저장된 뒤에도 완료 화면·리플레이·기존 저장 흐름이 그대로다."""
    import datetime as dt
    import streamlit as st
    st.secrets = _FakeSecrets()
    user = make_user()
    started = logic.now_kst() - dt.timedelta(minutes=5)
    track = [[37.2512 + i * (4.0 / 111195.0), 127.0432, i * 1.0] for i in range(61)]
    params = liverun.payload_to_params({
        "points": track, "started_ms": int(started.timestamp() * 1000),
        "duration_sec": 60, "distance_m": 240, "course": "리플레이 테스트", "share_chat": False})
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "home"
    for key, value in params.items():
        at.query_params[key] = value
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["page"] == "runs"
    saved = list(db.my_runs(user["id"], limit=10))
    assert len(saved) == 1 and saved[0]["course"] == "리플레이 테스트"
    labels = [e.label or "" for e in at.expander]
    assert any("🎬 경로 리플레이" in lb for lb in labels), labels
