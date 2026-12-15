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


def test_tiles_need_no_api_key():
    """지도 타일은 API 키가 필요 없는 OpenStreetMap을 쓴다(2026년 CartoDB 키 요구로 지도가 비던 문제)."""
    html = _html(mapview.routes_map([ROUTE_A]))
    assert "tile.openstreetmap.org" in html
    assert "cartocdn" not in html
    assert mapview.TILE_DEFAULT == "OpenStreetMap"


def test_dark_mode_adds_filter_without_key():
    html = _html(mapview.routes_map([ROUTE_A], dark=True))
    assert "leaflet-tile-pane" in html and "invert(1)" in html
    assert "cartocdn" not in html


def test_show_never_raises_when_render_fails(monkeypatch):
    """지도 렌더가 실패해도 화면(기록 폼·코스 공유)이 깨지지 않아야 한다."""
    def boom(*args, **kwargs):
        raise RuntimeError("render exploded")

    monkeypatch.setattr(mapview.components, "html", boom)
    fmap = mapview.routes_map([ROUTE_A])
    assert mapview.show(fmap, height=300) is False
    assert "render exploded" in mapview.last_error()
