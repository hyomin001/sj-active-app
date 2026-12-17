# -*- coding: utf-8 -*-
"""GPX 파서 테스트 — 표준 라이브러리만으로 거리·시간·고도를 뽑아내는지 검증."""
import gzip

import pytest

from utils import gpx

SIMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">
  <trk><name>수원천 아침런</name><trkseg>
    <trkpt lat="37.2600" lon="127.0300"><ele>30</ele><time>2026-12-14T01:00:00Z</time></trkpt>
    <trkpt lat="37.2650" lon="127.0300"><ele>42</ele><time>2026-12-14T01:05:00Z</time></trkpt>
    <trkpt lat="37.2700" lon="127.0350"><ele>36</ele><time>2026-12-14T01:10:00Z</time></trkpt>
  </trkseg></trk>
</gpx>"""

ROUTE_ONLY = """<gpx xmlns="http://www.topografix.com/GPX/1/1"><rte>
  <rtept lat="35.1000" lon="129.0000"/>
  <rtept lat="35.1010" lon="129.0010"/>
</rte></gpx>"""


def test_parse_gpx_distance_time_and_elevation():
    info = gpx.parse_gpx(SIMPLE.encode("utf-8"))
    assert info["ok"], info["error"]
    # 위도 0.005도 ≈ 556m, 대각선 ≈ 730m → 합계 1.2km 안팎
    assert 1.0 < info["distance_km"] < 1.5
    assert info["duration_sec"] == 600
    assert 0 < info["elev_gain_m"] <= 20
    assert info["start"] == [37.26, 127.03]
    assert info["raw_points"] == 3
    assert len(info["points"]) == 3
    assert info["name"] == "수원천 아침런"
    assert info["start_time"].startswith("2026-12-14T01:00")


def test_parse_gpx_route_point_and_missing_time():
    info = gpx.parse_gpx(ROUTE_ONLY.encode("utf-8"))
    assert info["ok"], info["error"]
    assert info["duration_sec"] is None       # time 태그가 없으면 시간은 비워 둔다
    assert 0.1 < info["distance_km"] < 0.3
    assert info["elev_gain_m"] == 0


def test_parse_gpx_accepts_gzip():
    raw = gzip.compress(SIMPLE.encode("utf-8"))
    info = gpx.parse_gpx(raw)
    assert info["ok"], info["error"]
    assert info["raw_points"] == 3


def test_parse_gpx_rejects_broken_files():
    assert not gpx.parse_gpx(b"")["ok"]
    assert not gpx.parse_gpx(b"not xml at all")["ok"]
    single = b'<gpx><trk><trkpt lat="37.2" lon="127.0"/></trk></gpx>'
    assert not gpx.parse_gpx(single)["ok"]
    too_big = b"x" * (gpx.MAX_GPX_BYTES + 10)
    assert "너무 커요" in gpx.parse_gpx(too_big)["error"]


def test_simplify_points_keeps_first_and_last():
    points = [[37.0 + i * 0.0001, 127.0] for i in range(2000)]
    out = gpx.simplify_points(points, 600)
    assert len(out) == 600
    assert out[0] == points[0] and out[-1] == points[-1]


def test_track_distance_km_and_haversine():
    # 같은 자리 두 점 → 0km
    assert gpx.track_distance_km([[37.0, 127.0], [37.0, 127.0]]) == pytest.approx(0, abs=1e-6)
    # 위도 0.01도 ≈ 1.11km
    assert gpx.track_distance_km([[37.0, 127.0], [37.01, 127.0]]) == pytest.approx(1.11, abs=0.05)
    assert gpx.haversine_m(37.0, 127.0, 37.0, 127.0) == pytest.approx(0, abs=1e-6)


def test_gpx_summary_contains_key_numbers():
    info = gpx.parse_gpx(SIMPLE.encode("utf-8"))
    summary = gpx.gpx_summary(info)
    assert "km" in summary and "포인트 3개" in summary and "+" in summary
    assert gpx.gpx_summary({"ok": False}) == ""


# ============================================================
# v3.2.0 — GPX 1.1 쓰기(build_gpx): 실시간 측정·저장 기록 다운로드
# ============================================================
import xml.etree.ElementTree as ET

import mongomock

from utils import db
from utils import gpx as gpx_mod
from utils.constants import SECURITY_QUESTIONS


@pytest.fixture()
def fresh_db():
    client = mongomock.MongoClient()
    database = client["sj_gpx_test"]
    db.set_db_for_test(database)
    db.init_indexes()
    yield database
    db.set_db_for_test(None)


def _make_user(username="gpxwriter", nickname="GPX러너"):
    ok, msg = db.create_user(username, "pw123456", nickname, "경기",
                             SECURITY_QUESTIONS[0], "수원", "")
    assert ok, msg
    return db.get_user_row(db.authenticate(username, "pw123456"))

GPXNS = "{http://www.topografix.com/GPX/1/1}"


def sample_points(n=11, step_m=4.0):
    d_lat = step_m / 111195.0
    return [[37.2512 + i * d_lat, 127.0432] for i in range(n)]


def test_build_gpx_is_valid_gpx_11():
    from datetime import datetime, timedelta, timezone
    start = datetime(2026, 12, 17, 19, 30, tzinfo=timezone(timedelta(hours=9)))
    raw = gpx_mod.build_gpx(sample_points(11), name="수원천 야간런", start=start, duration_sec=40)
    assert raw.startswith(b"<?xml")
    root = ET.fromstring(raw)
    assert root.tag == GPXNS + "gpx"
    assert root.get("version") == "1.1"
    assert root.get("creator") == "RunEveryDay"
    assert root.find(GPXNS + "metadata/" + GPXNS + "name").text == "수원천 야간런"
    pts = root.findall(".//" + GPXNS + "trkpt")
    assert len(pts) == 11
    assert pts[0].get("lat") == "37.251200"
    assert pts[0].get("lon") == "127.043200"
    # 출발 시각은 UTC 'Z' 표기(19:30 KST = 10:30 UTC)
    times = [p.find(GPXNS + "time").text for p in pts]
    assert times[0] == "2026-12-17T10:30:00Z"
    assert times[-1] == "2026-12-17T10:30:40Z"       # 40초를 10등분


def test_build_gpx_roundtrips_through_parser():
    pts = sample_points(41)
    raw = gpx_mod.build_gpx(pts, name="실시간 측정")
    info = gpx_mod.parse_gpx(raw)
    assert info["ok"], info.get("error")
    assert info["raw_points"] == 41
    # 파서가 읽은 거리 ≈ 원래 좌표 거리(160m)
    assert info["distance_km"] == pytest.approx(0.16, abs=0.01)


def test_build_gpx_keeps_elevation_and_needs_two_points():
    raw = gpx_mod.build_gpx([[37.25, 127.04, 32.5], [37.251, 127.04, 35.0]])
    root = ET.fromstring(raw)
    eles = [e.text for e in root.findall(".//" + GPXNS + "ele")]
    assert eles == ["32.5", "35.0"]
    with pytest.raises(ValueError):
        gpx_mod.build_gpx([[37.25, 127.04]])
    with pytest.raises(ValueError):
        gpx_mod.build_gpx([])


def test_build_gpx_skips_bad_points_and_uses_name_default():
    raw = gpx_mod.build_gpx([[37.25, 127.04], ["x", 1], [999, 0], [37.251, 127.04]])
    root = ET.fromstring(raw)
    assert len(root.findall(".//" + GPXNS + "trkpt")) == 2
    assert root.find(GPXNS + "metadata/" + GPXNS + "name").text == "RunEveryDay 러닝"


def test_build_run_gpx_from_saved_record(fresh_db):
    user = _make_user()
    ok, msg, rid = db.save_run(user, "2026-12-16", 5.2, 0, 30, 0, course="수원천 야간런",
                               run_time="19:30", route_points=sample_points(21),
                               source="gpx", gpx_name="실시간 측정")
    assert ok, msg
    run = db.get_run(rid)
    raw = gpx_mod.build_run_gpx(run)
    assert raw is not None
    info = gpx_mod.parse_gpx(raw)
    assert info["ok"] and info["raw_points"] == 21
    # 기록의 출발 시각(19:30 KST)이 GPX time으로 들어간다
    root = ET.fromstring(raw)
    assert root.find(".//" + GPXNS + "time").text == "2026-12-16T10:30:00Z"
    assert gpx_mod.gpx_filename(run) == "runday_20261216_5.2km.gpx"
    # 경로가 없는 기록은 None
    ok, msg, rid2 = db.save_run(user, "2026-12-15", 3.0, 0, 20, 0)
    assert ok, msg
    assert gpx_mod.build_run_gpx(db.get_run(rid2)) is None
