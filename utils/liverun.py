# -*- coding: utf-8 -*-
"""실시간 러닝 측정 — GPS 추적 · 실시간 미니 지도 · 화면 꺼짐 방지(Wake Lock) · 오터치 방지 잠금 (v3.2.3).

v3.2.3 — '저장하고 있어요…'에서 멈추던 버그와 그에 딸린 임시 기록 유실을 고쳤다.
------------------------------------------------------------------------------
Streamlit Community Cloud는 앱을 **sandbox iframe**(`/~/+/`, sandbox 속성에 allow-top-navigation 없음)
안에 넣어 서빙한다. v3.2.2까지는 저장할 때 최상위 문서(`window.parent`)를 이동시켰는데,
그 이동은 브라우저가 sandbox 권한 부족으로 막아 버려(SecurityError) `saving` 화면만 남고
아무 일도 일어나지 않았다. 이제는 **앱 문서 자신**을 쿼리와 함께 다시 연다(자기 이동은 항상 허용).
이동이 늦거나 막히면 8초 뒤 안내, 15초 뒤 [다시 저장 시도]·[GPX로 내려받기]가 나타난다.

또한 v3.2.2는 저장 버튼에서 곧바로 localStorage draft에 `savedAt`을 찍었고 `loadDraft()`가
그 표시를 보고 임시 기록을 지워 버려서, 위 멈춤과 겹치면 뛴 기록이 통째로 사라졌다.
이제 임시 기록은 **서버 저장이 확인된 뒤**(Python `clear_draft`)에만 지우고, 예전 버전이
`savedAt`을 찍어 둔 draft도 지우지 않고 복구할 수 있게 그대로 남긴다.

v3.2.2: '정밀 위치(정확한 위치)' 켜는 방법을 두 곳에 넣었다 — ① 러닝 탭 주의사항 카드의
접었다 펴는 `<details>` 안내 ② 측정 중 '신호 약함(acc > 100m)' 배너의 `❓ 켜는 법` 토글.
브라우저에서는 '정확한 위치'를 켜야 위성이 잡히므로, 실내에서 ±2000m로 잡히는 사용자가
설정 화면을 헤매지 않게 안드로이드(갤럭시)/아이폰 경로를 그대로 적어 둔다.

왜 Streamlit 위젯이 아니라 부모 문서에 직접 그리나
--------------------------------------------------
실시간 측정은 ① 사용자가 누른 그 클릭 안에서 위치 권한과 화면 잠금을 요청해야 하고,
② 측정 중에는 앱의 모든 버튼·탭을 덮는 전체 화면 오버레이가 필요하다.
Streamlit 컴포넌트 iframe 안에서는 두 가지가 모두 어렵기 때문에(권한 정책·전체 화면),
`utils/loading.py`와 같은 방식으로 **부모 문서(앱 iframe)의 DOM에 직접** 오버레이를 심는다.

- `navigator.geolocation.watchPosition({enableHighAccuracy:true})` → 좌표
- 정확도 100m 초과(대략적 위치)·시속 35km 초과 점프는 거리에서 버린다(3번 연속 튀면 기준점만 새로 잡는다)
  · 정확도 100m 초과 좌표는 거리에는 더하지 않지만 **지도에는 현재 위치 + 정확도 반경으로 표시**한다
- Haversine 거리 + 경과 시간 → 평균/현재(최근 60초) 페이스
- `navigator.wakeLock.request('screen')` → 화면 꺼짐 방지(visibilitychange 때 재요청)
- `position:fixed; inset:0` 오버레이 + `🔒` 잠금(2초 길게 눌러 해제)
- Leaflet 미니 지도(OSM 타일, 부모 문서에 동적 로드): 현재 위치 마커 + 정확도 원 + 이동 경로
- 달리는 중 새로고침돼도 살아남게 localStorage에 임시 저장(12시간)

측정을 마치면 결과를 URL 쿼리(`lrn`, `lr0..lrN`, `lrc`, `lrs`, `lrp`)로 실어 앱을 다시 열고,
Python(`handle_return`)이 `db.save_run`으로 저장한다 → EXP·포인트·AI 코치 피드백까지 한 번에.

v3.2.5 — 측정 완료 화면에 **🌍 지도에 경로 공개** 체크박스(기본 켜짐)를 넣어, 실시간 측정
기록도 지도(코스 지도 · 러너들의 GPX 기록)에 공개할지 고를 수 있다(`lrp=1|0`).

v3.4.0 — 측정 완료(`finish()`) 화면에서 **🎬 경로 리플레이 (Canvas)** 가 자동 재생된다.
뛴 좌표를 출발(S)→도착(F)까지 약 7초에 걸쳐 네온 볼트 선으로 그려 주고, 누적 거리·경과 시간·
평균/구간 페이스를 HUD로 함께 올린다. ▶재생/⏸일시정지 · 🔁처음부터 · 1x/2x · 🎬 영상으로 저장
(`canvas.captureStream(30)` + `MediaRecorder`, mp4 우선 → webm)을 지원한다. 캔버스 엔진은
`utils/replay.py`의 `REPLAY_JS` 하나를 저장된 기록 화면(`views/runs.py`)과 같이 쓴다.
녹화 중에도 `💾 달리기 종료 & 저장`을 누르면 녹화를 중단하고 정상 저장으로 넘어간다.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import math
from typing import Iterable, Optional

import streamlit as st
import streamlit.components.v1 as components

from utils import db, logic, replay

# 오버레이 DOM 구조(배너 안내 토글·저장 대기 안내·리플레이 캔버스)가 바뀌면 올린다 — 부모 문서에 남은 옛 오버레이를 버리고 새로 그린다.
LIVE_VERSION = "6"


# ---- 수집·저장 규칙(브라우저 JS와 같은 값 — 양쪽 테스트로 맞춘다) ----
ACC_GOOD_M = 30.0         # 이 안쪽이면 배지 '정밀'
ACC_MAX_M = 100.0         # 정확도(미터)가 이보다 나쁜 점은 거리에서 뺀다(대략적 위치는 지도에만 표시)
SPIKE_MAX_KMH = 35.0      # 이 속도보다 빠른 '점프'는 GPS 오류로 보고 버린다
MIN_STEP_M = 2.0          # 2m 안쪽 움직임은 흔들림으로 보고 거리에 더하지 않는다
SPIKE_RESET_AFTER = 3     # 튐이 3번 연속이면 터널·재접속으로 보고 기준점만 새로 잡는다
MIN_SAVE_KM = 0.1         # 이보다 짧으면 저장하지 않는다(db.save_run 최소 거리와 같다)
MIN_SAVE_SEC = 30         # 이보다 짧으면 저장하지 않는다
MAX_ROUTE_POINTS = 400    # URL로 넘길 좌표 개수(db는 600개까지 저장)
MAX_DISTANCE_KM = 200.0   # db.save_run 상한

DRAFT_KEY_BASE = "sj_live_run_v1"
DRAFT_TTL_SEC = 12 * 3600  # 임시 저장 유효 시간

PARAM_COUNT = "lrn"
PARAM_PREFIX = "lr"
PARAM_COURSE = "lrc"
PARAM_SHARE = "lrs"
PARAM_PUBLIC = "lrp"       # v3.2.5 — 지도에 경로 공개(1) / 비공개(0), 값이 없으면 공개(True)
PARAM_CHUNK = 2500         # 쿼리 한 칸 최대 길이(프록시 URL 길이 한도 안쪽)
MAX_URL_LEN = 8000         # 저장 결과를 싣는 URL 전체 한도 — 넘으면 좌표를 더 솎아 낸다
DEFAULT_COURSE = "실시간 측정"

# ---- 실시간 미니 지도(Leaflet) — 부모 문서에 동적으로 불러온다 ----
LEAFLET_JS_URL = "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js"
LEAFLET_CSS_URL = "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css"
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
TILE_ATTR = "© OpenStreetMap 기여자"
WEAK_BANNER_TEXT = ("현재 대략적 위치(±{acc}m)로 잡혀 거리 측정이 대기 중이에요. "
                    "폰 설정에서 '정밀 위치'를 켜고 실외로 나가 주세요.")


# =============================================================================
# 1) 측정 로직 — 브라우저 JS와 같은 규칙(순수 함수, 테스트 대상)
# =============================================================================
REASON_ACCURACY = "accuracy"
REASON_ORDER = "order"
REASON_SPIKE = "spike"
REASON_JITTER = "jitter"
REASON_INVALID = "invalid"

REASON_LABEL = {
    REASON_ACCURACY: "정확도 나쁨",
    REASON_ORDER: "시각 역행",
    REASON_SPIKE: "비정상 점프",
    REASON_JITTER: "흔들림",
    REASON_INVALID: "좌표 이상",
}


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    """두 좌표의 거리(미터)."""
    r = 6371000.0
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dphi = p2 - p1
    dlam = math.radians(float(lon2) - float(lon1))
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def speed_kmh(dist_m, dt_sec) -> float:
    """거리(m)와 걸린 시간(초) → 시속(km/h). 시간이 0 이하면 0."""
    try:
        dt_sec = float(dt_sec)
    except (TypeError, ValueError):
        return 0.0
    if dt_sec <= 0:
        return 0.0
    return (float(dist_m) / dt_sec) * 3.6


def pace_sec(distance_km, duration_sec) -> Optional[int]:
    """거리·시간 → 페이스(초/km). 거리나 시간이 0이면 None."""
    km = float(distance_km or 0)
    sec = float(duration_sec or 0)
    if km <= 0.001 or sec <= 0:
        return None
    return max(1, int(round(sec / km)))


def check_point(prev: Optional[dict], cur: dict, *, acc_max: float = ACC_MAX_M,
                speed_max: float = SPIKE_MAX_KMH, min_step: float = MIN_STEP_M) -> tuple[str, float]:
    """새 좌표 하나를 받아들일지 판정한다.

    돌려주는 값: (판정, prev→cur 거리m)
      '' (빈 문자열) = 통과, 그 밖에는 버린 이유 코드(REASON_*).
    """
    try:
        lat, lon = float(cur["lat"]), float(cur["lon"])
    except (KeyError, TypeError, ValueError):
        return REASON_INVALID, 0.0
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return REASON_INVALID, 0.0
    acc = cur.get("acc")
    if acc is not None:
        try:
            if float(acc) > float(acc_max):
                return REASON_ACCURACY, 0.0
        except (TypeError, ValueError):
            pass
    if prev is None:
        return "", 0.0
    dist = haversine_m(prev["lat"], prev["lon"], lat, lon)
    try:
        dt_sec = float(cur["t"]) - float(prev["t"])
    except (KeyError, TypeError, ValueError):
        return REASON_INVALID, dist
    if dt_sec <= 0:
        return REASON_ORDER, dist
    if speed_kmh(dist, dt_sec) > float(speed_max):
        return REASON_SPIKE, dist
    if dist < float(min_step):
        return REASON_JITTER, dist
    return "", dist


class LiveTracker:
    """좌표를 받아 거리·페이스를 쌓는 최소 상태기계(브라우저 JS와 1:1).

    · 정확도 100m 초과 → 거리에서 버림(dropped)
    · 시속 35km 초과 점프 → 버림(spikes). 단 3번 연속이면 GPS가 끊겼다 돌아온 것으로 보고
      새 기준점만 잡는다(resets, 거리에는 더하지 않음)
    · 2m 안쪽 흔들림 → 버림
    """

    def __init__(self, acc_max: float = ACC_MAX_M, speed_max: float = SPIKE_MAX_KMH,
                 min_step: float = MIN_STEP_M, reset_after: int = SPIKE_RESET_AFTER):
        self.acc_max = float(acc_max)
        self.speed_max = float(speed_max)
        self.min_step = float(min_step)
        self.reset_after = int(reset_after)
        self.points: list[dict] = []
        self.distance_m = 0.0
        self.spikes = 0
        self.dropped = 0
        self.resets = 0
        self._spike_streak = 0

    # ---- 좌표 추가 --------------------------------------------------------
    def add(self, lat, lon, t, accuracy=None) -> dict:
        """좌표 하나 추가. 돌려주는 값: {"ok", "reason", "dist_m", "distance_km"}."""
        cur = {"lat": lat, "lon": lon, "t": t,
               "acc": None if accuracy is None else accuracy}
        prev = self.points[-1] if self.points else None
        verdict, dist = check_point(prev, cur, acc_max=self.acc_max,
                                    speed_max=self.speed_max, min_step=self.min_step)
        if verdict == REASON_INVALID:
            self.dropped += 1
            return self._result(False, verdict)
        if verdict == REASON_ACCURACY:
            self.dropped += 1
            return self._result(False, verdict)
        if verdict == REASON_SPIKE:
            self._spike_streak += 1
            if self._spike_streak >= self.reset_after:
                # 터널·건물 사이에서 GPS가 끊겼다 돌아온 경우: 새 기준점만 잡는다
                self.resets += 1
                self._spike_streak = 0
                self.points.append({"lat": float(lat), "lon": float(lon),
                                    "t": float(t), "acc": cur["acc"]})
                return self._result(True, "reset")
            self.spikes += 1
            return self._result(False, verdict)
        if verdict:  # order / jitter
            return self._result(False, verdict)
        self._spike_streak = 0
        self.distance_m += dist
        self.points.append({"lat": float(lat), "lon": float(lon),
                            "t": float(t), "acc": cur["acc"]})
        return self._result(True, "", dist)

    def _result(self, ok: bool, reason: str, dist_m: float = 0.0) -> dict:
        return {"ok": bool(ok), "reason": reason, "dist_m": round(float(dist_m), 2),
                "distance_km": round(self.distance_m / 1000.0, 3)}

    # ---- 계산 ------------------------------------------------------------
    @property
    def distance_km(self) -> float:
        return round(self.distance_m / 1000.0, 3)

    def duration_sec(self) -> float:
        if not self.points:
            return 0.0
        return max(0.0, float(self.points[-1]["t"]) - float(self.points[0]["t"]))

    def current_pace(self, window_sec: float = 60.0) -> Optional[int]:
        """최근 window초 구간의 페이스(초/km). 표본이 적으면 None."""
        if not self.points:
            return None
        now_t = float(self.points[-1]["t"])
        win = [p for p in self.points if float(p["t"]) >= now_t - float(window_sec)]
        if len(win) < 3:
            return None
        dist = sum(haversine_m(a["lat"], a["lon"], b["lat"], b["lon"])
                   for a, b in zip(win, win[1:]))
        span = float(win[-1]["t"]) - float(win[0]["t"])
        if dist < 5.0 or span <= 0:
            return None
        return pace_sec(dist / 1000.0, span)

    def stats(self, duration_sec: Optional[float] = None) -> dict:
        sec = self.duration_sec() if duration_sec is None else float(duration_sec)
        km = self.distance_km
        return {
            "distance_km": km,
            "duration_sec": int(round(sec)),
            "pace_sec": pace_sec(km, sec),
            "current_pace_sec": self.current_pace(),
            "point_count": len(self.points),
            "spikes": self.spikes,
            "dropped": self.dropped,
            "resets": self.resets,
        }

    def route(self, max_points: int = MAX_ROUTE_POINTS) -> list[list[float]]:
        return decimate_points([[p["lat"], p["lon"], p["t"]] for p in self.points], max_points)


def decimate_points(points: Iterable, max_points: int = MAX_ROUTE_POINTS) -> list[list[float]]:
    """지도에 그릴 좌표를 고르게 솎아 낸다(첫 점·마지막 점은 반드시 남긴다)."""
    pts = []
    for p in points or []:
        try:
            lat, lon = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        t = float(p[2]) if len(p) > 2 else 0.0
        pts.append([round(lat, 5), round(lon, 5), round(t, 1)])
    max_points = max(2, int(max_points))
    if len(pts) <= max_points:
        return pts
    step = (len(pts) - 1) / float(max_points - 1)
    out = [pts[int(round(i * step))] for i in range(max_points)]
    out[0], out[-1] = pts[0], pts[-1]
    return out


# =============================================================================
# 2) 브라우저 ↔ Python 전달 — 한 줄 토큰(base64 JSON) → URL 쿼리 여러 칸
#    브라우저 JS(utils/liverun.py의 _CONTROLLER)가 같은 형식을 만든다.
# =============================================================================
def encode_body(points: Iterable, *, started_ms: int, duration_sec: float, distance_m: float,
                spikes: int = 0, dropped: int = 0) -> str:
    """좌표를 델타(1e-5도·초)로 줄여 base64 한 줄로 만든다."""
    pts = decimate_points(points)
    if pts:
        lat0, lon0 = int(round(pts[0][0] * 1e5)), int(round(pts[0][1] * 1e5))
    else:
        lat0, lon0 = 0, 0
    parts, pla, plo, pt = [], lat0, lon0, 0.0
    for p in pts:
        qla, qlo, qt = int(round(p[0] * 1e5)), int(round(p[1] * 1e5)), int(round(p[2]))
        parts.append(f"{qla - pla},{qlo - plo},{qt - int(round(pt))}")
        pla, plo, pt = qla, qlo, qt
    body = {"v": 1, "sm": int(started_ms), "dur": int(round(float(duration_sec))),
            "dm": int(round(float(distance_m))), "sp": int(spikes), "dr": int(dropped),
            "la": lat0, "lo": lon0, "p": ";".join(parts)}
    raw = json.dumps(body, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_body(token: str) -> Optional[dict]:
    """encode_body가 만든 토큰(또는 브라우저가 만든 같은 형식)을 푼다."""
    if not token:
        return None
    token = token.strip()
    pad = "=" * (-len(token) % 4)
    try:
        raw = base64.urlsafe_b64decode((token + pad).encode("ascii"))
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, TypeError, UnicodeDecodeError):
        return None
    if not isinstance(body, dict):
        return None
    try:
        started_ms = int(body.get("sm") or 0)
        duration = int(body.get("dur") or 0)
        distance_m = float(body.get("dm") or 0)
        lat0, lon0 = int(body.get("la") or 0), int(body.get("lo") or 0)
        spikes, dropped = int(body.get("sp") or 0), int(body.get("dr") or 0)
    except (TypeError, ValueError):
        return None
    points: list[list[float]] = []
    cur_la, cur_lo, cur_t = lat0, lon0, 0
    for chunk in str(body.get("p") or "").split(";"):
        if not chunk:
            continue
        bits = chunk.split(",")
        if len(bits) != 3:
            continue
        try:
            cur_la += int(bits[0])
            cur_lo += int(bits[1])
            cur_t += int(bits[2])
        except (TypeError, ValueError):
            continue
        points.append([cur_la / 1e5, cur_lo / 1e5, float(cur_t)])
    return {"version": int(body.get("v") or 1), "started_ms": started_ms,
            "duration_sec": duration, "distance_m": distance_m, "spikes": spikes,
            "dropped": dropped, "points": points}


def payload_to_params(payload: dict) -> dict:
    """payload → URL 쿼리 dict(칸 수·조각·코스·공유). 긴 토큰은 2500자씩 나눈다."""
    token = encode_body(payload.get("points") or [],
                        started_ms=int(payload.get("started_ms") or 0),
                        duration_sec=payload.get("duration_sec") or 0,
                        distance_m=payload.get("distance_m") or 0,
                        spikes=payload.get("spikes") or 0,
                        dropped=payload.get("dropped") or 0)
    chunks = [token[i:i + PARAM_CHUNK] for i in range(0, len(token), PARAM_CHUNK)] or [""]
    params = {PARAM_COUNT: str(len(chunks))}
    for i, chunk in enumerate(chunks):
        params[f"{PARAM_PREFIX}{i}"] = chunk
    course = str(payload.get("course") or "").strip()
    if course:
        params[PARAM_COURSE] = course
    params[PARAM_SHARE] = "1" if payload.get("share_chat") else "0"
    params[PARAM_PUBLIC] = "0" if payload.get("public") is False else "1"
    return params


def pending_from_query(params) -> Optional[dict]:
    """URL 쿼리에서 실시간 측정 결과를 꺼낸다(없으면 None)."""
    if params is None:
        return None
    try:
        count = int(str(params.get(PARAM_COUNT, "") or "0"))
    except (TypeError, ValueError):
        return None
    if count <= 0 or count > 200:
        return None
    token = "".join(str(params.get(f"{PARAM_PREFIX}{i}", "") or "") for i in range(count))
    body = decode_body(token)
    if not body:
        return None
    body["course"] = str(params.get(PARAM_COURSE, "") or "")[:60]
    body["share_chat"] = str(params.get(PARAM_SHARE, "0") or "0") == "1"
    # v3.2.5 — lrp가 없던 예전 링크는 기본 공개(True)로 본다
    body["public"] = str(params.get(PARAM_PUBLIC, "1") or "1") != "0"
    return body


def _param_keys() -> list[str]:
    return [PARAM_COUNT, PARAM_COURSE, PARAM_SHARE, PARAM_PUBLIC]


def _param_present(params, key: str) -> bool:
    try:
        return key in params
    except TypeError:
        return bool(params.get(key))


def normalize_payload(raw: Optional[dict]) -> Optional[dict]:
    """전달받은 값을 저장 가능한 형태로 다듬는다(이상값·시계 오차 방어)."""
    if not isinstance(raw, dict):
        return None
    try:
        started_ms = int(raw.get("started_ms") or 0)
    except (TypeError, ValueError):
        return None
    if started_ms <= 0:
        return None
    try:
        started = dt.datetime.fromtimestamp(started_ms / 1000.0, logic.KST)
    except (OverflowError, OSError, ValueError):
        return None
    now = logic.now_kst()
    # 기기 시계가 앞서 있으면 지금으로 맞춘다(db.save_run은 미래 날짜를 막는다)
    if started > now + dt.timedelta(minutes=5):
        started = now
    try:
        duration = int(raw.get("duration_sec") or 0)
    except (TypeError, ValueError):
        duration = 0
    duration = max(0, min(duration, 16 * 3600))
    points = decimate_points(raw.get("points") or [])
    try:
        km = float(raw.get("distance_m") or 0) / 1000.0
    except (TypeError, ValueError):
        km = 0.0
    if km <= 0 and len(points) >= 2:
        km = sum(haversine_m(a[0], a[1], b[0], b[1]) for a, b in zip(points, points[1:])) / 1000.0
    km = max(0.0, min(km, MAX_DISTANCE_KM))
    return {
        "started": started,
        "started_ms": started_ms,
        "duration_sec": duration,
        "distance_km": round(km, 3),
        "points": points,
        "spikes": int(raw.get("spikes") or 0),
        "dropped": int(raw.get("dropped") or 0),
        "course": str(raw.get("course") or "").strip()[:60],
        "share_chat": bool(raw.get("share_chat")),
        # v3.2.5 — 공개 여부는 값이 없으면 기본 True(공개). False/"0"만 비공개로 본다
        "public": _public_flag(raw.get("public")),
    }


def _public_flag(value, default: bool = True) -> bool:
    """지도 공개 값 해석 — 없음/빈 값은 default, False·'0'·'false'만 비공개."""
    if value is None or value == "":
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no", "off")
    return bool(value)


def save_payload(user: dict, raw: Optional[dict]) -> tuple[bool, str, Optional[str]]:
    """실시간 측정 결과를 러닝 기록으로 저장한다(EXP·포인트·AI 코치 피드백 연계)."""
    data = normalize_payload(raw)
    if not data:
        return False, "실시간 측정 결과를 읽지 못했어요. 러닝 탭에서 다시 시도해 주세요.", None
    if data["duration_sec"] < MIN_SAVE_SEC:
        return False, f"측정 시간이 {MIN_SAVE_SEC}초보다 짧아 저장하지 않았어요(계속 달려 주세요).", None
    if data["distance_km"] < MIN_SAVE_KM:
        return False, f"기록된 거리가 {MIN_SAVE_KM}km보다 짧아 저장하지 않았어요.", None
    hours, rem = divmod(int(data["duration_sec"]), 3600)
    minutes, seconds = divmod(rem, 60)
    return db.save_run(
        user, data["started"].date().isoformat(), data["distance_km"], hours, minutes, seconds,
        course=data["course"] or DEFAULT_COURSE, memo="", run_time=data["started"].strftime("%H:%M"),
        share_chat=data["share_chat"], route_points=[[p[0], p[1]] for p in data["points"]],
        share_public=data["public"], source="gpx", gpx_name=DEFAULT_COURSE,
    )


# =============================================================================
# 3) 화면 조각 — 안내 카드 · 오버레이 HTML
# =============================================================================
def notice_html() -> str:
    """측정 전 주의사항 카드(러닝 탭 상단·측정 시작 화면 공용)."""
    return f"""
<div class="sj-card sj-live-notice" style="border-color:rgba(255,201,58,.45);background:linear-gradient(135deg,rgba(255,201,58,.10),rgba(19,26,30,.96))">
  <div class="sj-row" style="align-items:flex-start">
    <div style="flex:1;min-width:0">
      <div style="font-weight:900;font-size:14.5px">📡 실시간 측정 — 시작 전 꼭 확인하세요</div>
      <div class="sj-muted" style="font-size:11px;margin-top:2px">휴대폰 브라우저(GPS)로 지금 달리는 거리·페이스를 바로 재는 모드예요</div>
    </div>
    <span class="sj-chip gold">웹 브라우저</span>
  </div>
  <ul style="margin:10px 0 0;padding-left:17px;font-size:12.4px;line-height:1.62">
    <li><b>화면이 꺼지거나 카톡·유튜브 등 다른 앱으로 나가면 GPS 측정이 멈춰요.</b> 그동안 달린 거리는 기록되지 않아요. 앱이 아니라 브라우저로 재기 때문에 어쩔 수 없어요.</li>
    <li>시작하면 <b>화면 꺼짐 방지(Wake Lock)</b>가 자동으로 켜지고, <b>🔒 화면 잠금</b>을 누르면 주머니 속 오터치가 막혀요(해제는 2초 길게 누르기).</li>
    <li>주머니에 넣고 뛰거나 <b>장거리</b>를 달릴 땐 <b>워치·삼성헬스·스트라바로 뛴 뒤 GPX 파일을 올리는 쪽</b>이 더 정확해요 — 여기 <b>➕ 기록</b> 탭에서 바로 올릴 수 있어요.</li>
    <li>달리는 중 새로고침돼도 <b>진행 상황이 {DRAFT_TTL_SEC // 3600}시간 동안 임시 저장</b>돼 이어서 측정할 수 있어요.</li>
    <li><b>±{int(ACC_MAX_M)}m보다 정확도가 나쁘면(실내·기지국 위치) 거리는 쌓지 않고 지도에 현재 위치만 보여 줘요.</b> 배지에 <b>'신호 약함'</b>이 뜨면 폰 설정에서 <b>'정밀 위치'</b>를 켜고 실외로 나가 주세요.</li>
  </ul>
  <details style="margin-top:10px;border-top:1px dashed rgba(255,201,58,.35);padding-top:9px">
    <summary style="cursor:pointer;font-weight:900;font-size:12.8px;color:#FFD166;line-height:1.45">📍 정밀 위치 켜는 방법 (안드로이드 · 아이폰) <span style="font-weight:700;font-size:11px;color:#8A99A0">— 눌러서 접기/펼치기</span></summary>
    <div style="margin-top:8px;font-size:12px;line-height:1.62;color:#DDE6E2">
      <div style="margin-top:6px"><b style="color:#FFFFFF">안드로이드(갤럭시)</b> — 설정 → 애플리케이션 → Chrome(또는 삼성 인터넷) → 권한 → 위치 → <b style="color:#FFFFFF">앱 사용 중에만 허용</b> + <b style="color:#FFFFFF">정확한 위치 사용</b> ON</div>
      <div style="margin-top:6px"><b style="color:#FFFFFF">아이폰</b> — 설정 → 개인정보 보호 및 보안 → 위치 서비스 → Safari(또는 Chrome) → <b style="color:#FFFFFF">앱을 사용하는 동안</b> + <b style="color:#FFFFFF">정확한 위치</b> ON</div>
      <div style="margin-top:6px"><b style="color:#FFFFFF">공통</b> — 건물 안(실내)에서는 위성 신호가 막혀 <b style="color:#FFFFFF">±2000m</b>로 잡힐 수 있으니 실외로 나가 주세요.</div>
    </div>
  </details>
</div>
"""


_CSS = """
#sj-live-root{position:fixed;inset:0;z-index:2147483100;display:flex;flex-direction:column;
 background:radial-gradient(900px 520px at 80% -10%,rgba(182,255,59,.10),transparent 60%),#080B0D;
 color:#F2F5EF;font-family:Pretendard,-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;
 overscroll-behavior:none;touch-action:manipulation;-webkit-user-select:none;user-select:none;
 padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left);}
#sj-live-root *{box-sizing:border-box;}
#sj-live-root .sjlv-screen{display:none;flex:1;min-height:0;flex-direction:column;}
#sj-live-root .sjlv-screen.on{display:flex;}
#sj-live-root .sjlv-top{display:flex;align-items:center;justify-content:space-between;gap:8px;
 padding:14px 16px 6px;}
#sj-live-root .sjlv-brand{display:flex;align-items:center;gap:8px;font-weight:900;letter-spacing:.06em;font-size:13px;}
#sj-live-root .sjlv-dot{width:9px;height:9px;border-radius:50%;background:#B6FF3B;box-shadow:0 0 10px #B6FF3B;}
#sj-live-root .sjlv-x{background:rgba(255,255,255,.08);border:0;color:#F2F5EF;width:38px;height:38px;
 border-radius:12px;font-size:16px;line-height:1;}
#sj-live-root .sjlv-body{flex:1;min-height:0;overflow-y:auto;padding:6px 16px 22px;display:flex;
 flex-direction:column;gap:12px;}
#sj-live-root .sjlv-screen[data-screen="start"] .sjlv-body{justify-content:center;}
#sj-live-root .sjlv-warn{border:1px solid rgba(255,201,58,.42);border-radius:16px;padding:13px 14px;
 background:linear-gradient(135deg,rgba(255,201,58,.12),rgba(19,26,30,.96));}
#sj-live-root .sjlv-warn-h{font-weight:900;font-size:13.5px;margin-bottom:6px;color:#FFC93A;}
#sj-live-root .sjlv-warn-list{display:flex;flex-direction:column;gap:6px;font-size:12.2px;
 line-height:1.6;color:#DDE6E2;}
#sj-live-root .sjlv-warn-li{display:flex;gap:7px;align-items:flex-start;}
/* 불릿은 글자가 아니라 CSS 원으로 그린다(폰트에 불릿 글리프가 없어도 항상 보이게) */
#sj-live-root .sjlv-b{flex:0 0 auto;width:5px;height:5px;border-radius:50%;background:#FFC93A;
 margin-top:8px;}
#sj-live-root .sjlv-warn b{color:#fff;}
#sj-live-root .sjlv-msg{font-size:12.5px;color:#9FB0B6;text-align:center;line-height:1.5;}
#sj-live-root .sjlv-btn{appearance:none;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.06);
 color:#F2F5EF;font-weight:800;font-size:14px;padding:13px 14px;border-radius:14px;width:100%;
 font-family:inherit;}
#sj-live-root .sjlv-btn:active{transform:scale(.99);opacity:.9;}
#sj-live-root .sjlv-btn.primary{background:#B6FF3B;color:#0A0D10;border-color:#B6FF3B;}
#sj-live-root .sjlv-btn.big{padding:18px 16px;font-size:16.5px;border-radius:16px;}
#sj-live-root .sjlv-btn.danger{color:#FF8A8A;border-color:rgba(255,107,107,.4);}
#sj-live-root .sjlv-btn.stop{background:rgba(255,107,107,.14);border-color:rgba(255,107,107,.5);color:#FFD3D3;}
#sj-live-root .sjlv-btn.lock{background:rgba(56,225,255,.12);border-color:rgba(56,225,255,.45);color:#BFF0FF;}
#sj-live-root .sjlv-row{display:flex;gap:8px;}
#sj-live-root .sjlv-link{background:none;border:0;color:#8A99A0;font-size:12px;text-decoration:underline;
 font-family:inherit;padding:6px;}
#sj-live-root .sjlv-tiny{font-size:11px;color:#7E8D93;text-align:center;line-height:1.5;}
#sj-live-root .sjlv-draft{border:1px solid rgba(56,225,255,.35);border-radius:14px;padding:12px;
 background:rgba(56,225,255,.07);display:flex;flex-direction:column;gap:8px;}
#sj-live-root .sjlv-draft-t{font-weight:900;font-size:12.5px;color:#38E1FF;}
#sj-live-root .sjlv-draft-v{font-size:12.5px;color:#DDE6E2;}
#sj-live-root .sjlv-chips{display:flex;gap:6px;flex-wrap:wrap;}
#sj-live-root .sjlv-chip{font-size:10.5px;font-weight:800;padding:5px 9px;border-radius:999px;
 border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.05);color:#B9C6CB;}
#sj-live-root .sjlv-chip.ok{border-color:rgba(182,255,59,.45);color:#D9FFA6;background:rgba(182,255,59,.10);}
#sj-live-root .sjlv-chip.warn{border-color:rgba(255,107,107,.45);color:#FFC7C7;background:rgba(255,107,107,.10);}
#sj-live-root .sjlv-chip.mid{border-color:rgba(255,201,58,.5);color:#FFE9B0;background:rgba(255,201,58,.10);}
#sj-live-root .sjlv-rec{display:flex;align-items:center;gap:6px;font-size:10.5px;font-weight:900;
 letter-spacing:.14em;color:#FF6B6B;}
#sj-live-root .sjlv-recdot{width:8px;height:8px;border-radius:50%;background:#FF6B6B;animation:sjlvBlink 1.2s infinite;}
@keyframes sjlvBlink{0%,100%{opacity:1;}50%{opacity:.25;}}
#sj-live-root .sjlv-runbody{flex:1;min-height:0;overflow-y:auto;display:flex;flex-direction:column;gap:8px;
 padding:0 16px 8px;}
#sj-live-root .sjlv-main{flex:0 0 auto;display:flex;flex-direction:column;align-items:center;
 justify-content:center;gap:6px;padding:6px 0 0;margin-top:auto;text-align:center;}
/* 실시간 미니 지도 — 페이스 카드 아래·잠금/종료 버튼 위 */
#sj-live-root .sjlv-mapwrap{position:relative;flex:0 0 auto;height:220px;border-radius:16px;overflow:hidden;
 border:1px solid rgba(255,255,255,.12);background:#0F1417;margin-bottom:auto;}
#sj-live-root .sjlv-map{position:absolute;inset:0;background:#0F1417;}
#sj-live-root .sjlv-map .leaflet-container{background:#0F1417;font-family:inherit;}
#sj-live-root .sjlv-map .leaflet-tile-pane{filter:invert(1) hue-rotate(180deg) brightness(.95) contrast(.9);}
#sj-live-root .sjlv-map .leaflet-control-attribution{background:rgba(8,11,13,.72);color:#8A99A0;font-size:9px;}
#sj-live-root .sjlv-map .leaflet-control-attribution a{color:#9FB0B6;}
#sj-live-root .sjlv-mapwait{position:absolute;inset:0;z-index:700;display:flex;align-items:center;
 justify-content:center;text-align:center;padding:12px;background:#0F1417;color:#9FB0B6;font-size:12.5px;
 font-weight:700;line-height:1.5;}
#sj-live-root .sjlv-mapbanner{position:absolute;left:8px;right:8px;bottom:8px;z-index:750;display:none;
 background:rgba(19,26,30,.95);border:1px solid rgba(255,159,71,.6);color:#FFE2B8;font-size:11.3px;
 font-weight:700;line-height:1.45;padding:8px 10px;border-radius:12px;text-align:left;
 box-shadow:0 6px 18px rgba(0,0,0,.45);pointer-events:none;
 max-height:calc(100% - 16px);overflow-y:auto;-webkit-overflow-scrolling:touch;}
/* 배너 안 '❓ 켜는 법' 버튼과 펼친 안내만 누를 수 있게(배너 자체는 지도 클릭을 막지 않는다) */
#sj-live-root .sjlv-guideb{pointer-events:auto;display:inline-flex;align-items:center;gap:4px;margin-top:7px;
 background:rgba(255,255,255,.09);border:1px solid rgba(255,159,71,.55);color:#FFE2B8;
 font-family:inherit;font-size:11px;font-weight:900;padding:6px 10px;border-radius:999px;line-height:1.2;}
#sj-live-root .sjlv-guideb:active{opacity:.85;}
#sj-live-root .sjlv-mapguide{pointer-events:auto;display:flex;flex-direction:column;gap:5px;margin-top:7px;
 font-size:11px;font-weight:600;line-height:1.5;color:#DDE6E2;}
#sj-live-root .sjlv-mapguide[hidden]{display:none!important;}
#sj-live-root .sjlv-mapguide b{color:#fff;font-weight:900;}
#sj-live-root .sjlv-mapguide .m{color:#FFC93A;font-weight:900;}
#sj-live-root .sjlv-meicon{background:transparent;border:0;}
#sj-live-root .sjlv-me{position:relative;width:22px;height:22px;}
#sj-live-root .sjlv-me i{position:absolute;inset:0;border-radius:50%;background:rgba(182,255,59,.28);
 animation:sjlvPulse 1.6s ease-out infinite;}
#sj-live-root .sjlv-me b{position:absolute;left:5px;top:5px;width:12px;height:12px;border-radius:50%;
 background:#B6FF3B;border:2px solid #0A0D10;box-shadow:0 0 12px rgba(182,255,59,.9);}
@keyframes sjlvPulse{0%{transform:scale(.65);opacity:.9;}100%{transform:scale(2);opacity:0;}}

#sj-live-root .sjlv-km{font-weight:900;font-size:clamp(58px,20vw,104px);line-height:.92;
 letter-spacing:-.04em;color:#B6FF3B;text-shadow:0 0 34px rgba(182,255,59,.22);}
#sj-live-root .sjlv-km i{font-style:normal;font-size:22px;font-weight:800;color:#7E8D93;margin-left:8px;}
#sj-live-root .sjlv-time{font-weight:900;font-size:clamp(30px,9vw,44px);letter-spacing:.02em;
 font-variant-numeric:tabular-nums;}
#sj-live-root .sjlv-paces{display:flex;gap:8px;width:100%;max-width:420px;margin-top:8px;}
#sj-live-root .sjlv-pacebox{flex:1;border:1px solid rgba(255,255,255,.1);border-radius:14px;
 padding:9px 6px;background:rgba(255,255,255,.045);}
#sj-live-root .sjlv-pacebox .l{font-size:10.5px;color:#8A99A0;font-weight:700;}
#sj-live-root .sjlv-pacebox .v{font-size:19px;font-weight:900;margin-top:2px;font-variant-numeric:tabular-nums;}
#sj-live-root .sjlv-note{font-size:11px;color:#7E8D93;margin-top:10px;line-height:1.45;}
#sj-live-root .sjlv-actions{display:flex;flex-direction:column;gap:8px;padding:10px 16px calc(16px + env(safe-area-inset-bottom));}
#sj-live-root .sjlv-screen.lock{position:relative;z-index:800;background:#05080A;}
#sj-live-root .sjlv-locktop{text-align:center;font-size:11.5px;font-weight:800;color:#38E1FF;
 padding:18px 16px 0;letter-spacing:.06em;}
#sj-live-root .sjlv-lockmain{flex:1;display:flex;flex-direction:column;align-items:center;
 justify-content:center;text-align:center;gap:10px;}
#sj-live-root .sjlv-lkm{font-weight:900;font-size:clamp(72px,26vw,132px);line-height:.9;
 letter-spacing:-.05em;color:#B6FF3B;}
#sj-live-root .sjlv-lkm i{font-style:normal;font-size:26px;color:#6C7A80;margin-left:8px;}
#sj-live-root .sjlv-ltime{font-weight:900;font-size:clamp(34px,11vw,52px);font-variant-numeric:tabular-nums;}
#sj-live-root .sjlv-lpace{font-size:20px;font-weight:900;color:#E7F0EC;}
#sj-live-root .sjlv-lpace small{font-size:11px;color:#7E8D93;margin-left:6px;font-weight:700;}
#sj-live-root .sjlv-hold{position:relative;overflow:hidden;margin:0 16px calc(20px + env(safe-area-inset-bottom));
 border:1px solid rgba(56,225,255,.5);background:rgba(56,225,255,.08);color:#DFF9FF;
 font-family:inherit;font-weight:900;font-size:14.5px;border-radius:18px;height:74px;touch-action:none;}
#sj-live-root .sjlv-holdfill{position:absolute;left:0;top:0;bottom:0;width:0;background:rgba(56,225,255,.35);
 transition:width .05s linear;}
#sj-live-root .sjlv-holdtxt{position:relative;z-index:1;}
#sj-live-root .sjlv-sum{display:flex;gap:8px;}
#sj-live-root .sjlv-sum>div{flex:1;border:1px solid rgba(255,255,255,.1);border-radius:14px;
 padding:12px 6px;text-align:center;background:rgba(255,255,255,.045);}
#sj-live-root .sjlv-sum span{display:block;font-weight:900;font-size:21px;font-variant-numeric:tabular-nums;}
#sj-live-root .sjlv-sum small{font-size:10.5px;color:#8A99A0;font-weight:700;}
/* v3.4.0 — 완료 화면 경로 리플레이 캔버스와 컨트롤 */
#sj-live-root .sjlv-replaycanvas{display:block;width:100%;max-width:min(100%,52vh);aspect-ratio:1/1;height:auto;
 margin:0 auto;border-radius:18px;border:1px solid rgba(255,255,255,.10);background:#0A0D0E;touch-action:pan-y;}
#sj-live-root .sjlv-replaymsg{display:none;border:1px dashed rgba(255,255,255,.18);border-radius:16px;
 padding:18px 14px;text-align:center;font-size:12.5px;font-weight:700;color:#8A99A0;line-height:1.5;}
#sj-live-root .sjlv-replayctl{display:grid;grid-template-columns:1.15fr .9fr .55fr 1.45fr;gap:6px;}
#sj-live-root .sjlv-rbtn{appearance:none;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.06);
 color:#F2F5EF;font-weight:800;font-size:12.5px;padding:11px 4px;border-radius:12px;font-family:inherit;
 line-height:1.2;white-space:nowrap;}
#sj-live-root .sjlv-rbtn.primary{background:#B6FF3B;color:#0A0D10;border-color:#B6FF3B;}
#sj-live-root .sjlv-rbtn:active{transform:scale(.98);}
#sj-live-root .sjlv-rbtn:disabled{opacity:.55;}
#sj-live-root .sjlv-replaystatus{min-height:16px;font-size:11.5px;font-weight:700;color:#8A99A0;
 text-align:center;line-height:1.4;word-break:break-all;}
#sj-live-root .sjlv-replaystatus.ok{color:#B6FF3B;}
#sj-live-root .sjlv-label{font-size:11.5px;color:#8A99A0;font-weight:800;}
#sj-live-root .sjlv-input{width:100%;padding:13px 14px;border-radius:13px;border:1px solid rgba(255,255,255,.16);
 background:#131A1E;color:#F2F5EF;font-size:16px;font-family:inherit;}
#sj-live-root .sjlv-check{display:flex;align-items:center;gap:8px;font-size:12.5px;color:#C9D6DB;}
#sj-live-root .sjlv-check input{width:18px;height:18px;}
#sj-live-root .sjlv-toast{position:absolute;left:50%;bottom:220px;transform:translateX(-50%);
 background:rgba(19,26,30,.97);border:1px solid rgba(255,201,58,.5);color:#FFE9B0;font-size:12px;
 font-weight:700;padding:10px 14px;border-radius:12px;max-width:86%;text-align:center;
 box-shadow:0 10px 30px rgba(0,0,0,.5);pointer-events:none;z-index:2;}
#sj-live-root .sjlv-savewait{display:none;flex-direction:column;gap:8px;width:100%;max-width:420px;
 padding:4px 18px 0;}
#sj-live-root .sjlv-savewait[data-shown="1"]{display:flex;}
"""

_TPL = """
<div class="sjlv-screen on" data-screen="start">
  <div class="sjlv-top">
    <div class="sjlv-brand"><span class="sjlv-dot"></span>실시간 측정 · RUNEVERYDAY</div>
    <button class="sjlv-x" data-act="close" aria-label="닫기">✕</button>
  </div>
  <div class="sjlv-body">
    <div class="sjlv-warn">
      <div class="sjlv-warn-h">⚠️ 시작 전 꼭 확인하세요</div>
      <div class="sjlv-warn-list">
        <div class="sjlv-warn-li"><span class="sjlv-b"></span><span><b>화면이 꺼지거나 카톡·유튜브로 나가면 GPS가 멈춰요.</b> 그동안 거리는 기록되지 않아요.</span></div>
        <div class="sjlv-warn-li"><span class="sjlv-b"></span><span>시작하면 <b>화면 꺼짐 방지</b>가 자동으로 켜져요(브라우저가 지원할 때).</span></div>
        <div class="sjlv-warn-li"><span class="sjlv-b"></span><span>주머니 러닝·장거리는 <b>워치/삼성헬스/스트라바 GPX 업로드</b>가 더 정확해요.</span></div>
        <div class="sjlv-warn-li"><span class="sjlv-b"></span><span>측정 중 아래 지도에서 내 위치와 이동 경로를 볼 수 있어요. <b>'신호 약함'</b>이 뜨면 거리는 쌓지 않고 지도에만 위치를 보여 줘요.</span></div>
      </div>
    </div>
    <div class="sjlv-draft" data-el="draft" style="display:none">
      <div class="sjlv-draft-t">🔄 이어서 측정할 기록이 있어요</div>
      <div class="sjlv-draft-v" data-el="draftv"></div>
      <div class="sjlv-tiny" data-el="draftnote" style="display:none;text-align:left"></div>
      <div class="sjlv-row">
        <button class="sjlv-btn primary" data-act="resume">▶ 이어서 측정</button>
        <button class="sjlv-btn" data-act="draftsave">💾 여기서 저장</button>
      </div>
      <button class="sjlv-link" data-act="draftdrop">지우고 새로 시작</button>
    </div>
    <div class="sjlv-msg" data-el="gpsmsg">측정 시작을 누르면 위치 권한을 물어봐요. '허용'을 눌러 주세요.</div>
    <button class="sjlv-btn primary big" data-act="start">▶ 측정 시작</button>
    <div class="sjlv-tiny">측정을 마치면 기록이 자동 저장되고 EXP·포인트와 AI 코치 피드백이 붙어요.</div>
  </div>
</div>
<div class="sjlv-screen" data-screen="run">
  <div class="sjlv-top">
    <div class="sjlv-chips">
      <span class="sjlv-chip" data-el="gpschip">🛰️ 연결 중</span>
      <span class="sjlv-chip" data-el="wakechip">🔆 화면 꺼짐 방지</span>
    </div>
    <div class="sjlv-rec"><span class="sjlv-recdot"></span>REC</div>
  </div>
  <div class="sjlv-runbody">
    <div class="sjlv-main">
      <div class="sjlv-km"><span data-el="km">0.00</span><i>km</i></div>
      <div class="sjlv-time" data-el="time">00:00</div>
      <div class="sjlv-paces">
        <div class="sjlv-pacebox"><div class="l">평균 페이스</div><div class="v" data-el="pace">--'--"</div></div>
        <div class="sjlv-pacebox"><div class="l">현재 페이스(60초)</div><div class="v" data-el="cur">--'--"</div></div>
      </div>
      <div class="sjlv-note" data-el="note">화면을 벗어나면 GPS가 멈춰요 · 화면을 켜 두세요</div>
    </div>
    <div class="sjlv-mapwrap">
      <div class="sjlv-map" data-el="map" aria-label="실시간 위치 지도"></div>
      <div class="sjlv-mapwait" data-el="mapwait">위치 잡는 중...</div>
      <div class="sjlv-mapbanner" data-el="mapbanner">
        <div class="sjlv-mapbanner-t" data-el="mapbannertext"></div>
        <button class="sjlv-guideb" type="button" data-act="guide" aria-expanded="false" aria-controls="sjlv-mapguide">❓ 켜는 법</button>
        <div class="sjlv-mapguide" data-el="mapguide" id="sjlv-mapguide" hidden>
          <div><b>안드로이드(갤럭시)</b> 설정 → 애플리케이션 → Chrome(또는 삼성 인터넷) → 권한 → 위치 → <b>'앱 사용 중에만 허용'</b> + <b>'정확한 위치 사용'</b> ON</div>
          <div><b>아이폰</b> 설정 → 개인정보 보호 및 보안 → 위치 서비스 → Safari(또는 Chrome) → <b>'앱을 사용하는 동안'</b> + <b>'정확한 위치'</b> ON</div>
          <div><b>공통</b> 건물 안(실내)은 위성 신호가 막혀 <b>±2000m</b>로 잡혀요. 실외로 나가면 바로 잡혀요.</div>
        </div>
      </div>
    </div>
  </div>
  <div class="sjlv-actions">
    <button class="sjlv-btn lock" data-act="lock">🔒 화면 잠금 (오터치 방지)</button>
    <button class="sjlv-btn stop" data-act="stop">⏹️ 달리기 종료 &amp; 저장</button>
  </div>
</div>
<div class="sjlv-screen lock" data-screen="lock">
  <div class="sjlv-locktop">🔒 화면 잠금 중 · 버튼이 눌리지 않아요</div>
  <div class="sjlv-lockmain">
    <div class="sjlv-lkm"><span data-el="lkm">0.00</span><i>km</i></div>
    <div class="sjlv-ltime" data-el="ltime">00:00</div>
    <div class="sjlv-lpace"><span data-el="lpace">--'--"</span><small>/km 평균</small></div>
  </div>
  <button class="sjlv-hold" data-act="hold">
    <span class="sjlv-holdfill" data-el="holdfill"></span>
    <span class="sjlv-holdtxt">🔓 2초 길게 눌러 잠금 해제</span>
  </button>
</div>
<div class="sjlv-screen" data-screen="done">
  <div class="sjlv-top"><div class="sjlv-brand">🏁 측정 완료 · 저장하기</div></div>
  <div class="sjlv-body">
    <div class="sjlv-sum">
      <div><span data-el="dkm">0.00</span><small>km</small></div>
      <div><span data-el="dtime">00:00</span><small>시간</small></div>
      <div><span data-el="dpace">--'--"</span><small>/km 평균</small></div>
    </div>
    <canvas class="sjlv-replaycanvas" data-el="replaycanvas" width="720" height="720" aria-label="경로 리플레이"></canvas>
    <div class="sjlv-replaymsg" data-el="replaymsg"></div>
    <div class="sjlv-replayctl" data-el="replayctl">
      <button class="sjlv-rbtn" type="button" data-act="replaytoggle" data-el="replaytoggle">▶ 재생</button>
      <button class="sjlv-rbtn" type="button" data-act="replayrestart">🔁 처음부터</button>
      <button class="sjlv-rbtn" type="button" data-act="replayspeed" data-el="replayspeed">1x</button>
      <button class="sjlv-rbtn primary" type="button" data-act="replaysave" data-el="replaysave">🎬 영상으로 저장</button>
    </div>
    <div class="sjlv-replaystatus" data-el="replaystatus"></div>
    <div class="sjlv-label">코스 이름 (선택)</div>
    <input class="sjlv-input" data-el="course" placeholder="예: 수원천 야간런" maxlength="40">
    <label class="sjlv-check"><input type="checkbox" data-el="public" checked> 🌍 지도에 경로 공개 (다른 러너도 코스를 볼 수 있어요)</label>
    <label class="sjlv-check"><input type="checkbox" data-el="share"> 톡방에 자동 공유</label>
    <button class="sjlv-btn primary big" data-act="save">💾 달리기 종료 &amp; 저장</button>
    <div class="sjlv-row">
      <button class="sjlv-btn" data-act="more">계속 달리기</button>
      <button class="sjlv-btn danger" data-act="discard">버리기</button>
    </div>
    <div class="sjlv-tiny">저장하면 거리·시간·경로가 기록되고, <b>지도에 경로 공개</b>를 켜면 코스 지도와 '러너들의 GPX 기록'에 바로 올라가요(나중에 기록 화면에서도 바꿀 수 있어요).</div>
  </div>
</div>
<div class="sjlv-screen" data-screen="saving">
  <div class="sjlv-lockmain">
    <div style="font-weight:900;font-size:18px">저장하고 있어요…</div>
    <div class="sjlv-tiny" data-el="savetip">잠시 뒤 기록 화면으로 돌아갑니다. 이 화면을 닫지 마세요.</div>
    <div class="sjlv-savewait" data-el="savewait" style="display:none">
      <div class="sjlv-tiny" data-el="savewaitmsg"></div>
      <button class="sjlv-btn primary" data-act="saveretry" type="button">🔁 저장 다시 시도</button>
      <button class="sjlv-btn" data-act="savegpx" type="button">📥 GPX 파일로 내려받기</button>
      <div class="sjlv-tiny">기록은 휴대폰에 <b>임시 저장</b>돼 있어요. 이 화면을 닫거나 새로고침해도 잃지 않고,
        러닝 탭의 <b>이어서 측정할 기록</b>에서 다시 저장할 수 있어요.</div>
    </div>
  </div>
</div>
<div class="sjlv-toast" data-el="toast" style="display:none"></div>
"""

_CONTROLLER = r"""
/* 이 코드는 앱 문서(app iframe `/~/+/`)의 realm에서 돈다 → window가 곧 앱 문서다.
   Streamlit Cloud는 앱을 sandbox iframe에 넣어 서빙하므로 최상위 문서(parent) 이동은
   브라우저가 막는다(allow-top-navigation 없음). 그래서 오버레이도 앱 문서에 그리고,
   저장할 때도 앱 문서 자신을 다시 연다(자기 이동은 항상 허용). */
var P = window, D = document, N = navigator;
var KEY = '__sjLiveRun';

/* v3.4.0 — 경로 리플레이 캔버스 엔진(utils/replay.py의 REPLAY_JS 하나를 저장된 기록 화면과 같이 쓴다) */
var RER = null;
try { if (CONF.replayJs) RER = (new P.Function(CONF.replayJs))(); } catch (e) { RER = null; }

/* v3.2.2 이하 버전은 오버레이를 최상위 문서에 심었다 — 남아 있으면 걷어 낸다(저장 멈춤 화면 포함) */
(function sweepLegacy(){
  try {
    var T = window.parent;
    if (!T || T === window || !T.document) return;
    var r = T.document.getElementById('sj-live-root'); if (r && r.parentNode) r.parentNode.removeChild(r);
    var s = T.document.getElementById('sj-live-style'); if (s && s.parentNode) s.parentNode.removeChild(s);
    try { delete T.__sjLiveRun; } catch (e) { T.__sjLiveRun = null; }
  } catch (e) {}
})();

var old = P[KEY];
if (old && old.version === CONF.v) {
  if (old.nonce === CONF.nonce) { old.ensure(); return; }
  old.destroy();
}

var root = null, styleEl = null;
var state = {
  running: false, startedMs: 0, pausedMs: 0, frozenMs: null, pauseAt: 0,
  points: [], distanceM: 0, spikes: 0, dropped: 0, resets: 0, spikeStreak: 0,
  watchId: null, wake: null, timer: null, lastDraftAt: 0, lastAcc: null,
  hiddenAt: 0, toastTimer: null, discardArmed: 0, holdTimer: null,
  screen: 'start', hasPos: false, lastPos: null, mapZoomed: false, mapMode: null,
  saveUrl: '', saveTries: 0, saveTimer: null, replay: null
};
var map = null, mapOk = false, meMarker = null, accCircle = null, trackLine = null;

function q(sel){ return root ? root.querySelector(sel) : null; }
function qa(sel){ return root ? root.querySelectorAll(sel) : []; }
function el(name){ return q('[data-el="' + name + '"]'); }
function pad2(n){ return (n < 10 ? '0' : '') + n; }

function fmtTime(ms){
  var s = Math.floor(Math.max(0, ms) / 1000);
  var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  return h ? (h + ':' + pad2(m) + ':' + pad2(ss)) : (pad2(m) + ':' + pad2(ss));
}
function fmtPace(sec){
  if (!sec || !isFinite(sec) || sec <= 0) return "--'--\"";
  var m = Math.floor(sec / 60), s = Math.round(sec % 60);
  if (s === 60) { m += 1; s = 0; }
  return pad2(m) + "'" + pad2(s) + '"';
}

/* ---------- 거리 계산: Python LiveTracker와 같은 규칙 ---------- */
function hav(la1, lo1, la2, lo2){
  var R = 6371000, r = Math.PI / 180;
  var dLa = (la2 - la1) * r, dLo = (lo2 - lo1) * r;
  var a = Math.sin(dLa/2) * Math.sin(dLa/2) +
          Math.cos(la1*r) * Math.cos(la2*r) * Math.sin(dLo/2) * Math.sin(dLo/2);
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
}
function addPoint(la, lo, t, acc){
  var prev = state.points.length ? state.points[state.points.length - 1] : null;
  if (typeof la !== 'number' || typeof lo !== 'number' || !isFinite(la) || !isFinite(lo)) {
    state.dropped++; return {ok:false, reason:'invalid'};
  }
  var dist = prev ? hav(prev.la, prev.lo, la, lo) : 0;
  if (acc !== null && acc !== undefined && acc > CONF.accMax) {
    state.dropped++; return {ok:false, reason:'accuracy', dist:dist};
  }
  if (prev) {
    var dt = t - prev.t;
    if (dt <= 0) return {ok:false, reason:'order', dist:dist};
    if ((dist / dt) * 3.6 > CONF.spikeMax) {
      state.spikeStreak++;
      if (state.spikeStreak >= CONF.resetAfter) {
        state.resets++; state.spikeStreak = 0;
        state.points.push({la:la, lo:lo, t:t, acc:acc});
        return {ok:true, reason:'reset', dist:0};
      }
      state.spikes++;
      return {ok:false, reason:'spike', dist:dist};
    }
    if (dist < CONF.minStep) return {ok:false, reason:'jitter', dist:dist};
  }
  state.spikeStreak = 0;
  state.distanceM += dist;
  state.points.push({la:la, lo:lo, t:t, acc:acc});
  return {ok:true, reason:'', dist:dist};
}
function currentPace(nowS){
  var pts = state.points, i = pts.length - 1, win = [];
  while (i >= 0 && pts[i].t >= nowS - 60) { win.unshift(pts[i]); i--; }
  if (win.length < 3) return null;
  var d = 0;
  for (var k = 1; k < win.length; k++) {
    d += hav(win[k-1].la, win[k-1].lo, win[k].la, win[k].lo);
  }
  var dt = win[win.length-1].t - win[0].t;
  if (d < 5 || dt <= 0) return null;
  return dt / (d / 1000);
}
function decimate(limit){
  var pts = state.points, n = pts.length, out = [];
  var maxP = Math.max(2, limit || CONF.maxPoints);
  if (!n) return out;
  if (n <= maxP) return pts.slice(0);
  var step = (n - 1) / (maxP - 1);
  for (var i = 0; i < maxP; i++) out.push(pts[Math.round(i * step)]);
  out[0] = pts[0]; out[out.length - 1] = pts[n - 1];
  return out;
}

/* ---------- localStorage 임시 저장 ---------- */
function lsSet(v){ try { P.localStorage.setItem(CONF.draftKey, v); } catch (e) {} }
function lsGet(){ try { return P.localStorage.getItem(CONF.draftKey); } catch (e) { return null; } }
function lsDel(){ try { P.localStorage.removeItem(CONF.draftKey); } catch (e) {} }
function saveDraft(){
  if (!state.startedMs) return;
  var pts = decimate().map(function(p){ return [Math.round(p.la*1e5)/1e5, Math.round(p.lo*1e5)/1e5, Math.round(p.t)]; });
  lsSet(JSON.stringify({v:1, at:state.startedMs, el:Math.round(elapsedMs()/1000),
                        dm:Math.round(state.distanceM), sp:state.spikes, dr:state.dropped, pts:pts}));
}
function loadDraft(){
  var raw = lsGet();
  if (!raw) return null;
  var d = null;
  try { d = JSON.parse(raw); } catch (e) { lsDel(); return null; }
  if (!d || !d.at) { lsDel(); return null; }
  /* v3.2.2 예전 버전은 저장 버튼에서 savedAt을 찍었고 그 표시만 보고 임시 기록을 지워 버렸다.
     서버 저장이 확인되지 않은 기록일 수 있으므로 지우지 않고 복구할 수 있게 그대로 살린다
     (서버 저장이 끝나면 Python의 clear_draft가 지운다). */
  if ((Date.now() - d.at) / 1000 > CONF.draftTtl) { lsDel(); return null; }
  if ((d.el || 0) < 10 && (d.dm || 0) < 30) { lsDel(); return null; }
  return d;
}

/* ---------- 실시간 미니 지도(Leaflet — 부모 문서에 동적 로드) ---------- */
function setMapWait(text){
  var w = el('mapwait');
  if (!w) return;
  if (text === null) { w.style.display = 'none'; return; }
  w.textContent = text;
  w.style.display = 'flex';
}
function mapFail(){
  if (!mapOk) setMapWait('지도를 불러오지 못했어요 · 측정은 계속돼요');
}
function loadLeaflet(){
  var head = D.head || D.documentElement;
  if (!D.getElementById('sj-live-leaflet-css')) {
    var link = D.createElement('link');
    link.id = 'sj-live-leaflet-css'; link.rel = 'stylesheet'; link.href = CONF.leafletCss;
    head.appendChild(link);
  }
  if (P.L && P.L.map) { onLeaflet(); return; }
  var ex = D.getElementById('sj-live-leaflet-js');
  if (ex) {
    ex.addEventListener('load', function(){ onLeaflet(); });
    ex.addEventListener('error', mapFail);
    return;
  }
  var js = D.createElement('script');
  js.id = 'sj-live-leaflet-js'; js.async = true; js.src = CONF.leafletJs;
  js.onload = function(){ onLeaflet(); };
  js.onerror = mapFail;
  head.appendChild(js);
}
function onLeaflet(){
  if (state.screen === 'run') initMap();
}
function initMap(){
  if (map || !root) return;
  if (!(P.L && P.L.map)) return;
  var box = el('map');
  if (!box) return;
  try {
    map = P.L.map(box, {zoomControl:false, dragging:false, touchZoom:false, scrollWheelZoom:false,
      doubleClickZoom:false, boxZoom:false, keyboard:false, inertia:false, fadeAnimation:false,
      zoomAnimation:false, attributionControl:true});
    P.L.tileLayer(CONF.tileUrl, {maxZoom:19, attribution:CONF.tileAttr}).addTo(map);
    map.setView([37.5665, 126.978], 15);
    mapOk = true;
    setMapWait(state.hasPos ? null : '위치 잡는 중...');
    updateTrack();
    if (state.hasPos && state.lastPos) drawPos(state.lastPos.la, state.lastPos.lo, state.lastPos.acc);
  } catch (e) {
    map = null; mapOk = false;
    setMapWait('지도를 불러오지 못했어요 · 측정은 계속돼요');
  }
}
function drawPos(lat, lon, acc){
  if (!map || !mapOk || !(P.L && P.L.map)) return;
  var L = P.L, ll = [lat, lon];
  if (!meMarker) {
    meMarker = L.marker(ll, {icon:L.divIcon({className:'sjlv-meicon',
      html:'<div class="sjlv-me"><i></i><b></b></div>', iconSize:[22, 22], iconAnchor:[11, 11]}),
      zIndexOffset:1000, interactive:false}).addTo(map);
  } else meMarker.setLatLng(ll);
  var a = (typeof acc === 'number' && isFinite(acc) && acc > 0) ? acc : null;
  if (a !== null) {
    if (!accCircle) {
      accCircle = L.circle(ll, {radius:a, color:'#38E1FF', weight:1, fillColor:'#38E1FF',
        fillOpacity:0.12, interactive:false}).addTo(map);
    } else { accCircle.setLatLng(ll); accCircle.setRadius(a); }
  }
  var weak = (a !== null && a > CONF.accMax);
  var mode = weak ? 'weak' : 'precise';
  if (!state.mapZoomed || state.mapMode !== mode) {
    // 정밀↔대략 모드가 바뀔 때만 줌을 바꾼다(정확도가 90↔110m로 떨려도 화면이 덜 흔들리게)
    state.mapZoomed = true; state.mapMode = mode;
    var wz = a > 1500 ? 12 : (a > 500 ? 13 : 14);
    map.setView(ll, weak ? wz : 17);
  } else {
    map.panTo(ll, {animate:true, duration:0.25});
  }
}
function updateMap(lat, lon, acc){
  if (typeof lat !== 'number' || typeof lon !== 'number' || !isFinite(lat) || !isFinite(lon)) return;
  if (lat < -90 || lat > 90 || lon < -180 || lon > 180) return;
  state.hasPos = true;
  state.lastPos = {la:lat, lo:lon, acc:acc};
  if (mapOk) { setMapWait(null); drawPos(lat, lon, acc); }
}
function updateTrack(){
  if (!map || !mapOk || !(P.L && P.L.map)) return;
  var pts = [];
  for (var i = 0; i < state.points.length; i++) pts.push([state.points[i].la, state.points[i].lo]);
  if (!trackLine) {
    trackLine = P.L.polyline(pts, {color:'#B6FF3B', weight:4, opacity:0.9, interactive:false}).addTo(map);
  } else trackLine.setLatLngs(pts);
}

/* ---------- 화면 ---------- */
function setScreen(name){
  state.screen = name;
  qa('.sjlv-screen').forEach(function(s){
    s.classList.toggle('on', s.getAttribute('data-screen') === name);
  });
  if (name === 'run') {
    if (mapOk) setTimeout(function(){ try { map.invalidateSize(); } catch (e) {} }, 60);
    else if (P.L && P.L.map) initMap();
    else loadLeaflet();
    updateTrack();
  }
}
function toast(msg){
  var t = el('toast');
  if (!t) return;
  t.textContent = msg;
  t.style.display = 'block';
  if (state.toastTimer) clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(function(){ t.style.display = 'none'; }, 4200);
}
function setChip(name, text, kind){
  var c = el(name);
  if (!c) return;
  c.textContent = text;
  c.className = 'sjlv-chip' + (kind ? ' ' + kind : '');
}
function setGpsChip(text, kind){ setChip('gpschip', text, kind); }
function setWakeChip(on, text){
  setChip('wakechip', text || (on ? '🔆 화면 꺼짐 방지 ON' : '🔆 화면 꺼짐 방지 미지원'), on ? 'ok' : 'warn');
}

function elapsedMs(){
  if (state.frozenMs !== null) return state.frozenMs;
  if (!state.startedMs) return 0;
  return Math.max(0, Date.now() - state.startedMs - state.pausedMs);
}
function paint(){
  var ms = elapsedMs(), km = state.distanceM / 1000;
  var pace = (km > 0.01 && ms > 5000) ? (ms / 1000) / km : null;
  var cur = currentPace(ms / 1000);
  if (el('km')) el('km').textContent = km.toFixed(2);
  if (el('time')) el('time').textContent = fmtTime(ms);
  if (el('pace')) el('pace').textContent = fmtPace(pace);
  if (el('cur')) el('cur').textContent = fmtPace(cur);
  if (el('lkm')) el('lkm').textContent = km.toFixed(2);
  if (el('ltime')) el('ltime').textContent = fmtTime(ms);
  if (el('lpace')) el('lpace').textContent = fmtPace(pace);
}

/* ---------- 화면 꺼짐 방지 ---------- */
function requestWake(){
  if (!N.wakeLock || !N.wakeLock.request) { setWakeChip(false); wakeHint(); return; }
  if (state.wake) { setWakeChip(true); return; }
  try {
    N.wakeLock.request('screen').then(function(sentinel){
      state.wake = sentinel;
      setWakeChip(true);
      sentinel.addEventListener('release', function(){
        state.wake = null;
        if (state.running) setTimeout(function(){ if (state.running) requestWake(); }, 1200);
      });
    }).catch(function(){ setWakeChip(false); wakeHint(); });
  } catch (e) { setWakeChip(false); wakeHint(); }
}
function wakeHint(){
  if (state.wakeHinted) return;
  state.wakeHinted = true;
  toast('이 브라우저는 화면 꺼짐 방지를 지원하지 않아요. 폰 설정 → 화면 자동 꺼짐을 5분 이상으로 바꾸고, 주머니 러닝은 GPX 업로드를 써 주세요.');
}
function releaseWake(){
  try { if (state.wake) { state.wake.release(); } } catch (e) {}
  state.wake = null;
}

/* ---------- GPS ---------- */
function accuracyInfo(acc){
  var a = Math.round(acc);
  if (acc <= CONF.accGood) return {text:'🛰️ ±' + a + 'm · 정밀', kind:'ok', weak:false};
  if (acc <= CONF.accMax) return {text:'🛰️ ±' + a + 'm · 보통', kind:'mid', weak:false};
  return {text:'🛰️ ±' + a + 'm · 신호 약함', kind:'warn', weak:true};
}
function showWeakBanner(weak, acc){
  var b = el('mapbanner'), t = el('mapbannertext');
  if (!b) return;
  if (!weak) { b.style.display = 'none'; closeGuide(); return; }
  // 문구는 전용 노드에만 쓴다(배너 안의 '켜는 법' 버튼·안내를 지우지 않게)
  if (t) t.textContent = "현재 대략적 위치(±" + Math.round(acc) + "m)로 잡혀 거리 측정이 대기 중이에요. " +
    "폰 설정에서 '정밀 위치'를 켜고 실외로 나가 주세요.";
  b.style.display = 'block';
}
/* 배너 안 '❓ 켜는 법' — 갤럭시/아이폰 설정 경로를 그 자리에서 펼친다 */
function closeGuide(){
  var g = el('mapguide'), btn = q('[data-act="guide"]');
  if (g) g.hidden = true;
  if (btn) { btn.setAttribute('aria-expanded', 'false'); btn.textContent = '❓ 켜는 법'; }
}
function toggleGuide(){
  var g = el('mapguide'), btn = q('[data-act="guide"]');
  if (!g) return;
  var open = !!g.hidden;
  g.hidden = !open;
  if (btn) {
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    btn.textContent = open ? '접기' : '❓ 켜는 법';
  }
}
function onPos(pos){
  var c = pos.coords || {};
  var t = (Date.now() - state.startedMs - state.pausedMs) / 1000;
  var acc = (typeof c.accuracy === 'number' && isFinite(c.accuracy)) ? c.accuracy : null;
  state.lastAcc = acc;
  // 거리 누적과 상관없이 지도에는 항상 지금 잡힌 위치(대략적 위치 포함)를 보여 준다
  updateMap(c.latitude, c.longitude, acc);
  var r = addPoint(c.latitude, c.longitude, t, acc);
  if (r.ok) updateTrack();
  if (acc !== null && acc !== undefined) {
    var info = accuracyInfo(acc);
    var label = info.text;
    if (r.reason === 'spike') label += ' · 튐 무시';
    var kind = info.kind;
    if (!r.ok && (info.weak || r.reason === 'spike' || r.reason === 'accuracy')) kind = 'warn';
    setGpsChip(label, kind);
    showWeakBanner(info.weak, acc);
  } else {
    setGpsChip('🛰️ 위치 확인 중', '');
    showWeakBanner(false);
  }
  paint();
}
function onGeoErr(err){
  var code = err && err.code;
  var msg = code === 1
    ? '위치 권한이 꺼져 있어요. 주소창 옆 🔒(자물쇠) → 위치 → 허용으로 바꾼 뒤 다시 시작해 주세요.'
    : code === 2
      ? '위치를 잡지 못했어요. 하늘이 보이는 곳에서 잠시 기다려 주세요.'
      : 'GPS 응답이 없어요. 잠시 뒤 다시 시도해 주세요.';
  setGpsChip(code === 1 ? '⚠️ 위치 권한 필요' : '⚠️ GPS 대기', 'warn');
  if (state.running) {
    if (state.points.length) return;   // 이미 좌표를 잡고 있으면 칩만 바꾸고 조용히 넘어간다
    toast(msg);
  } else { var m = el('gpsmsg'); if (m) m.textContent = msg; }
}
function startWatch(){
  if (!N.geolocation || !N.geolocation.watchPosition) {
    var m = el('gpsmsg');
    if (m) m.textContent = '이 브라우저는 위치 기능을 지원하지 않아요. 삼성헬스·스트라바로 뛰고 GPX를 올려 주세요.';
    return false;
  }
  try {
    state.watchId = N.geolocation.watchPosition(onPos, onGeoErr,
      {enableHighAccuracy:true, maximumAge:0, timeout:20000});
    return true;
  } catch (e) {
    setGpsChip('⚠️ GPS 시작 실패', 'warn');
    return false;
  }
}
function stopWatch(){
  try { if (state.watchId !== null && N.geolocation) N.geolocation.clearWatch(state.watchId); } catch (e) {}
  state.watchId = null;
}

/* ---------- 측정 시작/종료 ---------- */
function begin(resume){
  if (!resume) {
    state.startedMs = Date.now();
    state.points = []; state.distanceM = 0; state.spikes = 0; state.dropped = 0;
    state.spikeStreak = 0; state.pausedMs = 0;
    state.mapZoomed = false; state.mapMode = null; state.hasPos = false; state.lastPos = null;
    showWeakBanner(false);
    if (mapOk) setMapWait('위치 잡는 중...');
  }
  state.frozenMs = null;
  state.running = true;
  setScreen('run');
  paint();
  requestWake();
  startWatch();
  if (!state.timer) {
    state.timer = setInterval(function(){
      if (!state.running) return;
      paint();
      if (Date.now() - state.lastDraftAt > 5000) { state.lastDraftAt = Date.now(); saveDraft(); }
    }, 500);
  }
  saveDraft();
}
function finish(){
  state.frozenMs = elapsedMs();
  state.pauseAt = Date.now();
  state.running = false;
  stopWatch();
  releaseWake();
  saveDraft();
  paint();
  var km = state.distanceM / 1000, ms = state.frozenMs;
  var pace = (km > 0.01 && ms > 5000) ? (ms / 1000) / km : null;
  if (el('dkm')) el('dkm').textContent = km.toFixed(2);
  if (el('dtime')) el('dtime').textContent = fmtTime(ms);
  if (el('dpace')) el('dpace').textContent = fmtPace(pace);
  setScreen('done');
  mountReplay();
}
function more(){
  replayCancel();
  if (state.pauseAt) { state.pausedMs += Date.now() - state.pauseAt; state.pauseAt = 0; }
  begin(true);
}

/* ---------- v3.4.0 완료 화면 경로 리플레이 ---------- */
function setReplayStatus(text){
  var st = el('replaystatus');
  if (!st) return;
  st.textContent = text || '';
  st.className = 'sjlv-replaystatus' + (text && text.indexOf('✅') === 0 ? ' ok' : '');
}
function onReplayState(s){
  var tb = el('replaytoggle'), sb = el('replayspeed'), sv = el('replaysave'), rb = q('[data-act="replayrestart"]');
  var rec = !!s.recording;
  if (tb) { tb.textContent = s.playing ? '⏸ 일시정지' : '▶ 재생'; tb.disabled = rec; }
  if (sb) { sb.textContent = s.speed + 'x'; sb.disabled = rec; }
  if (rb) rb.disabled = rec;
  if (sv) { sv.disabled = rec; sv.textContent = rec ? '🎬 저장 중…' : '🎬 영상으로 저장'; }
}
function replayDateStr(){
  try {
    var d = new Date(state.startedMs || Date.now());
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  } catch (e) { return ''; }
}
function mountReplay(){
  var cv = el('replaycanvas'), msg = el('replaymsg'), box = el('replayctl');
  if (state.replay) { try { state.replay.dispose(); } catch (e) {} state.replay = null; }
  var pts = [];
  for (var i = 0; i < state.points.length; i++) {
    var p = state.points[i];
    pts.push([p.la, p.lo, p.t]);
  }
  if (!RER || pts.length < 2) {
    if (cv) cv.style.display = 'none';
    if (box) box.style.display = 'none';
    if (msg) {
      msg.style.display = 'block';
      msg.textContent = (!RER) ? '이 브라우저에서는 리플레이를 그릴 수 없어요.'
                               : '경로가 너무 짧아 리플레이를 생략했어요. (GPS 좌표 2개 이상 필요)';
    }
    setReplayStatus('');
    return;
  }
  if (msg) msg.style.display = 'none';
  if (cv) cv.style.display = 'block';
  if (box) box.style.display = 'grid';
  var courseEl = el('course');
  var course = (courseEl && String(courseEl.value || '').trim()) || '실시간 측정';
  try {
    state.replay = RER.mount(cv, {
      points: pts,
      distanceM: state.distanceM,
      durationSec: (state.frozenMs !== null ? state.frozenMs : elapsedMs()) / 1000,
      date: replayDateStr(),
      course: course,
      autoplay: true,
      onState: onReplayState,
      onStatus: setReplayStatus
    });
  } catch (e) {
    state.replay = null;
    if (cv) cv.style.display = 'none';
    if (box) box.style.display = 'none';
    if (msg) { msg.style.display = 'block'; msg.textContent = '리플레이를 그리지 못했어요.'; }
  }
}
function replayCancel(){
  if (state.replay) { try { state.replay.cancel(); } catch (e) {} }
  setReplayStatus('');
}

/* ---------- 결과 전달(앱으로 돌아가기) ---------- */
function buildQuery(limit){
  var pts = decimate(limit);
  var la = pts.length ? Math.round(pts[0].la * 1e5) : 0;
  var lo = pts.length ? Math.round(pts[0].lo * 1e5) : 0;
  var parts = [], pla = la, plo = lo, pt = 0;
  for (var i = 0; i < pts.length; i++) {
    var qla = Math.round(pts[i].la * 1e5), qlo = Math.round(pts[i].lo * 1e5), qt = Math.round(pts[i].t);
    parts.push((qla - pla) + ',' + (qlo - plo) + ',' + (qt - pt));
    pla = qla; plo = qlo; pt = qt;
  }
  var body = {v:1, sm:state.startedMs, dur:Math.round(state.frozenMs / 1000),
              dm:Math.round(state.distanceM), sp:state.spikes, dr:state.dropped,
              la:la, lo:lo, p:parts.join(';')};
  var token = '';
  try { token = P.btoa(JSON.stringify(body)); } catch (e) { token = ''; }
  var chunks = [], CH = CONF.chunk;
  for (var j = 0; j < token.length; j += CH) chunks.push(token.substr(j, CH));
  if (!chunks.length) chunks.push('');
  var params = [CONF.pCount + '=' + chunks.length];
  for (var k = 0; k < chunks.length; k++) {
    params.push(CONF.pPrefix + k + '=' + encodeURIComponent(chunks[k]));
  }
  var courseEl = el('course');
  var course = courseEl ? String(courseEl.value || '').trim() : '';
  if (course) params.push(CONF.pCourse + '=' + encodeURIComponent(course));
  var shareEl = el('share');
  params.push(CONF.pShare + '=' + (shareEl && shareEl.checked ? '1' : '0'));
  var publicEl = el('public');
  params.push(CONF.pPublic + '=' + (publicEl && publicEl.checked ? '1' : '0'));
  return params.join('&');
}
function save(){
  /* v3.4.0 — 리플레이 녹화 중이어도 저장을 누르면 녹화를 중단하고 바로 정상 저장으로 넘어간다 */
  replayCancel();
  if (!state.startedMs) { toast('저장할 측정 기록이 없어요. 먼저 측정을 시작해 주세요.'); return; }
  if (state.frozenMs === null) state.frozenMs = elapsedMs();
  var query = '';
  try { query = queryWithinBudget(); } catch (e) { query = ''; }
  if (!query) { toast('저장할 측정 기록을 만들지 못했어요. 잠시 뒤 다시 시도해 주세요.'); return; }
  /* 저장이 확인되기 전에는 localStorage의 임시 기록을 절대 지우거나 savedAt을 찍지 않는다.
     (서버 저장이 끝나면 Python이 clear_draft로 지운다 — 여기서 지우면 멈춤 사고 때 기록이 사라진다) */
  setScreen('saving');
  state.saveUrl = location.origin + location.pathname + '?' + query;
  state.saveTries = 0;
  armSaveWatch();
  goSave();
}
/* 저장 결과를 실어 앱을 다시 연다 — URL 한도(CONF.maxUrl)를 넘으면 좌표를 더 솎아 낸다 */
function queryWithinBudget(){
  var limits = [CONF.maxPoints, 200, 120, 60], q = '';
  for (var i = 0; i < limits.length; i++) {
    q = buildQuery(limits[i]);
    if (q.length <= CONF.maxUrl || i === limits.length - 1) return q;
  }
  return q;
}
function goSave(){
  if (!state.saveUrl) return false;
  state.saveTries++;
  /* ① 앱 문서 자신을 다시 연다 — Streamlit Cloud의 sandbox iframe에서도 허용되는 이동 */
  try { location.href = state.saveUrl; return true; } catch (e) {}
  /* ② 앱이 최상위로 열린 환경(로컬 실행·다른 호스트)이면 최상위 이동도 시도한다 */
  try { if (window.top && window.top !== window) { window.top.location.href = state.saveUrl; return true; } } catch (e) {}
  try { window.parent.location.href = state.saveUrl; return true; } catch (e) {}
  showSaveWait(true);
  return false;
}
/* 이동이 늦거나 막혔을 때 — 8초 뒤 안내, 15초 뒤 다시 시도/GPX 내려받기 버튼 */
function armSaveWatch(){
  if (state.saveTimer) clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(function(){
    state.saveTimer = null;
    if (state.screen !== 'saving') return;
    showSaveWait(false);
    state.saveTimer = setTimeout(function(){
      state.saveTimer = null;
      if (state.screen === 'saving') showSaveWait(true);
    }, 7000);
  }, 8000);
}
function showSaveWait(stuck){
  var box = el('savewait'), msg = el('savewaitmsg'), tip = el('savetip');
  if (tip) {
    tip.textContent = stuck
      ? '화면 이동이 막혔어요. 기록은 지워지지 않고 휴대폰에 임시 저장돼 있어요.'
      : '앱을 다시 여는 중이에요. 기다려도 안 되면 아래 버튼을 눌러 주세요.';
  }
  if (box) { box.style.display = 'flex'; box.setAttribute('data-shown', '1'); }
  if (msg) msg.textContent = stuck
    ? '저장 화면으로 넘어가지 못했어요. 아래에서 다시 시도하거나 GPX로 내려받아 두세요.'
    : '연결이 평소보다 느려요. 조금만 더 기다려 주세요.';
}
/* 저장이 오래 막혔 때의 마지막 대피름 — 지금까지 측정한 좌표를 GPX 1.1 파일로 내려받는다
   (러닝 탭 ➕ 기록에서 GPX 업로드로 그대로 저장할 수 있다) */
function downloadGpx(){
  var pts = state.points || [];
  if (pts.length < 2) { toast('내려받을 좌표가 없어요.'); return false; }
  var head = '<?xml version="1.0" encoding="UTF-8"?>\n' +
    '<gpx version="1.1" creator="RunEveryDay" xmlns="http://www.topografix.com/GPX/1/1">\n' +
    '<trk><name>실시간 측정</name><trkseg>\n';
  var body = '';
  for (var i = 0; i < pts.length; i++) {
    var p = pts[i];
    var when = '';
    try { when = '<time>' + new Date(state.startedMs + p.t * 1000).toISOString() + '</time>'; } catch (e) {}
    body += '<trkpt lat="' + Number(p.la).toFixed(6) + '" lon="' + Number(p.lo).toFixed(6) + '">' + when + '</trkpt>\n';
  }
  var xml = head + body + '</trkseg></trk></gpx>\n';
  try {
    var blob = new Blob([xml], {type: 'application/gpx+xml'});
    var url = (P.URL || URL).createObjectURL(blob);
    var a = D.createElement('a');
    var dn = new Date(), dj = dn.getFullYear() + '-' + ('0' + (dn.getMonth() + 1)).slice(-2) + '-' + ('0' + dn.getDate()).slice(-2);
    a.href = url; a.download = 'runeveryday-gps-' + dj + '.gpx';
    a.style.display = 'none';
    (D.body || D.documentElement).appendChild(a);
    a.click();
    setTimeout(function(){ try { a.parentNode.removeChild(a); (P.URL || URL).revokeObjectURL(url); } catch (e) {} }, 4000);
    toast('GPX 파일로 내려받았어요. ➕ 기록에서 올리면 그대로 저장돼요.');
    return true;
  } catch (e) {
    toast('이 브라우저에서는 GPX 내려받기를 지원하지 않아요.');
    return false;
  }
}
function discard(){
  if (!state.discardArmed) {
    state.discardArmed = Date.now();
    var b = q('[data-act="discard"]');
    if (b) b.textContent = '⚠️ 한 번 더 누르면 지워져요';
    setTimeout(function(){
      if (Date.now() - state.discardArmed > 4000) {
        state.discardArmed = 0;
        var bb = q('[data-act="discard"]');
        if (bb) bb.textContent = '버리기';
      }
    }, 4200);
    return;
  }
  lsDel();
  state.discardArmed = 0;
  replayCancel();
  forceClose();
}

/* ---------- 잠금(2초 길게 눌러 해제) ---------- */
function holdStart(ev){
  if (state.holdTimer) return;
  if (ev && ev.preventDefault) ev.preventDefault();
  var started = Date.now();
  var fill = el('holdfill');
  state.holdTimer = setInterval(function(){
    var p = Math.min(1, (Date.now() - started) / 2000);
    if (fill) fill.style.width = (p * 100) + '%';
    if (p >= 1) { holdStop(); setScreen('run'); if (el('holdfill')) el('holdfill').style.width = '0'; }
  }, 40);
}
function holdStop(){
  if (state.holdTimer) { clearInterval(state.holdTimer); state.holdTimer = null; }
  var fill = el('holdfill');
  if (fill) fill.style.width = '0';
}

/* ---------- 이벤트 ---------- */
function onClick(ev){
  var t = ev.target;
  var btn = t && t.closest ? t.closest('[data-act]') : null;
  if (!btn) return;
  var act = btn.getAttribute('data-act');
  if (act === 'close') { hide(); return; }
  if (act === 'start') { begin(false); return; }
  if (act === 'resume') { resumeDraft(); return; }
  if (act === 'draftsave') { draftSaveNow(); return; }
  if (act === 'draftdrop') { lsDel(); showDraft(null); return; }
  if (act === 'lock') { paint(); var tt = el('toast'); if (tt) tt.style.display = 'none';
                        setScreen('lock'); return; }
  if (act === 'guide') { toggleGuide(); return; }
  if (act === 'stop') { finish(); return; }
  if (act === 'replaytoggle') { if (state.replay) state.replay.toggle(); return; }
  if (act === 'replayrestart') { if (state.replay) state.replay.restart(); return; }
  if (act === 'replayspeed') { if (state.replay) state.replay.cycleSpeed(); return; }
  if (act === 'replaysave') { if (state.replay) state.replay.startRecording(); return; }
  if (act === 'more') { more(); return; }
  if (act === 'save') { save(); return; }
  if (act === 'saveretry') { showSaveWait(false); goSave(); return; }
  if (act === 'savegpx') { downloadGpx(); return; }
  if (act === 'discard') { discard(); return; }
}
function onHoldDown(ev){
  if (ev && ev.currentTarget && ev.currentTarget.setPointerCapture && ev.pointerId !== undefined) {
    try { ev.currentTarget.setPointerCapture(ev.pointerId); } catch (e) {}
  }
  holdStart(ev);
}

var draftCache = null;
function showDraft(d){
  draftCache = d;
  var box = el('draft');
  if (!box) return;
  if (!d) { box.style.display = 'none'; return; }
  box.style.display = 'flex';
  var v = el('draftv');
  if (v) {
    var km = ((d.dm || 0) / 1000).toFixed(2);
    v.textContent = '달린 거리 ' + km + 'km · ' + fmtTime((d.el || 0) * 1000) + ' (최근 ' + Math.round((Date.now() - d.at) / 60000) + '분 전까지)';
  }
  var note = el('draftnote');
  if (note) {
    if (d.savedAt) {
      note.textContent = '※ 예전에 저장을 시도한 기록이에요. [나의 기록]에 없다면 [여기서 저장]으로 다시 저장해 주세요.';
      note.style.display = 'block';
    } else {
      note.style.display = 'none';
    }
  }
}
function resumeDraft(){
  if (!draftCache) return;
  var d = draftCache;
  state.points = (d.pts || []).map(function(p){ return {la:p[0], lo:p[1], t:p[2], acc:null}; });
  state.distanceM = d.dm || 0;
  state.spikes = d.sp || 0;
  state.dropped = d.dr || 0;
  state.startedMs = Date.now() - (d.el || 0) * 1000;
  state.pausedMs = 0;
  showDraft(null);
  begin(true);
}
function draftSaveNow(){
  if (!draftCache) return;
  var d = draftCache;
  var km = (d.dm || 0) / 1000;
  var ms = (d.el || 0) * 1000;
  var pace = km > 0.01 ? (ms / 1000) / km : null;
  if (d.pts && d.pts.length) {
    state.points = d.pts.map(function(p){ return {la:p[0], lo:p[1], t:p[2], acc:null}; });
  }
  state.distanceM = d.dm || 0;
  /* 임시 기록은 시작 시각(at)을 절대값으로 갖고 있다 — 저장하면 그 시각으로 기록된다
     (새로고침 뒤 '여기서 저장'해도 뛴 시간대가 그대로 남게) */
  state.startedMs = (d.at && isFinite(d.at) && d.at > 0) ? Math.round(d.at) : (Date.now() - ms);
  state.pausedMs = 0;
  state.frozenMs = ms;
  if (el('dkm')) el('dkm').textContent = km.toFixed(2);
  if (el('dtime')) el('dtime').textContent = fmtTime(ms);
  if (el('dpace')) el('dpace').textContent = fmtPace(pace);
  setScreen('done');
  mountReplay();
}

function onVis(){
  if (!state.running) return;
  if (D.visibilityState === 'visible') {
    if (state.hiddenAt && Date.now() - state.hiddenAt > 20000) {
      toast('화면을 벗어난 동안 GPS가 멈춰 거리가 조금 빠졌을 수 있어요.');
    }
    state.hiddenAt = 0;
    requestWake();
  } else {
    state.hiddenAt = Date.now();
    saveDraft();
  }
}

/* ---------- DOM 생성 ---------- */
function buildStyle(){
  styleEl = D.createElement('style');
  styleEl.id = 'sj-live-style';
  styleEl.textContent = CONF.css;
  (D.head || D.documentElement).appendChild(styleEl);
}
function buildRoot(){
  root = D.createElement('div');
  root.id = 'sj-live-root';
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-label', '실시간 러닝 측정');
  root.innerHTML = TPL;
  (D.body || D.documentElement).appendChild(root);
  root.addEventListener('click', onClick, true);
  var hold = q('[data-act="hold"]');
  if (hold) {
    hold.addEventListener('pointerdown', onHoldDown);
    ['pointerup', 'pointercancel', 'pointerleave'].forEach(function(name){
      hold.addEventListener(name, holdStop);
    });
    hold.addEventListener('contextmenu', function(e){ e.preventDefault(); });
  }
  D.addEventListener('visibilitychange', onVis);
  var courseInput = el('course');
  if (courseInput) courseInput.addEventListener('input', function(){
    if (state.replay) {
      try { state.replay.setMeta({course: String(courseInput.value || '').trim() || '실시간 측정'}); } catch (e) {}
    }
  });
  loadLeaflet();
}
function hide(){
  replayCancel();
  if (root) root.style.display = 'none';
  if (!state.running) { stopWatch(); releaseWake(); }
  if (typeof P.__sjLiveHidden === 'function') P.__sjLiveHidden();
}
function ensure(){
  if (!root) return;
  if (!root.parentNode) (D.body || D.documentElement).appendChild(root);
}
function forceClose(){
  if (root && root.parentNode) root.parentNode.removeChild(root);
  root = null;
}
function destroy(){
  state.running = false;
  stopWatch();
  releaseWake();
  if (state.timer) { clearInterval(state.timer); state.timer = null; }
  holdStop();
  replayCancel();
  if (state.replay) { try { state.replay.dispose(); } catch (e) {} state.replay = null; }
  D.removeEventListener('visibilitychange', onVis);
  if (map) { try { map.remove(); } catch (e) {} }
  map = null; mapOk = false; meMarker = null; accCircle = null; trackLine = null;
  forceClose();
  if (styleEl && styleEl.parentNode) styleEl.parentNode.removeChild(styleEl);
  styleEl = null;
  try { delete P[KEY]; } catch (e) { P[KEY] = null; }
}

buildStyle();
buildRoot();
showDraft(loadDraft());
P[KEY] = {version:CONF.v, nonce:CONF.nonce, ensure:ensure, destroy:destroy, state:state};
"""

_PANEL_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8">
<style>html,body{margin:0;padding:0;background:transparent;overflow:hidden;}</style></head>
<body>
<script>
(function(){
  var CONF = __CONF__;
  var TPL = __TPL__;
  var CODE = __CODE__;
  function boot(){
    var P = window.parent;
    if (!P || P === window || !P.document) return false;
    try {
      if (!P.__sjLiveRun || P.__sjLiveRun.version !== CONF.v || P.__sjLiveRun.nonce !== CONF.nonce) {
        var fn = new P.Function('CONF', 'TPL', CODE);
        fn(CONF, TPL);
      } else if (P.__sjLiveRun.ensure) {
        P.__sjLiveRun.ensure();
      }
      return true;
    } catch (e) { return false; }
  }
  boot();
})();
</script>
</body></html>"""


def panel_html(user: dict, nonce: int) -> str:
    """부모 문서에 실시간 측정 오버레이를 심는 컴포넌트 HTML(테스트에서도 이 함수로 검사)."""
    conf = {
        "v": LIVE_VERSION,
        "nonce": int(nonce),
        "css": _CSS,
        "draftKey": draft_key(user),
        "draftTtl": DRAFT_TTL_SEC,
        "accGood": ACC_GOOD_M,
        "accMax": ACC_MAX_M,
        "leafletCss": LEAFLET_CSS_URL,
        "leafletJs": LEAFLET_JS_URL,
        "tileUrl": TILE_URL,
        "tileAttr": TILE_ATTR,
        "spikeMax": SPIKE_MAX_KMH,
        "minStep": MIN_STEP_M,
        "resetAfter": SPIKE_RESET_AFTER,
        "maxPoints": MAX_ROUTE_POINTS,
        "chunk": PARAM_CHUNK,
        "maxUrl": MAX_URL_LEN,
        "pCount": PARAM_COUNT,
        "pPrefix": PARAM_PREFIX,
        "pCourse": PARAM_COURSE,
        "pShare": PARAM_SHARE,
        "pPublic": PARAM_PUBLIC,
        "replayJs": replay.REPLAY_JS,
    }
    return (_PANEL_HTML
            .replace("__CONF__", json.dumps(conf, ensure_ascii=False))
            .replace("__TPL__", json.dumps(_TPL, ensure_ascii=False))
            .replace("__CODE__", json.dumps(_CONTROLLER, ensure_ascii=False)))


def draft_key(user: dict) -> str:
    return f"{DRAFT_KEY_BASE}_{user.get('id', 'anon')}"


def clear_draft_html(user: dict) -> str:
    """저장을 마치고 돌아왔을 때 브라우저의 임시 저장을 지우는 작은 스크립트."""
    key = json.dumps(draft_key(user))
    return ("<!DOCTYPE html><html><head><meta charset='utf-8'></head><body><script>"
            "(function(){try{window.parent.localStorage.removeItem(" + key + ");}catch(e){}})();"
            "</script></body></html>")


# =============================================================================
# 4) Streamlit 연결 — 화면 부착 · 측정 결과 저장
# =============================================================================
def mount_panel(user: dict, nonce: int) -> None:
    """실시간 측정 오버레이를 부모 문서에 심는다(iframe 자체는 높이 0)."""
    components.html(panel_html(user, nonce), height=0, scrolling=False)


def clear_draft(user: dict) -> None:
    try:
        components.html(clear_draft_html(user), height=0, scrolling=False)
    except Exception:
        pass


def handle_return(user: dict) -> bool:
    """URL에 실려 돌아온 실시간 측정 결과를 저장하고 러닝 화면으로 보낸다.

    새로고침·다른 앱에서 돌아왔을 때 app.py가 가장 먼저 부른다(페이지와 무관하게 처리).
    한 번 처리하면 URL의 측정 값(lrn·lr0..·lrc·lrs·lrp)을 지워 같은 기록이 두 번 저장되지 않게 한다.
    """
    try:
        params = st.query_params
    except Exception:
        return False
    from utils.flash import flash  # 순환 import 방지
    payload = pending_from_query(params)
    if not payload:
        # lrn이 실려 왔는데 읽지 못한 경우(URL이 잘리거나 형식이 깨짐) — 조용히 넘기지 않고 알려 준다.
        # 임시(localStorage) 기록은 건드리지 않았으므로 러닝 탭에서 다시 저장할 수 있다.
        if _param_present(params, PARAM_COUNT):
            for key in _param_keys() + [f"{PARAM_PREFIX}{i}" for i in range(200)]:
                try:
                    if key in st.query_params:
                        del st.query_params[key]
                except Exception:
                    pass
            flash("실시간 측정 결과를 읽지 못했어요. 러닝 탭의 '이어서 측정할 기록'에서 다시 저장해 주세요.",
                  "error")
        return False
    # 측정 값만 지운다(다른 쿼리 파라미터는 그대로 둔다) — 같은 기록이 두 번 저장되지 않게
    for key in _param_keys() + [f"{PARAM_PREFIX}{i}" for i in range(200)]:
        try:
            if key in st.query_params:
                del st.query_params[key]
        except Exception:
            pass
    ok, msg, rid = save_payload(user, payload)
    st.session_state["page"] = "runs"
    st.session_state["live_run_panel"] = False
    if ok:
        st.session_state["last_run_id"] = rid
        # 서버 저장이 확인된 뒤에만 브라우저의 임시 기록을 지운다(그 전에는 절대 건드리지 않는다)
        clear_draft(user)
    flash(msg + (" · 실시간 측정 기록으로 저장했어요" if ok else ""), "success" if ok else "error")
    return True
