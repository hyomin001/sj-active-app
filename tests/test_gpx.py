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
