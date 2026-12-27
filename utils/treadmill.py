# -*- coding: utf-8 -*-
"""러닝머신 구간·인터벌 상세 기록 (v3.3.0) — 순수 파이썬 도우미.

Streamlit·DB·외부 패키지에 의존하지 않는다(표준 라이브러리만 사용). 그래서
단위 테스트에서 그대로 검증하고, 화면(views/runs.py)·피드 카드(utils/ui.py)·
AI 코치(utils/coach.py)가 같은 계산 결과를 함께 쓴다.

[구간(segment) 모델]
    {"speed_kmh": 11.0, "duration_min": 1.0, "label": "질주", "incline_pct": None}
  · "repeat" 키가 있으면 반복 블록이다 — 연속으로 같은 repeat(>1) 값을 가진 구간들이
    한 세트가 되어 repeat번 반복된다. 예:
        [{"speed_kmh": 11, "duration_min": 1, "repeat": 3},
         {"speed_kmh": 6,  "duration_min": 2, "repeat": 3}]
        → 11×1분, 6×2분, 11×1분, 6×2분, 11×1분, 6×2분
  · 저장(runs.treadmill_segments)은 반복을 모두 펼친(expand) 뒤의 목록이다.

[한 줄 빠른 입력] parse_treadmill_text(text)
  · 한국어 문장: "처음 5분은 speed 4로 1분 4.5로 1분 ... 웜업하고 그 이후 6으로 2분 걷고
    11로 1분 6으로 2분 걷기 3회 반복 속도 12로 13분 뛰고 15로 1분 뛰고 3분 걷기"
  · 축약 수식: "4 1분, 4.5 1분, (11 1분 + 6 2분)x3, 12 13분, 15 1분, 5 3분"
  · 기호 변형: "4x1, 4.5x1, 6/2m, (11 1m + 6 2m)*3, 12 13m, 15 1m, 6 3m"
  · 속도가 빠진 구간(예: "3분 걷기")은 기본 5.0 km/h로 채우고 경고(warnings)로 알린다.
"""
from __future__ import annotations

import copy
import html
import math
import re
from typing import Optional

# ---------------------------------------------------------------- 상수
MAX_SPEED_KMH = 35.0        # 이보다 빠르면 입력 실수로 본다
MAX_TOTAL_MIN = 600.0       # 10시간
MAX_REPEAT = 20             # 반복 횟수 상한
DEFAULT_WALK_KMH = 5.0      # 속도가 빠진 걷기 구간의 기본 속도
WALK_MAX_KMH = 6.5          # 이하이면 '걷기' 영역(색 구분용)
STEADY_MAX_KMH = 9.5        # 이하이면 '조깅/지속' 영역
FAST_MAX_KMH = 12.5         # 이하이면 '빠른 달리기', 초과는 '질주'
INCLINE_MIN, INCLINE_MAX = -15.0, 30.0
LABEL_MAX_LEN = 12

MODE_QUICK = "quick"
MODE_TABLE = "table"

# 구간표(data_editor) 열 이름 — views/runs.py와 테스트가 함께 쓴다
COL_LABEL = "구간"
COL_SPEED = "속도(km/h)"
COL_MIN = "시간(분)"
COL_INCLINE = "경사도(%)"
COL_REPEAT = "반복"
EDITOR_COLUMNS = [COL_LABEL, COL_SPEED, COL_MIN, COL_INCLINE, COL_REPEAT]

# 저장 문서에 남기는 필드(이 순서로 dict를 만든다)
SEGMENT_FIELDS = ("speed_kmh", "duration_min", "label", "incline_pct")


# ---------------------------------------------------------------- 작은 도우미
def _num(value) -> str:
    """4.0 → '4', 4.5 → '4.5', 4.87 → '4.87' (과한 0 제거)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if math.isnan(v) or math.isinf(v):
        return "0"
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s or "0"


def _to_float(value) -> Optional[float]:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def fmt_clock(total_sec) -> str:
    """총 시간(초) → '33:00' (1시간 이상은 '1:05:30')."""
    try:
        sec = max(0, int(round(float(total_sec or 0))))
    except (TypeError, ValueError):
        sec = 0
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_pace(pace_sec) -> str:
    """평균 페이스(초/km) → 6'47\" (값이 없으면 '-')."""
    v = _to_float(pace_sec)
    if not v or v <= 0:
        return "-"
    m, s = divmod(int(round(v)), 60)
    return f"{m}'{s:02d}\""


def _dur_text(minutes) -> str:
    """구간 시간(분) → '1분', '30초', '1분 30초'."""
    v = _to_float(minutes)
    if v is None:
        return "-"
    sec = int(round(v * 60))
    if sec <= 0:
        return "0분"
    if sec % 60 == 0:
        return f"{sec // 60}분"
    if sec < 60:
        return f"{sec}초"
    return f"{sec // 60}분 {sec % 60}초"


def clean_label(label) -> str:
    """구간 이름(예: 웜업/질주/회복)을 한 줄로 정리."""
    text = re.sub(r"\s+", " ", str(label or "")).strip()
    return text[:LABEL_MAX_LEN]


def auto_label(speed_kmh) -> str:
    """이름이 비어 있을 때 속도로 붙이는 참고 이름(저장하지 않음)."""
    v = _to_float(speed_kmh)
    if v is None or v <= 0:
        return ""
    if v <= WALK_MAX_KMH:
        return "걷기"
    if v <= STEADY_MAX_KMH:
        return "지속"
    if v <= FAST_MAX_KMH:
        return "빠르게"
    return "질주"


# ---------------------------------------------------------------- 구간 정리 · 전개
def clean_segment(row) -> Optional[dict]:
    """입력 행 하나를 표준 구간 dict로. dict가 아니면 None.

    speed_kmh / duration_min 은 숫자로 바꿀 수 없으면 None 으로 둔다(검증에서 걸러진다).
    """
    if not isinstance(row, dict):
        return None
    raw_speed = row.get("speed_kmh", row.get("speed"))
    raw_min = row.get("duration_min", row.get("min", row.get("minutes")))
    raw_inc = row.get("incline_pct", row.get("incline"))
    out = {
        "speed_kmh": _to_float(raw_speed),
        "duration_min": _to_float(raw_min),
        "label": clean_label(row.get("label")),
        "incline_pct": _to_float(raw_inc),
    }
    if row.get("defaulted"):
        out["defaulted"] = True
    return out


def _repeat_of(row) -> int:
    if not isinstance(row, dict):
        return 1
    raw = row.get("repeat", 1)
    v = _to_float(raw)
    if v is None or v < 1:
        return 1
    return max(1, min(MAX_REPEAT, int(round(v))))


def expand_segments(rows) -> list[dict]:
    """repeat 블록을 실제 순서대로 펼친 구간 목록을 돌려준다.

    · repeat > 1 인 '연속된' 행들은 한 세트(블록)로 묶여 repeat번 반복된다.
    · repeat가 1인 행은 그대로 한 번만 들어간다.
    · 결과 행에는 repeat 키가 없다(저장·통계·차트 공용 형태).
    """
    items = [r for r in (rows or []) if isinstance(r, dict)]
    out: list[dict] = []
    i = 0
    n = len(items)
    while i < n:
        rep = _repeat_of(items[i])
        j = i
        if rep > 1:
            while j + 1 < n and _repeat_of(items[j + 1]) == rep:
                j += 1
        block = []
        for raw in items[i:j + 1]:
            seg = clean_segment(raw)
            if seg is not None:
                seg.pop("defaulted", None)
                block.append(seg)
        if rep > 1:
            for _ in range(rep):
                out.extend(copy.deepcopy(block))
        else:
            out.extend(copy.deepcopy(block))
        i = j + 1
    return out


def storage_segments(rows) -> list[dict]:
    """DB(runs.treadmill_segments)에 저장할 깨끗한 구간 목록 — 반복은 펼치고 필드만 남긴다."""
    cleaned = []
    for seg in expand_segments(rows):
        if not seg.get("speed_kmh") or not seg.get("duration_min"):
            continue
        item = {
            "speed_kmh": round(float(seg["speed_kmh"]), 2),
            "duration_min": round(float(seg["duration_min"]), 3),
            "label": clean_label(seg.get("label")),
            "incline_pct": (round(float(seg["incline_pct"]), 1)
                            if seg.get("incline_pct") is not None else None),
        }
        cleaned.append(item)
    return cleaned


def segments_of(run) -> list[dict]:
    """기록 문서(dict)에서 펼쳐진 구간 목록을 꺼낸다. 없으면 [].

    v3.3.0 이전 러닝머신 기록에는 treadmill_segments가 없으므로 빈 목록이 된다.
    """
    if not isinstance(run, dict):
        return []
    raw = run.get("treadmill_segments")
    if not raw:
        return []
    return expand_segments(raw)


def has_segments(run) -> bool:
    """기록에 러닝머신 구간 데이터가 있는지."""
    return bool(isinstance(run, dict) and run.get("treadmill_segments"))


# ---------------------------------------------------------------- 검증
def validate_segments(rows, expanded: bool = True) -> list[str]:
    """구간 목록의 문제를 사람이 읽을 수 있는 메시지 목록으로. 문제없으면 []."""
    segs = expand_segments(rows) if expanded else [
        clean_segment(r) for r in (rows or []) if isinstance(r, dict)]
    segs = [s for s in segs if s]
    if not segs:
        return []
    errors: list[str] = []
    total_min = 0.0
    for idx, s in enumerate(segs, 1):
        sp = s.get("speed_kmh")
        du = s.get("duration_min")
        if sp is None:
            errors.append(f"{idx}번째 구간의 속도(km/h)를 입력해 주세요.")
        elif sp <= 0:
            errors.append(f"{idx}번째 구간의 속도는 0보다 커야 해요 (입력: {_num(sp)} km/h).")
        elif sp > MAX_SPEED_KMH:
            errors.append(f"{idx}번째 구간의 속도 {_num(sp)} km/h가 너무 빨라요 — "
                          f"{_num(MAX_SPEED_KMH)} km/h 이하로 입력해 주세요.")
        if du is None:
            errors.append(f"{idx}번째 구간의 시간(분)을 입력해 주세요.")
        elif du <= 0:
            errors.append(f"{idx}번째 구간의 시간은 0분보다 커야 해요.")
        elif sp is not None and sp > 0 and sp <= MAX_SPEED_KMH:
            total_min += du
        inc = s.get("incline_pct")
        if inc is not None and not (INCLINE_MIN <= inc <= INCLINE_MAX):
            errors.append(f"{idx}번째 구간의 경사도 {_num(inc)}%는 "
                          f"{_num(INCLINE_MIN)}~{_num(INCLINE_MAX)}% 범위로 입력해 주세요.")
        if len(errors) >= 12:
            errors.append("… 문제가 너무 많아 앞부분만 보여 드려요.")
            break
    if total_min > MAX_TOTAL_MIN:
        errors.append(f"총 시간이 {_num(total_min)}분으로 {int(MAX_TOTAL_MIN)}분(10시간)을 넘어요 — "
                      "반복 횟수나 시간을 확인해 주세요.")
    return errors


# ---------------------------------------------------------------- 통계
def segment_stats(rows, expanded: bool = True) -> dict:
    """러닝머신 구간 통계.

    · 각 구간 거리(km) = speed_kmh × (duration_min ÷ 60)
    · 총 시간(분/초), 총 거리(km), 평균 속도(km/h), 평균 페이스(초/km)
    · 구간별 누적 거리·누적 시간·평균 속도(rows)
    """
    segs = expand_segments(rows) if expanded else [
        clean_segment(r) for r in (rows or []) if isinstance(r, dict)]
    segs = [s for s in segs if s]
    errors = validate_segments(segs, expanded=False)

    out_rows: list[dict] = []
    total_min = 0.0
    total_km = 0.0
    max_speed = 0.0
    min_speed: Optional[float] = None
    high_segments = 0
    for idx, s in enumerate(segs, 1):
        sp = s.get("speed_kmh")
        du = s.get("duration_min")
        valid = (sp is not None and du is not None and 0 < sp <= MAX_SPEED_KMH and du > 0)
        dist = (sp * du / 60.0) if valid else 0.0
        start_min = total_min
        if valid:
            total_min += du
            total_km += dist
            max_speed = max(max_speed, sp)
            min_speed = sp if min_speed is None else min(min_speed, sp)
            if sp >= 10.0:
                high_segments += 1
        out_rows.append({
            "index": idx,
            "speed_kmh": sp,
            "duration_min": du,
            "label": s.get("label") or "",
            "incline_pct": s.get("incline_pct"),
            "distance_km": round(dist, 4),
            "start_min": round(start_min, 4),
            "end_min": round(total_min if valid else start_min, 4),
            "cum_min": round(total_min, 4),
            "cum_sec": int(round(total_min * 60)),
            "cum_km": round(total_km, 4),
        })

    total_sec = int(round(total_min * 60))
    avg_speed = (total_km / (total_min / 60.0)) if total_min > 0 else 0.0
    avg_pace = (total_sec / total_km) if total_km > 0 else None
    has_interval = bool(max_speed >= 10.0 and min_speed is not None
                        and (max_speed - min_speed) >= 3.0)
    return {
        "ok": not errors,
        "errors": errors,
        "has_segments": bool(segs),
        "count": len(out_rows),
        "total_min": round(total_min, 4),
        "total_sec": total_sec,
        "total_km": round(total_km, 4),
        "avg_speed_kmh": round(avg_speed, 2),
        "avg_pace_sec": (round(avg_pace, 1) if avg_pace else None),
        "max_speed_kmh": max_speed,
        "min_speed_kmh": min_speed or 0.0,
        "has_interval": has_interval,
        "high_segments": high_segments,
        "rows": out_rows,
    }


# ---------------------------------------------------------------- 압축 요약
def _same_item(a: dict, b: dict) -> bool:
    """반복 블록 비교용 — 속도·시간만 본다(라벨 차이는 무시)."""
    return (round(float(a.get("speed_kmh") or 0), 2) == round(float(b.get("speed_kmh") or 0), 2)
            and round(float(a.get("duration_min") or 0), 3) == round(float(b.get("duration_min") or 0), 3))


def _item_text(it: dict) -> str:
    return f"{_num(it.get('speed_kmh'))}×{_dur_text(it.get('duration_min'))}"


def compress_summary(rows, expanded: bool = True) -> str:
    """구간 목록을 한 줄로 압축한 요약.

    예) '4→6 웜업 · 6×2분 · (11×1분/6×2분)×3 · 12×13분 · 15×1분 · 5×3분'
    · 같은 라벨이 3개 이상 이어지며 속도가 오르/내리면 '시작→끝 라벨'로 묶는다.
    · 같은 (속도, 시간) 꼬리가 반복되면 '(a/b)×n'으로 접는다.
    """
    items = expand_segments(rows) if expanded else [
        clean_segment(r) for r in (rows or []) if isinstance(r, dict)]
    items = [it for it in items
             if it and it.get("speed_kmh") and it.get("duration_min")
             and it["speed_kmh"] > 0 and it["duration_min"] > 0]
    if not items:
        return ""
    out: list[str] = []
    i = 0
    n = len(items)
    while i < n:
        lbl = items[i].get("label") or ""
        # 1) 같은 라벨의 연속 구간(3개 이상, 서로 다른 속도, 단조 증가/감소) → '4→6 웜업'
        if lbl:
            j = i
            while j < n and (items[j].get("label") or "") == lbl:
                j += 1
            span = j - i
            if span >= 3:
                speeds = [round(float(it["speed_kmh"]), 2) for it in items[i:j]]
                inc = all(speeds[k] <= speeds[k + 1] for k in range(span - 1))
                dec = all(speeds[k] >= speeds[k + 1] for k in range(span - 1))
                if len(set(speeds)) >= 2 and (inc or dec):
                    out.append(f"{_num(speeds[0])}→{_num(speeds[-1])} {lbl}")
                    i = j
                    continue
        # 2) 반복 블록 찾기 — 가장 많이 덮는 (주기 p, 반복 r) 선택
        #    꼬리가 어중간하게 남는 주기(L % p != 0)는 건너뛰고 앞 구간을 먼저 낸다.
        #    예: '6×2분, (11×1분, 6×2분)×3' 에서 앞의 6×2분이 블록에 끌려 들어가지 않게.
        best_cov, best_p, best_r = 0, 0, 0
        max_p = min(8, (n - i) // 2)
        for p in range(1, max_p + 1):
            length = p
            while i + length < n and _same_item(items[i + length], items[i + length - p]):
                length += 1
            r = length // p
            if r >= 2 and length % p == 0 and length > best_cov:
                best_cov, best_p, best_r = length, p, r
        if best_r >= 2:
            if best_p == 1:
                unit = f"({_item_text(items[i])})"
            else:
                unit = "(" + "/".join(_item_text(it) for it in items[i:i + best_p]) + ")"
            out.append(f"{unit}×{best_r}")
            i += best_cov
        else:
            out.append(_item_text(items[i]))
            i += 1
    return " · ".join(out)


# ---------------------------------------------------------------- 한 줄 빠른 입력 파서
_HEADER_RE = re.compile(
    r"^\s*처음\s*\d+(?:\.\d+)?\s*(?:분|초|min|m)(?:은|는|간)?\s*(?:(?:speed|속도)\s*)?"
    r"(?=\d+(?:\.\d+)?\s*(?:으로|로)|\d+(?:\.\d+)?\s*(?:분|초|min|m))",
    re.I,
)
_CONNECTOR_RE = re.compile(
    r"(그\s*이후|그\s*후|그다음|그\s*다음|이후|그리고\s*나서|그리고|다음으로|이어서|그\s*뒤에?)")
_LABEL_WORD = (
    r"(?:웜업|워밍업|워밍\s*업|준비\s*운동|쿨다운|정리\s*운동|걷기|걷고|걷는|걸어|워킹|"
    r"뛰기|뛰고|뛰는|달리기|달리고|달려|질주|조깅|러닝|스퍼트)(?:하고|끝나고|마치고|후|나서)?"
)
_TOKEN_RE = re.compile(
    r"""
      (?P<sep>\|)
    | (?P<lparen>\()
    | (?P<rparen>\))
    | (?P<repeat>[x*]\s*\d+|\d+\s*(?:회|세트|번)\s*(?:반복(?:하기)?)?|반복)
    | (?P<sx>\d+(?:\.\d+)?\s*[x*]\s*\d+(?:\.\d+)?\s*(?:(?:분|min|m|초)(?:\s*\d+(?:\.\d+)?\s*초)?)?(?![a-zA-Z]))
    | (?P<speed_kw>(?:speed|속도)\s*\d+(?:\.\d+)?)
    | (?P<num_ro>\d+(?:\.\d+)?\s*(?:으로|로))
    | (?P<dur>\d+(?:\.\d+)?\s*(?:분|min|m|초)(?:\s*\d+(?:\.\d+)?\s*초)?(?![a-zA-Z]))
    | (?P<num>\d+(?:\.\d+)?)
    | (?P<label>""" + _LABEL_WORD + r""")
    """,
    re.I | re.X,
)

_LABEL_MAP = {
    "웜업": "웜업", "워밍업": "웜업", "워밍업": "웜업", "워밍": "웜업", "준비운동": "웜업",
    "쿨다운": "쿨다운", "정리운동": "쿨다운",
    "걷기": "걷기", "걷": "걷기", "걷는": "걷기", "걸어": "걷기", "워킹": "걷기",
    "뛰기": "뛰기", "뛰": "뛰기", "뛰는": "뛰기", "달리기": "뛰기", "달리": "뛰기",
    "달려": "뛰기", "질주": "뛰기", "조깅": "뛰기", "러닝": "뛰기", "스퍼트": "뛰기",
}


def _normalize_text(text: str) -> str:
    t = str(text or "").strip()
    if not t:
        return ""
    t = (t.replace("（", "(").replace("）", ")").replace("，", ",").replace("、", ",")
         .replace("×", "x").replace("✕", "x").replace("✖", "x").replace("＊", "*"))
    t = re.sub(r"\s+", " ", t)
    # "처음 5분은 speed 4로 1분 …" 의 '처음 5분은'은 총 시간 안내 문구라 구간이 아니다
    t = _HEADER_RE.sub(" ", t, count=1)
    t = _CONNECTOR_RE.sub(" | ", t)
    t = t.replace(",", " | ").replace("\n", " | ").replace(";", " | ")
    return t


def _parse_label_token(token: str) -> tuple[str, bool]:
    """라벨 토큰 → (정규 라벨, 절을 닫는 접속형인지)."""
    t = re.sub(r"\s+", "", token)
    conj = False
    for suf in ("하고", "끝나고", "마치고", "나서", "후", "뒤"):
        if t.endswith(suf) and len(t) > len(suf):
            t = t[:-len(suf)]
            conj = True
            break
    if not conj and t.endswith("고") and len(t) > 1:
        t = t[:-1]
        conj = True
    return _LABEL_MAP.get(t, ""), conj


def _duration_minutes(token: str) -> Optional[float]:
    """'1분'→1, '30초'→0.5, '1분 30초'→1.5, '2m'→2, '90min'→90."""
    t = token.lower()
    total = 0.0
    found = False
    for val, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(분|min|m|초)", t):
        v = float(val)
        if unit == "초":
            total += v / 60.0
        else:
            total += v
        found = True
    return round(total, 3) if found else None


def _count_of(token: str) -> Optional[int]:
    m = re.search(r"\d+", token or "")
    return int(m.group()) if m else None


def parse_treadmill_text(text: str) -> dict:
    """한 줄 빠른 입력 → 구간 목록.

    반환: {"ok", "segments", "warnings", "errors", "defaulted_count"}
      · segments: 펼쳐진 구간(각 {speed_kmh, duration_min, label, incline_pct, defaulted?})
      · 속도가 빠진 구간은 DEFAULT_WALK_KMH(5.0)로 채우고 warnings에 적는다.
    """
    warnings: list[str] = []
    errors: list[str] = []
    segs: list[dict] = []
    phrase_start = 0
    pending_speed: Optional[float] = None
    pending_label = ""
    paren_stack: list[dict] = []
    last_group: Optional[tuple] = None

    norm = _normalize_text(text)

    def add_segment(speed, duration, label=""):
        segs.append({"speed_kmh": speed, "duration_min": duration,
                     "label": label or "", "incline_pct": None})

    def apply_conjunctive(label: str):
        nonlocal pending_label
        applied = False
        for k in range(phrase_start, len(segs)):
            if not segs[k].get("label"):
                segs[k]["label"] = label
                applied = True
        if not applied:
            pending_label = label

    pos = 0
    while pos < len(norm):
        m = _TOKEN_RE.match(norm, pos)
        if not m:
            pos += 1
            continue
        pos = m.end()
        kind = m.lastgroup
        token = m.group()

        if kind == "sep":
            pending_speed = None
            pending_label = ""
            last_group = None
            phrase_start = len(segs)
        elif kind == "lparen":
            paren_stack.append({"group_start": len(segs), "phrase_start": phrase_start})
            phrase_start = len(segs)
            pending_speed = None
            pending_label = ""
            last_group = None
        elif kind == "rparen":
            if paren_stack:
                ctx = paren_stack.pop()
                last_group = (ctx["group_start"], len(segs))
            phrase_start = len(segs)
            pending_speed = None
            pending_label = ""
        elif kind == "repeat":
            count = _count_of(token)
            if count is None:
                count = 1
                warnings.append("반복 횟수를 찾지 못해 1회로 두었어요 — '3회 반복'처럼 횟수를 적어 주세요.")
            count = max(1, min(MAX_REPEAT, count))
            if last_group is not None and last_group[1] == len(segs):
                g_start, g_end = last_group
                block = copy.deepcopy(segs[g_start:g_end])
                if block and count > 1:
                    for _ in range(count - 1):
                        segs.extend(copy.deepcopy(block))
                last_group = None
            else:
                block = segs[phrase_start:len(segs)]
                if not block:
                    warnings.append(f"'{token.strip()}' 앞에 반복할 구간이 없어 건너뛰었어요.")
                elif count > 1:
                    for _ in range(count - 1):
                        segs.extend(copy.deepcopy(block))
            phrase_start = len(segs)
            pending_speed = None
            pending_label = ""
        elif kind == "sx":
            left, right = re.split(r"[x*]", token, maxsplit=1, flags=re.I)
            sp = _to_float(left.strip())
            if re.search(r"분|초|min|m", right, re.I):
                dur = _duration_minutes(right)
            else:
                num = re.search(r"\d+(?:\.\d+)?", right)
                dur = float(num.group()) if num else None
            if sp is not None and dur is not None:
                add_segment(sp, dur, pending_label)
                pending_label = ""
                pending_speed = None
                last_group = None
        elif kind == "speed_kw":
            val = re.search(r"\d+(?:\.\d+)?", token)
            if val:
                pending_speed = float(val.group())
                last_group = None
        elif kind == "num_ro":
            val = re.search(r"\d+(?:\.\d+)?", token)
            if val:
                pending_speed = float(val.group())
                last_group = None
        elif kind == "dur":
            dur = _duration_minutes(token)
            if dur is not None:
                if pending_speed is not None:
                    add_segment(pending_speed, dur, pending_label)
                else:
                    add_segment(None, dur, pending_label)
                pending_speed = None
                pending_label = ""
                last_group = None
        elif kind == "num":
            pending_speed = float(token)
            last_group = None
        elif kind == "label":
            lbl, conj = _parse_label_token(token)
            if not lbl:
                continue
            if conj:
                apply_conjunctive(lbl)
                phrase_start = len(segs)
                pending_speed = None
            else:
                if len(segs) > phrase_start and not segs[-1].get("label"):
                    segs[-1]["label"] = lbl
                else:
                    pending_label = lbl

    # 속도가 빠진 구간 → 기본 5.0 km/h로 채우고 알린다
    defaulted = []
    for idx, seg in enumerate(segs, 1):
        if seg.get("speed_kmh") is None:
            seg["speed_kmh"] = DEFAULT_WALK_KMH
            seg["defaulted"] = True
            defaulted.append((idx, seg.get("duration_min")))
    defaulted_count = len(defaulted)
    if defaulted_count:
        sample = ", ".join(f"{idx}번째 {_dur_text(du)}" for idx, du in defaulted[:3])
        more = " 외" if defaulted_count > 3 else ""
        warnings.append(
            f"속도가 빠진 구간 {defaulted_count}개({sample}{more})는 기본 "
            f"{_num(DEFAULT_WALK_KMH)} km/h로 채웠어요 — 실제 속도가 다르면 구간표에서 고쳐 주세요.")

    if not segs:
        errors.append("구간을 찾지 못했어요. 예: '4로 1분 5로 1분 (11로 1분 6으로 2분 걷기) 3회 반복 12로 13분'")
    else:
        errors.extend(validate_segments(segs, expanded=False))

    return {
        "ok": bool(segs) and not errors,
        "segments": segs,
        "warnings": warnings,
        "errors": errors,
        "defaulted_count": defaulted_count,
    }


# ---------------------------------------------------------------- 계단 그래프 SVG
_TIER_COLORS = (
    (WALK_MAX_KMH, "#38E1FF"),     # 걷기 — 시안
    (STEADY_MAX_KMH, "#B6FF3B"),   # 조깅/지속 — 민트(볼트)
    (FAST_MAX_KMH, "#FFC93A"),     # 빠른 달리기 — 주황(골드)
    (float("inf"), "#FF6B6B"),     # 질주 — 코랄
)


def _tier_color(speed) -> str:
    for limit, color in _TIER_COLORS:
        if speed <= limit:
            return color
    return "#FF6B6B"


def _svg_text(value) -> str:
    return html.escape(str(value), quote=True)


def profile_svg(rows, width: int = 420, height: int = 210, compact: bool = False,
                expanded: bool = True) -> str:
    """러닝머신 속도 프로파일 계단 그래프 — 외부 라이브러리 없는 인라인 SVG.

    · 시간축(분)·속도축(km/h) 격자, 구간별 막대(걷기=시안 / 지속=민트 / 빠름=주황 / 질주=코랄)
    · 평균 속도 점선, 최고 속도 표시, 폭이 충분하면 구간별 속도 숫자(compact=True면 생략)
    · 기본 폭 420 — 390px 폰 화면에서 글자가 읽히도록 좁게 잡는다(viewBox가 100%로 늘어남).
    · 구간이 없거나 계산 불가면 빈 문자열
    """
    stats = segment_stats(rows, expanded=expanded)
    if not stats["has_segments"] or stats["total_min"] <= 0 or stats["total_km"] <= 0:
        return ""
    valid_rows = [r for r in stats["rows"]
                  if r["speed_kmh"] is not None and r["duration_min"]
                  and r["speed_kmh"] > 0 and r["duration_min"] > 0
                  and 0 < r["speed_kmh"] <= MAX_SPEED_KMH]
    if not valid_rows:
        return ""

    total_min = stats["total_min"]
    max_speed = stats["max_speed_kmh"]
    avg_speed = stats["avg_speed_kmh"]
    y_max = max(10.0, math.ceil(max_speed / 5.0) * 5.0)

    pad_l, pad_r, pad_t, pad_b = (30, 10, 16, 20) if not compact else (28, 8, 14, 18)
    plot_w = max(40.0, width - pad_l - pad_r)
    plot_h = max(30.0, height - pad_t - pad_b)

    def X(minute: float) -> float:
        return pad_l + plot_w * (max(0.0, min(total_min, minute)) / total_min)

    def Y(speed: float) -> float:
        return pad_t + plot_h * (1.0 - max(0.0, min(y_max, speed)) / y_max)

    font = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif"
    parts: list[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" '
        f'class="tm-profile-svg" data-tm-profile="1" role="img" preserveAspectRatio="xMidYMid meet" '
        f'aria-label="{_svg_text("러닝머신 속도 프로파일 · 총 " + fmt_clock(stats["total_sec"]) + " · " + f"{stats['total_km']:.2f}" + "km · 평균 " + _num(avg_speed) + "km/h · 최고 " + _num(max_speed) + "km/h")}" '
        f'style="display:block;width:100%;height:auto;max-width:100%;font-family:{font}">')
    parts.append(f'<rect x="0" y="0" width="{width}" height="{height}" rx="14" '
                 f'fill="#0E1418" stroke="rgba(255,255,255,0.08)" stroke-width="1"/>')

    # Y축 격자 + 눈금 (0 / 중간 / 최고 눈금)
    y_ticks = (0.0, y_max / 2.0, y_max)
    for v in y_ticks:
        y = Y(v)
        parts.append(f'<line x1="{pad_l:.1f}" y1="{y:.1f}" x2="{width - pad_r:.1f}" y2="{y:.1f}" '
                     f'stroke="rgba(255,255,255,0.08)" stroke-width="1"/>')
        parts.append(f'<text x="{pad_l - 5:.1f}" y="{y + 3.5:.1f}" text-anchor="end" '
                     f'font-size="10" fill="#8A99A0">{_num(v)}</text>')

    # X축 눈금 (분) — 눈금 간격은 총 시간에 맞춰 고른다
    step = 1
    for cand in (1, 2, 5, 10, 15, 20, 30, 60):
        step = cand
        if total_min / cand <= 6:
            break
    t = 0.0
    tick_vals = []
    while t < total_min - 1e-9:
        tick_vals.append(t)
        t += step
    tick_vals.append(total_min)
    for i, tm in enumerate(tick_vals):
        x = X(tm)
        if 0 < i < len(tick_vals) - 1:
            parts.append(f'<line x1="{x:.1f}" y1="{pad_t:.1f}" x2="{x:.1f}" y2="{pad_t + plot_h:.1f}" '
                         f'stroke="rgba(255,255,255,0.05)" stroke-width="1"/>')
        label = f"{_num(tm)}분" if i == len(tick_vals) - 1 else _num(tm)
        anchor = "end" if i == len(tick_vals) - 1 else ("start" if i == 0 and tm == 0 else "middle")
        if i == 0:
            anchor = "start"
        parts.append(f'<text x="{x:.1f}" y="{height - 5:.1f}" text-anchor="{anchor}" '
                     f'font-size="9.5" fill="#8A99A0">{label}</text>')

    # 구간별 계단 막대
    base_y = Y(0)
    for r in valid_rows:
        x0 = X(r["start_min"]) + 0.6
        x1 = X(r["end_min"]) - 0.6
        bw = max(1.4, x1 - x0)
        y = Y(r["speed_kmh"])
        bh = max(1.4, base_y - y)
        rx = 2 if bw >= 4 else 0
        color = _tier_color(r["speed_kmh"])
        parts.append(f'<rect x="{x0:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
                     f'rx="{rx}" fill="{color}" fill-opacity="0.88"/>')
        if not compact and len(valid_rows) <= 16:
            num_txt = _num(r["speed_kmh"])
            if bw >= 7 + 5.0 * len(num_txt):
                parts.append(f'<text x="{(x0 + x1) / 2:.1f}" y="{max(pad_t + 12.0, y - 3):.1f}" '
                             f'text-anchor="middle" font-size="9.5" font-weight="700" '
                             f'fill="#E8F0EA">{num_txt}</text>')

    # 평균 속도 점선
    y_avg = Y(avg_speed)
    parts.append(f'<line x1="{pad_l:.1f}" y1="{y_avg:.1f}" x2="{width - pad_r:.1f}" y2="{y_avg:.1f}" '
                 f'stroke="#FFFFFF" stroke-opacity="0.45" stroke-width="1" stroke-dasharray="4 4"/>')
    # 평균 점선 — 라벨은 왼쪽(웜업 구간 위 빈 공간)에 두어 막대와 겹치지 않게 한다
    avg_txt_y = y_avg + 11 if (y_avg + 11) < (base_y - 4) else y_avg - 4
    parts.append(f'<text x="{pad_l + 4:.1f}" y="{avg_txt_y:.1f}" '
                 f'text-anchor="start" font-size="9.5" fill="#DDE6E0">평균 {_num(avg_speed)}</text>')
    parts.append(f'<text x="{pad_l + 4:.1f}" y="{pad_t - 4 if pad_t >= 12 else pad_t + 10:.1f}" '
                 f'text-anchor="start" font-size="10" font-weight="700" '
                 f'fill="#FFC93A">최고 {_num(max_speed)} km/h</text>')
    parts.append('</svg>')
    return "".join(parts)
