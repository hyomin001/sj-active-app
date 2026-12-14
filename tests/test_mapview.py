# -*- coding: utf-8 -*-
"""코스 지도(folium) 테스트 — 경로·출발/도착 핀이 실제로 그려지는지 확인."""
from utils import mapview

ROUTE_A = {"points": [[37.26, 127.03], [37.265, 127.03], [37.27, 127.035]], "label": "수원천"}
ROUTE_B = {"points": [[35.10, 129.00], [35.11, 129.01]], "label": "부산 해운대", "color": "#38E1FF"}


def _html(fmap) -> str:
    return fmap.get_root().render()


def test_routes_map_draws_polyline_and_pins():
    fmap = mapview.routes_map([ROUTE_A])
    assert fmap is not None
    html = _html(fmap)
    assert "polyline" in html.lower()
    assert "circleMarker" in html or "circlemarker" in html.lower()
    assert "수원천" in html
    assert "출발" in html and "도착" in html


def test_routes_map_handles_multiple_routes_and_bounds():
    fmap = mapview.routes_map([ROUTE_A, ROUTE_B], height=300)
    html = _html(fmap)
    assert html.count("polyline") >= 2
    assert "38E1FF" in html.upper()
    box = mapview.bounds_of([ROUTE_A, ROUTE_B])
    assert box[0][0] < 36 < box[1][0]
    assert box[0][1] < 128 < box[1][1]


def test_routes_map_returns_none_without_points():
    assert mapview.routes_map([]) is None
    assert mapview.routes_map([{"points": []}]) is None
    assert mapview.routes_map([{"points": [[999, 127]]}]) is None
    assert mapview.bounds_of([]) is None


def test_route_html_points_prefers_route_points():
    assert mapview.route_html_points({"route_points": [[37.1, 127.1], [37.2, 127.2]]}) == \
        [[37.1, 127.1], [37.2, 127.2]]
    assert mapview.route_html_points({"gpx_points": [[37.1, 127.1], [37.2, 127.2]]}) == \
        [[37.1, 127.1], [37.2, 127.2]]
    assert mapview.route_html_points({}) == []
    assert mapview.route_html_points({"route_points": [[37.1, 127.1]]}) == []   # 점 1개는 경로가 아니다


def test_show_calls_components_html(monkeypatch):
    calls = {}

    def fake_html(body, **kwargs):
        calls["body"] = body
        calls["kwargs"] = kwargs

    monkeypatch.setattr(mapview.components, "html", fake_html)
    fmap = mapview.routes_map([ROUTE_A])
    assert mapview.show(fmap, height=320) is True
    assert "leaflet" in calls["body"].lower()
    assert calls["kwargs"]["height"] == 320
    # 지도가 없으면 안내 문구만 짧게 그리고 False
    assert mapview.show(None, height=320, empty_hint="코스가 없어요") is False
    assert "코스가 없어요" in calls["body"]
