# -*- coding: utf-8 -*-
"""러닝 코스 지도 — folium(Leaflet)으로 GPX 경로·코스 핀을 그린다.

지도는 OpenStreetMap/Carto 타일을 쓰는 정적 Leaflet 지도라 API 키가 필요 없다.
Streamlit 위젯(streamlit-folium) 없이 folium이 만든 HTML을 components.html로 그대로 띄운다:
  · Streamlit 1.41과 충돌하는 위젯 버전 문제가 없다
  · 지도 여러 개를 한 화면에 놓아도 서로 간섭하지 않는다(각자 iframe)
  · 탭을 바꾸거나 새로고침해도 상태가 꼬이지 않는다
"""
from __future__ import annotations

from typing import Iterable, Optional

import folium
import streamlit.components.v1 as components

TILE_LIGHT = "OpenStreetMap"
TILE_DARK = "CartoDB dark_matter"
START_COLOR = "#B6FF3B"
END_COLOR = "#FF6B6B"
ROUTE_COLORS = ["#B6FF3B", "#38E1FF", "#FFC93A", "#FF6B6B", "#C39BFF"]


def _valid_points(points: Iterable) -> list:
    out = []
    for point in points or []:
        try:
            lat, lon = float(point[0]), float(point[1])
        except (TypeError, ValueError, IndexError):
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            out.append([lat, lon])
    return out


def bounds_of(routes: Iterable[dict]) -> Optional[list]:
    lats, lons = [], []
    for route in routes or []:
        for lat, lon in _valid_points(route.get("points")):
            lats.append(lat)
            lons.append(lon)
    if not lats:
        return None
    return [[min(lats), min(lons)], [max(lats), max(lons)]]


def routes_map(routes: Iterable[dict], height: int = 380, dark: bool = True,
               show_markers: bool = True, zoom_start: int = 13) -> Optional[folium.Map]:
    """경로 목록 → folium.Map.

    routes: [{"points": [[lat,lon],...], "label": "수원천 야간런", "color": "#38E1FF"}, ...]
    포인트가 하나도 없으면 None을 돌려준다(화면에서는 안내 문구로 대체).
    """
    routes = [r for r in (routes or []) if _valid_points(r.get("points"))]
    if not routes:
        return None
    box = bounds_of(routes)
    center = [(box[0][0] + box[1][0]) / 2, (box[0][1] + box[1][1]) / 2]
    fmap = folium.Map(location=center, zoom_start=zoom_start, tiles=TILE_DARK if dark else TILE_LIGHT,
                      control_scale=True, prefer_canvas=True)
    for idx, route in enumerate(routes):
        points = _valid_points(route.get("points"))
        color = route.get("color") or ROUTE_COLORS[idx % len(ROUTE_COLORS)]
        folium.PolyLine(points, color=color, weight=5, opacity=0.92,
                        tooltip=(route.get("label") or "")[:80]).add_to(fmap)
        if show_markers and points:
            folium.CircleMarker(points[0], radius=7, color=START_COLOR, weight=3, fill=True,
                                fill_color=START_COLOR, fill_opacity=0.9,
                                tooltip=f"출발 · {(route.get('label') or '')[:60]}").add_to(fmap)
            if len(points) > 1:
                folium.CircleMarker(points[-1], radius=6, color=END_COLOR, weight=3, fill=True,
                                    fill_color=END_COLOR, fill_opacity=0.85,
                                    tooltip="도착").add_to(fmap)
        for mark in route.get("pins") or []:
            pts = _valid_points([mark.get("point")])
            if not pts:
                continue
            folium.Marker(pts[0], tooltip=(mark.get("label") or "")[:60],
                          icon=folium.Icon(color="green", icon="flag", prefix="fa")).add_to(fmap)
    if box and (box[0] != box[1]):
        try:
            fmap.fit_bounds(box, padding=(24, 24))
        except Exception:
            pass
    return fmap


def route_html_points(run: dict) -> list:
    """DB 기록 문서에서 지도용 포인트를 꺼낸다(route_points → gpx_points 순)."""
    for key in ("route_points", "gpx_points"):
        points = _valid_points((run or {}).get(key) or [])
        if len(points) >= 2:
            return points
    return []


def show(m: Optional[folium.Map], height: int = 380, empty_hint: str = "") -> bool:
    """folium.Map을 화면에 그린다. 지도가 없으면 안내 문구를 보여주고 False."""
    if m is None:
        if empty_hint:
            components.html(
                "<div style='font-family:sans-serif;color:#8A99A0;font-size:12px;"
                "display:flex;align-items:center;justify-content:center;height:100%'>"
                f"{empty_hint}</div>", height=min(height, 120))
        return False
    components.html(m.get_root().render(), height=height, scrolling=False)
    return True
