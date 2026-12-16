# -*- coding: utf-8 -*-
"""GPX(러닝 경로) 파서 — 표준 라이브러리(xml.etree.ElementTree)만 쓴다.

가민·삼성헬스·스트라바·나이키런 등에서 내려받은 표준 GPX를 그대로 읽어
- 위경도 트랙 포인트(지도에 그릴 경로)
- 총 거리(km)
- 소요 시간(트랙에 time이 있을 때)
- 획득 고도(m)
- 평균 페이스
를 계산한다. 외부 패키지가 필요 없어 Streamlit Cloud에서 추가 설치 없이 동작한다.

지도 렌더링(Leaflet)은 utils/mapview.py가 folium으로 담당하고, 이 모듈은 순수 파싱만 한다
(단위 테스트에서 DB·Streamlit 없이 그대로 검증된다).
"""
from __future__ import annotations

import gzip
import math
from datetime import datetime, timedelta, timezone
from typing import Optional

import xml.etree.ElementTree as ET

MAX_GPX_BYTES = 12 * 1024 * 1024      # 업로드 허용 크기(12MB). 그 이상은 거부한다.
MAX_POINTS = 600                      # DB·지도에 저장하는 최대 포인트(긴 트랙은 균등 샘플링)
MAX_ELEV_GAIN_M = 20000               # 고도 획득 상한(비정상 파일 방어)

EARTH_RADIUS_M = 6371008.8
# 타임존 표기가 없는 GPX time(예: 2026-12-15T23:30:00)은 기기 로컬 시각으로 쓰인 경우가 많다.
# RunEveryDay 사용자는 한국 시간대이므로 KST로 해석한다(UTC로 보면 날짜가 하루 앞당겨져 폼 범위를 벗어난다).
KST = timezone(timedelta(hours=9), "KST")


# ============================================================
# 거리 계산
# ============================================================
def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """두 위경도 사이의 거리(m)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def track_distance_km(points: list) -> float:
    """[[lat, lon], ...] 경로의 총 거리(km)."""
    total = 0.0
    for a, b in zip(points, points[1:]):
        try:
            total += haversine_m(float(a[0]), float(a[1]), float(b[0]), float(b[1]))
        except Exception:
            continue
    return total / 1000.0


def simplify_points(points: list, limit: int = MAX_POINTS) -> list:
    """포인트가 너무 많으면 균등 간격으로 줄인다(첫 점·마지막 점은 항상 남긴다)."""
    if not points:
        return []
    if len(points) <= limit:
        return [list(p) for p in points]
    step = (len(points) - 1) / float(limit - 1)
    idx = sorted({int(round(i * step)) for i in range(limit)})
    return [list(points[i]) for i in idx]


# ============================================================
# XML 파싱
# ============================================================
def _local(tag: str) -> str:
    """'{namespace}trkpt' -> 'trkpt'."""
    return tag.rsplit("}", 1)[-1].lower() if tag else ""


def _find_child(el, name: str):
    for child in list(el):
        if _local(child.tag) == name:
            return child
    return None


def _text(el, name: str) -> str:
    node = _find_child(el, name)
    return (node.text or "").strip() if node is not None and node.text else ""


def _parse_time(value: str) -> Optional[datetime]:
    """GPX time(ISO 8601, 보통 Z) → tz-aware datetime."""
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except Exception:
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
            try:
                parsed = datetime.strptime(value.strip()[:19], fmt)
                break
            except Exception:
                parsed = None
        if parsed is None:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed


def _maybe_gunzip(raw: bytes) -> bytes:
    """삼성헬스 등이 주는 .gpx.gz도 그대로 받아 준다."""
    if raw[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(raw)
        except Exception:
            return raw
    return raw


def parse_gpx(raw: bytes) -> dict:
    """GPX 파일 바이트 → 코스 정보 dict.

    돌려주는 값:
      ok(bool) · error(str) · points([[lat,lon],...]) · distance_km · duration_sec(없으면 None)
      · elev_gain_m · start([lat,lon]|None) · end · start_time(ISO 문자열|None)
      · moving_points(원본 포인트 수) · name(트랙 이름)
    """
    empty = {"ok": False, "error": "", "points": [], "distance_km": 0.0, "duration_sec": None,
             "elev_gain_m": 0, "start": None, "end": None, "start_time": None,
             "raw_points": 0, "name": ""}
    if not raw:
        return {**empty, "error": "GPX 파일이 비어 있어요."}
    if len(raw) > MAX_GPX_BYTES:
        return {**empty, "error": f"GPX 파일이 너무 커요(최대 {MAX_GPX_BYTES // (1024 * 1024)}MB)."}
    data = _maybe_gunzip(raw)
    try:
        root = ET.fromstring(data)
    except Exception:
        return {**empty, "error": "GPX 파일을 읽지 못했어요. 확장자가 .gpx인지 확인해주세요."}

    raw_points: list = []      # [(lat, lon, ele|None, time|None)]
    name = ""
    for el in root.iter():
        tag = _local(el.tag)
        if tag in ("trkpt", "rtept", "wpt"):
            try:
                lat = float(el.get("lat"))
                lon = float(el.get("lon"))
            except (TypeError, ValueError):
                continue
            ele_node = _find_child(el, "ele")
            ele = None
            if ele_node is not None and ele_node.text:
                try:
                    ele = float(ele_node.text)
                except ValueError:
                    ele = None
            when = _parse_time(_text(el, "time"))
            raw_points.append((lat, lon, ele, when))
        elif tag == "name" and not name:
            name = (el.text or "").strip()[:60]

    if len(raw_points) < 2:
        return {**empty, "error": "GPX 안에 경로 포인트가 2개 미만이에요. 기록이 담긴 파일인지 확인해주세요."}

    points = [[round(p[0], 6), round(p[1], 6)] for p in raw_points]
    distance_km = round(track_distance_km(points), 3)
    if distance_km <= 0:
        return {**empty, "error": "GPX 경로의 거리가 0km예요. 다른 파일을 올려주세요."}
    if distance_km > 300:
        return {**empty, "error": "GPX 거리가 300km를 넘어요. 러닝 기록 파일이 맞는지 확인해주세요."}

    # 소요 시간: 첫 포인트와 마지막 포인트의 time 차이
    times = [p[3] for p in raw_points if p[3] is not None]
    duration_sec = None
    start_time = None
    if len(times) >= 2:
        delta = (times[-1] - times[0]).total_seconds()
        if 0 < delta <= 24 * 3600:
            duration_sec = int(round(delta))
        start_time = times[0].astimezone(timezone.utc).isoformat()

    # 획득 고도: 올라간 구간만 더한다(1m 미만 흔들림은 노이즈로 무시)
    gain = 0.0
    prev = None
    for _lat, _lon, ele, _when in raw_points:
        if ele is None:
            continue
        if prev is not None and ele > prev:
            gain += ele - prev
        prev = ele
    elev_gain_m = int(min(MAX_ELEV_GAIN_M, round(gain)))

    return {
        "ok": True,
        "error": "",
        "points": simplify_points(points, MAX_POINTS),
        "distance_km": distance_km,
        "duration_sec": duration_sec,
        "elev_gain_m": elev_gain_m,
        "start": points[0],
        "end": points[-1],
        "start_time": start_time,
        "raw_points": len(raw_points),
        "name": name,
    }


def elevation_gain_of(info: dict) -> int:
    """파싱 결과에서 획득 고도를 꺼낸다(키 이름 혼동 방지용 헬퍼)."""
    if not info or not info.get("ok"):
        return 0
    try:
        return max(0, int(info.get("elev_gain_m") or info.get("elevation_gain") or 0))
    except (TypeError, ValueError):
        return 0


def gpx_summary(info: dict) -> str:
    """파싱 결과를 한 줄 요약(화면 안내용)."""
    if not info or not info.get("ok"):
        return ""
    parts = [f"📍 {info['distance_km']:.2f}km", f"🧭 포인트 {info.get('raw_points', 0)}개"]
    if info.get("duration_sec"):
        sec = int(info["duration_sec"])
        h, rem = divmod(sec, 3600)
        m, s = divmod(rem, 60)
        parts.append(f"⏱ {h}:{m:02d}:{s:02d}" if h else f"⏱ {m}:{s:02d}")
        pace = sec / info["distance_km"] if info["distance_km"] else 0
        if pace:
            pm, ps = divmod(int(round(pace)), 60)
            parts.append(f"⚡ {pm}'{ps:02d}\"/km")
    if info.get("elev_gain_m"):
        parts.append(f"⛰ +{info['elev_gain_m']}m")
    return " · ".join(parts)
