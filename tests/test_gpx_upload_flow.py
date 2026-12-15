# -*- coding: utf-8 -*-
"""GPX 업로드 → 파싱 → 지도/카드 렌더 전체 흐름 테스트.

실제 앱 화면(AppTest)에서 `st.file_uploader`만 가짜 업로드 파일로 바꿔,
러닝 기록 화면과 코스 공유 화면이 GPX 파일을 받았을 때
① 예외 없이 그려지는지 ② 미리보기 지도(components.html)가 실제로 만들어지는지
③ 값이 자동으로 채워지는지 ④ 깨진 파일은 친절한 안내로 끝나는지를 검증한다.

샘플 파일은 `samples/gpx/`에 실제 표준 GPX로 들어 있다(가민·삼성헬스·Strava·rtept·시간 없음·2포인트·깨진 파일).
"""
from __future__ import annotations

import pathlib

import mongomock
import pytest
import streamlit as st

from utils import db, gpx
from utils.constants import SECURITY_QUESTIONS

ROOT = pathlib.Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples" / "gpx"


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


def make_uploaded_file(data: bytes, name: str):
    """Streamlit이 실제로 넘겨주는 UploadedFile 객체를 그대로 만들어 쓴다.

    가짜 dict가 아니라 진짜 클래스라서, 존재하지 않는 메서드(예: getsize)를 호출하면
    실서비스와 똑같이 AttributeError가 나 테스트에서 잡힌다.
    """
    from streamlit.proto.Common_pb2 import FileURLs as FileURLsProto
    from streamlit.runtime.uploaded_file_manager import UploadedFile, UploadedFileRec

    record = UploadedFileRec("gpx-file", name, "application/gpx+xml", data)
    return UploadedFile(record, FileURLsProto())


@pytest.fixture(scope="module")
def user():
    st.secrets = _FakeSecrets()
    db.set_db_for_test(mongomock.MongoClient()["sj_active_gpx_test"])
    db.init_indexes()
    ok, msg = db.create_user("gpxrunner", "pw123456", "지피엑스", "수원 러너",
                             SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    return db.get_user_row(db.authenticate("gpxrunner", "pw123456"))


def _app_with_upload(monkeypatch, sample: str, page: str, user_row: dict):
    from streamlit.testing.v1 import AppTest

    data = (SAMPLES / sample).read_bytes()
    monkeypatch.setattr(st, "file_uploader", lambda *a, **k: make_uploaded_file(data, sample))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["user"] = user_row
    at.session_state["page"] = page
    at.run()
    return at


def _text(at) -> str:
    return "\n".join(m.value or "" for m in at.markdown) + "\n" + "\n".join(c.value or "" for c in at.caption)


def _error_detail(at) -> str:
    codes = "\n".join(c.value or "" for c in at.code)
    errors = "\n".join(e.value or "" for e in at.error)
    return f"{errors}\n{codes}"


SAMPLES_OK = [
    "garmin_suwoncheon.gpx",
    "samsung_morning.gpx",
    "no_time_no_ele.gpx",
    "route_only.gpx",
    "tiny_two_points.gpx",
    "strava_suwoncheon.gpx.gz",
    "naive_local_time.gpx",
]


@pytest.mark.parametrize("sample", SAMPLES_OK)
def test_run_page_upload_renders_without_error(monkeypatch, user, sample):
    at = _app_with_upload(monkeypatch, sample, "runs", user)
    assert not at.exception, _error_detail(at)
    assert not [e.value for e in at.error], _error_detail(at)
    assert "GPX 읽기 완료" in _text(at)


@pytest.mark.parametrize("sample", SAMPLES_OK)
def test_course_page_upload_renders_without_error(monkeypatch, user, sample):
    at = _app_with_upload(monkeypatch, sample, "courses", user)
    assert not at.exception, _error_detail(at)
    assert not [e.value for e in at.error], _error_detail(at)
    assert "GPX 읽기 완료" in _text(at)


def test_uploaded_gpx_fills_distance_and_time(monkeypatch, user):
    at = _app_with_upload(monkeypatch, "garmin_suwoncheon.gpx", "runs", user)
    numbers = {n.label: n.value for n in at.number_input}
    assert abs(float(numbers["거리 (km)"]) - 1.4) < 0.2      # GPX 거리(1.44km)가 채워짐
    assert int(numbers["분"]) == 20                          # 1,200초 = 20분
    assert int(numbers["초"]) == 0


def test_gpx_without_time_keeps_defaults(monkeypatch, user):
    at = _app_with_upload(monkeypatch, "no_time_no_ele.gpx", "runs", user)
    numbers = {n.label: n.value for n in at.number_input}
    assert abs(float(numbers["거리 (km)"]) - 0.8) < 0.2
    assert int(numbers["분"]) == 30           # 시간 정보가 없으면 기본값 유지


def test_broken_gpx_shows_guidance_not_crash(monkeypatch, user):
    at = _app_with_upload(monkeypatch, "broken.gpx", "runs", user)
    assert not at.exception
    assert any("GPX" in (e.value or "") for e in at.error)
    # 폼은 그대로 쓸 수 있어야 한다(수동 입력으로 계속 진행)
    assert any("기록 저장" in (b.label or "") for b in at.button)


def test_late_evening_naive_time_does_not_break_form(monkeypatch, user, tmp_path):
    """로컬 시각(타임존 없음)이 자정을 넘겨 '내일'이 되면 date_input 범위를 벗어나 화면이 깨지던 버그."""
    from utils import logic

    tomorrow_ish = f"{logic.today_kst()}T23:50:00"
    body = f'''<?xml version="1.0"?><gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">
<trk><trkseg>
<trkpt lat="37.26" lon="127.03"><time>{tomorrow_ish}</time></trkpt>
<trkpt lat="37.27" lon="127.035"><time>{tomorrow_ish}</time></trkpt>
</trkseg></trk></gpx>'''
    sample = tmp_path / "late_evening.gpx"
    sample.write_text(body, encoding="utf-8")

    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(st, "file_uploader",
                        lambda *a, **k: make_uploaded_file(sample.read_bytes(), sample.name))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["user"] = user
    at.session_state["page"] = "runs"
    at.run()
    assert not at.exception, _error_detail(at)
    assert not [e.value for e in at.error], _error_detail(at)
    dates = [d.value for d in at.date_input]
    assert dates and str(dates[0]) <= logic.today_kst()


def test_future_timestamp_in_gpx_is_clamped_to_today(monkeypatch, user, tmp_path):
    """기기 시계가 앞서 있어 GPX에 내일 시각이 찍혀도 날짜 입력이 범위를 벗어나 깨지지 않아야 한다."""
    from utils import logic

    future = (logic.now_kst().date() + __import__("datetime").timedelta(days=1)).isoformat()
    body = f'''<?xml version="1.0"?><gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">
<trk><trkseg>
<trkpt lat="37.26" lon="127.03"><time>{future}T07:00:00Z</time></trkpt>
<trkpt lat="37.27" lon="127.035"><time>{future}T07:10:00Z</time></trkpt>
</trkseg></trk></gpx>'''
    sample = tmp_path / "future.gpx"
    sample.write_text(body, encoding="utf-8")

    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(st, "file_uploader",
                        lambda *a, **k: make_uploaded_file(sample.read_bytes(), sample.name))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["user"] = user
    at.session_state["page"] = "runs"
    at.run()
    assert not at.exception, _error_detail(at)
    assert not [e.value for e in at.error], _error_detail(at)
    assert str(at.date_input[0].value) <= logic.today_kst()


def test_naive_time_is_read_as_korean_time():
    """타임존 표기가 없는 GPX 시간은 한국 시간으로 해석한다(UTC로 보면 날짜가 하루 앞당겨진다)."""
    info = gpx.parse_gpx((SAMPLES / "naive_local_time.gpx").read_bytes())
    assert info["ok"]
    assert info["start_time"].startswith("2026-12-14T14:30")   # 23:30 KST = 14:30 UTC


def test_saved_run_from_gpx_has_route_and_map():
    """GPX로 저장한 기록은 경로·고도가 남고, 코스 지도에 그릴 수 있어야 한다."""
    user = db.get_user_row(db.get_db().users.find_one({"username": "gpxrunner"}))
    info = gpx.parse_gpx((SAMPLES / "garmin_suwoncheon.gpx").read_bytes())
    assert info["ok"]
    from utils import mapview
    ok, msg, rid = db.save_run(user, info["start_time"][:10], info["distance_km"], 0, 20, 0,
                               course="수원천 아침런", route_points=info["points"],
                               elevation_gain=info["elev_gain_m"], share_public=True, source="gpx")
    assert ok, msg
    run = db.get_run(rid)
    assert len(db.route_points_of(run)) == 5
    assert run["elevation_gain"] == info["elev_gain_m"]
    fmap = mapview.routes_map([{"points": db.route_points_of(run), "label": run["course"]}])
    assert fmap is not None and "polyline" in fmap.get_root().render().lower()


# ---------------------------------------------------------------- 회귀 가드
def test_no_nonexistent_uploaded_file_attributes():
    """UploadedFile에 없는 속성/메서드(getsize, getSize, filename 등)를 쓰지 않는지 코드 전체를 검사한다.

    실서비스에서 `AttributeError: 'UploadedFile' object has no attribute 'getsize'`로
    코스 탭이 통째로 깨졌던 회귀를 막는다. 실제 API: name · size · type · getvalue() · getbuffer() · read()
    """
    import re

    bad_names = ("getsize", "getSize", "get_size", "getfilename", "getFilename")
    offenders = []
    for folder in ("views", "utils"):
        for path in (ROOT / folder).glob("*.py"):
            source = path.read_text(encoding="utf-8")
            for name in bad_names:
                if re.search(rf"\.{name}\s*\(", source):
                    offenders.append(f"{folder}/{path.name}: .{name}(")
    assert not offenders, offenders


def test_course_tab_accepts_real_uploaded_file_with_korean_name(monkeypatch, user):
    """사용자가 실제로 올린 '2026-경기마라톤-하프코스.gpx' 같은 한글 파일명도 코스 탭에서 통과해야 한다."""
    data = (SAMPLES / "garmin_suwoncheon.gpx").read_bytes()
    monkeypatch.setattr(st, "file_uploader",
                        lambda *a, **k: make_uploaded_file(data, "2026-경기마라톤-하프코스.gpx"))
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["user"] = user
    at.session_state["page"] = "courses"
    at.run()
    assert not at.exception, _error_detail(at)
    assert not [e.value for e in at.error], _error_detail(at)
    text = _text(at)
    assert "GPX 읽기 완료" in text
    # 코스 폼에 GPX 거리(1.44km)가 자동으로 들어간다
    numbers = {n.label: n.value for n in at.number_input}
    assert abs(float(numbers["거리 (km)"]) - 1.44) < 0.2
    assert any("코스 공유하기" in (b.label or "") for b in at.button)


# ---------------------------------------------------------------- 저장까지 이어지는 전체 흐름
def _click(at, text: str) -> bool:
    for button in at.button:
        if text in (button.label or ""):
            button.click()
            return True
    return False


def test_run_save_from_upload_keeps_route_elevation_and_coach(monkeypatch, user):
    """GPX를 올려 그대로 저장하면 경로·고도·AI 코치 피드백까지 이어져야 한다."""
    at = _app_with_upload(monkeypatch, "garmin_suwoncheon.gpx", "runs", user)
    assert _click(at, "기록 저장"), "저장 버튼을 찾지 못함"
    at.run()
    assert not at.exception, _error_detail(at)
    assert not [e.value for e in at.error], _error_detail(at)
    text = _text(at)
    assert "AI 코치 피드백" in text          # 등록 직후 코치 피드백
    assert "내가 달린 경로" in text          # 저장한 경로 지도
    run = db.get_db().runs.find_one({"user_id": user["id"]})
    assert run and len(run.get("route_points") or []) == 5
    assert run.get("elevation_gain", 0) > 0     # 획득 고도도 함께 저장
    assert run.get("source") == "gpx"


def test_course_share_from_upload_reaches_map(monkeypatch, user):
    """GPX를 올려 코스를 공유하면 코스 지도 피드에 경로와 함께 나타나야 한다."""
    at = _app_with_upload(monkeypatch, "2026-경기마라톤-하프코스.gpx", "courses", user)
    # 코스 지도 탭 맨 위에 검색창이 생겨 인덱스 대신 라벨로 폼 입력칸을 찾는다
    name_box = next(t for t in at.text_input if (t.label or "") == "코스 이름")
    name_box.set_value("경기마라톤 하프코스")
    assert _click(at, "코스 공유하기"), "코스 공유 버튼을 찾지 못함"
    at.run()
    assert not at.exception, _error_detail(at)
    assert not [e.value for e in at.error], _error_detail(at)
    course = db.get_db().courses.find_one({"name": "경기마라톤 하프코스"})
    assert course is not None
    assert len(course.get("route_points") or []) == 5
    assert course.get("elevation_gain", 0) > 0
    assert course.get("has_route") is True
    listing = _text(at)
    assert "경기마라톤 하프코스" in listing
