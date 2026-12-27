# -*- coding: utf-8 -*-
"""RunEveryDay AI 러닝 코치 — 데이터·스포츠과학 룰 기반 엔진(외부 API·유료 키 없이 즉시 동작).

LLM 없이도 다음을 계산해 바로 답한다.
  · 기록 하나의 훈련 유형(회복주/이지런/템포런/인터벌/LSD) 판정
  · 급성/만성 부하 비율(ACWR)로 과훈련·부상 위험 경고
  · 등록 직후 보여줄 2~3줄 피드백과 '다음 스텝' 처방(거리·목표 페이스·휴식)
  · 대회 D-day에 맞춘 주차별 훈련 로드맵(기초 → 빌드업 → 피크 → 테이퍼링)
  · Riegel 공식 기반 예상 완주 기록(5K/10K/하프/풀)
  · 주간 컨디션 점수와 오늘의 추천 훈련

DB·Streamlit에 의존하지 않는 순수 함수만 둔다(단위 테스트에서 그대로 검증).
Streamlit secrets에 선택적 LLM 키(OPENAI_API_KEY 등)가 있으면, 이 엔진이 만든 요약을
문장으로 다듬는 데만 쓸 수 있도록 화면 쪽에서 확장 지점을 열어 둔다(없어도 100% 동작).
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Iterable, Optional

from utils import treadmill
from utils.constants import HOF_EVENTS, HOF_KM, HOF_LABELS

# ============================================================
# 훈련 유형
# ============================================================
TRAINING_TYPES = {
    "recovery": {"key": "recovery", "label": "회복주", "emoji": "🌿",
                 "desc": "아주 편안한 페이스로 몸을 푸는 러닝"},
    "easy": {"key": "easy", "label": "이지런", "emoji": "🙂",
             "desc": "대화가 가능한 편안한 페이스의 기본 러닝"},
    "tempo": {"key": "tempo", "label": "템포런", "emoji": "🔥",
              "desc": "숨이 조금 차는 '편안하게 힘든' 페이스"},
    "interval": {"key": "interval", "label": "인터벌", "emoji": "⚡",
                 "desc": "짧고 빠르게 심폐를 끌어올리는 스피드 훈련"},
    "long": {"key": "long", "label": "LSD 롱런", "emoji": "🛣️",
             "desc": "천천히 길게, 지구력과 지방 연소를 키우는 러닝"},
}

# 거리 종목: 키 -> (표시명, km)
RACE_DISTANCES = {e["key"]: (e["label"], e["km"]) for e in HOF_EVENTS}
RACE_KEYS = [e["key"] for e in HOF_EVENTS]

# ACWR(급성:만성 부하 비율) 판정 구간 — 스포츠과학에서 널리 쓰는 0.8~1.3 최적 구간
ACWR_UNDER = 0.8
ACWR_HIGH = 1.3
ACWR_DANGER = 1.5

# 종목별 주간 권장 거리 상한(무리한 로드맵 방지)
WEEKLY_CAP_KM = {"5k": 30.0, "10k": 45.0, "half": 60.0, "full": 75.0}
# 종목별 롱런 상한
LONG_CAP_KM = {"5k": 8.0, "10k": 15.0, "half": 24.0, "full": 34.0}
# 종목별 기준 주간 주행량(기록이 없을 때 시작점)
BASE_WEEKLY_KM = {"5k": 12.0, "10k": 20.0, "half": 30.0, "full": 38.0}


def _f(value, default: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(out) or math.isinf(out):
        return default
    return out


def _to_date(value) -> Optional[dt.date]:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    text = str(value or "").strip()[:10]
    if not text:
        return None
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        return None


def _today(day=None) -> dt.date:
    return _to_date(day) or dt.date.today()


def _km(run: dict) -> float:
    return _f((run or {}).get("distance_km"))


def _pace(run: dict) -> float:
    pace = _f((run or {}).get("pace_sec"))
    if pace > 0:
        return pace
    dur = _f((run or {}).get("duration_sec"))
    km = _km(run)
    return dur / km if km > 0 and dur > 0 else 0.0


def fmt_pace(seconds) -> str:
    sec = _f(seconds)
    if sec <= 0:
        return "-"
    m, s = divmod(int(round(sec)), 60)
    return f"{m}'{s:02d}\"/km"


def fmt_km(km) -> str:
    value = _f(km)
    return f"{value:.1f}".rstrip("0").rstrip(".") if value % 1 else f"{value:.0f}"


# ============================================================
# 기록 하나 판정
# ============================================================
def classify_run(km, pace_sec, duration_sec: float = 0, after_hard: bool = False,
                 weekly_km: float = 0.0) -> dict:
    """러닝 한 건의 훈련 유형을 판정한다.

    km·pace_sec만으로 판정하고, duration_sec·after_hard·weekly_km는 보정에만 쓴다.
    """
    km = _f(km)
    pace = _f(pace_sec)
    duration = _f(duration_sec) or (km * pace if pace else 0)
    if km <= 0 or pace <= 0:
        return {**TRAINING_TYPES["easy"], "why": "거리·페이스 정보가 부족해 기본값으로 봤어요."}

    # 15km 이상은 페이스와 무관하게 지구력 훈련(롱런)
    if km >= 15 or (km >= 12 and duration >= 4800):
        key, why = "long", f"{fmt_km(km)}km를 {fmt_pace(pace)}로 길게 이어 갔어요"
    elif after_hard and pace > 340:
        key, why = "recovery", "전날 강한 훈련 뒤라 편안한 페이스로 본 회복주예요"
    elif pace <= 290:
        key = "interval" if km < 6 else "tempo"
        why = f"{fmt_pace(pace)}의 빠른 페이스"
    elif pace <= 340:
        key, why = "tempo", f"{fmt_pace(pace)}는 '편안하게 힘든' 템포 구간이에요"
    elif pace <= 405:
        key, why = "easy", f"{fmt_pace(pace)}는 대화가 가능한 이지 페이스예요"
    else:
        key, why = "recovery", f"{fmt_pace(pace)}의 아주 편안한 페이스"

    # 짧고 아주 빠른 러닝은 인터벌로 본다(예: 20분 4km)
    if key == "tempo" and km <= 6 and pace <= 290:
        key, why = "interval", f"{fmt_km(km)}km를 {fmt_pace(pace)}로 짧고 빠르게 끊었어요"

    info = dict(TRAINING_TYPES[key])
    info["why"] = why
    return info


# ============================================================
# 부하(ACWR)
# ============================================================
def recent_load(runs: Iterable[dict], today=None) -> dict:
    """최근 7일/28일 거리·횟수·최장거리·최고 페이스·마지막 러닝 경과일."""
    day = _today(today)
    d7 = day - dt.timedelta(days=6)
    d28 = day - dt.timedelta(days=27)
    km7 = km28 = 0.0
    cnt7 = cnt28 = 0
    longest28 = 0.0
    best_pace28 = 0.0
    days28: set = set()
    last_date = None
    for run in runs or []:
        run_date = _to_date((run or {}).get("date"))
        if not run_date or run_date > day:
            continue
        km = _km(run)
        if d28 <= run_date <= day:
            km28 += km
            cnt28 += 1
            days28.add(run_date)
            longest28 = max(longest28, km)
            pace = _pace(run)
            if pace > 0 and km >= 3 and (best_pace28 == 0 or pace < best_pace28):
                best_pace28 = pace
        if d7 <= run_date <= day:
            km7 += km
            cnt7 += 1
        if last_date is None or run_date > last_date:
            last_date = run_date
    ratio = None
    if km28 > 0:
        chronic = km28 / 4.0
        ratio = round(km7 / chronic, 2) if chronic > 0 else None
    return {
        "today": day.isoformat(),
        "km7": round(km7, 2), "km28": round(km28, 2),
        "count7": cnt7, "count28": cnt28,
        "days28": len(days28),
        "longest28": round(longest28, 2),
        "best_pace28": round(best_pace28) if best_pace28 else 0,
        "avg_weekly28": round(km28 / 4.0, 2),
        "acwr": ratio,
        "acwr_reliable": ratio is not None and len(days28) >= 6,
        "days_since_last": (day - last_date).days if last_date else None,
    }


def acwr(km7, km28) -> Optional[float]:
    """급성(7일)/만성(28일 평균) 부하 비율."""
    km7 = _f(km7)
    km28 = _f(km28)
    if km28 <= 0:
        return None
    return round(km7 / (km28 / 4.0), 2)


def load_status(ratio, days_known: Optional[int] = None) -> dict:
    """ACWR 값 → 위험 단계 dict.

    days_known(기록이 있는 날 수)이 6일 미만이면 판정을 보류한다 — 기록 첫 주에
    만성 부하가 작아 비율이 2~4배로 튀는 것을 과훈련으로 오해하지 않게 하기 위해서다.
    """
    if ratio is None:
        return {"key": "unknown", "label": "데이터 수집 중", "color": "#8A99A0", "emoji": "🧪",
                "advice": "기록이 2주쯤 쌓이면 부하 분석이 정확해져요. 지금은 편하게 달리세요."}
    if days_known is not None and days_known < 6:
        return {"key": "unknown", "label": "데이터 수집 중", "color": "#8A99A0", "emoji": "🧪",
                "advice": "아직 기록이 적어 부하 판정을 보류했어요. 꾸준히 남겨 주세요."}
    if ratio < ACWR_UNDER:
        return {"key": "under", "label": "여유 구간", "color": "#38E1FF", "emoji": "😌",
                "advice": "부하가 만성 수준보다 낮아요. 몸이 가볍다면 조금씩 늘려도 좋아요."}
    if ratio <= ACWR_HIGH:
        return {"key": "sweet", "label": "적정 부하", "color": "#B6FF3B", "emoji": "✅",
                "advice": "부상 위험이 가장 낮은 최적 구간이에요. 지금 리듬을 유지하세요."}
    if ratio <= ACWR_DANGER:
        return {"key": "high", "label": "부하 급증", "color": "#FFC93A", "emoji": "⚠️",
                "advice": "지난주보다 부하가 확 늘었어요. 다음은 가볍게, 수면과 스트레칭을 챙기세요."}
    return {"key": "danger", "label": "과훈련 위험", "color": "#FF6B6B", "emoji": "🚨",
            "advice": "부하가 급격히 뛰었어요. 1~2일은 쉬거나 걷기로 회복하는 게 안전해요."}


# ============================================================
# 등록 직후 피드백 + 다음 스텝 처방
# ============================================================
def _previous_run(runs: list, run: dict) -> Optional[dict]:
    run_date = _to_date((run or {}).get("date"))
    candidates = []
    for other in runs or []:
        if str((other or {}).get("_id")) and str(other.get("_id")) == str((run or {}).get("_id")):
            continue
        other_date = _to_date((other or {}).get("date"))
        if other_date and run_date and other_date < run_date:
            candidates.append((other_date, other))
    if not candidates:
        return None
    return max(candidates, key=lambda pair: pair[0])[1]


def next_step(runs: Iterable[dict], load: Optional[dict] = None, goal: Optional[dict] = None,
              today=None) -> dict:
    """다음 러닝 처방: 권장 거리·목표 페이스·휴식일."""
    runs = list(runs or [])
    load = load or recent_load(runs, today)
    status = load_status(load.get("acwr"), load.get("days28", 28))
    base_pace = _f(load.get("best_pace28")) or 420.0
    avg_weekly = _f(load.get("avg_weekly28"))
    goal_key = (goal or {}).get("distance")
    goal_long = LONG_CAP_KM.get(goal_key, 12.0)

    if not runs:
        return {"title": "첫 3km 이지런", "km": 3.0, "pace": fmt_pace(450),
                "rest": "러닝 후 1일 휴식", "kind": "easy",
                "why": "첫 기록이 쌓이면 몸에 맞는 페이스와 거리를 자동으로 잡아 드려요."}

    if status["key"] == "danger":
        return {"title": "완전 휴식 (또는 20분 걷기)", "km": 0.0, "pace": "-",
                "rest": "1~2일", "kind": "rest",
                "why": f"7일 부하가 28일 평균의 {load['acwr']}배예요. 지금 더 달리면 부상 위험이 커져요."}
    if status["key"] == "high":
        return {"title": "회복주 4km", "km": 4.0, "pace": fmt_pace(base_pace + 55),
                "rest": "하루는 완전 휴식", "kind": "recovery",
                "why": f"급성 부하가 {load['acwr']}배로 올라왔어요. 페이스를 1분가량 늦춰 몸을 식혀 주세요."}

    difficulty = (load.get("longest28") or 0) >= 12 or (load.get("best_pace28") or 999) <= 330
    if difficulty:
        km = min(goal_long, max(4.0, round(avg_weekly * 0.35 * 2) / 2))
    else:
        km = min(goal_long, max(3.0, round(avg_weekly * 0.4 * 2) / 2))
    km = round(min(km, 22.0), 1)

    # 마지막 러닝 유형으로 다음 훈련을 번갈아 배치한다
    last = classify_run(_km(runs[-1]) if runs else 0, _pace(runs[-1]) if runs else 0) if runs else None
    last_key = (last or {}).get("key")
    if last_key in ("tempo", "interval"):
        return {"title": f"회복 위주 이지런 {fmt_km(km)}km", "km": km, "pace": fmt_pace(base_pace + 40),
                "rest": "내일은 휴식", "kind": "easy",
                "why": "빠른 훈련 다음날은 느리게 달려야 다음 스피드 세션의 질이 올라가요."}
    if last_key == "long":
        return {"title": f"회복주 {fmt_km(min(5.0, km))}km", "km": round(min(5.0, km), 1),
                "pace": fmt_pace(base_pace + 55), "rest": "하루 휴식", "kind": "recovery",
                "why": "롱런 다음날은 다리 근육이 회복 중이에요. 아주 가볍게만 움직이세요."}
    if status["key"] == "under":
        return {"title": f"템포런 {fmt_km(km)}km", "km": km, "pace": fmt_pace(base_pace + 10),
                "rest": "2일 뒤 롱런", "kind": "tempo",
                "why": "부하가 여유 구간이에요. 조금 자극을 주면 같은 거리를 더 쉽게 뛸 수 있어요."}
    return {"title": f"이지런 {fmt_km(km)}km", "km": km, "pace": fmt_pace(base_pace + 35),
            "rest": "주 1회 완전 휴식", "kind": "easy",
            "why": "쉬는 페이스로 쌓는 거리가 결국 기록을 만듭니다."}


def _treadmill_line(run: dict) -> str:
    """v3.3.0 — 러닝머신 구간·인터벌 기록이 있으면 한 줄로 요약(없으면 빈 문자열)."""
    segs = treadmill.segments_of(run)
    if not segs:
        return ""
    st = treadmill.segment_stats(segs, expanded=False)
    if not st.get("has_segments"):
        return ""
    mx = float(st.get("max_speed_kmh") or 0)
    mx_txt = f"{mx:.2f}".rstrip("0").rstrip(".") or "0"
    line = (f"🏠 러닝머신 구간 {st['count']}개 · 총 {treadmill.fmt_clock(st['total_sec'])} · "
            f"최고 {mx_txt}km/h")
    if st.get("has_interval"):
        line += f" · ⚡ 인터벌 포함(고속 {st.get('high_segments', 0)}구간)"
    else:
        line += " · 인터벌 없음(일정 속도)"
    return line + "."


def run_feedback(run: dict, runs: Iterable[dict], goal: Optional[dict] = None,
                 today=None) -> dict:
    """방금 등록한 러닝에 대한 3줄 피드백 + 다음 스텝."""
    runs = list(runs or [])
    km = _km(run)
    pace = _pace(run)
    duration = _f((run or {}).get("duration_sec"))
    load = recent_load(runs, today)
    status = load_status(load.get("acwr"), load.get("days28", 28))
    prev = _previous_run(runs, run)
    after_hard = bool(prev) and classify_run(_km(prev), _pace(prev))["key"] in ("tempo", "interval", "long")
    kind = classify_run(km, pace, duration, after_hard=after_hard, weekly_km=load["km7"])
    nxt = next_step(runs, load, goal, today)

    # 1) 오늘 기록 요약
    when = _to_date((run or {}).get("date"))
    date_txt = f"{when.month}/{when.day} " if when else ""
    line1 = f"{date_txt}{fmt_km(km)}km · {fmt_pace(pace)} → {kind['emoji']} {kind['label']}에 가까워요."
    comps = []
    last_pace = _pace(prev) if prev else 0
    if last_pace:
        diff = pace - last_pace
        if abs(diff) >= 8:
            comps.append(f"직전 기록보다 {'느린' if diff > 0 else '빠른'} 페이스")
    avg_weekly = load["avg_weekly28"]
    if avg_weekly:
        if pace and load.get("best_pace28") and pace < load["best_pace28"]:
            comps.append("최근 4주 최고 페이스 갱신")
        if km >= max(avg_weekly * 0.4, 8):
            comps.append("주간 누적을 끌어올린 러닝")
    if comps:
        line1 += " " + " · ".join(comps[:2])

    # 2) 부하
    if status["key"] == "unknown":
        line2 = f"최근 7일 {fmt_km(load['km7'])}km / 28일 {fmt_km(load['km28'])}km — 기록이 더 쌓이면 부하 경고가 정확해져요."
    else:
        line2 = (f"최근 7일 {fmt_km(load['km7'])}km / 28일 {fmt_km(load['km28'])}km "
                 f"→ 급성:만성 부하 {load['acwr']}배, {status['emoji']} {status['label']}.")
        if status["key"] in ("high", "danger"):
            line2 += " " + status["advice"]

    # 3) 목표/리듬
    goal_days = None
    goal_name = ""
    if goal and (goal.get("date") or goal.get("name")):
        gdate = _to_date(goal.get("date"))
        if gdate:
            goal_days = (gdate - _today(today)).days
        goal_name = str(goal.get("name") or RACE_DISTANCES.get(goal.get("distance"), ("대회",))[0])
    if goal_days is not None and goal_days >= 0:
        line3 = f"🎯 {goal_name} D-{goal_days} · 이번 주 {load['count7']}회 · 다음은 '{nxt['title']}' 추천."
    else:
        line3 = f"이번 주 {load['count7']}회 · 이번 달 {load['count28']}회 페이스로 달리고 있어요. 다음은 '{nxt['title']}' 추천."

    lines = [line1]
    seg_line = _treadmill_line(run or {})
    if seg_line:
        lines.append(seg_line)
    lines += [line2, line3]
    return {
        "type": kind,
        "load": load,
        "status": status,
        "lines": lines,
        "next": nxt,
        "km": km,
        "pace": pace,
    }


# ============================================================
# 주간 컨디션 점수
# ============================================================
def weekly_condition(runs: Iterable[dict], today=None, goal: Optional[dict] = None) -> dict:
    """0~100 컨디션 점수와 구성 요소."""
    load = recent_load(runs, today)
    status = load_status(load.get("acwr"), load.get("days28", 28))
    target = _f(load.get("avg_weekly28")) or BASE_WEEKLY_KM.get((goal or {}).get("distance"), 15.0)
    target = max(8.0, target)

    volume = min(35.0, (load["km7"] / target) * 35.0) if load["km7"] else 0.0
    frequency = min(25.0, (load["count7"] / 4.0) * 25.0)
    load_pts = {"sweet": 25.0, "under": 18.0, "high": 12.0, "danger": 4.0, "unknown": 15.0}[status["key"]]
    recency = 0.0
    if load["days_since_last"] is not None:
        recency = {0: 15.0, 1: 15.0, 2: 12.0, 3: 9.0, 4: 6.0, 5: 4.0, 6: 2.0}.get(load["days_since_last"], 0.0)
    score = int(max(0.0, min(100.0, round(volume + frequency + load_pts + recency))))
    if score >= 80:
        label, color, emoji = "최상", "#B6FF3B", "🔥"
    elif score >= 65:
        label, color, emoji = "좋음", "#B6FF3B", "💪"
    elif score >= 50:
        label, color, emoji = "보통", "#FFC93A", "🙂"
    elif score >= 35:
        label, color, emoji = "주의", "#FFC93A", "😮‍💨"
    else:
        label, color, emoji = "회복 필요", "#FF6B6B", "🛌"
    return {"score": score, "label": label, "color": color, "emoji": emoji,
            "parts": {"volume": round(volume, 1), "frequency": round(frequency, 1),
                      "load": load_pts, "recency": recency},
            "load": load, "status": status}


# ============================================================
# 예상 완주 기록 (Riegel)
# ============================================================
def riegel(time_sec, from_km, to_km, exponent: float = 1.06) -> int:
    """Riegel 공식: T2 = T1 × (D2/D1)^1.06."""
    time_sec = _f(time_sec)
    from_km = _f(from_km)
    to_km = _f(to_km)
    if time_sec <= 0 or from_km <= 0 or to_km <= 0:
        return 0
    return int(round(time_sec * (to_km / from_km) ** exponent))


def predictions(runs: Iterable[dict], today=None) -> dict:
    """종목별 예상 완주 기록. 근거가 약한 종목은 None을 돌려준다.

    - 기준 기록은 목표 거리의 50% 이상을 달린 러닝만 쓴다(짧은 기록으로 긴 거리를 과대평가하지 않도록).
    - 그중 Riegel 예상 기록이 가장 빠른 기록을 '현재 실력'으로 본다.
    """
    runs = [r for r in (runs or []) if _km(r) >= 3 and _pace(r) > 0]
    out = {}
    for key in RACE_KEYS:
        target_km = HOF_KM[key]
        min_ref = max(3.0, target_km * 0.5)
        best = None
        source = None
        for run in runs:
            km = _km(run)
            if km < min_ref:
                continue
            sec = _f(run.get("duration_sec")) or km * _pace(run)
            est = riegel(sec, km, target_km)
            if est and (best is None or est < best):
                best = est
                source = run
        out[key] = {
            "key": key,
            "label": HOF_LABELS[key],
            "km": target_km,
            "time_sec": best,
            "time_label": fmt_record_time(best) if best else None,
            "pace": fmt_pace(best / target_km) if best else None,
            "source_km": round(_km(source), 2) if source else None,
            "source_pace": fmt_pace(_pace(source)) if source else None,
        }
    return out


def fmt_record_time(seconds) -> str:
    sec = int(_f(seconds))
    if sec <= 0:
        return "-"
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ============================================================
# 대회 로드맵
# ============================================================
PHASE_META = {
    "base": {"label": "기초", "emoji": "🧱", "color": "#38E1FF"},
    "build": {"label": "빌드업", "emoji": "🧗", "color": "#B6FF3B"},
    "peak": {"label": "피크", "emoji": "🔥", "color": "#FFC93A"},
    "taper": {"label": "테이퍼링", "emoji": "🪶", "color": "#FF8FB1"},
}

_KEY_SESSIONS = {
    "base": {
        "5k": "이지런 + 스트라이드 20초×6",
        "10k": "이지런 + 스트라이드 20초×6",
        "half": "주말 롱런 (대화 가능한 페이스)",
        "full": "주말 롱런 (천천히, 2시간 이내)",
    },
    "build": {
        "5k": "인터벌 400m×8 (레이스 페이스보다 약간 빠르게)",
        "10k": "템포런 3km×2 (레이스 페이스)",
        "half": "템포런 5km + 주말 롱런",
        "full": "주말 롱런 점증 (레이스 페이스 +60초)",
    },
    "peak": {
        "5k": "레이스 페이스 3km 타임 체크",
        "10k": "레이스 페이스 5km 페이스 체크",
        "half": "레이스 페이스 10km 페이스 체크",
        "full": "레이스 페이스 15km 페이스 체크",
    },
    "taper": {
        "5k": "짧고 가볍게 — 이지런 20분 + 스트라이드",
        "10k": "짧고 가볍게 — 이지런 30분 + 스트라이드",
        "half": "이지런 40분, 거리 줄이고 페이스 유지",
        "full": "이지런 50분 + 대회 페이스 3km",
    },
}


def _phase_split(weeks_total: int) -> list:
    """총 주차 → [(phase, 주수)] — 기초 → 빌드업 → 피크 → 테이퍼링 순서."""
    n = max(1, int(weeks_total))
    if n <= 2:
        return [("taper", n)]
    if n == 3:
        return [("base", 1), ("build", 1), ("taper", 1)]
    if n == 4:
        return [("base", 1), ("build", 1), ("peak", 1), ("taper", 1)]
    taper = max(1, min(3, int(round(n * 0.18))))
    peak = max(1, min(3, int(round(n * 0.22))))
    build = max(1, int(round(n * 0.32)))
    base = n - taper - peak - build
    while base < 1 and build > 1:
        build -= 1
        base = n - taper - peak - build
    while base < 1 and peak > 1:
        peak -= 1
        base = n - taper - peak - build
    if base < 1:
        taper = max(1, n - peak - build)
        base = max(0, n - taper - peak - build)
    chunks = [("base", base), ("build", build), ("peak", peak), ("taper", taper)]
    return [(phase, count) for phase, count in chunks if count > 0]


def race_roadmap(goal: Optional[dict], today=None, base_weekly_km: Optional[float] = None,
                 runs: Optional[Iterable[dict]] = None) -> dict:
    """대회 목표 → 남은 주차에 맞춘 주차별 훈련 로드맵.

    goal = {"name": "2027 서울마라톤", "distance": "10k", "date": "2027-03-21"}
    """
    day = _today(today)
    goal = goal or {}
    gdate = _to_date(goal.get("date"))
    key = goal.get("distance") if goal.get("distance") in RACE_KEYS else None
    if not gdate or not key:
        return {"ok": False, "reason": "대회 날짜와 종목을 먼저 정해 주세요.", "weeks": []}
    days_left = (gdate - day).days
    if days_left < 0:
        return {"ok": False, "reason": "이미 지난 대회예요. 새 목표를 등록해 주세요.", "weeks": []}

    weeks_total = max(1, math.ceil(max(days_left, 1) / 7))
    weeks_total = min(weeks_total, 40)

    if base_weekly_km is None:
        recent = _f(recent_load(runs or [], day).get("avg_weekly28"))
        # 기록이 적은 러너도 종목에 맞는 최소 주행량에서 시작한다
        base_weekly_km = max(recent, BASE_WEEKLY_KM[key] * 0.6) if recent > 0 else BASE_WEEKLY_KM[key]
    base_weekly_km = max(6.0, min(_f(base_weekly_km), WEEKLY_CAP_KM[key] * 0.85))

    label, target_km = RACE_DISTANCES[key]
    chunks = _phase_split(weeks_total)
    weeks = []
    idx = 0
    monday = day - dt.timedelta(days=day.weekday())
    for phase, count in chunks:
        for i in range(count):
            idx += 1
            if phase == "base":
                factor = 0.72 + 0.1 * min(i, 3)
            elif phase == "build":
                factor = 0.95 + 0.06 * min(i, 3)
            elif phase == "peak":
                factor = 1.12 if i == 0 else 1.0
            else:
                factor = 0.62 if i == 0 else (0.5 if i == 1 else 0.38)
            km = round(min(WEEKLY_CAP_KM[key], base_weekly_km * factor) * 2) / 2
            long_km = round(min(LONG_CAP_KM[key], max(km * 0.45, 4.0)) * 2) / 2
            start = monday + dt.timedelta(weeks=idx - 1)
            end = start + dt.timedelta(days=6)
            meta = PHASE_META[phase]
            weeks.append({
                "week": idx,
                "phase": phase,
                "phase_label": meta["label"],
                "emoji": meta["emoji"],
                "color": meta["color"],
                "start": start.isoformat(),
                "end": end.isoformat(),
                "km": km,
                "long_km": long_km,
                "key": _KEY_SESSIONS[phase][key],
                "note": _phase_note(phase, key, km, long_km),
            })
    current = next((w for w in weeks if w["start"] <= day.isoformat() <= w["end"]), weeks[0] if weeks else None)
    return {
        "ok": True,
        "reason": "",
        "goal": {"name": str(goal.get("name") or label), "distance": key, "label": label,
                 "date": gdate.isoformat(), "km": target_km},
        "days_left": days_left,
        "weeks_total": weeks_total,
        "weeks": weeks,
        "current": current,
        "phases": [{"phase": p, "label": PHASE_META[p]["label"], "emoji": PHASE_META[p]["emoji"],
                    "weeks": sum(1 for w in weeks if w["phase"] == p)} for p in ("base", "build", "peak", "taper")
                   if any(w["phase"] == p for w in weeks)],
    }


def _phase_note(phase: str, key: str, km: float, long_km: float) -> str:
    if phase == "base":
        return f"주 {fmt_km(km)}km · 편하게 거리 쌓기. 롱런 {fmt_km(long_km)}km"
    if phase == "build":
        return f"주 {fmt_km(km)}km · 템포·인터벌로 속도 올리기. 롱런 {fmt_km(long_km)}km"
    if phase == "peak":
        return f"주 {fmt_km(km)}km · 대회 페이스 감각 확인. 롱런 {fmt_km(long_km)}km"
    return f"주 {fmt_km(km)}km · 거리 줄이고 다리 풀기. 대회 주에는 20~30분 가볍게"


def sessions_for_week(week: Optional[dict], key: str = "10k") -> list:
    """이번 주 권장 세션 3~4개(화면 표시용)."""
    if not week:
        return []
    phase = week.get("phase", "base")
    long_km = _f(week.get("long_km"))
    if phase == "base":
        return [
            {"day": "화", "title": "이지런 30~40분", "detail": "대화 가능한 페이스"},
            {"day": "목", "title": "스트라이드 20초×6", "detail": "이지런 뒤 가볍게"},
            {"day": "일", "title": f"롱런 {fmt_km(long_km)}km", "detail": "천천히, 거리 목표만"},
        ]
    if phase == "build":
        return [
            {"day": "화", "title": _KEY_SESSIONS["build"][key], "detail": "핵심 훈련 — 컨디션 좋을 때"},
            {"day": "목", "title": "이지런 40분", "detail": "핵심 훈련 사이 회복"},
            {"day": "일", "title": f"롱런 {fmt_km(long_km)}km", "detail": "레이스 페이스 +60초"},
        ]
    if phase == "peak":
        return [
            {"day": "화", "title": _KEY_SESSIONS["peak"][key], "detail": "대회 페이스 감각 확인"},
            {"day": "목", "title": "이지런 30분", "detail": "가볍게 다리 풀기"},
            {"day": "일", "title": f"롱런 {fmt_km(long_km)}km", "detail": "마지막 긴 거리"},
        ]
    return [
        {"day": "화", "title": "이지런 25분", "detail": "숨이 차지 않는 정도"},
        {"day": "목", "title": "대회 페이스 2~3km", "detail": "감각만 확인"},
        {"day": "일", "title": "20분 가볍게 + 스트레칭", "detail": "대회 3일 전부터는 완전 휴식"},
    ]


# ============================================================
# 오늘의 추천 훈련
# ============================================================
def today_recommendation(runs: Iterable[dict], goal: Optional[dict] = None, today=None) -> dict:
    """오늘 뭘 하면 좋을지 한 줄 처방."""
    runs = list(runs or [])
    load = recent_load(runs, today)
    status = load_status(load.get("acwr"), load.get("days28", 28))
    base_pace = _f(load.get("best_pace28")) or 420.0
    road = race_roadmap(goal, today=today, runs=runs) if goal else {"ok": False}
    current = road.get("current") if road.get("ok") else None

    if not runs:
        return {"title": "첫 3km 이지런", "detail": f"{fmt_pace(450)} 정도로 숨이 편할 때까지",
                "km": 3.0, "chip": "🌱 시작", "why": "첫 기록을 남기면 코치가 다음 거리를 자동으로 잡아 줘요."}
    if status["key"] == "danger":
        return {"title": "오늘은 회복", "detail": "20분 걷기 또는 완전 휴식 · 스트레칭 10분",
                "km": 0.0, "chip": "🛌 회복", "why": status["advice"]}
    if load.get("days_since_last") == 0:
        return {"title": "오늘은 마무리", "detail": "이미 달렸어요 — 스트레칭과 수분 보충",
                "km": 0.0, "chip": "✅ 완료", "why": "하루 두 번 달리는 날은 다음날 회복이 늦어질 수 있어요."}
    if current and current.get("phase") in ("build", "peak"):
        return {"title": current["key"], "detail": f"이번 주 목표 {fmt_km(current['km'])}km · 롱런 {fmt_km(current['long_km'])}km",
                "km": _f(current["long_km"]), "chip": f"{current['emoji']} {current['phase_label']}",
                "why": f"{road['goal']['name']} D-{road['days_left']} — 이번 주 핵심 세션은 '{current['key']}'예요."}
    if status["key"] == "under":
        return {"title": "템포런 5km", "detail": f"본문 3km를 {fmt_pace(base_pace + 10)}로",
                "km": 5.0, "chip": "🔥 템포", "why": "부하가 여유로워요. 짧게 자극을 주면 지구력이 붙습니다."}
    nxt = next_step(runs, load, goal, today)
    return {"title": nxt["title"], "detail": f"목표 페이스 {nxt['pace']} · {nxt['rest']}",
            "km": nxt["km"], "chip": f"🏃 {TRAINING_TYPES.get(nxt.get('kind'), TRAINING_TYPES['easy'])['label']}",
            "why": nxt["why"]}


# ============================================================
# 주행량 추이
# ============================================================
def weekly_volume(runs: Iterable[dict], weeks: int = 4, today=None) -> list:
    """최근 N주 주간 거리(오래된 주 → 이번 주)."""
    day = _today(today)
    monday = day - dt.timedelta(days=day.weekday())
    out = []
    for i in range(weeks - 1, -1, -1):
        start = monday - dt.timedelta(weeks=i)
        end = start + dt.timedelta(days=6)
        km = 0.0
        count = 0
        for run in runs or []:
            run_date = _to_date((run or {}).get("date"))
            if run_date and start <= run_date <= min(end, day):
                km += _km(run)
                count += 1
        label = f"{start.month}/{start.day}"
        out.append({"start": start.isoformat(), "end": end.isoformat(), "label": label,
                    "km": round(km, 1), "count": count,
                    "current": i == 0})
    return out


def bar_rows(values: list, labels: list, unit: str = "km", max_width: int = 100) -> str:
    """막대 그래프 HTML(Streamlit 차트 대신 가볍게 쓰는 용도)."""
    peak = max([_f(v) for v in values] + [1.0])
    rows = []
    for value, label in zip(values, labels):
        pct = max(2.0, _f(value) / peak * max_width)
        rows.append(
            f'<div style="display:flex;align-items:center;gap:8px;margin-bottom:5px">'
            f'<span style="width:38px;font-size:10px;color:#8A99A0">{label}</span>'
            f'<div style="flex:1;height:9px;border-radius:999px;background:rgba(255,255,255,.07);overflow:hidden">'
            f'<i style="display:block;height:100%;width:{pct:.1f}%;border-radius:999px;'
            f'background:linear-gradient(90deg,#9BE81F,#B6FF3B)"></i></div>'
            f'<span style="width:44px;text-align:right;font-size:11px;font-weight:800">{fmt_km(value)}{unit}</span>'
            f'</div>')
    return "".join(rows)


def llm_available(secrets_like) -> bool:
    """선택적 LLM 키가 secrets에 있는지(있을 때만 문장 다듬기 확장)."""
    try:
        return bool(secrets_like.get("OPENAI_API_KEY") or secrets_like.get("ANTHROPIC_API_KEY"))
    except Exception:
        return False
