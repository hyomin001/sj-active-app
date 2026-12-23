# -*- coding: utf-8 -*-
"""RunEveryDay 순수 로직 모음.

Streamlit·MongoDB에 전혀 의존하지 않는다. 페이스 계산, 레벨/EXP, 스트릭,
뱃지 판정, 챌린지 달성률, N빵 정산, 라이벌 승부처럼 "계산"에 해당하는 것만
여기에 두어 단위 테스트(tests/)로 검증한다.
"""
from __future__ import annotations

import datetime as dt
import math
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable, Optional

from utils.constants import (
    MAX_LEVEL,
    BADGE_BY_ID,
    HOF_EVENT_BY_KEY,
    HOF_EVENT_KEYS,
    HOF_EVENTS,
    HOF_KM,
    HOF_LABELS,
    HOF_MAX_SEC,
    HOF_MIN_PACE_SEC,
    exp_to_next,
    grade_for_level,
)

KST = dt.timezone(dt.timedelta(hours=9), "KST")


# ================= 시간 =================
def now_kst() -> dt.datetime:
    """한국시간(UTC+9) 현재 시각. Streamlit Cloud 서버가 UTC여도 항상 KST로 계산한다."""
    return dt.datetime.now(KST)


def today_kst() -> str:
    return now_kst().date().isoformat()


def date_kst(offset_days: int = 0) -> str:
    return (now_kst().date() + dt.timedelta(days=offset_days)).isoformat()


def parse_date(value: str) -> dt.date:
    return dt.date.fromisoformat(str(value)[:10])


def week_bounds(day: Optional[dt.date] = None) -> tuple[dt.date, dt.date]:
    """해당 날짜가 속한 주의 월요일~일요일."""
    day = day or now_kst().date()
    monday = day - dt.timedelta(days=day.weekday())
    return monday, monday + dt.timedelta(days=6)


def week_key(day: Optional[dt.date] = None) -> str:
    monday, _ = week_bounds(day)
    return monday.isoformat()


def week_label(day: Optional[dt.date] = None) -> str:
    monday, sunday = week_bounds(day)
    return f"{monday.month}/{monday.day} ~ {sunday.month}/{sunday.day}"


def month_key(day: Optional[dt.date] = None) -> str:
    day = day or now_kst().date()
    return f"{day.year:04d}-{day.month:02d}"


def month_label(key: str) -> str:
    try:
        y, m = key.split("-")
        return f"{int(y)}년 {int(m)}월"
    except Exception:
        return key


def in_week(date_str: str, day: Optional[dt.date] = None) -> bool:
    """YYYY-MM-DD 문자열이 해당 주(월~일) 안에 있는지."""
    try:
        d = parse_date(date_str)
    except Exception:
        return False
    monday, sunday = week_bounds(day)
    return monday <= d <= sunday


def in_month(date_str: str, key: Optional[str] = None) -> bool:
    try:
        return parse_date(date_str).strftime("%Y-%m") == (key or month_key())
    except Exception:
        return False


# ================= 숫자 / 표기 =================
def to_float(value, default: Optional[float] = None) -> Optional[float]:
    try:
        if value is None or value == "":
            return default
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return default


def to_int(value, default: Optional[int] = None) -> Optional[int]:
    f = to_float(value)
    return default if f is None else int(f)


def fmt_km(km) -> str:
    """거리 표시 — 최대 소수 둘째 자리까지 깔끔하게(둘째 자리가 0이면 첫째 자리까지만).

    v3.2.5: 12.25km가 ‘12.2’로 잘려 보이던 문제를 고쳤다.
      5.0 -> '5.0', 12.2 -> '12.2', 12.25 -> '12.25', 12.20 -> '12.2', 0/None -> '0.0'
    소수 셋째 자리는 사람이 기대하는 반올림(half-up)으로 둘째 자리에 반영한다
    (실수 12.245는 이진수라 f-string .2f로는 12.24로 내려가므로 Decimal로 계산).
    """
    v = to_float(km, 0.0) or 0.0
    d = Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    s = f"{d:.2f}"
    return s[:-1] if s.endswith("0") else s


def fmt_km_trim(km) -> str:
    """불필요한 .0 은 떼고 보여준다. 10.0 -> '10', 10.5 -> '10.5'"""
    v = to_float(km, 0.0) or 0.0
    return f"{v:.1f}".rstrip("0").rstrip(".") if v != int(v) else str(int(v))


def fmt_duration(seconds) -> str:
    """3725 -> '1:02:05', 372 -> '06:12' (1시간 미만이면 분:초)"""
    sec = max(0, int(to_float(seconds, 0) or 0))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def fmt_duration_ko(seconds) -> str:
    """3725 -> '1시간 2분 5초'"""
    sec = max(0, int(to_float(seconds, 0) or 0))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h}시간")
    if m:
        parts.append(f"{m}분")
    if s or not parts:
        parts.append(f"{s}초")
    return " ".join(parts)


def fmt_pace(seconds_per_km) -> str:
    """페이스(초/km) -> 5'32\"/km. 값이 없으면 '-'"""
    sec = to_float(seconds_per_km)
    if not sec or sec <= 0:
        return "-"
    m, s = divmod(int(round(sec)), 60)
    return f"{m}'{s:02d}\""


def parse_hms(hours, minutes, seconds) -> int:
    """시/분/초 입력을 총 초로."""
    h = to_int(hours, 0) or 0
    m = to_int(minutes, 0) or 0
    s = to_int(seconds, 0) or 0
    return max(0, h) * 3600 + max(0, m) * 60 + max(0, s)


def parse_mmss(text: str) -> Optional[int]:
    """'5:32' 또는 '5:32/km' -> 332초. 해석 불가면 None."""
    if not text:
        return None
    cleaned = str(text).strip().replace("/km", "").replace("km", "").replace(" ", "")
    if ":" not in cleaned:
        return None
    parts = cleaned.split(":")
    if len(parts) != 2:
        return None
    try:
        m, s = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if m < 0 or s < 0 or s >= 60:
        return None
    return m * 60 + s


# ================= 명예의 전당 (공식 대회 기록) =================
def hof_event_key(value) -> Optional[str]:
    """'10km' · '10K' · '하프' · 'Half' · '42.195km' 같은 입력을 5k/10k/half/full 키로 맞춘다.

    대소문자·공백은 무시하고, 별칭에 없으면 숫자(거리 km)로 한 번 더 찾는다.
    맞는 종목이 없으면 None.
    """
    text = str(value or "").strip().lower().replace(" ", "")
    if not text:
        return None
    if text in HOF_EVENT_BY_KEY:
        return text
    for ev in HOF_EVENTS:
        if text in ev["aliases"]:
            return ev["key"]
    try:
        km = float(text.replace("km", "").replace("킬로", "").replace("k", ""))
    except (TypeError, ValueError):
        return None
    for key, ref in HOF_KM.items():
        if abs(km - ref) <= max(0.3, ref * 0.02):
            return key
    return None


def hof_event_from_km(distance_km) -> Optional[str]:
    """러닝 기록의 거리로 종목을 추정한다(기존 데이터 매핑용).

    시계·앱 측정 오차를 감안해 5km ±0.4 · 10km ±0.6 · 하프/풀 ±1.0km까지 인정하고
    그 밖의 애매한 거리는 None을 돌려준다.
    """
    km = to_float(distance_km)
    if not km or km <= 0:
        return None
    slack = {"5k": 0.4, "10k": 0.6, "half": 1.0, "full": 1.0}
    for key in HOF_EVENT_KEYS:
        if abs(km - HOF_KM[key]) <= slack.get(key, 0.3):
            return key
    return None


def parse_record_time(text) -> Optional[int]:
    """공식 기록 문자열을 총 초로. '00:45:12' · '1:45:12'(시:분:초), '45:12'(분:초).

    분·초가 60 이상이거나 형식이 다르면 None.
    """
    raw = str(text or "").strip().replace(" ", "")
    if not raw or ":" not in raw:
        return None
    parts = raw.split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    if any(n < 0 for n in nums):
        return None
    if nums[-1] >= 60 or (len(nums) == 3 and nums[1] >= 60):
        return None
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    return nums[0] * 3600 + nums[1] * 60 + nums[2]


def fmt_record_time(seconds) -> str:
    """명예의 전당 표기: 2712 -> '00:45:12', 11742 -> '03:15:42' (항상 시:분:초)."""
    sec = max(0, int(to_float(seconds, 0) or 0))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def record_time_problem(event_key, seconds) -> Optional[str]:
    """공식 기록으로 받아들이기 어려운 시간이면 안내문을, 정상이면 None을 돌려준다."""
    key = hof_event_key(event_key)
    if not key:
        return "종목을 선택해주세요."
    sec = int(to_float(seconds, 0) or 0)
    if sec <= 0:
        return "공식 기록(시·분·초)을 입력해주세요."
    label = HOF_LABELS[key]
    km = HOF_KM[key]
    if km and sec / km < HOF_MIN_PACE_SEC:
        return (f"{label} 기록으로는 너무 빨라요(2분 30초/km 미만). "
                "시·분·초를 다시 확인해주세요.")
    limit = HOF_MAX_SEC.get(key)
    if limit and sec > limit:
        return f"{label} 기록으로는 너무 긴 시간이에요. 시·분·초를 다시 확인해주세요."
    return None


def hof_board(records, top: int = 3) -> dict:
    """공식 기록 목록을 종목별 1·2·3위로 정리한다.

    - status가 approved(또는 없는 예전 데이터)인 기록만 센다 → 연습·자유 러닝은 애초에 들어오지 않는다.
    - 한 사람이 같은 종목에 여러 기록을 올렸으면 가장 좋은 기록 하나만 쓴다(포디움에 같은 이름이 겹치지 않게).
    - 정렬: 기록이 짧은 순 → 같은 기록이면 대회 날짜가 이른 순 → 이름 순.
    반환: {"5k": [{rank, user_id, nickname, department, event, time_sec, time_label, pace_sec,
                   race_name, race_date}, ...], "10k": [...], "half": [...], "full": [...]}
    """
    best: dict = {}
    for rec in records or []:
        if (rec.get("status") or "approved") != "approved":
            continue
        key = hof_event_key(rec.get("event"))
        if not key:
            continue
        sec = int(to_float(rec.get("time_sec"), 0) or 0)
        if sec <= 0:
            continue
        uid = str(rec.get("user_id") or rec.get("nickname") or "")
        if not uid:
            continue
        race_date = str(rec.get("race_date") or "9999-12-31")[:10]
        order = (sec, race_date)
        cur = best.get((key, uid))
        if cur is None or order < cur[0]:
            best[(key, uid)] = (order, rec)

    board: dict = {key: [] for key in HOF_EVENT_KEYS}
    for (key, _uid), (_order, rec) in best.items():
        sec = int(to_float(rec.get("time_sec"), 0) or 0)
        board[key].append({
            "user_id": str(rec.get("user_id") or ""),
            "nickname": str(rec.get("nickname") or "회원"),
            "department": str(rec.get("department") or ""),
            "event": key,
            "time_sec": sec,
            "time_label": fmt_record_time(sec),
            "pace_sec": calc_pace(sec, HOF_KM[key]),
            "race_name": str(rec.get("race_name") or ""),
            "race_date": str(rec.get("race_date") or "")[:10],
        })
    for key, rows in board.items():
        rows.sort(key=lambda r: (r["time_sec"], r["race_date"] or "9999-12-31", r["nickname"]))
        for idx, row in enumerate(rows, start=1):
            row["rank"] = idx
        board[key] = rows[:max(0, int(top))] if top else rows
    return board


def hof_participant_count(records) -> dict:
    """종목별 공식 기록 보유 인원(전당 카드의 '공식 N명' 표시용)."""
    seen: dict = {key: set() for key in HOF_EVENT_KEYS}
    for rec in records or []:
        if (rec.get("status") or "approved") != "approved":
            continue
        key = hof_event_key(rec.get("event"))
        if not key:
            continue
        seen[key].add(str(rec.get("user_id") or rec.get("nickname") or ""))
    return {key: len(uids) for key, uids in seen.items()}


def calc_pace(duration_sec, distance_km) -> Optional[int]:
    """총 시간(초)과 거리(km)로 페이스(초/km). 거리/시간이 0이면 None."""
    sec = to_float(duration_sec, 0) or 0
    km = to_float(distance_km, 0) or 0
    if sec <= 0 or km <= 0:
        return None
    return int(round(sec / km))


def pace_grade(pace_sec) -> str:
    """페이스대 표기(5분대 등)."""
    p = to_float(pace_sec)
    if not p or p <= 0:
        return "-"
    return f"{int(p // 60)}분대"


def difficulty_of(distance_km, elevation_gain) -> dict:
    """코스 난이도 — 1km당 획득 고도로 나눈다(코스 카드·지도 목록의 배지).

    고도 정보가 없는 코스(GPX 없이 핀만 올린 경우)는 난이도를 지어내지 않고 '고도 미정'으로 둔다.
    """
    km = to_float(distance_km, 0) or 0
    gain = to_int(elevation_gain, 0) or 0
    if km <= 0:
        return {"key": "unknown", "label": "난이도 미정", "emoji": "❔", "cls": ""}
    if gain <= 0:
        return {"key": "unknown", "label": "고도 미정", "emoji": "❔", "cls": ""}
    per_km = gain / km
    if per_km < 4:
        return {"key": "easy", "label": "쉬움", "emoji": "🌿", "cls": "volt"}
    if per_km < 12:
        return {"key": "normal", "label": "보통", "emoji": "⛰️", "cls": "gold"}
    return {"key": "hard", "label": "어려움", "emoji": "🔥", "cls": "coral"}



# ================= 레벨 / EXP =================
def exp_for_level_start(level: int) -> int:
    """해당 레벨이 시작되는 누적 EXP. Lv.1 = 0."""
    level = max(1, int(level))
    total = 0
    for lv in range(1, min(level, MAX_LEVEL)):
        total += exp_to_next(lv)
    return total


def level_from_exp(total_exp) -> int:
    """누적 EXP로 현재 레벨(1~100)을 구한다."""
    exp = max(0, int(to_float(total_exp, 0) or 0))
    level = 1
    while level < MAX_LEVEL and exp >= exp_to_next(level):
        exp -= exp_to_next(level)
        level += 1
    return level


def level_info(total_exp) -> dict:
    """레벨 게이지에 필요한 모든 값.

    반환: level, grade(dict), exp_in_level, exp_needed, progress(0~1),
          total_exp, next_total_exp, is_max
    """
    exp = max(0, int(to_float(total_exp, 0) or 0))
    level = 1
    remaining = exp
    while level < MAX_LEVEL and remaining >= exp_to_next(level):
        remaining -= exp_to_next(level)
        level += 1
    needed = exp_to_next(level) if level < MAX_LEVEL else 0
    progress = 1.0 if level >= MAX_LEVEL else (remaining / needed if needed else 0.0)
    return {
        "level": level,
        "grade": grade_for_level(level),
        "exp_in_level": remaining,
        "exp_needed": needed,
        "progress": max(0.0, min(1.0, progress)),
        "total_exp": exp,
        "next_total_exp": exp + (needed - remaining) if level < MAX_LEVEL else exp,
        "is_max": level >= MAX_LEVEL,
    }


def run_rewards(km) -> tuple[int, int]:
    """러닝 1회 저장 시 EXP/포인트. (km*10 + 완주 보너스 25, km*2 + 5)"""
    d = max(0.0, to_float(km, 0) or 0)
    exp = int(round(d * 10)) + (25 if d > 0 else 0)
    point = int(round(d * 2)) + (5 if d > 0 else 0)
    return exp, point


# ================= 스트릭 / 기록 통계 =================
def streak_from_dates(dates: Iterable[str], today: Optional[str] = None) -> int:
    """오늘(또는 어제)까지 며칠 연속으로 기록했는지. 오늘 기록이 없으면 어제부터 센다."""
    day_set = set()
    for d in dates:
        try:
            day_set.add(parse_date(d))
        except Exception:
            continue
    if not day_set:
        return 0
    cur = parse_date(today) if today else now_kst().date()
    if cur not in day_set:
        cur -= dt.timedelta(days=1)
    streak = 0
    while cur in day_set:
        streak += 1
        cur -= dt.timedelta(days=1)
    return streak


def max_streak(dates: Iterable[str]) -> int:
    """역대 최장 연속 기록일."""
    days = sorted({parse_date(d) for d in dates if d})
    if not days:
        return 0
    best = run = 1
    for prev, cur in zip(days, days[1:]):
        if (cur - prev).days == 1:
            run += 1
            best = max(best, run)
        elif (cur - prev).days > 1:
            run = 1
    return best


def challenge_progress(total_km, target_km) -> dict:
    """동호회 합산 챌린지 달성률."""
    total = max(0.0, to_float(total_km, 0) or 0)
    target = max(1.0, to_float(target_km, 1) or 1)
    pct = total / target * 100
    return {
        "total": total,
        "target": target,
        "pct": pct,
        "ratio": max(0.0, min(1.0, total / target)),
        "remaining": max(0.0, target - total),
        "done": total >= target,
    }


# ================= 뱃지 =================
def badge_earned(badge: dict, stats: dict) -> bool:
    """뱃지 정의와 통계 dict로 획득 여부를 판정한다."""
    if badge.get("op") == "bool":
        return bool(stats.get(badge["stat"]))
    value = to_float(stats.get(badge.get("stat")), None)
    if value is None:
        # best_pace_sec 처럼 기록이 없으면 None -> 페이스 뱃지는 미획득
        return False
    threshold = to_float(badge.get("value"), 0) or 0
    if badge.get("op") == "lte":
        return value <= threshold
    return value >= threshold


def evaluate_badges(stats: dict, owned_ids: Iterable[str] = ()) -> list[dict]:
    """새로 획득한 뱃지 목록(이미 가진 것은 제외)."""
    owned = set(owned_ids)
    gained = []
    for badge in BADGE_BY_ID.values():
        if badge["id"] in owned:
            continue
        if badge_earned(badge, stats):
            gained.append(badge)
    return gained


# ================= 라이벌 =================
def rival_result(my_km, my_pace, other_km, other_pace) -> str:
    """주간 승부 판정: 거리 우선, 같으면 최고 페이스(낮을수록 좋음). 'win'/'lose'/'draw'."""
    a = max(0.0, to_float(my_km, 0) or 0)
    b = max(0.0, to_float(other_km, 0) or 0)
    if abs(a - b) > 0.05:
        return "win" if a > b else "lose"
    pa = to_float(my_pace)
    pb = to_float(other_pace)
    if pa and pb:
        if abs(pa - pb) <= 1:
            return "draw"
        return "win" if pa < pb else "lose"
    if pa and not pb:
        return "win"
    if pb and not pa:
        return "lose"
    return "draw"


# ================= N빵 정산 =================
def settle(total_amount, people: int, unit: int = 1) -> dict:
    """총 금액을 인원수로 나눈 1인당 금액(올림)과 정산 문구를 만든다.

    unit: 1 / 100 / 1000원 단위로 올림. (예: 100 → 24,000원 단위)
    """
    total = max(0, int(to_float(total_amount, 0) or 0))
    n = max(1, int(to_float(people, 1) or 1))
    unit = int(unit) if int(unit) in (1, 10, 100, 1000) else 1
    raw = total / n
    per = int(math.ceil(raw / unit) * unit) if unit > 1 else int(math.ceil(raw))
    collected = per * n
    return {
        "total": total,
        "people": n,
        "unit": unit,
        "per_person": per,
        "collected": collected,
        "diff": collected - total,
    }


def settlement_text(total_amount, people: int, unit: int = 1, title: str = "",
                    attendees: Optional[list] = None, account: str = "") -> str:
    """카톡에 그대로 붙여넣을 수 있는 정산 문구."""
    s = settle(total_amount, people, unit)
    lines = ["🧾 RunEveryDay 정산"]
    if title.strip():
        lines.append(f"· 모임: {title.strip()}")
    lines.append(f"· 총 금액: {s['total']:,}원")
    lines.append(f"· 인원: {s['people']}명")
    if attendees:
        names = ", ".join([str(a).strip() for a in attendees if str(a).strip()])
        if names:
            lines.append(f"· 참석자: {names}")
    lines.append(f"· 1인당: {s['per_person']:,}원")
    if unit > 1:
        lines.append(f"  ({unit:,}원 단위 올림)")
    if s["diff"] > 0:
        lines.append(f"· 올림으로 남는 금액: {s['diff']:,}원 (간식비로!)")
    if account.strip():
        lines.append(f"· 입금 계좌: {account.strip()}")
    lines.append("")
    lines.append("입금 후 이 채팅에 '완료' 한마디 부탁드려요 🙏")
    return "\n".join(lines)


# ================= 랭킹 =================
def rank_rows(rows: list[dict], key: str, reverse: bool = True) -> list[dict]:
    """dict 목록을 key 기준으로 정렬하고 rank를 붙인다(동점은 같은 순위)."""
    clean = [r for r in rows if to_float(r.get(key)) is not None]
    clean.sort(key=lambda r: to_float(r.get(key), 0) or 0, reverse=reverse)
    out, prev, prev_rank = [], None, 0
    for i, r in enumerate(clean, start=1):
        val = to_float(r.get(key), 0) or 0
        if prev is not None and abs(val - prev) < 1e-9:
            rank = prev_rank
        else:
            rank = i
        out.append({**r, "rank": rank})
        prev, prev_rank = val, rank
    return out


# ================= 대회(마라톤) D-day =================
WEEKDAYS_KO = ["월", "화", "수", "목", "금", "토", "일"]


def dday_days(date_str, today: Optional[str] = None) -> Optional[int]:
    """오늘 기준 대회까지 남은 일수. 당일이면 0, 지난 날짜는 음수. 날짜가 이상하면 None."""
    try:
        target = parse_date(date_str)
    except Exception:
        return None
    base = parse_date(today) if today else now_kst().date()
    return (target - base).days


def dday_label(days: Optional[int]) -> str:
    """남은 일수를 표기로: 3 -> 'D-3', 0 -> 'D-DAY 🔥', -2 -> 'D+2'."""
    if days is None:
        return "날짜 미정"
    if days > 0:
        return f"D-{days}"
    if days == 0:
        return "D-DAY 🔥"
    return f"D+{abs(days)}"


def short_date(date_str) -> str:
    """'2026-12-08' -> '12/08 (화)'. 형식이 다르면 원문을 그대로."""
    try:
        d = parse_date(date_str)
    except Exception:
        return str(date_str or "")
    return f"{d.month:02d}/{d.day:02d} ({WEEKDAYS_KO[d.weekday()]})"


def marathon_subtitle(distances, deadline: str = "") -> str:
    """'하프 외' 처럼 종목 요약. 여러 개면 '첫 종목 외'."""
    items = [str(d).strip() for d in (distances or []) if str(d).strip()]
    if not items:
        return "종목 미정"
    return items[0] if len(items) == 1 else f"{items[0]} 외"


def marathon_line(marathon: dict, today: Optional[str] = None) -> dict:
    """상단 D-day 공지 한 줄에 필요한 값만 뽑는다(ui.dday_ticker 입력)."""
    date_str = str(marathon.get("date") or "")[:10]
    days = dday_days(date_str, today)
    sub = marathon_subtitle(marathon.get("distances"))
    date_label = short_date(date_str).split(" ")[0] if date_str else "날짜 미정"
    return {
        "id": str(marathon.get("_id", "")),
        "title": str(marathon.get("title") or ""),
        "date": date_str,
        "date_label": date_label,
        "detail": f"{date_label} · {sub}",
        "sub": sub,
        "dday": dday_label(days),
        "days": days,
    }


def mission_requirement(spec: str) -> tuple[str, Optional[float]]:
    """'run_km:3' -> ('run_km', 3.0). 'chat' -> ('chat', None)."""
    if not spec:
        return "manual", None
    if ":" in spec:
        kind, value = spec.split(":", 1)
        return kind.strip(), to_float(value)
    return spec.strip(), None
