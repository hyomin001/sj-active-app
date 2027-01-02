# -*- coding: utf-8 -*-
"""경로 리플레이 엔진 (v3.4.0 → v3.4.1) — 뛴 경로를 HTML5 Canvas로 쭈우우욱 그려 주고 동영상으로 저장한다.

한 곳(`REPLAY_JS`)에서 만든 캔버스 엔진을 두 화면이 같이 쓴다.
  · 실시간 측정 종료 화면(`utils/liverun.py`의 완료 화면) — 종료하자마자 자동 재생(autoplay)
  · 저장된 러닝 기록(`views/runs.py`의 `🎬 경로 리플레이`) — 접이식 카드에서 다시 보기·영상 저장

기능 (100% 브라우저 안에서 동작, 서버·유료 API 없음)
  · 다크 매트(#0A0D0E) + 네온 볼트(#B6FF3B) — 좌표 그리드, 옅은 전체 경로 가이드, 진행률만큼 그려지는 볼트 선
  · 출발(S)·도착(F) 핀, 발광하는 러너 점, 상단 RUNEVERYDAY 워터마크·날짜·코스명·진행률
  · 하단 HUD — 누적 거리(km) · 경과 시간(mm:ss) · 평균/구간 페이스('/km), 진행 바(스크러버: 끌어서 이동)
  · ▶ 재생 / ⏸ 일시정지 · 🔁 처음부터 · 1x/2x 배속 · 🎬 영상으로 저장(canvas.captureStream + MediaRecorder)

동영상 저장
  · 30fps `canvas.captureStream(30)` → `MediaRecorder`, 포맷은 브라우저가 지원하는 것 자동 선택
    (`video/mp4` 우선 → `video/webm;codecs=vp9` → `video/webm;codecs=vp8` → `video/webm`)
  · v3.4.1: `rec.start()`(timeslice 없음) + 4Mbps — 조각 헤더 꼬임·모바일 인코더 부담을 줄인다
  · v3.4.1: 녹화가 끝나면 브라우저 안에서(서버·외부 라이브러리 없이) Blob의 컨테이너를 다시 쓴다
    - MP4 fMP4(moof/mdat 여러 개) → 표준 flat(non-fragmented) MP4 (샘플 표 stbl 재구성, mvhd/tkhd/mdhd 재계산)
    - 이미 flat인 MP4 → mvhd/tkhd/mdhd/mehd duration을 실제 경과 시간으로 보정
    - WebM → EBML Segment/Info/Duration을 유지·갱신(없으면 삽입 + SeekHead/Cues 위치 보정)
    → Android 갤러리·MediaStore가 영상 길이를 00:03처럼 짧게 오인하던 문제 해결
  · 저장을 누르면 처음부터 1회(약 7.5초: 7초 완주 + 0.5초 도착 프레임 유지) 완주를 녹화하고
    `runeveryday_YYYYMMDD_X.XXkm.(mp4|webm)`로 내려받는다
  · 미지원 브라우저에서는 에러 없이 화면 녹화를 안내한다
  · 캔버스에는 외부 이미지(지도 타일)를 전혀 그리지 않는다 → 캔버스가 외부 출처로 오염(taint)되지 않아
    `captureStream`이 어떤 브라우저에서도 깨지지 않는다. 배경은 벡터 그리드로 직접 그린다.

이 파일은 Streamlit·DB에 의존하지 않는 순수 모듈이다(테스트에서 그대로 import).
"""
from __future__ import annotations

import datetime as dt
import json
import math

# ---- 캔버스 규격(고정 버퍼 — 녹화 결과물 크기도 항상 같다) ----
REPLAY_W = 720
REPLAY_H = 720
REPLAY_FPS = 30
REPLAY_DURATION_MS = 7000      # 1x 재생 1회 완주 시간(6~8초 범위)
REPLAY_HOLD_MS = 500           # 도착 프레임을 잠깐 붙잡아 두는 시간(녹화 끝부분)
REPLAY_SPEEDS = (1, 2)
REPLAY_MAX_POINTS = 900
DEFAULT_EMBED_HEIGHT = 520     # components.html에 넣을 때 권장 높이

# ---- 디자인 토큰 ----
COLOR_MATTE = "#0A0D0E"
COLOR_VOLT = "#B6FF3B"
WATERMARK = "RUNEVERYDAY"

# ---- 브라우저가 고르는 녹화 포맷 순서 (앞이 우선) ----
MIME_CANDIDATES = (
    "video/mp4",
    "video/webm;codecs=vp9",
    "video/webm;codecs=vp8",
    "video/webm",
)

TOO_SHORT_MESSAGE = "경로가 너무 짧아 리플레이를 생략했어요. (GPS 좌표 2개 이상 필요)"
UNSUPPORTED_MESSAGE = "이 브라우저는 영상 저장을 지원하지 않아요. 휴대폰 화면 녹화(화면 기록)로 저장해 주세요."


# =============================================================================
# 1) 순수 파이썬 도우미 (테스트 대상)
# =============================================================================
def haversine_m(lat1, lon1, lat2, lon2) -> float:
    """두 좌표의 거리(미터)."""
    r = 6371000.0
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dphi = p2 - p1
    dlam = math.radians(float(lon2) - float(lon1))
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlam / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def normalize_points(points, max_points: int = REPLAY_MAX_POINTS) -> list[list]:
    """좌표 목록([[lat, lon] 또는 [lat, lon, t], ...])을 다듬는다.

    · 위도/경도 범위를 벗어나거나 숫자가 아닌 점은 버린다
    · t(초)는 있으면 살리고 없으면 None (저장된 기록은 시각이 없다 → 거리 비례 시간으로 재생)
    · 점이 너무 많으면 고르게 솎아 낸다(첫 점·마지막 점은 반드시 남긴다)
    """
    out: list[list] = []
    for p in points or []:
        try:
            lat, lon = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        t = None
        if len(p) > 2 and p[2] is not None:
            try:
                tv = float(p[2])
                if math.isfinite(tv):
                    t = round(tv, 1)
            except (TypeError, ValueError):
                t = None
        out.append([round(lat, 6), round(lon, 6), t])
    max_points = max(2, int(max_points or 2))
    if len(out) <= max_points:
        return out
    step = (len(out) - 1) / float(max_points - 1)
    idx = [int(round(i * step)) for i in range(max_points)]
    dec = [out[i] for i in idx]
    dec[0], dec[-1] = out[0], out[-1]
    return dec


def cumulative_distances_m(points) -> list[float]:
    """점 목록 → 각 점까지의 누적 거리(미터) 목록. 점이 없으면 빈 목록."""
    pts = normalize_points(points)
    cum: list[float] = []
    total = 0.0
    for i, p in enumerate(pts):
        if i:
            total += haversine_m(pts[i - 1][0], pts[i - 1][1], p[0], p[1])
        cum.append(round(total, 2))
    return cum


def total_distance_m(points) -> float:
    cum = cumulative_distances_m(points)
    return cum[-1] if cum else 0.0


def format_pace(sec) -> str:
    """페이스(초/km) → '5'12\"'. 값이 없으면 '--'--\"'."""
    try:
        sec = float(sec)
    except (TypeError, ValueError):
        return "--'--\""
    if not math.isfinite(sec) or sec <= 0:
        return "--'--\""
    sec = int(round(sec))
    m, s = divmod(sec, 60)
    return f"{m}'{s:02d}\""


def format_clock(sec) -> str:
    """경과 시간(초) → 'mm:ss' (1시간 넘으면 'h:mm:ss')."""
    try:
        sec = int(max(0, float(sec)))
    except (TypeError, ValueError):
        sec = 0
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def date_digits(date_str) -> str:
    """'2027-01-01' · '2027-01-01T07:30' 등 → '20270101'. 없으면 오늘 날짜."""
    digits = "".join(ch for ch in str(date_str or "") if ch.isdigit())
    if len(digits) >= 8:
        return digits[:8]
    return dt.date.today().strftime("%Y%m%d")


def ext_for_mime(mime) -> str:
    """녹화 MIME → 파일 확장자. mp4가 들어 있으면 mp4, 아니면 webm."""
    return "mp4" if "mp4" in str(mime or "").lower() else "webm"


def replay_filename(date_str, distance_km, ext: str = "webm") -> str:
    """저장 파일 이름 — runeveryday_YYYYMMDD_X.XXkm.(mp4|webm)."""
    d = date_digits(date_str)
    try:
        km = float(distance_km or 0)
    except (TypeError, ValueError):
        km = 0.0
    if not math.isfinite(km) or km < 0:
        km = 0.0
    ext = "mp4" if str(ext or "").lower().lstrip(".") == "mp4" else "webm"
    return f"runeveryday_{d}_{km:.2f}km.{ext}"


def pick_mime(supported) -> str:
    """브라우저가 지원한다고 알려 준 포맷(isTypeSupported) 중 가장 앞선 후보. 없으면 ''."""
    for mime in MIME_CANDIDATES:
        try:
            if supported(mime):
                return mime
        except Exception:
            continue
    return ""


def build_replay_data(points, *, distance_km=0.0, duration_sec=0, date_str="", course="",
                      autoplay: bool = False) -> dict:
    """캔버스 엔진에 넘길 설정 dict(JSON으로 JS에 그대로 전달)."""
    pts = normalize_points(points)
    try:
        km = float(distance_km or 0)
    except (TypeError, ValueError):
        km = 0.0
    if not math.isfinite(km) or km < 0:
        km = 0.0
    try:
        dur = max(0.0, float(duration_sec or 0))
    except (TypeError, ValueError):
        dur = 0.0
    return {
        "points": pts,
        "distanceM": round(km * 1000.0, 1),
        "durationSec": round(dur, 1),
        "date": str(date_str or "")[:10],
        "course": str(course or "").strip()[:40],
        "autoplay": bool(autoplay),
        "durationMs": REPLAY_DURATION_MS,
    }


def replay_ready(points) -> bool:
    """리플레이를 그릴 수 있는지(유효한 좌표 2개 이상)."""
    return len(normalize_points(points)) >= 2


# =============================================================================
# 2) 캔버스 엔진 JavaScript (브라우저에서 실행) — liverun.py · replay_html 공용
#    `new Function(REPLAY_JS)()` 또는 `(function(){ REPLAY_JS })()` 로 감싸 호출하면
#    {mount, formatPace, ...} API를 돌려준다.
# =============================================================================
REPLAY_JS = r"""
var DW = 720, DH = 720, FPS = 30;
var DURATION_MS = 7000, HOLD_MS = 500, MAX_PTS = 900;
var VOLT = '#B6FF3B', MATTE = '#0A0D0E', INK = '#F2F5EF', MUTE = '#8A99A0';
var FONT = '"Pretendard","Noto Sans KR","Noto Sans CJK KR","Malgun Gothic",-apple-system,BlinkMacSystemFont,sans-serif';
var MIME_CANDIDATES = ['video/mp4', 'video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'];
var PAD_L = 58, PAD_R = 58, PAD_T = 118, PAD_B = 206;
var WATERMARK = 'RUNEVERYDAY';

function p2(n){ return (n < 10 ? '0' : '') + n; }
function fmtPace(sec){
  if (!sec || !isFinite(sec) || sec <= 0) return "--'--\"";
  var m = Math.floor(sec / 60), s = Math.round(sec % 60);
  if (s === 60) { m += 1; s = 0; }
  return m + "'" + p2(s) + '"';
}
function fmtClock(sec){
  sec = Math.max(0, Math.floor(sec || 0));
  var h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? (h + ':' + p2(m) + ':' + p2(s)) : (p2(m) + ':' + p2(s));
}
function hav(la1, lo1, la2, lo2){
  var R = 6371000, r = Math.PI / 180;
  var dLa = (la2 - la1) * r, dLo = (lo2 - lo1) * r;
  var a = Math.sin(dLa / 2) * Math.sin(dLa / 2) +
          Math.cos(la1 * r) * Math.cos(la2 * r) * Math.sin(dLo / 2) * Math.sin(dLo / 2);
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
}
function nowMs(){
  try { return (window.performance && window.performance.now) ? window.performance.now() : Date.now(); }
  catch (e) { return Date.now(); }
}
function pickMime(){
  try {
    if (typeof window.MediaRecorder === 'undefined' || typeof window.MediaRecorder.isTypeSupported !== 'function') return '';
    for (var i = 0; i < MIME_CANDIDATES.length; i++) {
      try { if (window.MediaRecorder.isTypeSupported(MIME_CANDIDATES[i])) return MIME_CANDIDATES[i]; } catch (e) {}
    }
  } catch (e) {}
  return '';
}
function extOf(mime){ return /mp4/i.test(String(mime || '')) ? 'mp4' : 'webm'; }
function replayName(date, kmv, ext){
  var d = String(date || '').replace(/[^0-9]/g, '');
  if (d.length >= 8) d = d.slice(0, 8);
  else { var n = new Date(); d = '' + n.getFullYear() + p2(n.getMonth() + 1) + p2(n.getDate()); }
  return 'runeveryday_' + d + '_' + (kmv > 0 ? kmv : 0).toFixed(2) + 'km.' + ext;
}

function cleanPoints(raw){
  var out = [];
  if (!raw || !raw.length) return out;
  for (var i = 0; i < raw.length; i++) {
    var p = raw[i]; if (!p) continue;
    var la = Number(p[0]), lo = Number(p[1]);
    if (!isFinite(la) || !isFinite(lo) || la < -90 || la > 90 || lo < -180 || lo > 180) continue;
    var t = null;
    if (p.length > 2 && p[2] !== null && p[2] !== undefined && p[2] !== '' && isFinite(Number(p[2]))) t = Number(p[2]);
    out.push([la, lo, t]);
  }
  if (out.length > MAX_PTS) {
    var dec = [], step = (out.length - 1) / (MAX_PTS - 1);
    for (var k = 0; k < MAX_PTS; k++) dec.push(out[Math.round(k * step)]);
    dec[0] = out[0]; dec[dec.length - 1] = out[out.length - 1];
    return dec;
  }
  return out;
}

function buildGeo(pts){
  var n = pts.length, cum = [0], total = 0, i;
  for (i = 1; i < n; i++) total += hav(pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]);
  for (i = 1; i < n; i++) cum.push((i === n - 1) ? total : cum[i - 1] + hav(pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]));
  var la0 = 0, lo0 = 0;
  for (i = 0; i < n; i++) { la0 += pts[i][0]; lo0 += pts[i][1]; }
  la0 /= n; lo0 /= n;
  var cosl = Math.max(0.2, Math.cos(la0 * Math.PI / 180));
  var mx = [], my = [], minx = 1e18, maxx = -1e18, miny = 1e18, maxy = -1e18;
  for (i = 0; i < n; i++) {
    var x = (pts[i][1] - lo0) * 111320 * cosl;
    var y = -(pts[i][0] - la0) * 110540;
    mx.push(x); my.push(y);
    if (x < minx) minx = x; if (x > maxx) maxx = x;
    if (y < miny) miny = y; if (y > maxy) maxy = y;
  }
  var spanX = Math.max(maxx - minx, 25), spanY = Math.max(maxy - miny, 25);
  var areaW = DW - PAD_L - PAD_R, areaH = DH - PAD_T - PAD_B;
  var scale = Math.min(areaW / spanX, areaH / spanY);
  var cx = PAD_L + areaW / 2, cy = PAD_T + areaH / 2;
  var midx = (minx + maxx) / 2, midy = (miny + maxy) / 2;
  var px = [], py = [];
  for (i = 0; i < n; i++) { px.push(cx + (mx[i] - midx) * scale); py.push(cy + (my[i] - midy) * scale); }
  var hasTime = true, t0 = pts[0][2], tEnd = pts[n - 1][2];
  for (i = 0; i < n; i++) {
    if (pts[i][2] === null || !isFinite(pts[i][2])) { hasTime = false; break; }
    if (i && pts[i][2] < pts[i - 1][2] - 0.001) { hasTime = false; break; }
  }
  if (!hasTime || !(tEnd > t0 + 0.2)) hasTime = false;
  return {n: n, cum: cum, total: total, px: px, py: py, hasTime: hasTime, t0: t0, tEnd: tEnd};
}

function locate(geo, p){
  p = Math.max(0, Math.min(1, p));
  if (geo.n < 2 || geo.total <= 0) return {x: geo.px[0], y: geo.py[0], idx: 0, f: 0};
  var target = p * geo.total;
  var lo = 0, hi = geo.n - 1;
  while (lo < hi - 1) { var mid = (lo + hi) >> 1; if (geo.cum[mid] <= target) lo = mid; else hi = mid; }
  var seg = geo.cum[hi] - geo.cum[lo];
  var f = seg > 0 ? (target - geo.cum[lo]) / seg : 0;
  f = Math.max(0, Math.min(1, f));
  return {x: geo.px[lo] + (geo.px[hi] - geo.px[lo]) * f, y: geo.py[lo] + (geo.py[hi] - geo.py[lo]) * f, idx: lo, f: f};
}

function roundRect(c, x, y, w, h, r){
  r = Math.min(r, w / 2, h / 2);
  c.beginPath();
  c.moveTo(x + r, y);
  c.lineTo(x + w - r, y); c.arcTo(x + w, y, x + w, y + r, r);
  c.lineTo(x + w, y + h - r); c.arcTo(x + w, y + h, x + w - r, y + h, r);
  c.lineTo(x + r, y + h); c.arcTo(x, y + h, x, y + h - r, r);
  c.lineTo(x, y + r); c.arcTo(x, y, x + r, y, r);
  c.closePath();
}

function fitText(c, text, maxW){
  text = String(text || '');
  if (c.measureText(text).width <= maxW) return text;
  var cut = text;
  while (cut.length > 1 && c.measureText(cut + '…').width > maxW) cut = cut.slice(0, -1);
  return cut + '…';
}

  /* ---------- v3.4.1 녹화 파일 duration 보정 (MP4 · WebM, 100% 브라우저 JS) ----------
     Android Chrome의 MediaRecorder(video/mp4)는 fragmented MP4(fMP4)로 떨어지고
     mvhd/tkhd/mdhd/mehd의 duration이 비거나 일부 조각 길이만 적혀, 갤러리 선택 화면이
     영상을 00:03처럼 짧게(또는 재생 불가) 오인하는 일이 있다. 녹화가 끝나면 Blob을
     메모리에서 다시 써서
       · fMP4(moof/mdat 여러 개) → 표준 flat(non-fragmented) MP4 (stbl 샘플 표 재구성)
       · 이미 flat인 MP4 → mvhd/tkhd/mdhd/mehd duration을 실제 경과 시간 기준으로 보정
       · WebM → Segment/Info/Duration(EBML) 유지·갱신(없으면 삽입)
     서버·외부 라이브러리 없이 브라우저 안에서만 처리한다. */
  function be32(b, i){ return ((b[i] << 24) | (b[i + 1] << 16) | (b[i + 2] << 8) | b[i + 3]) >>> 0; }
  function be32s(b, i){ var v = be32(b, i); return v > 0x7FFFFFFF ? v - 4294967296 : v; }
  function be64(b, i){ return be32(b, i) * 4294967296 + be32(b, i + 4); }
  function putU32(b, i, v){ b[i] = (v >>> 24) & 255; b[i + 1] = (v >>> 16) & 255; b[i + 2] = (v >>> 8) & 255; b[i + 3] = v & 255; }
  function putU64(b, i, v){ var hi = Math.floor(v / 4294967296), lo = v - hi * 4294967296; putU32(b, i, hi >>> 0); putU32(b, i + 4, lo >>> 0); }
  function cc4(b, i){ return String.fromCharCode(b[i], b[i + 1], b[i + 2], b[i + 3]); }
  function catBytes(parts){
    var n = 0, i, o = 0;
    for (i = 0; i < parts.length; i++) n += parts[i].length;
    var out = new Uint8Array(n);
    for (i = 0; i < parts.length; i++) { out.set(parts[i], o); o += parts[i].length; }
    return out;
  }
  function mkBox(type, parts){
    var body = catBytes(parts);
    var out = new Uint8Array(8 + body.length);
    putU32(out, 0, out.length);
    out[4] = type.charCodeAt(0); out[5] = type.charCodeAt(1); out[6] = type.charCodeAt(2); out[7] = type.charCodeAt(3);
    out.set(body, 8);
    return out;
  }
  function zbytes(n){ return new Uint8Array(n); }

  function mp4Boxes(b, start, end){
    var out = [], i = start;
    while (i + 8 <= end) {
      var size = be32(b, i), typ = cc4(b, i + 4), hdr = 8;
      if (size === 1) { if (i + 16 > end) break; size = be64(b, i + 8); hdr = 16; }
      else if (size === 0) size = end - i;
      if (size < hdr || i + size > end) break;
      out.push({type: typ, start: i, size: size, ds: i + hdr, de: i + size});
      i += size;
    }
    return out;
  }
  function mp4Find(boxes, type){ for (var i = 0; i < boxes.length; i++) if (boxes[i].type === type) return boxes[i]; return null; }
  function mp4All(boxes, type){ var o = []; for (var i = 0; i < boxes.length; i++) if (boxes[i].type === type) o.push(boxes[i]); return o; }
  function mp4Kids(b, box){ return mp4Boxes(b, box.ds, box.de); }
  function mp4Field(b, box){ /* mvhd · mdhd: timescale + duration */
    var v = b[box.ds], tsOff = box.ds + 4 + (v === 1 ? 16 : 8), duOff = tsOff + 4;
    return {v: v, tsOff: tsOff, duOff: duOff, timescale: be32(b, tsOff), duration: v === 1 ? be64(b, duOff) : be32(b, duOff)};
  }
  function mp4WriteDur(b, v, duOff, ticks){
    ticks = Math.max(0, Math.round(ticks || 0));
    if (v === 1) putU64(b, duOff, ticks); else putU32(b, duOff, Math.min(4294967295, ticks));
  }
  function mp4WriteField(b, f, ticks){ mp4WriteDur(b, f.v, f.duOff, ticks); }
  function mp4TkhdField(b, box){
    var v = b[box.ds], duOff = box.ds + (v === 1 ? 28 : 20), idOff = box.ds + (v === 1 ? 20 : 12);
    return {v: v, duOff: duOff, idOff: idOff, trackId: be32(b, idOff)};
  }
  function mp4ParseStts(b, stts){
    var n = be32(b, stts.ds + 4), ticks = 0, i;
    for (i = 0; i < n && stts.ds + 16 + i * 8 <= stts.de; i++) ticks += be32(b, stts.ds + 8 + i * 8) * be32(b, stts.ds + 12 + i * 8);
    return ticks;
  }
  function mp4Rebuild(b, kids, replaceMap, dropMap, extra){
    var parts = [], i, kb;
    for (i = 0; i < kids.length; i++) {
      kb = kids[i];
      if (dropMap && dropMap[kb.type]) continue;
      if (replaceMap && replaceMap[kb.type]) parts.push(replaceMap[kb.type]);
      else parts.push(b.subarray(kb.start, kb.de));
    }
    if (extra) for (i = 0; i < extra.length; i++) parts.push(extra[i]);
    return parts;
  }
  function mp4CopyBox(u8, box){
    return new Uint8Array(u8.subarray(box.start, box.de));
  }
  function mp4Rel(box){ return {ds: box.ds - box.start, de: box.de - box.start, start: 0, size: box.size, type: box.type}; }

  /* fMP4(moof 조각들) → 표준 flat MP4. 샘플 표(stts/stss/ctts/stsc/stsz/stco)를 새로 만든다. */
  function mp4Flatten(u8, elapsedMs){
    var top = mp4Boxes(u8, 0, u8.length);
    var moov = mp4Find(top, 'moov'), moofs = mp4All(top, 'moof');
    if (!moov || !moofs.length) return null;
    var mk = mp4Kids(u8, moov);
    var mvhd = mp4Find(mk, 'mvhd'), mvex = mp4Find(mk, 'mvex'), trak = mp4Find(mk, 'trak');
    if (!mvhd || !mvex || !trak || mp4All(mk, 'trak').length !== 1) return null;
    var tk = mp4Kids(u8, trak), tkhd = mp4Find(tk, 'tkhd'), mdia = mp4Find(tk, 'mdia');
    if (!tkhd || !mdia) return null;
    var dk = mp4Kids(u8, mdia), mdhd = mp4Find(dk, 'mdhd'), minf = mp4Find(dk, 'minf');
    if (!mdhd || !minf) return null;
    var nk = mp4Kids(u8, minf), stbl = mp4Find(nk, 'stbl');
    if (!stbl) return null;
    var sk = mp4Kids(u8, stbl), stsd = mp4Find(sk, 'stsd');
    if (!stsd) return null;
    var movieTs = mp4Field(u8, mvhd).timescale || 1000;
    var mediaTs = mp4Field(u8, mdhd).timescale || 1000;
    var trackId = mp4TkhdField(u8, tkhd).trackId;
    var trexDur = 0, trexSize = 0, trexFlags = 0, mi;
    var mvexKids = mp4Kids(u8, mvex);
    for (mi = 0; mi < mvexKids.length; mi++) {
      if (mvexKids[mi].type !== 'trex') continue;
      var trx = mvexKids[mi];
      if (be32(u8, trx.ds + 4) === trackId) {
        trexDur = be32(u8, trx.ds + 12); trexSize = be32(u8, trx.ds + 16); trexFlags = be32(u8, trx.ds + 20);
      }
    }
    var samples = [], sumDur = 0, tlStart = -1, tlEnd = 0, fi, ti, ri, k;
    for (fi = 0; fi < moofs.length; fi++) {
      var moof = moofs[fi], trafs = mp4All(mp4Kids(u8, moof), 'traf');
      for (ti = 0; ti < trafs.length; ti++) {
        var ck = mp4Kids(u8, trafs[ti]);
        var tfhd = mp4Find(ck, 'tfhd'), tfdt = mp4Find(ck, 'tfdt'), truns = mp4All(ck, 'trun');
        if (!tfhd || !truns.length) return null;
        var tf = be32(u8, tfhd.ds) & 0xFFFFFF, p = tfhd.ds + 4;
        if (be32(u8, p) !== trackId) return null;
        p += 4;
        var baseOff = moof.start;
        if (tf & 0x000001) { baseOff = be64(u8, p); p += 8; }
        if (tf & 0x000002) { p += 4; }
        var dDur = trexDur, dSize = trexSize, dFlags = trexFlags;
        if (tf & 0x000008) { dDur = be32(u8, p); p += 4; }
        if (tf & 0x000010) { dSize = be32(u8, p); p += 4; }
        if (tf & 0x000020) { dFlags = be32(u8, p); p += 4; }
        var tbase = 0, hasTfdt = false;
        if (tfdt) { hasTfdt = true; tbase = u8[tfdt.ds] === 1 ? be64(u8, tfdt.ds + 4) : be32(u8, tfdt.ds + 4); }
        var cursor = baseOff, trafDur = 0;
        for (ri = 0; ri < truns.length; ri++) {
          var run = truns[ri];
          var rv = u8[run.ds], rflags = be32(u8, run.ds) & 0xFFFFFF, q = run.ds + 4;
          if (q + 4 > run.de) return null;
          var cnt = be32(u8, q); q += 4;
          var dOff = null, firstFl = null;
          if (rflags & 0x000001) { if (q + 4 > run.de) return null; dOff = be32s(u8, q); q += 4; }
          if (rflags & 0x000004) { if (q + 4 > run.de) return null; firstFl = be32(u8, q); q += 4; }
          var runOff = (dOff === null) ? cursor : (baseOff + dOff);
          for (k = 0; k < cnt; k++) {
            var dur = dDur, sz = dSize, fl = dFlags, cto = 0;
            if (rflags & 0x000100) { dur = be32(u8, q); q += 4; }
            if (rflags & 0x000200) { sz = be32(u8, q); q += 4; }
            if (rflags & 0x000400) { fl = be32(u8, q); q += 4; }
            else if (k === 0 && firstFl !== null) fl = firstFl;
            if (rflags & 0x000800) { cto = be32(u8, q); q += 4; if (rv === 1 && cto > 0x7FFFFFFF) cto -= 4294967296; }
            if (q > run.de) return null;
            if (!(sz > 0) || runOff < 0 || runOff + sz > u8.length) return null;
            samples.push({off: runOff, size: sz, dur: dur, cto: cto, sync: ((fl & 0x00010000) === 0)});
            runOff += sz; trafDur += dur; sumDur += dur;
          }
          cursor = runOff;
        }
        if (hasTfdt) {
          if (tlStart < 0 || tbase < tlStart) tlStart = tbase;
          if (tbase + trafDur > tlEnd) tlEnd = tbase + trafDur;
        }
      }
    }
    if (!samples.length) return null;
    var totalDur = sumDur > 0 ? sumDur : ((tlStart >= 0 && tlEnd > tlStart) ? (tlEnd - tlStart) : 0);
    var durMs = totalDur > 0 ? (totalDur / mediaTs * 1000) : 0;
    var durOk = true, si;
    for (si = 0; si < samples.length; si++) if (!(samples[si].dur > 0)) { durOk = false; break; }
    /* 샘플 타임라인이 비었거나 실제 경과 시간과 크게 어긋나면 경과 시간(elapsedMs)을 기준으로 채운다 */
    if (!durOk || durMs <= 0 || (elapsedMs > 0 && (durMs < elapsedMs * 0.4 || durMs > elapsedMs * 2.5))) {
      if (elapsedMs > 0) {
        var each = Math.max(1, Math.round(elapsedMs / 1000 * mediaTs / samples.length));
        for (si = 0; si < samples.length; si++) samples[si].dur = each;
        totalDur = each * samples.length; durMs = totalDur / mediaTs * 1000;
      }
    }
    if (!(totalDur > 0)) return null;
    var durSec = totalDur / mediaTs;
    var i, j;

    /* stts — 샘플 지속 시간 런렝스 */
    var sttsRuns = [];
    for (i = 0; i < samples.length; i++) {
      var dv = samples[i].dur;
      if (sttsRuns.length && sttsRuns[sttsRuns.length - 1].delta === dv) sttsRuns[sttsRuns.length - 1].count++;
      else sttsRuns.push({count: 1, delta: dv});
    }
    var sttsPay = zbytes(8 + sttsRuns.length * 8);
    putU32(sttsPay, 4, sttsRuns.length);
    for (i = 0; i < sttsRuns.length; i++) { putU32(sttsPay, 8 + i * 8, sttsRuns[i].count); putU32(sttsPay, 12 + i * 8, sttsRuns[i].delta); }
    var sttsBox = mkBox('stts', [sttsPay]);

    /* stss — 키프레임(싱크 샘플) 목록. 전부 싱크면 상자 생략 */
    var syncList = [], allSync = true, anySync = false;
    for (i = 0; i < samples.length; i++) {
      if (samples[i].sync) { syncList.push(i + 1); anySync = true; } else allSync = false;
    }
    var stssBox = null;
    if (!allSync) {
      if (!anySync) syncList = [1];
      var stssPay = zbytes(8 + syncList.length * 4);
      putU32(stssPay, 4, syncList.length);
      for (i = 0; i < syncList.length; i++) putU32(stssPay, 8 + i * 4, syncList[i]);
      stssBox = mkBox('stss', [stssPay]);
    }

    /* ctts — 컴포지션 오프셋(있을 때만) */
    var hasCto = false, negCto = false;
    for (i = 0; i < samples.length; i++) { if (samples[i].cto) { hasCto = true; if (samples[i].cto < 0) negCto = true; } }
    var cttsBox = null;
    if (hasCto) {
      var cRuns = [];
      for (i = 0; i < samples.length; i++) {
        var co = samples[i].cto;
        if (cRuns.length && cRuns[cRuns.length - 1].cto === co) cRuns[cRuns.length - 1].count++;
        else cRuns.push({count: 1, cto: co});
      }
      var cPay = zbytes(8 + cRuns.length * 8);
      cPay[0] = negCto ? 1 : 0;
      putU32(cPay, 4, cRuns.length);
      for (i = 0; i < cRuns.length; i++) {
        putU32(cPay, 8 + i * 8, cRuns[i].count);
        var cv = cRuns[i].cto < 0 ? (cRuns[i].cto + 4294967296) >>> 0 : cRuns[i].cto;
        putU32(cPay, 12 + i * 8, cv);
      }
      cttsBox = mkBox('ctts', [cPay]);
    }

    /* stsz · stsc · stco(청크 1개에 모든 샘플) */
    var szPay = zbytes(12 + samples.length * 4);
    putU32(szPay, 4, 0); putU32(szPay, 8, samples.length);
    for (i = 0; i < samples.length; i++) putU32(szPay, 12 + i * 4, samples[i].size);
    var stszBox = mkBox('stsz', [szPay]);
    var scPay = zbytes(20);
    putU32(scPay, 4, 1); putU32(scPay, 8, 1); putU32(scPay, 12, samples.length); putU32(scPay, 16, 1);
    var stscBox = mkBox('stsc', [scPay]);
    var coPay = zbytes(12);
    putU32(coPay, 4, 1); putU32(coPay, 8, 0);
    var stcoBox = mkBox('stco', [coPay]);

    var stblParts = [u8.subarray(stsd.start, stsd.de), sttsBox];
    if (cttsBox) stblParts.push(cttsBox);
    if (stssBox) stblParts.push(stssBox);
    stblParts.push(stscBox, stszBox, stcoBox);
    var newStbl = mkBox('stbl', stblParts);
    var newMinf = mkBox('minf', mp4Rebuild(u8, nk, {stbl: newStbl}, null, null));

    var mdhdBuf = mp4CopyBox(u8, mdhd);
    var mdF = mp4Field(mdhdBuf, mp4Rel(mdhd));
    mp4WriteField(mdhdBuf, mdF, Math.round(durSec * (mdF.timescale || mediaTs)));
    var newMdia = mkBox('mdia', mp4Rebuild(u8, dk, {mdhd: mdhdBuf, minf: newMinf}, null, null));

    var tkhdBuf = mp4CopyBox(u8, tkhd);
    var tkF = mp4TkhdField(tkhdBuf, mp4Rel(tkhd));
    mp4WriteDur(tkhdBuf, tkF.v, tkF.duOff, Math.round(durSec * movieTs));
    var newTrak = mkBox('trak', mp4Rebuild(u8, tk, {tkhd: tkhdBuf, mdia: newMdia}, null, null));

    var mvhdBuf = mp4CopyBox(u8, mvhd);
    var mvF = mp4Field(mvhdBuf, mp4Rel(mvhd));
    mp4WriteField(mvhdBuf, mvF, Math.round(durSec * (mvF.timescale || movieTs)));
    var newMoov = mkBox('moov', mp4Rebuild(u8, mk, {mvhd: mvhdBuf, trak: newTrak}, {mvex: true}, null));

    var ftyp = mp4Find(top, 'ftyp');
    var ftypBytes = ftyp ? u8.subarray(ftyp.start, ftyp.de)
      : mkBox('ftyp', [new Uint8Array([0x69, 0x73, 0x6f, 0x6d, 0, 0, 2, 0, 0x69, 0x73, 0x6f, 0x6d, 0x69, 0x73, 0x6f, 0x32, 0x6d, 0x70, 0x34, 0x31])]);
    var mdatParts = [];
    for (i = 0; i < samples.length; i++) mdatParts.push(u8.subarray(samples[i].off, samples[i].off + samples[i].size));
    var mdatBody = catBytes(mdatParts);
    if (8 + mdatBody.length > 0xFFFFFFFF) return null;
    var mdat = new Uint8Array(8 + mdatBody.length);
    putU32(mdat, 0, mdat.length);
    mdat[4] = 0x6d; mdat[5] = 0x64; mdat[6] = 0x61; mdat[7] = 0x74;
    mdat.set(mdatBody, 8);

    var out = catBytes([ftypBytes, newMoov, mdat]);
    var chunkOff = ftypBytes.length + newMoov.length + 8;
    /* stco의 첫 청크 오프셋을 새 mdat 페이로드 위치로 */
    var stcoAt = -1;
    for (i = ftypBytes.length + newMoov.length - 4; i >= ftypBytes.length + 4; i--) {
      if (out[i] === 0x73 && out[i + 1] === 0x74 && out[i + 2] === 0x63 && out[i + 3] === 0x6f) {
        if (be32(out, i - 4) === 20 && be32(out, i + 8) === 1) { stcoAt = i; break; }
      }
    }
    if (stcoAt < 0) return null;
    putU32(out, stcoAt + 12, chunkOff);
    return out;
  }

  /* 이미 flat인 MP4 — mvhd/tkhd/mdhd/mehd duration 보정 (경과 시간 기준) */
  function mp4PatchFlatDurations(u8, elapsedMs){
    var out = new Uint8Array(u8);
    var top = mp4Boxes(out, 0, out.length), moov = mp4Find(top, 'moov');
    if (!moov) return out;
    var mk = mp4Kids(out, moov), mvhd = mp4Find(mk, 'mvhd');
    if (!mvhd) return out;
    var mvF = mp4Field(out, mvhd), movieTs = mvF.timescale || 1000;
    var traks = mp4All(mk, 'trak'), durSec = 0, t;
    for (t = 0; t < traks.length; t++) {
      var tk = mp4Kids(out, traks[t]), mdia = mp4Find(tk, 'mdia');
      if (!mdia) continue;
      var dk = mp4Kids(out, mdia), mdhd = mp4Find(dk, 'mdhd');
      if (!mdhd) continue;
      var mediaTs = mp4Field(out, mdhd).timescale || 1000;
      var minf = mp4Find(dk, 'minf'), stbl = minf ? mp4Find(mp4Kids(out, minf), 'stbl') : null;
      var stts = stbl ? mp4Find(mp4Kids(out, stbl), 'stts') : null;
      var sec = elapsedMs > 0 ? elapsedMs / 1000 : (stts ? mp4ParseStts(out, stts) / mediaTs : 0);
      if (!(sec > 0)) sec = stts ? mp4ParseStts(out, stts) / mediaTs : 0;
      if (sec > durSec) durSec = sec;
      mp4WriteField(out, mp4Field(out, mdhd), Math.round(sec * mediaTs));
      var tkhd = mp4Find(tk, 'tkhd');
      if (tkhd) { var tf = mp4TkhdField(out, tkhd); mp4WriteDur(out, tf.v, tf.duOff, Math.round(sec * movieTs)); }
    }
    if (!(durSec > 0)) return out;
    mp4WriteField(out, mvF, Math.round(durSec * movieTs));
    var mvex = mp4Find(mk, 'mvex');
    if (mvex) {
      var mehd = mp4Find(mp4Kids(out, mvex), 'mehd');
      if (mehd) mp4WriteDur(out, out[mehd.ds] === 1 ? 1 : 0, mehd.ds + 4, Math.round(durSec * movieTs));
    }
    return out;
  }

  /* fMP4인데 평탄화가 안 될 때(멀티 트랙 등) 최후 수단 — duration 보정 + mehd 추가 */
  function mp4PatchFmp4Durations(u8, elapsedMs){
    if (!(elapsedMs > 0)) return u8;
    var top = mp4Boxes(u8, 0, u8.length), moov = mp4Find(top, 'moov');
    if (!moov) return u8;
    var body = mp4CopyBox(u8, moov), rel = mp4Rel(moov);
    var mk = mp4Kids(body, rel), mvhd = mp4Find(mk, 'mvhd');
    if (!mvhd) return u8;
    var mvF = mp4Field(body, mvhd), movieTs = mvF.timescale || 1000;
    var durSec = elapsedMs / 1000;
    mp4WriteField(body, mvF, Math.round(durSec * movieTs));
    var traks = mp4All(mk, 'trak'), t, i;
    for (t = 0; t < traks.length; t++) {
      var tk = mp4Kids(body, traks[t]), tkhd = mp4Find(tk, 'tkhd'), mdia = mp4Find(tk, 'mdia');
      if (tkhd) { var tf = mp4TkhdField(body, tkhd); mp4WriteDur(body, tf.v, tf.duOff, Math.round(durSec * movieTs)); }
      if (mdia) {
        var mdhd = mp4Find(mp4Kids(body, mdia), 'mdhd');
        if (mdhd) { var mf = mp4Field(body, mdhd); mp4WriteField(body, mf, Math.round(durSec * (mf.timescale || 1000))); }
      }
    }
    var mvex = mp4Find(mk, 'mvex'), newMoovBody = null;
    if (mvex) {
      var mxKids = mp4Kids(body, mvex), mehd = mp4Find(mxKids, 'mehd');
      var movieTicks = Math.round(durSec * movieTs);
      if (mehd) {
        mp4WriteDur(body, body[mehd.ds] === 1 ? 1 : 0, mehd.ds + 4, movieTicks);
      } else {
        var mhPay = zbytes(movieTicks > 4294967295 ? 12 : 8);
        if (movieTicks > 4294967295) { mhPay[0] = 1; putU64(mhPay, 4, movieTicks); }
        else putU32(mhPay, 4, movieTicks);
        var mehdBox = mkBox('mehd', [mhPay]);
        var mvexReplacement = mkBox('mvex', [mehdBox].concat(mp4Rebuild(body, mxKids, null, null, null)));
        newMoovBody = mkBox('moov', mp4Rebuild(body, mk, {mvex: mvexReplacement}, null, null));
      }
    }
    if (!newMoovBody) newMoovBody = mkBox('moov', body.subarray(rel.ds, rel.de));
    return catBytes([u8.subarray(0, moov.start), newMoovBody, u8.subarray(moov.de)]);
  }

  /* ---------- WebM(EBML) Segment/Info/Duration ---------- */
  function ebmlIdLen(b, i){
    var f = b[i]; if (!f) return 0;
    var len = 1, mask = 0x80;
    while (len <= 4 && !(f & mask)) { mask >>= 1; len++; }
    return (len <= 4 && i + len <= b.length) ? len : 0;
  }
  function ebmlIdVal(b, i, len){ var v = 0, k; for (k = 0; k < len; k++) v = v * 256 + b[i + k]; return v; }
  function ebmlSize(b, i){
    var f = b[i]; if (!f) return null;
    var len = 1, mask = 0x80;
    while (len <= 8 && !(f & mask)) { mask >>= 1; len++; }
    if (len > 8 || i + len > b.length) return null;
    var val = f & (mask - 1), ones = (val === mask - 1), k;
    for (k = 1; k < len; k++) { val = val * 256 + b[i + k]; if (b[i + k] !== 0xFF) ones = false; }
    return {len: len, value: val, unknown: ones};
  }
  function writeEbmlSize(b, i, width, value){
    var k, v = value;
    for (k = width - 1; k >= 0; k--) { b[i + k] = v % 256; v = Math.floor(v / 256); }
    b[i] |= (0x80 >> (width - 1));
  }
  function readUintBE(b, i, n){ var v = 0, k; for (k = 0; k < n; k++) v = v * 256 + b[i + k]; return v; }
  function writeUintBE(b, i, n, v){ var k; for (k = n - 1; k >= 0; k--) { b[i + k] = v % 256; v = Math.floor(v / 256); } }
  function ebmlScan(b, start, end){
    var out = [], i = start;
    while (i + 2 <= end) {
      var il = ebmlIdLen(b, i); if (!il) break;
      var id = ebmlIdVal(b, i, il), sl = ebmlSize(b, i + il);
      if (!sl) break;
      var hdr = il + sl.len, ds = i + hdr;
      var de = sl.unknown ? end : ds + sl.value;
      if (!sl.unknown && de > end) break;
      out.push({id: id, pos: i, idLen: il, sizeLen: sl.len, size: sl.value, unknown: sl.unknown, ds: ds, de: de});
      if (sl.unknown) break;
      i = de;
    }
    return out;
  }
  function webmPatchDuration(u8, elapsedMs){
    if (!(elapsedMs > 0)) return u8;
    if (!(u8.length > 16 && u8[0] === 0x1A && u8[1] === 0x45 && u8[2] === 0xDF && u8[3] === 0xA3)) return u8;
    var b = u8, topEls = ebmlScan(b, 0, b.length), seg = null, i;
    for (i = 0; i < topEls.length; i++) if (topEls[i].id === 0x18538067) { seg = topEls[i]; break; }
    if (!seg) return u8;
    var segEnd = seg.unknown ? b.length : seg.de;
    var lv1 = ebmlScan(b, seg.ds, segEnd), info = null;
    for (i = 0; i < lv1.length; i++) if (lv1[i].id === 0x1549A966) { info = lv1[i]; break; }
    if (!info) return u8;
    var infoKids = ebmlScan(b, info.ds, info.de), scale = 1000000, durEl = null;
    for (i = 0; i < infoKids.length; i++) {
      var kid = infoKids[i];
      if (kid.id === 0x2AD7B1) scale = readUintBE(b, kid.ds, kid.size) || 1000000;
      if (kid.id === 0x4489) durEl = kid;
    }
    if (!(scale > 0)) scale = 1000000;
    var ticks = elapsedMs * 1000000 / scale;
    if (durEl) {
      var out = new Uint8Array(b), dv = new DataView(out.buffer, out.byteOffset, out.byteLength);
      if (durEl.size === 4) dv.setFloat32(durEl.ds, ticks, false);
      else if (durEl.size === 8) dv.setFloat64(durEl.ds, ticks, false);
      else if (durEl.size === 1 || durEl.size === 2) writeUintBE(out, durEl.ds, durEl.size, Math.round(ticks));
      else return out;
      return out;
    }
    /* Duration이 없으면 Info 끝에 float64 Duration(11바이트)을 넣고 크기·위치를 보정 */
    var add = 11;
    var newInfoSize = info.size + add;
    if (newInfoSize >= Math.pow(2, 7 * info.sizeLen) - 1) return u8;
    var durBytes = zbytes(add);
    durBytes[0] = 0x44; durBytes[1] = 0x89; durBytes[2] = 0x88;
    new DataView(durBytes.buffer).setFloat64(3, ticks, false);
    var outB = new Uint8Array(b.length + add);
    outB.set(b.subarray(0, info.de), 0);
    outB.set(durBytes, info.de);
    outB.set(b.subarray(info.de), info.de + add);
    writeEbmlSize(outB, info.pos + info.idLen, info.sizeLen, newInfoSize);
    if (!seg.unknown) writeEbmlSize(outB, seg.pos + seg.idLen, seg.sizeLen, seg.size + add);
    /* SeekHead · Cues의 세그먼트 상대 위치를 +add */
    var threshold = info.de - seg.ds;
    var segEnd2 = seg.unknown ? outB.length : seg.de + add;
    var lv1b = ebmlScan(outB, seg.ds, segEnd2);
    for (i = 0; i < lv1b.length; i++) {
      var el = lv1b[i];
      if (el.id === 0x114D9B74) { /* SeekHead */
        var seeks = ebmlScan(outB, el.ds, el.de), s, q;
        for (s = 0; s < seeks.length; s++) {
          if (seeks[s].id !== 0x4DBB) continue;
          var sKids = ebmlScan(outB, seeks[s].ds, seeks[s].de);
          for (q = 0; q < sKids.length; q++) {
            if (sKids[q].id === 0x53AC) {
              var pv = readUintBE(outB, sKids[q].ds, sKids[q].size);
              if (pv >= threshold) {
                var nv = pv + add;
                if (nv < Math.pow(2, 8 * sKids[q].size)) writeUintBE(outB, sKids[q].ds, sKids[q].size, nv);
              }
            }
          }
        }
      } else if (el.id === 0x1C53BB6B) { /* Cues */
        var cps = ebmlScan(outB, el.ds, el.de), c, d, e;
        for (c = 0; c < cps.length; c++) {
          if (cps[c].id !== 0xBB) continue;
          var cpKids = ebmlScan(outB, cps[c].ds, cps[c].de);
          for (d = 0; d < cpKids.length; d++) {
            if (cpKids[d].id !== 0xB7) continue;
            var tpKids = ebmlScan(outB, cpKids[d].ds, cpKids[d].de);
            for (e = 0; e < tpKids.length; e++) {
              if (tpKids[e].id === 0xF1) {
                var cv = readUintBE(outB, tpKids[e].ds, tpKids[e].size);
                if (cv >= threshold) {
                  var ncv = cv + add;
                  if (ncv < Math.pow(2, 8 * tpKids[e].size)) writeUintBE(outB, tpKids[e].ds, tpKids[e].size, ncv);
                }
              }
            }
          }
        }
      }
    }
    return outB;
  }

  function sniffContainer(b){
    if (b.length >= 12 && (cc4(b, 4) === 'ftyp' || cc4(b, 4) === 'styp' || cc4(b, 4) === 'moov')) return 'mp4';
    if (b.length >= 4 && b[0] === 0x1A && b[1] === 0x45 && b[2] === 0xDF && b[3] === 0xA3) return 'webm';
    return '';
  }
  function fixRecordedDuration(u8, mime, elapsedMs){
    if (!u8 || !u8.length) return u8;
    var kind = sniffContainer(u8);
    if (!kind) kind = /mp4/i.test(String(mime || '')) ? 'mp4' : (/webm/i.test(String(mime || '')) ? 'webm' : '');
    try {
      if (kind === 'mp4') {
        var top = mp4Boxes(u8, 0, u8.length);
        if (mp4All(top, 'moof').length) {
          var flat = mp4Flatten(u8, elapsedMs);
          if (flat) return flat;
          var patched = mp4PatchFmp4Durations(u8, elapsedMs);
          return patched || u8;
        }
        return mp4PatchFlatDurations(u8, elapsedMs);
      }
      if (kind === 'webm') return webmPatchDuration(u8, elapsedMs);
    } catch (e) {}
    return u8;
  }

function mount(canvas, options){
  options = options || {};
  var ctx = canvas.getContext('2d');
  if (canvas.width !== DW) canvas.width = DW;
  if (canvas.height !== DH) canvas.height = DH;
  try { canvas.style.touchAction = 'pan-y'; } catch (e) {}
  var pts = cleanPoints(options.points || []);
  var geo = buildGeo(pts.length ? pts : [[0, 0, null], [0, 0, null]]);
  var D = (options.distanceM > 0) ? Number(options.distanceM) : geo.total;
  var dur = (options.durationSec > 0) ? Number(options.durationSec)
            : (geo.hasTime ? (geo.tEnd - geo.t0) : 0);
  var durMs = (options.durationMs > 0) ? Number(options.durationMs) : DURATION_MS;
  var meta = {date: options.date || '', course: options.course || ''};
  var S = {p: options.autoplay ? 0 : 1, playing: false, speed: 1, raf: 0, lastTs: 0,
           holding: false, holdMs: 0, rec: null, drag: false};

  function timeFrac(p){
    if (!geo.hasTime || geo.n < 2) return p;
    var loc = locate(geo, p);
    var a = pts[loc.idx][2], b = pts[loc.idx + 1][2];
    var tt = a + (b - a) * loc.f;
    return Math.max(0, Math.min(1, (tt - geo.t0) / (geo.tEnd - geo.t0)));
  }
  function emit(){
    if (typeof options.onState === 'function') {
      try { options.onState({playing: S.playing, p: S.p, speed: S.speed, recording: !!S.rec}); } catch (e) {}
    }
  }
  function status(msg){
    if (typeof options.onStatus === 'function') { try { options.onStatus(msg); } catch (e) {} }
  }

  /* ---------- 그리기 ---------- */
  function drawPin(c, x, y, label, active){
    c.save();
    c.beginPath(); c.arc(x, y, 15, 0, Math.PI * 2);
    if (active) { c.fillStyle = VOLT; c.shadowColor = 'rgba(182,255,59,.9)'; c.shadowBlur = 18; c.fill(); }
    else { c.fillStyle = '#131A1E'; c.lineWidth = 2.5; c.strokeStyle = 'rgba(242,245,239,.55)'; c.fill(); c.stroke(); }
    c.restore();
    c.fillStyle = active ? '#0A0D0E' : INK;
    c.font = '900 15px ' + FONT; c.textAlign = 'center'; c.textBaseline = 'middle';
    c.fillText(label, x, y + 1);
    c.textBaseline = 'alphabetic';
  }

  function render(p, pulseT){
    p = Math.max(0, Math.min(1, p));
    var c = ctx, i;
    c.save();
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.globalAlpha = 1; c.shadowBlur = 0; c.shadowColor = 'transparent';
    c.lineJoin = 'round'; c.lineCap = 'round';

    /* 배경 — 다크 매트 + 은은한 볼트 글로우 + 좌표 그리드 (외부 이미지 없음 → 캔버스 오염 없음) */
    c.fillStyle = MATTE; c.fillRect(0, 0, DW, DH);
    var bg = c.createRadialGradient(DW * 0.82, DH * 0.06, 8, DW * 0.82, DH * 0.06, DW * 0.95);
    bg.addColorStop(0, 'rgba(182,255,59,0.11)');
    bg.addColorStop(0.45, 'rgba(182,255,59,0.025)');
    bg.addColorStop(1, 'rgba(0,0,0,0)');
    c.fillStyle = bg; c.fillRect(0, 0, DW, DH);
    c.strokeStyle = 'rgba(255,255,255,0.04)'; c.lineWidth = 1;
    c.beginPath();
    for (var gx = 36; gx < DW; gx += 36) { c.moveTo(gx + 0.5, 0); c.lineTo(gx + 0.5, DH); }
    for (var gy = 36; gy < DH; gy += 36) { c.moveTo(0, gy + 0.5); c.lineTo(DW, gy + 0.5); }
    c.stroke();

    /* 전체 경로 가이드라인 */
    var n = geo.n;
    c.strokeStyle = 'rgba(255,255,255,0.14)'; c.lineWidth = 5;
    c.beginPath(); c.moveTo(geo.px[0], geo.py[0]);
    for (i = 1; i < n; i++) c.lineTo(geo.px[i], geo.py[i]);
    c.stroke();

    /* 진행률만큼 그려지는 네온 볼트 선 */
    var loc = locate(geo, p);
    if (p > 0.0008) {
      c.beginPath(); c.moveTo(geo.px[0], geo.py[0]);
      for (i = 1; i <= loc.idx; i++) c.lineTo(geo.px[i], geo.py[i]);
      c.lineTo(loc.x, loc.y);
      c.save();
      c.shadowColor = 'rgba(182,255,59,0.85)'; c.shadowBlur = 22;
      c.strokeStyle = 'rgba(182,255,59,0.55)'; c.lineWidth = 10; c.stroke();
      c.restore();
      c.strokeStyle = VOLT; c.lineWidth = 6; c.stroke();
    }

    /* 출발(S) · 도착(F) 핀 — 순환 코스처럼 둘이 겹치면 서로 가리지 않게 살짝 벌린다 */
    var sx = geo.px[0], sy = geo.py[0], fx = geo.px[n - 1], fy = geo.py[n - 1];
    if (Math.sqrt((fx - sx) * (fx - sx) + (fy - sy) * (fy - sy)) < 28) {
      sx -= 20; sy -= 20; fx += 20; fy += 20;
    }
    drawPin(c, sx, sy, 'S', false);
    drawPin(c, fx, fy, 'F', p >= 0.999);

    /* 발광하는 러너 점 */
    var pulse = 0.5 + 0.5 * Math.sin((pulseT || 0) / 260);
    var halo = 36 + pulse * 10;
    var rg = c.createRadialGradient(loc.x, loc.y, 0, loc.x, loc.y, halo);
    rg.addColorStop(0, 'rgba(182,255,59,0.55)');
    rg.addColorStop(0.4, 'rgba(182,255,59,0.22)');
    rg.addColorStop(1, 'rgba(182,255,59,0)');
    c.fillStyle = rg; c.beginPath(); c.arc(loc.x, loc.y, halo, 0, Math.PI * 2); c.fill();
    c.strokeStyle = 'rgba(182,255,59,' + (0.75 - 0.35 * pulse).toFixed(3) + ')'; c.lineWidth = 2.5;
    c.beginPath(); c.arc(loc.x, loc.y, 16 + pulse * 6, 0, Math.PI * 2); c.stroke();
    c.fillStyle = '#FFFFFF'; c.beginPath(); c.arc(loc.x, loc.y, 7, 0, Math.PI * 2); c.fill();
    c.strokeStyle = VOLT; c.lineWidth = 3; c.beginPath(); c.arc(loc.x, loc.y, 9.5, 0, Math.PI * 2); c.stroke();

    /* 상단 HUD — 워터마크 · 날짜/코스명 · 진행률 */
    c.fillStyle = VOLT; c.beginPath(); c.arc(46, 51, 6, 0, Math.PI * 2); c.fill();
    c.fillStyle = INK; c.font = '900 22px ' + FONT; c.textAlign = 'left'; c.textBaseline = 'alphabetic';
    if ('letterSpacing' in c) { try { c.letterSpacing = '3px'; } catch (e) {} }
    c.fillText(WATERMARK, 62, 59);
    if ('letterSpacing' in c) { try { c.letterSpacing = '0px'; } catch (e) {} }
    var sub = String(meta.date || '') + (meta.course ? ('  ·  ' + meta.course) : '');
    if (sub) {
      c.fillStyle = MUTE; c.font = '700 15px ' + FONT;
      c.fillText(fitText(c, sub, 420), 44, 87);
    }
    c.textAlign = 'right'; c.fillStyle = VOLT; c.font = '900 30px ' + FONT;
    c.fillText(Math.round(p * 100) + '%', DW - 40, 63);
    c.fillStyle = MUTE; c.font = '700 12px ' + FONT;
    if ('letterSpacing' in c) { try { c.letterSpacing = '2px'; } catch (e) {} }
    c.fillText('REPLAY', DW - 40, 86);
    if ('letterSpacing' in c) { try { c.letterSpacing = '0px'; } catch (e) {} }

    /* 하단 HUD — 누적 거리 · 경과 시간 · 평균/구간 페이스 */
    var distM = p * D;
    var elapsed = timeFrac(p) * dur;
    var avgPace = (distM > 3 && elapsed > 0) ? elapsed / (distM / 1000) : null;
    var q = Math.max(0, p - 0.08);
    var dd = (p - q) * D, dtSeg = (timeFrac(p) - timeFrac(q)) * dur;
    var segPace = (dd > 2 && dtSeg > 0) ? dtSeg / (dd / 1000) : null;
    if (segPace !== null && (segPace < 120 || segPace > 1800)) segPace = null;

    var bx = 34, by = DH - 190, bw = DW - 68, bh = 104;
    roundRect(c, bx, by, bw, bh, 22);
    c.fillStyle = 'rgba(255,255,255,0.045)'; c.fill();
    c.strokeStyle = 'rgba(255,255,255,0.09)'; c.lineWidth = 1.5; c.stroke();
    var colW = bw / 3;

    c.textAlign = 'left';
    /* 1) 누적 거리 */
    c.fillStyle = MUTE; c.font = '700 12px ' + FONT;
    c.fillText('누적 거리', bx + 22, by + 26);
    c.fillStyle = VOLT; c.font = '900 38px ' + FONT;
    var kmTxt = (distM / 1000).toFixed(2);
    c.fillText(kmTxt, bx + 22, by + 78);
    var kmW = c.measureText(kmTxt).width;
    c.fillStyle = MUTE; c.font = '800 15px ' + FONT;
    c.fillText('km', bx + 22 + kmW + 7, by + 78);

    /* 2) 경과 시간 */
    c.fillStyle = MUTE; c.font = '700 12px ' + FONT;
    c.fillText('경과 시간', bx + colW + 14, by + 26);
    c.fillStyle = INK; c.font = '900 34px ' + FONT;
    c.fillText(fmtClock(elapsed), bx + colW + 14, by + 78);

    /* 3) 평균 / 구간 페이스 */
    c.fillStyle = MUTE; c.font = '700 12px ' + FONT;
    c.fillText('평균 페이스', bx + colW * 2 + 14, by + 26);
    c.fillStyle = INK; c.font = '900 32px ' + FONT;
    c.fillText(fmtPace(avgPace), bx + colW * 2 + 14, by + 66);
    c.fillStyle = segPace !== null ? VOLT : MUTE; c.font = '800 14px ' + FONT;
    c.fillText('구간 ' + fmtPace(segPace), bx + colW * 2 + 14, by + 90);

    /* 진행 바(스크러버) */
    var sx0 = 34, sx1 = DW - 34, sy = DH - 32;
    c.lineCap = 'round';
    c.strokeStyle = 'rgba(255,255,255,0.14)'; c.lineWidth = 6;
    c.beginPath(); c.moveTo(sx0, sy); c.lineTo(sx1, sy); c.stroke();
    var kx = sx0 + (sx1 - sx0) * p;
    if (p > 0.001) {
      c.strokeStyle = VOLT; c.lineWidth = 6;
      c.beginPath(); c.moveTo(sx0, sy); c.lineTo(kx, sy); c.stroke();
    }
    c.fillStyle = '#FFFFFF'; c.beginPath(); c.arc(kx, sy, 7.5, 0, Math.PI * 2); c.fill();
    c.strokeStyle = VOLT; c.lineWidth = 2; c.beginPath(); c.arc(kx, sy, 9.5, 0, Math.PI * 2); c.stroke();
    c.restore();
  }

  /* ---------- 재생 루프 ---------- */
  function loop(ts){
    S.raf = 0;
    if (S.holding) {
      var dth = S.lastTs ? Math.min(200, ts - S.lastTs) : 0; S.lastTs = ts;
      S.holdMs -= dth;
      render(1, ts);
      if (S.holdMs <= 0) {
        S.holding = false; S.lastTs = 0;
        var R = S.rec;
        try { if (R) { R.stopAt = nowMs(); if (R.rec.state !== 'inactive') R.rec.stop(); } } catch (e) {}
      } else S.raf = requestAnimationFrame(loop);
      return;
    }
    if (!S.playing) return;
    var dt = S.lastTs ? Math.min(150, ts - S.lastTs) : 0; S.lastTs = ts;
    var span = S.rec ? durMs : (durMs / S.speed);
    S.p = Math.min(1, S.p + dt / span);
    render(S.p, ts);
    if (S.rec) status('저장 중... ' + Math.round(S.p * 100) + '%');
    if (S.p >= 1) {
      S.playing = false;
      if (S.rec) { S.holding = true; S.holdMs = HOLD_MS; S.raf = requestAnimationFrame(loop); }
      emit();
      return;
    }
    emit();
    S.raf = requestAnimationFrame(loop);
  }

  function play(){
    if (S.rec || S.holding || S.playing) return;
    if (S.p >= 0.999) S.p = 0;
    S.playing = true; S.lastTs = 0;
    render(S.p, nowMs());
    if (!S.raf) S.raf = requestAnimationFrame(loop);
    emit();
  }
  function pause(){
    if (!S.playing) return;
    S.playing = false; S.lastTs = 0;
    if (S.raf) { try { cancelAnimationFrame(S.raf); } catch (e) {} S.raf = 0; }
    emit();
  }
  function toggle(){ if (S.playing) pause(); else play(); }
  function restart(){
    if (S.rec || S.holding) return;
    S.p = 0; S.playing = true; S.lastTs = 0;
    render(0, nowMs());
    if (!S.raf) S.raf = requestAnimationFrame(loop);
    emit();
  }
  function setSpeed(v){
    if (S.rec || S.holding) return;
    S.speed = (Number(v) === 2) ? 2 : 1;
    emit();
  }
  function cycleSpeed(){ setSpeed(S.speed === 1 ? 2 : 1); }
  function seek(p){
    if (S.rec || S.holding) return;
    S.p = Math.max(0, Math.min(1, Number(p) || 0));
    render(S.p, nowMs());
    emit();
  }

  /* ---------- 영상 저장 (captureStream + MediaRecorder) ---------- */
  function stopStream(st){ try { st.getTracks().forEach(function(t){ t.stop(); }); } catch (e) {} }

  function startRecording(){
    if (S.rec || S.holding) return;
    if (typeof canvas.captureStream !== 'function' || typeof window.MediaRecorder === 'undefined') {
      status('이 브라우저는 영상 저장을 지원하지 않아요. 휴대폰 화면 녹화(화면 기록)로 저장해 주세요.');
      return;
    }
    var stream = null;
    try { stream = canvas.captureStream(FPS); } catch (e) { stream = null; }
    if (!stream) {
      status('영상 캡처를 시작하지 못했어요. 휴대폰 화면 녹화(화면 기록)로 저장해 주세요.');
      return;
    }
    var mime = pickMime();
    var rec = null;
    try {
      rec = mime ? new window.MediaRecorder(stream, {mimeType: mime, videoBitsPerSecond: 4000000})
                 : new window.MediaRecorder(stream);
    } catch (e) {
      try { rec = new window.MediaRecorder(stream); } catch (e2) { rec = null; }
    }
    if (!rec) {
      stopStream(stream);
      status('영상 녹화를 시작하지 못했어요. 휴대폰 화면 녹화(화면 기록)로 저장해 주세요.');
      return;
    }
    var R = {rec: rec, stream: stream, chunks: [], aborted: false, mime: rec.mimeType || mime || 'video/webm', startedAt: 0, stopAt: 0};
    S.rec = R;
    rec.ondataavailable = function(ev){ if (ev.data && ev.data.size) R.chunks.push(ev.data); };
    rec.onerror = function(){ R.aborted = true; };
    rec.onstop = function(){
      stopStream(stream);
      var wasAborted = R.aborted;
      if (S.rec === R) S.rec = null;
      S.holding = false;
      if (wasAborted || !R.chunks.length) {
        status('');
        emit();
        return;
      }
      var ext = extOf(R.mime);
      var kmv = (D > 0 ? D : geo.total) / 1000;
      var name = replayName(meta.date, kmv, ext);
      var mimeOut = String(R.mime || '').split(';')[0] || ('video/' + ext);
      var elapsed = (R.stopAt && R.stopAt > R.startedAt) ? (R.stopAt - R.startedAt) : (nowMs() - R.startedAt);
      var rawBlob = new Blob(R.chunks, {type: mimeOut});
      function deliver(blob){
        try {
          var url = (window.URL || window.webkitURL).createObjectURL(blob);
          var a = document.createElement('a');
          a.href = url; a.download = name; a.style.display = 'none';
          (document.body || document.documentElement).appendChild(a);
          a.click();
          setTimeout(function(){ try { a.parentNode.removeChild(a); (window.URL || window.webkitURL).revokeObjectURL(url); } catch (e) {} }, 5000);
          status('✅ 영상 저장 완료 · ' + name);
        } catch (e) {
          status('영상 파일을 만들지 못했어요. 휴대폰 화면 녹화(화면 기록)로 저장해 주세요.');
        }
        emit();
      }
      function withFixed(bytes){
        try {
          var fixed = fixRecordedDuration(bytes, R.mime, elapsed);
          if (fixed && fixed.length) return new Blob([fixed], {type: mimeOut});
        } catch (e) {}
        return rawBlob;
      }
      try {
        if (rawBlob.arrayBuffer) {
          rawBlob.arrayBuffer().then(function(ab){ deliver(withFixed(new Uint8Array(ab))); }, function(){ deliver(rawBlob); });
        } else if (typeof window.FileReader !== 'undefined') {
          var fr = new window.FileReader();
          fr.onload = function(){ deliver(withFixed(new Uint8Array(fr.result))); };
          fr.onerror = function(){ deliver(rawBlob); };
          fr.readAsArrayBuffer(rawBlob);
        } else deliver(rawBlob);
      } catch (e) { deliver(rawBlob); }
    };
    S.speed = 1; S.p = 0; S.holding = false; S.lastTs = 0; S.playing = true;
    render(0, nowMs());
    R.startedAt = nowMs();
    try { rec.start(); } catch (e) {
      S.rec = null; S.playing = false; stopStream(stream);
      status('영상 녹화를 시작하지 못했어요. 휴대폰 화면 녹화(화면 기록)로 저장해 주세요.');
      emit();
      return;
    }
    status('저장 중... 0%');
    emit();
    if (!S.raf) S.raf = requestAnimationFrame(loop);
  }

  function cancel(){
    S.playing = false; S.holding = false; S.drag = false; S.lastTs = 0;
    if (S.raf) { try { cancelAnimationFrame(S.raf); } catch (e) {} S.raf = 0; }
    var R = S.rec;
    if (R) {
      R.aborted = true;
      S.rec = null;
      try { if (R.rec.state !== 'inactive') R.rec.stop(); } catch (e) {}
      stopStream(R.stream);
    }
    emit();
  }

  /* ---------- 스크러버 끌기 ---------- */
  function designX(ev){
    var r = canvas.getBoundingClientRect();
    if (!r || !r.width) return null;
    return (ev.clientX - r.left) * DW / r.width;
  }
  function designY(ev){
    var r = canvas.getBoundingClientRect();
    if (!r || !r.height) return null;
    return (ev.clientY - r.top) * DH / r.height;
  }
  function onDown(ev){
    if (S.rec || S.holding) return;
    var y = designY(ev);
    if (y === null || y < DH - 62) return;
    S.drag = true;
    if (S.playing) pause();
    onMove(ev);
    try { if (canvas.setPointerCapture && ev.pointerId !== undefined) canvas.setPointerCapture(ev.pointerId); } catch (e) {}
    if (ev.preventDefault) ev.preventDefault();
  }
  function onMove(ev){
    if (!S.drag) return;
    var x = designX(ev);
    if (x === null) return;
    seek((x - 34) / (DW - 68));
  }
  function onUp(){ S.drag = false; }
  canvas.addEventListener('pointerdown', onDown);
  canvas.addEventListener('pointermove', onMove);
  canvas.addEventListener('pointerup', onUp);
  canvas.addEventListener('pointercancel', onUp);

  function setMeta(m){
    if (!m) return;
    if (typeof m.course !== 'undefined') meta.course = String(m.course || '').slice(0, 40);
    if (typeof m.date !== 'undefined') meta.date = String(m.date || '').slice(0, 10);
    render(S.p, nowMs());
  }
  function getState(){ return {p: S.p, playing: S.playing, speed: S.speed, recording: !!S.rec || S.holding}; }
  function dispose(){
    cancel();
    canvas.removeEventListener('pointerdown', onDown);
    canvas.removeEventListener('pointermove', onMove);
    canvas.removeEventListener('pointerup', onUp);
    canvas.removeEventListener('pointercancel', onUp);
  }

  render(S.p, nowMs());
  emit();
  if (options.autoplay) play();

  return {play: play, pause: pause, toggle: toggle, restart: restart, setSpeed: setSpeed,
          cycleSpeed: cycleSpeed, seek: seek, startRecording: startRecording, cancel: cancel,
          dispose: dispose, setMeta: setMeta, getState: getState, durationMs: durMs};
}

return {mount: mount, pickMime: pickMime, fmtPace: fmtPace, fmtClock: fmtClock,
        replayName: replayName, durationMs: DURATION_MS, candidates: MIME_CANDIDATES,
        fixRecordedDuration: fixRecordedDuration, sniffContainer: sniffContainer,
        mp4Flatten: mp4Flatten, mp4PatchFlatDurations: mp4PatchFlatDurations,
        mp4PatchFmp4Durations: mp4PatchFmp4Durations, webmPatchDuration: webmPatchDuration};
"""


# =============================================================================
# 3) 저장된 기록용 독립 HTML (views/runs.py — components.html에 넣는다)
# =============================================================================
def _js_json(obj) -> str:
    """JSON 문자열을 <script> 안에 안전하게 넣는다(</script>·줄바꿈 문자 이스케이프)."""
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (raw.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


_HTML_HEAD = """<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
html,body{margin:0;padding:0;background:#0A0D0E;color:#F2F5EF;
 font-family:Pretendard,-apple-system,BlinkMacSystemFont,"Noto Sans KR","Noto Sans CJK KR","Malgun Gothic",sans-serif;}
*{box-sizing:border-box;}
.re-wrap{max-width:420px;margin:0 auto;padding:8px 8px 10px;}
.re-canvas{display:block;width:100%;aspect-ratio:1/1;height:auto;border-radius:18px;
 border:1px solid rgba(255,255,255,.10);background:#0A0D0E;}
.re-ctl{display:grid;grid-template-columns:1fr 0.8fr 0.6fr 1.5fr;gap:6px;margin-top:8px;}
.re-btn{appearance:none;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.06);
 color:#F2F5EF;font-weight:800;font-size:12.5px;padding:10px 4px;border-radius:12px;font-family:inherit;
 line-height:1.2;cursor:pointer;white-space:nowrap;}
.re-btn:active{transform:scale(.98);}
.re-btn.volt{background:#B6FF3B;color:#0A0D10;border-color:#B6FF3B;}
.re-btn:disabled{opacity:.55;cursor:default;}
.re-st{min-height:18px;margin-top:6px;font-size:11.5px;font-weight:700;color:#8A99A0;text-align:center;
 line-height:1.4;word-break:break-all;}
.re-st.ok{color:#B6FF3B;}
</style></head>
<body>
<div class="re-wrap">
  <canvas class="re-canvas" id="re-canvas" width="720" height="720" aria-label="경로 리플레이"></canvas>
  <div class="re-ctl">
    <button class="re-btn" id="re-toggle" type="button">▶ 재생</button>
    <button class="re-btn" id="re-restart" type="button">🔁 처음부터</button>
    <button class="re-btn" id="re-speed" type="button">1x</button>
    <button class="re-btn volt" id="re-save" type="button">🎬 영상으로 저장</button>
  </div>
  <div class="re-st" id="re-st"></div>
</div>
<script>
var RER = (function(){
__REPLAY_JS__
})();
(function(){
  var cv = document.getElementById('re-canvas');
  var bT = document.getElementById('re-toggle'), bR = document.getElementById('re-restart');
  var bS = document.getElementById('re-speed'), bV = document.getElementById('re-save');
  var st = document.getElementById('re-st');
  var CTL = null;
  var OPTS = __OPTS__;
  OPTS.onState = paint;
  OPTS.onStatus = setStatus;
  try {
    CTL = RER.mount(cv, OPTS);
  } catch (e) {
    st.textContent = '리플레이를 불러오지 못했어요.';
    return;
  }
  function setStatus(msg){
    st.textContent = msg || '';
    st.className = 're-st' + (msg && msg.indexOf('✅') === 0 ? ' ok' : '');
  }
  function paint(s){
    bT.textContent = s.playing ? '⏸ 일시정지' : '▶ 재생';
    bS.textContent = s.speed + 'x';
    bV.disabled = !!s.recording;
    bV.textContent = s.recording ? '🎬 저장 중…' : '🎬 영상으로 저장';
    bT.disabled = bR.disabled = bS.disabled = !!s.recording;
  }
  bT.addEventListener('click', function(){ CTL.toggle(); });
  bR.addEventListener('click', function(){ CTL.restart(); });
  bS.addEventListener('click', function(){ CTL.cycleSpeed(); });
  bV.addEventListener('click', function(){ CTL.startRecording(); });
  window.__reCtl = CTL;
})();
</script>
</body></html>"""

_TOO_SHORT_HTML = """<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"></head>
<body style="margin:0;background:#0A0D0E;color:#8A99A0;font-family:Pretendard,'Noto Sans KR','Malgun Gothic',sans-serif;">
<div style="padding:18px 12px;text-align:center;font-size:12.5px;font-weight:700;line-height:1.5;">
경로가 너무 짧아 리플레이를 생략했어요. (GPS 좌표 2개 이상 필요)</div>
</body></html>"""


def replay_html(points, *, distance_km=0.0, duration_sec=0, date_str="", course="",
                autoplay: bool = False) -> str:
    """저장된 기록용 독립 리플레이 HTML(iframe 안에서 혼자 돈다).

    좌표가 2개 미만이면 캔버스 대신 안내 문구만 있는 작은 HTML을 돌려준다.
    """
    if not replay_ready(points):
        return _TOO_SHORT_HTML
    data = build_replay_data(points, distance_km=distance_km, duration_sec=duration_sec,
                             date_str=date_str, course=course, autoplay=autoplay)
    html = _HTML_HEAD.replace("__REPLAY_JS__", REPLAY_JS).replace("__OPTS__", _js_json(data))
    return html
