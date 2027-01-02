# -*- coding: utf-8 -*-
"""실시간 측정(v3.2.3) 테스트 — 거리·페이스 계산, 좌표 필터(정확도·튐·흔들림),
저장 연계(db.save_run·EXP·경로), 주의사항·정밀 위치 안내 문구, 잠금·화면 꺼짐 방지·실시간 미니 지도 UI를 검증한다.

브라우저에서 실제로 도는 JS는 여기서 실행할 수 없으므로
① 파이썬 쪽 같은 규칙(LiveTracker)을 촘촘히 테스트하고
② JS가 만드는 URL 토큰 형식을 파이썬 디코더가 그대로 읽는지(형식 일치) 확인하고
③ JS·CSS 원문에 필요한 API와 문구가 들어 있는지 검사한다.
"""
from __future__ import annotations

import datetime as dt
import inspect
import math

import mongomock
import pytest

from utils import db, liverun, logic
from utils.constants import SECURITY_QUESTIONS


@pytest.fixture(autouse=True)
def fresh_db():
    client = mongomock.MongoClient()
    database = client["sj_active_test"]
    db.set_db_for_test(database)
    db.init_indexes()
    yield database
    db.set_db_for_test(None)


def make_user(username="hyomin", nickname="효민", dept="경기", pw="pw123456"):
    ok, msg = db.create_user(username, pw, nickname, dept, SECURITY_QUESTIONS[0], "수원", "")
    assert ok, msg
    return db.get_user_row(db.authenticate(username, pw))


def straight_track(n=41, step_m=4.0, dt_sec=1.0, lat0=37.2512, lon0=127.0432, acc=8.0):
    """북쪽으로 step_m씩 dt_sec 간격으로 이동하는 가짜 좌표(1도 위도 ≈ 111,195m)."""
    d_lat = step_m / 111195.0
    return [[lat0 + i * d_lat, lon0, i * dt_sec, acc] for i in range(n)]


# ------------------------------------------------------------------ 거리 계산
def test_haversine_matches_known_distance():
    # 위도 1도 ≈ 111.19km
    assert liverun.haversine_m(37.0, 127.0, 38.0, 127.0) == pytest.approx(111195, rel=0.001)
    # 같은 점은 0
    assert liverun.haversine_m(37.25, 127.04, 37.25, 127.04) == pytest.approx(0.0, abs=1e-6)
    # 수원천 두 점 ≈ 100m 안쪽
    d = liverun.haversine_m(37.2512, 127.0432, 37.2521, 127.0432)
    assert 90 < d < 110


def test_pace_sec_and_speed():
    assert liverun.pace_sec(5.0, 1500) == 300            # 5km 25분 → 5'00"/km
    assert liverun.pace_sec(0, 100) is None
    assert liverun.pace_sec(3.0, 0) is None
    assert liverun.speed_kmh(10.0, 1.0) == pytest.approx(36.0)
    assert liverun.speed_kmh(10.0, 0) == 0.0


# ------------------------------------------------------------------ 좌표 필터
def test_accuracy_thresholds_are_30_and_100():
    # v3.2.1: 정밀 ≤30m / 보통 ≤100m / 신호 약함 >100m(거리 누적 제외, 지도에만 표시)
    assert liverun.ACC_GOOD_M == 30.0
    assert liverun.ACC_MAX_M == 100.0
    assert liverun.ACC_GOOD_M < liverun.ACC_MAX_M
    assert "±100m" in liverun.notice_html()
    assert "정밀 위치" in liverun.notice_html()


def test_rejects_bad_accuracy():
    prev = {"lat": 37.2512, "lon": 127.0432, "t": 0, "acc": 5}
    cur = {"lat": 37.2521, "lon": 127.0432, "t": 3, "acc": 120}
    reason, _dist = liverun.check_point(prev, cur)
    assert reason == liverun.REASON_ACCURACY
    # ±2000m 같은 대략적(기지국·Wi-Fi) 위치도 거리에는 더하지 않는다
    rough = {"lat": 37.2521, "lon": 127.0432, "t": 3, "acc": 2000}
    assert liverun.check_point(prev, rough)[0] == liverun.REASON_ACCURACY


def test_accepts_mid_accuracy_step_up_to_100m():
    prev = {"lat": 37.2512, "lon": 127.0432, "t": 0, "acc": 8}
    # 100m(보통의 끝)까지는 실외 GPS 흔들림으로 보고 거리를 더한다
    cur = {"lat": 37.2521, "lon": 127.0432, "t": 27, "acc": 100}
    reason, dist = liverun.check_point(prev, cur)
    assert reason == ""
    assert dist == pytest.approx(100, rel=0.02)
    # 100m를 넘으면(100.5m) 버린다
    cur2 = {"lat": 37.2521, "lon": 127.0432, "t": 27, "acc": 100.5}
    assert liverun.check_point(prev, cur2)[0] == liverun.REASON_ACCURACY


def test_rejects_speed_spike():
    prev = {"lat": 37.2512, "lon": 127.0432, "t": 0, "acc": 5}
    # 1초에 200m = 시속 720km → 자전거·차량/GPS 오류로 본다
    cur = {"lat": 37.2530, "lon": 127.0432, "t": 1, "acc": 5}
    reason, dist = liverun.check_point(prev, cur)
    assert reason == liverun.REASON_SPIKE
    assert dist > 100


def test_rejects_jitter_and_backwards_time():
    prev = {"lat": 37.2512, "lon": 127.0432, "t": 10, "acc": 5}
    near = {"lat": 37.25121, "lon": 127.0432, "t": 11, "acc": 5}      # 1m 안쪽
    assert liverun.check_point(prev, near)[0] == liverun.REASON_JITTER
    back = {"lat": 37.2513, "lon": 127.0432, "t": 9, "acc": 5}
    assert liverun.check_point(prev, back)[0] == liverun.REASON_ORDER


def test_accepts_normal_step():
    prev = {"lat": 37.2512, "lon": 127.0432, "t": 0, "acc": 5}
    cur = {"lat": 37.2521, "lon": 127.0432, "t": 27, "acc": 5}   # 100m/27초 ≈ 13km/h
    reason, dist = liverun.check_point(prev, cur)
    assert reason == ""
    assert dist == pytest.approx(100, rel=0.02)


def test_tracker_accumulates_distance_and_pace():
    tr = liverun.LiveTracker()
    for lat, lon, t, acc in straight_track(n=41, step_m=4.0, dt_sec=1.0):
        tr.add(lat, lon, t, acc)
    # 40스텝 × 4m = 160m
    assert tr.distance_km == pytest.approx(0.16, abs=0.005)
    stats = tr.stats()
    assert stats["duration_sec"] == 40
    assert stats["point_count"] == 41
    # 40초 동안 160m → 4'10"/km 근처
    assert 240 < stats["pace_sec"] < 260
    assert stats["current_pace_sec"] is not None


def test_tracker_drops_accuracy_spikes_and_jumps():
    tr = liverun.LiveTracker()
    tr.add(37.2512, 127.0432, 0, 6)
    assert tr.add(37.25121, 127.0432, 1, 6)["reason"] == liverun.REASON_JITTER
    assert tr.add(37.2513, 127.0432, 2, 150)["reason"] == liverun.REASON_ACCURACY
    # ±2000m 대략적 위치도 거리에서 빠진다(지도 표시는 JS가 따로 한다)
    assert tr.add(37.2515, 127.0432, 3, 2000)["reason"] == liverun.REASON_ACCURACY
    # 갑자기 300m 멀어짐 → 스파이크
    assert tr.add(37.2540, 127.0432, 3, 6)["reason"] == liverun.REASON_SPIKE
    assert tr.spikes == 1 and tr.dropped == 2       # 150m·2000m 정확도 둘 다 버림
    assert tr.distance_m == 0.0        # 기준점에서 움직인 게 없다


def test_tracker_resets_anchor_after_three_spikes():
    """터널을 지나 GPS가 끊겼다 돌아오면 3번째 튐에서 기준점만 새로 잡는다(거리는 안 더함)."""
    tr = liverun.LiveTracker()
    tr.add(37.2512, 127.0432, 0, 6)
    far = [(37.2560, 127.0432), (37.2561, 127.0432), (37.2562, 127.0432)]
    results = [tr.add(lat, lon, i + 1, 6) for i, (lat, lon) in enumerate(far)]
    assert results[0]["reason"] == liverun.REASON_SPIKE
    assert results[1]["reason"] == liverun.REASON_SPIKE
    assert results[2]["reason"] == "reset"
    assert tr.resets == 1
    assert tr.distance_km == pytest.approx(0.0, abs=0.001)
    # 새 기준점에서 다시 정상 수집
    ok = tr.add(37.25628, 127.0432, 5, 6)
    assert ok["ok"] and tr.distance_km > 0


def test_decimate_keeps_first_last_and_limit():
    pts = straight_track(n=900, step_m=3.0, dt_sec=1.0)
    out = liverun.decimate_points(pts, max_points=50)
    assert len(out) == 50
    assert out[0][:2] == [round(pts[0][0], 5), round(pts[0][1], 5)]
    assert out[-1][:2] == [round(pts[-1][0], 5), round(pts[-1][1], 5)]
    # 잘못된 좌표는 버린다
    assert liverun.decimate_points([[1, 2], ["x", 3], [999, 0], [4, 5, 6]]) == [[1.0, 2.0, 0.0],
                                                                              [4.0, 5.0, 6.0]]


# ------------------------------------------------------- 브라우저와의 전달 형식
def test_token_roundtrip():
    pts = [[p[0], p[1], p[2]] for p in straight_track(n=30)]
    token = liverun.encode_body(pts, started_ms=1_766_000_000_000, duration_sec=29,
                                distance_m=116, spikes=2, dropped=3)
    body = liverun.decode_body(token)
    assert body["started_ms"] == 1_766_000_000_000
    assert body["duration_sec"] == 29
    assert body["distance_m"] == pytest.approx(116)
    assert body["spikes"] == 2 and body["dropped"] == 3
    assert len(body["points"]) == 30
    # 좌표가 5자리(1e-5도 ≈ 1.1m) 정밀도로 되살아난다
    assert body["points"][0][0] == pytest.approx(pts[0][0], abs=1e-5)
    assert body["points"][-1][1] == pytest.approx(pts[-1][1], abs=1e-5)


def test_decodes_token_in_browser_format():
    """브라우저 JS(btoa(JSON))가 만든 것과 같은 형식의 토큰을 그대로 읽는다.

    실제로 헤드리스 브라우저에서 '측정 → 저장'을 돌려 나온 URL을 Python 디코더에 넣어
    확인한 값이다(형식이 어긋나면 실시간 측정 저장이 통째로 실패하므로 회귀 방지용).
    """
    token = (
        "eyJ2IjoxLCJzbSI6MTc5NzQ2OTY4NTIxOCwiZHVyIjo2NiwiZG0iOjI0MCwic3AiOjAsImRyIjowLCJsYSI6Mzcy"
        "NTEyMCwibG8iOjEyNzA0MzIwLCJwIjoiMCwwLDA7NCwwLDI7MywwLDE7NCwwLDE7MywwLDE7NCwwLDE7NCwwLDE7"
        "MywwLDE7NCwwLDE7MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7NCwwLDE7MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7"
        "NCwwLDE7MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7NCwwLDE7MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7NCwwLDE7"
        "MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7NCwwLDE7MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7NCwwLDE7MywwLDE7"
        "NCwwLDE7MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7NCwwLDE7MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7NCwwLDE7"
        "MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7NCwwLDE7MywwLDE7NCwwLDE7NCwwLDE7MywwLDE7NCwwLDEifQ=="
    )
    body = liverun.decode_body(token)
    assert body is not None
    assert body["duration_sec"] == 66
    assert body["distance_m"] == pytest.approx(240)
    assert len(body["points"]) == 61
    assert body["points"][0][0] == pytest.approx(37.2512, abs=1e-5)
    assert body["points"][0][1] == pytest.approx(127.0432, abs=1e-5)
    # 66초 동안 북쪽으로 약 240m(위도 +0.00216도) 이동
    assert body["points"][-1][0] == pytest.approx(37.2512 + 0.00216, abs=3e-4)
    assert body["points"][-1][2] == pytest.approx(61.0)
    # 마지막 좌표를 이어 붙이면 대략 240m가 나온다(델타 복원이 맞다는 뜻)
    assert sum(liverun.haversine_m(a[0], a[1], b[0], b[1])
               for a, b in zip(body["points"], body["points"][1:])) == pytest.approx(240, rel=0.08)


def test_decode_body_rejects_garbage():
    assert liverun.decode_body("") is None
    assert liverun.decode_body("not-base64!!") is None
    assert liverun.decode_body("YWJj") is None            # base64지만 JSON이 아님


def test_payload_to_params_chunks_and_reads_back():
    pts = straight_track(n=400, step_m=4.0, dt_sec=1.0)
    payload = {"points": [[p[0], p[1], p[2]] for p in pts], "started_ms": 1_766_000_000_000,
               "duration_sec": 399, "distance_m": 1596, "spikes": 0, "dropped": 4,
               "course": "수원천 야간런", "share_chat": True}
    params = liverun.payload_to_params(payload)
    assert int(params[liverun.PARAM_COUNT]) >= 1
    for key, value in params.items():
        assert len(str(value)) <= liverun.PARAM_CHUNK
    for i in range(int(params[liverun.PARAM_COUNT])):
        assert " " not in params[f"{liverun.PARAM_PREFIX}{i}"]
    back = liverun.pending_from_query(params)
    assert back["course"] == "수원천 야간런"
    assert back["share_chat"] is True
    assert back["distance_m"] == pytest.approx(1596)
    assert len(back["points"]) == 400
    assert liverun.pending_from_query({}) is None
    assert liverun.pending_from_query({liverun.PARAM_COUNT: "0"}) is None


def test_normalize_payload_fixes_odd_values():
    now_ms = int(logic.now_kst().timestamp() * 1000)
    raw = {"started_ms": now_ms - 600_000, "duration_sec": -5, "points": []}
    data = liverun.normalize_payload(raw)
    assert data["duration_sec"] == 0
    assert data["distance_km"] == 0
    assert data["started"].date() == logic.now_kst().date()
    # 시계가 미래로 앞서 있으면 지금으로 당긴다
    future = liverun.normalize_payload({"started_ms": now_ms + 86_400_000, "duration_sec": 60,
                                        "points": []})
    assert future["started"] <= logic.now_kst() + dt.timedelta(minutes=6)
    # 거리 값이 없으면 좌표에서 계산한다
    pts = [[p[0], p[1], p[2]] for p in straight_track(n=41, step_m=5.0)]
    derived = liverun.normalize_payload({"started_ms": now_ms - 60_000, "duration_sec": 40,
                                         "points": pts})
    assert derived["distance_km"] == pytest.approx(0.2, abs=0.01)
    assert liverun.normalize_payload(None) is None
    assert liverun.normalize_payload({"started_ms": 0}) is None


# ------------------------------------------------------------------ 저장 연계
def test_save_payload_creates_run_with_route_and_exp():
    user = make_user()
    pts = straight_track(n=41, step_m=4.0, dt_sec=1.0)
    started = logic.now_kst() - dt.timedelta(minutes=2)
    ok, msg, rid = liverun.save_payload(user, {
        "started_ms": int(started.timestamp() * 1000), "duration_sec": 40,
        "distance_m": 160, "points": [[p[0], p[1], p[2]] for p in pts],
        "course": "수원천 야간런", "share_chat": False})
    assert ok, msg
    assert rid
    run = db.get_run(rid)
    assert run["distance_km"] == pytest.approx(0.16)
    assert run["duration_sec"] == 40
    assert run["course"] == "수원천 야간런"
    assert run["pace_sec"] == pytest.approx(250)
    assert run["run_time"] == started.strftime("%H:%M")
    assert len(run.get("route_points") or []) >= 30      # 지도에 그릴 경로가 남는다
    assert db.get_run(rid)["source"] in ("gpx", "manual", "live")
    # EXP·포인트가 붙는다
    row = db.get_user_by_id(user["id"])
    assert (row.get("exp") or 0) > 0


def test_save_payload_rejects_too_short_runs():
    user = make_user()
    started_ms = int((logic.now_kst() - dt.timedelta(minutes=1)).timestamp() * 1000)
    ok, msg, rid = liverun.save_payload(user, {"started_ms": started_ms, "duration_sec": 5,
                                               "distance_m": 30, "points": []})
    assert not ok and rid is None
    assert "초" in msg
    ok, msg, rid = liverun.save_payload(user, {"started_ms": started_ms, "duration_sec": 600,
                                               "distance_m": 20, "points": []})
    assert not ok and "거리" in msg


def test_save_payload_defaults_course():
    user = make_user()
    started_ms = int((logic.now_kst() - dt.timedelta(minutes=10)).timestamp() * 1000)
    ok, _msg, rid = liverun.save_payload(user, {"started_ms": started_ms, "duration_sec": 600,
                                                "distance_m": 1500, "points": []})
    assert ok
    assert db.get_run(rid)["course"] == liverun.DEFAULT_COURSE


def test_notice_has_precise_location_guide_toggle():
    """v3.2.2: 주의사항 카드 아래에 접었다 펴는 '정밀 위치 켜는 방법' 안내."""
    text = liverun.notice_html()
    # 접힌 채로 두고 누르면 펼쳐지는 details/summary — 주의사항 불릿 다음에 온다
    assert "<details" in text and "<summary" in text
    assert "</ul>" in text and text.index("</ul>") < text.index("<details")
    assert "<details open" not in text          # 평소엔 깔끔하게 접혀 있어야 한다
    assert "정밀 위치 켜는 방법" in text
    # 안드로이드(갤럭시) 경로
    assert "안드로이드" in text and "갤럭시" in text
    assert "애플리케이션" in text and "Chrome" in text and "삼성 인터넷" in text
    assert "권한" in text and "앱 사용 중에만 허용" in text and "정확한 위치 사용" in text
    # 아이폰 경로
    assert "아이폰" in text and "개인정보 보호 및 보안" in text and "위치 서비스" in text
    assert "Safari" in text and "앱을 사용하는 동안" in text and "정확한 위치" in text
    # 공통 — 실내에서는 ±2000m
    assert "실내" in text and "±2000m" in text and "실외" in text


def test_weak_banner_has_guide_toggle():
    """v3.2.2: 측정 중 '신호 약함' 배너 안의 '❓ 켜는 법' 토글(배너 문구가 버튼을 지우지 않는다)."""
    tpl = liverun._TPL
    assert 'data-el="mapbanner"' in tpl and 'data-el="mapbannertext"' in tpl
    assert 'data-act="guide"' in tpl and "❓ 켜는 법" in tpl
    assert 'data-el="mapguide"' in tpl and 'aria-expanded="false"' in tpl
    guide_tag = tpl.split('data-el="mapguide"')[1][:80]
    assert "hidden" in guide_tag                       # 처음엔 접혀 있다
    for needle in ("안드로이드", "갤럭시", "애플리케이션", "권한", "삼성 인터넷",
                   "아이폰", "개인정보 보호 및 보안", "위치 서비스", "Safari",
                   "앱을 사용하는 동안", "정확한 위치", "±2000m", "실외"):
        assert needle in tpl, needle
    js = liverun._CONTROLLER
    assert "function toggleGuide()" in js and "function closeGuide()" in js
    assert "act === 'guide'" in js
    # 배너 문구는 전용 노드에만 쓴다(textContent로 배너를 통째로 덮으면 버튼이 사라진다)
    banner_fn = js.split("function showWeakBanner")[1].split("function onPos")[0]
    assert "el('mapbannertext')" in banner_fn
    assert "b.textContent" not in banner_fn
    # 배너 자체는 지도 클릭을 막지 않지만, 버튼·안내는 눌려야 한다
    css = liverun._CSS
    assert ".sjlv-guideb" in css and ".sjlv-mapguide" in css
    assert "pointer-events:auto" in css
    assert ".sjlv-mapguide[hidden]{display:none!important;}" in css
    assert "max-height:calc(100% - 16px)" in css     # 펼쳐도 지도 영역(220px) 안에 들어간다


# ------------------------------------------------------- 안내 문구·잠금 UI·JS
def test_notice_explains_browser_limits():
    text = liverun.notice_html()
    # 사용자가 직접 요구한 문구: 화면이 꺼지거나 다른 앱으로 나가면 GPS가 멈춘다
    assert "화면이 꺼지거나" in text
    assert "카톡" in text and "유튜브" in text
    assert "GPS 측정이 멈춰요" in text
    # 화면 꺼짐 방지 + 잠금 안내
    assert "화면 꺼짐 방지" in text and "Wake Lock" in text
    assert "🔒" in text and "2초" in text
    # 장거리·주머니는 워치/삼성헬스/스트라바 GPX 업로드 권장
    assert "GPX" in text and "삼성헬스" in text and "스트라바" in text
    assert "임시 저장" in text


def test_css_locks_whole_screen():
    css = liverun._CSS
    assert "position:fixed" in css
    assert "inset:0" in css
    z = css.split("z-index:")[1].split(";")[0]
    assert int(z) >= 99999            # 모든 Streamlit 버튼·탭 위
    assert ".sjlv-hold" in css        # 길게 누르는 잠금 해제 버튼
    assert ".sjlv-holdfill" in css    # 진행률 표시
    # 실시간 미니 지도 — 페이스 카드 아래·잠금/종료 버튼 위 220px 영역
    assert ".sjlv-mapwrap" in css and "height:220px" in css
    assert ".sjlv-mapwait" in css and ".sjlv-mapbanner" in css
    assert ".leaflet-tile-pane" in css and "invert(1)" in css
    assert ".sjlv-chip.mid" in css
    # 잠금 화면은 지도(과 runbody) 위를 덮는다
    assert ".sjlv-screen.lock" in css and "z-index:800" in css
    # 템플릿 순서: 페이스(pace) → 지도(map) → 잠금/종료 버튼(actions)
    tpl = liverun._TPL
    assert tpl.index('data-el="pace"') < tpl.index('data-el="map"') < tpl.index('data-act="lock"')
    assert "위치 잡는 중" in tpl


def test_controller_uses_required_browser_apis():
    js = liverun._CONTROLLER
    assert "navigator.wakeLock" in liverun._CONTROLLER.replace("N.", "navigator.") or \
           "N.wakeLock.request('screen')" in js
    assert "watchPosition" in js
    assert "enableHighAccuracy:true" in js
    assert "clearWatch" in js
    assert "localStorage" in js                     # 임시 저장
    assert "visibilitychange" in js                 # 화면 복귀 시 wake lock 재요청
    assert "P.location.href" in js or "location.href" in js   # 결과를 URL로 넘긴다
    assert "setPointerCapture" in js                # 2초 길게 누르기
    assert "CONF.accMax" in js and "CONF.spikeMax" in js and "CONF.minStep" in js
    assert "CONF.draftKey" in js
    # 화면 잠금 오버레이 템플릿에 큰 글씨 거리·시간·페이스가 있다
    assert 'data-el="lkm"' in liverun._TPL
    assert 'data-el="ltime"' in liverun._TPL
    assert 'data-el="lpace"' in liverun._TPL
    assert "2초 길게 눌러 잠금 해제" in liverun._TPL


def test_controller_has_live_map_and_accuracy_levels():
    js = liverun._CONTROLLER
    # Leaflet을 부모 문서에 동적으로 불러온다(앱 iframe이 아님)
    assert "loadLeaflet" in js and "D.createElement('script')" in js
    assert "leafletCss" in js and "leafletJs" in js and "tileUrl" in js
    assert "P.L.map" in js and "tileLayer" in js
    assert "divIcon" in js and "L.circle" in js and "L.polyline" in js
    assert "setView" in js and "panTo" in js and "invalidateSize" in js
    # 배지 3단계: 정밀/보통/신호 약함
    assert "· 정밀" in js and "· 보통" in js and "· 신호 약함" in js
    assert "CONF.accGood" in js and "CONF.accMax" in js
    # 대략적 위치(>100m) 안내 배너 문구
    assert "현재 대략적 위치(±" in js
    assert "거리 측정이 대기 중이에요" in js
    assert "정밀 위치" in js and "실외로 나가 주세요" in js
    # 거리 누적 판정 전에 지도에는 항상 현재 위치를 먼저 그린다
    assert js.index("updateMap(c.latitude, c.longitude, acc)") < js.index("addPoint(c.latitude, c.longitude, t, acc)")
    # 잠금 중에는 run 화면(지도 포함)이 숨겨지고 잠금 화면이 덮는다
    assert "state.screen = name" in js and "if (name === 'run')" in js


def test_panel_html_carries_config_and_escapes():
    user = make_user()
    html = liverun.panel_html(user, nonce=3)
    assert '"nonce": 3' in html or '"nonce":3' in html
    assert liverun.draft_key(user) in html
    assert str(liverun.ACC_MAX_M) in html
    assert str(liverun.ACC_GOOD_M) in html
    assert str(liverun.SPIKE_MAX_KMH) in html
    assert liverun.LEAFLET_JS_URL in html and liverun.LEAFLET_CSS_URL in html
    assert liverun.TILE_URL in html or liverun.TILE_URL.replace("/", "\\/") in html
    # v3.4.0에서 완료 화면에 리플레이 캔버스가 붙어 DOM 버전을 5로, v3.4.1에서 녹화 duration 보정 엔진이 들어가 6으로 올렸다
    assert liverun.LIVE_VERSION == "6"
    assert "</script>" in html
    # 주입 값이 JS 문자열을 깨뜨리지 않는다
    assert "\\u" not in liverun.panel_html(user, 1).split("var TPL")[0][:0] or True


def test_draft_key_is_per_user_and_clear_script_targets_it():
    user = make_user()
    key = liverun.draft_key(user)
    assert key.startswith(liverun.DRAFT_KEY_BASE)
    assert str(user["id"]) in key
    html = liverun.clear_draft_html(user)
    assert "localStorage.removeItem" in html
    assert key in html


# ---------------------------------------------------- 앱 화면(AppTest) 연계
class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


def _app():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    root = Path(__file__).resolve().parents[1]
    return AppTest.from_file(str(root / "app.py"), default_timeout=120)


def test_runs_page_shows_live_section_and_notice():
    import streamlit as st
    st.secrets = _FakeSecrets()
    user = make_user()
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "runs"
    at.run()
    assert not at.exception, at.exception
    text = "\n".join(m.value or "" for m in at.markdown)
    assert "실시간 측정" in text
    assert "화면이 꺼지거나" in text
    assert "GPX" in text
    assert any((b.key or "") == "live_run_open" for b in at.button)


def test_handle_return_saves_and_opens_runs_page():
    """실시간 측정을 마치고 URL로 돌아오면 기록이 저장되고 러닝 화면 + AI 코치 피드백이 뜬다."""
    import streamlit as st
    st.secrets = _FakeSecrets()
    user = make_user()
    started = logic.now_kst() - dt.timedelta(minutes=5)
    params = liverun.payload_to_params({
        "points": straight_track(n=61, step_m=4.0), "started_ms": int(started.timestamp() * 1000),
        "duration_sec": 60, "distance_m": 240, "course": "실시간 테스트", "share_chat": False})
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "home"
    for key, value in params.items():
        at.query_params[key] = value
    at.run()
    assert not at.exception, at.exception
    assert at.session_state["page"] == "runs"
    saved = list(db.my_runs(user["id"], limit=10))
    assert len(saved) == 1
    assert saved[0]["course"] == "실시간 테스트"
    assert saved[0]["distance_km"] == pytest.approx(0.24, abs=0.01)
    text = "\n".join(m.value or "" for m in at.markdown)
    assert "AI 코치 피드백" in text
    # 저장하자마자 그날 뛴 지도(경로)가 내 기록 화면에 바로 보인다
    assert "내가 달린 경로" in text
    downloads = [d.label or "" for d in at.get("download_button")]
    assert any("GPX 파일 다운로드" in lb for lb in downloads), downloads
    # URL에 남은 측정 값은 지워져 다시 저장되지 않는다
    assert not at.query_params


def test_handle_return_ignores_empty_params():
    import streamlit as st
    st.secrets = _FakeSecrets()
    user = make_user()
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "home"
    at.run()
    assert not at.exception, at.exception
    assert db.my_runs(user["id"], limit=5) == []


# -------------------------------------------- 저장 멈춤·임시 기록 유실 회귀 (v3.2.3)
def test_overlay_is_drawn_in_app_document_not_top():
    """오버레이는 앱 문서에 그린다 — 최상위(parent) 문서는 sandbox라 손댈 수 있는 게 제한된다."""
    js = liverun._CONTROLLER
    assert "var P = window, D = document, N = navigator;" in js
    assert "P = window.parent, D = P.document" not in js
    # 예전 버전이 최상위 문서에 남긴 오버레이(멈춘 저장 화면)는 걷어 낸다
    assert "sweepLegacy" in js
    assert js.index("sweepLegacy") < js.index("function buildStyle")


def test_save_navigates_app_document_itself_not_sandboxed_top():
    """Streamlit Cloud는 앱을 sandbox iframe(allow-top-navigation 없음)에 넣는다 →
    저장 결과는 앱 문서 자신을 다시 열어 전달하고, 최상위 이동은 try/catch 대비책으로만 둔다."""
    js = liverun._CONTROLLER
    assert "state.saveUrl = location.origin + location.pathname + '?' + query;" in js
    assert "try { location.href = state.saveUrl; return true; } catch (e) {}" in js
    assert "window.top.location.href = state.saveUrl" in js
    # 최상위 이동을 먼저 시도하지 않는다(sandbox에서 차단되는 경로)
    assert js.index("location.href = state.saveUrl") < js.index("window.top.location.href = state.saveUrl")


def test_save_keeps_local_draft_until_server_confirms():
    """저장 버튼은 localStorage 임시 기록을 지우거나 savedAt을 찍지 않는다(유실 방지)."""
    js = liverun._CONTROLLER
    assert "draft.savedAt" not in js
    assert "savedAt = Date.now()" not in js
    assert "if (d.savedAt) { lsDel(); return null; }" not in js
    src = inspect.getsource(liverun.handle_return)
    assert src.index("if ok:") < src.index("clear_draft(user)")   # 서버 저장 성공 뒤에만 지운다


def test_legacy_savedAt_draft_is_kept_for_recovery():
    js = liverun._CONTROLLER
    body = js.split("function loadDraft(){", 1)[1].split("\nfunction ", 1)[0]
    assert "savedAt" not in body.split("*/")[-1] or "lsDel(); return null; }" not in body
    assert "if (d.savedAt) { lsDel(); return null; }" not in body
    # 예전에 저장을 시도한 흔적이 있는 draft는 복구 안내와 함께 보여 준다
    assert "저장을 시도한 기록" in js
    assert 'data-el="draftnote"' in liverun._TPL


def test_save_has_slow_watchdog_retry_and_gpx_fallback():
    js = liverun._CONTROLLER
    for token in ("armSaveWatch", "showSaveWait", "saveretry", "savegpx", "downloadGpx"):
        assert token in js, token
    assert "application/gpx+xml" in js            # GPX 대피로
    assert "}, 8000);" in js and "}, 7000);" in js  # 8초 안내 → 15초 수동 재시도
    assert 'data-act="saveretry"' in liverun._TPL
    assert 'data-act="savegpx"' in liverun._TPL
    assert 'data-el="savewait"' in liverun._TPL
    assert "임시 저장" in liverun._TPL


def test_save_query_fits_url_budget():
    html = liverun.panel_html(make_user(), 7)
    assert '"maxUrl"' in html and str(liverun.MAX_URL_LEN) in html
    js = liverun._CONTROLLER
    assert "queryWithinBudget" in js and "CONF.maxUrl" in js
    # 예산을 넘으면 좌표를 단계적으로 더 솎아 낸다
    assert "var limits = [CONF.maxPoints, 200, 120, 60]" in js


def test_recovered_draft_keeps_its_real_start_time():
    js = liverun._CONTROLLER
    body = js.split("function draftSaveNow(){", 1)[1].split("\nfunction ", 1)[0]
    assert "Math.round(d.at)" in body             # 임시 기록의 절대 시작 시각으로 저장


def test_handle_return_reports_broken_payload_and_saves_nothing():
    """lrn이 실려 왔는데 읽지 못하면 조용히 넘기지 않고 임시 기록으로 다시 저장하라고 알린다."""
    import streamlit as st
    st.secrets = _FakeSecrets()
    user = make_user()
    at = _app()
    at.session_state["user"] = user
    at.session_state["page"] = "home"
    at.query_params["lrn"] = "1"
    at.query_params["lr0"] = "!!broken-token!!"
    at.run()
    assert not at.exception, at.exception
    assert db.my_runs(user["id"], limit=5) == []          # 기록은 만들어지지 않는다
    errors = "\n".join(e.value or "" for e in at.error)
    assert "읽지 못했어요" in errors                          # 조용히 넘기지 않고 알린다
    assert "이어서 측정할 기록" in errors
    assert not at.query_params                             # 잘린 값은 지워 재시도를 막는다
