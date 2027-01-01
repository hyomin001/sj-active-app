# -*- coding: utf-8 -*-
"""러닝 기록 · GPX 지도 · AI 코치 즉시 피드백 · 전체 러닝 피드 · 랭킹 · 러닝 카드 · 히트맵."""
import datetime as dt

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from utils import card, coach, db, gpx, liverun, logic, mapview, replay, treadmill, ui
from utils.constants import (
    CHEER_EMOJIS,
    COURSES,
    RUN_TYPE_OPTIONS,
    RUN_TYPE_TREADMILL,
    TREADMILL_BADGE,
    is_treadmill,
    run_type_from_option,
    run_type_label,
    run_type_of,
)
from utils.flash import flash


def _heatmap(days: dict) -> str:
    today = logic.now_kst().date()
    monday, _ = logic.week_bounds(today)
    weeks = [monday - dt.timedelta(weeks=i) for i in range(13, -1, -1)]
    cells = []
    for wstart in weeks:
        col = []
        for i in range(7):
            d = wstart + dt.timedelta(days=i)
            km = days.get(d.isoformat(), 0)
            if d > today:
                bg, txt = "transparent", ""
            elif km <= 0:
                bg, txt = "#1A2227", ""
            elif km < 3:
                bg, txt = "#2F4A1B", ""
            elif km < 6:
                bg, txt = "#4C7818", ""
            elif km < 10:
                bg, txt = "#7CBB1E", ""
            else:
                bg, txt = "#B6FF3B", ""
            col.append(f'<div title="{d.isoformat()} · {logic.fmt_km(km)}km" '
                       f'style="width:100%;aspect-ratio:1;border-radius:4px;background:{bg};'
                       f'border:1px solid rgba(255,255,255,.04)"></div>')
        cells.append(f'<div style="display:flex;flex-direction:column;gap:4px;min-width:14px">{"".join(col)}</div>')
    labels = "".join(f'<span style="flex:1;text-align:center;font-size:9px;color:#6C7A80">'
                     f'{["월","화","수","목","금","토","일"][i]}</span>' for i in range(7))
    return f"""
<div class="sj-card">
  <div class="sj-row" style="margin-bottom:10px">
    <span style="font-weight:900;font-size:13px">최근 14주</span>
    <span class="sj-muted" style="font-size:10.5px">색이 진할수록 많이 달렸어요</span>
  </div>
  <div style="display:flex;gap:4px;overflow-x:auto;padding-bottom:4px">{''.join(cells)}</div>
  <div style="display:flex;gap:4px;margin-top:5px;padding:0 1px">{labels}</div>
</div>
"""


def _rank_block(rows: list, value_key: str, uid: str, suffix: str = "km", pace: bool = False,
                level: bool = False) -> None:
    if not rows:
        ui.md(ui.empty("🏁", "아직 순위가 없어요. 첫 기록을 남겨보세요!"))
        return
    mine = next((r for r in rows if r["user_id"] == uid), None)
    levels = {r["user_id"]: r["level"] for r in db.ranking_levels(1000)}
    html_rows = []
    for r in rows[:20]:
        if level:
            value = f'<span class="sj-chip volt">Lv.{r["level"]}</span>'
            sub = f'{r["grade_icon"]} {r["grade"]} · {r["points"]:,}P'
        else:
            v = r.get(value_key, 0)
            value = f'{logic.fmt_pace(v)}<span style="font-size:10px">/km</span>' if pace else f'{logic.fmt_km(v)}<span style="font-size:10px">{suffix}</span>'
            sub = ""
            if pace:
                sub = f'{logic.fmt_km(r.get("km"))}km · {r.get("date","")[5:]}'
        html_rows.append(ui.leader_row(r["rank"], r["nickname"], r.get("department", ""), value,
                                       sub, r["user_id"] == uid,
                                       level=levels.get(r["user_id"], 0)))
    ui.md(f'<div class="sj-list">{"".join(html_rows)}</div>')
    if mine and mine["rank"] > 20:
        st.caption(f'내 순위: {mine["rank"]}위')


# ---------------------------------------------------------------- 🧩 러닝머신 구간·인터벌 상세 기록 (v3.3.0)
TM_QUICK_HINT = ("예: 4로 1분 4.5로 1분 5로 1분 5.5로 1분 6으로 1분 웜업하고 그 이후 6으로 2분 걷고 "
                 "11로 1분 6으로 2분 걷기 3회 반복 12로 13분 뛰고 15로 1분 뛰고 3분 걷기")
TM_MODE_QUICK = "✍️ 한 줄로 빠른 입력"
TM_MODE_TABLE = "📋 구간표 직접 편집"


def _tm_flat_row(seg: dict) -> dict:
    """펼쳐진 구간 dict → 구간표 행(repeat=1 포함)."""
    seg = seg or {}
    return {
        "label": treadmill.clean_label(seg.get("label")),
        "speed_kmh": seg.get("speed_kmh"),
        "duration_min": seg.get("duration_min"),
        "incline_pct": seg.get("incline_pct"),
        "repeat": 1,
    }


def _tm_flat_rows(segs) -> list[dict]:
    return [_tm_flat_row(s) for s in (segs or []) if isinstance(s, dict)]


def _tm_nan_to_none(value):
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _tm_rows_to_df(rows):
    """구간 행 목록 → data_editor용 DataFrame."""
    records = []
    for r in rows or []:
        r = r or {}
        records.append({
            treadmill.COL_LABEL: str(r.get("label") or ""),
            treadmill.COL_SPEED: float(r["speed_kmh"]) if r.get("speed_kmh") is not None else None,
            treadmill.COL_MIN: float(r["duration_min"]) if r.get("duration_min") is not None else None,
            treadmill.COL_INCLINE: float(r["incline_pct"]) if r.get("incline_pct") is not None else None,
            treadmill.COL_REPEAT: int(r.get("repeat") or 1),
        })
    if not records:
        return pd.DataFrame({
            treadmill.COL_LABEL: pd.Series(dtype="object"),
            treadmill.COL_SPEED: pd.Series(dtype="float64"),
            treadmill.COL_MIN: pd.Series(dtype="float64"),
            treadmill.COL_INCLINE: pd.Series(dtype="float64"),
            treadmill.COL_REPEAT: pd.Series(dtype="int64"),
        })
    return pd.DataFrame(records, columns=treadmill.EDITOR_COLUMNS)


def _tm_df_to_rows(df) -> list[dict]:
    """data_editor 결과 DataFrame → 구간 행 목록(빈 줄은 버림)."""
    if df is None:
        return []
    try:
        records = df.to_dict("records")
    except Exception:
        records = [r for r in df if isinstance(r, dict)] if hasattr(df, "__iter__") else []
    rows = []
    for rec in records:
        label_raw = rec.get(treadmill.COL_LABEL)
        label = "" if _tm_nan_to_none(label_raw) is None and not isinstance(label_raw, str) \
            else str(label_raw or "").strip()
        speed = _tm_nan_to_none(rec.get(treadmill.COL_SPEED))
        dur = _tm_nan_to_none(rec.get(treadmill.COL_MIN))
        inc = _tm_nan_to_none(rec.get(treadmill.COL_INCLINE))
        rep_raw = _tm_nan_to_none(rec.get(treadmill.COL_REPEAT))
        rep = max(1, min(treadmill.MAX_REPEAT, int(round(rep_raw)))) if rep_raw else 1
        if not label and speed is None and dur is None and inc is None:
            continue
        rows.append({"label": label[:treadmill.LABEL_MAX_LEN], "speed_kmh": speed,
                     "duration_min": dur, "incline_pct": inc, "repeat": rep})
    return rows


def _treadmill_segment_builder(prefix: str, initial_rows=None, show_apply: bool = False) -> list[dict]:
    """🧩 러닝머신 구간·인터벌 입력 UI(기록·수정 화면 공용).

    · ✍️ 한 줄로 빠른 입력 → [구간으로 변환] → 구간표·요약·그래프 즉시 갱신
    · 📋 구간표 직접 편집 → st.data_editor (+구간 추가 / 인터벌 세트×3 / 초기화)
    · 실시간 요약 배지 + 속도 프로파일 SVG, show_apply면 [📏 거리·시간 칸에 적용]
    반환: 현재 입력된 구간 행 목록(repeat 포함)
    """
    rows_key = f"{prefix}_rows"
    nonce_key = f"{prefix}_editor_nonce"
    mode_key = f"{prefix}_mode"
    notices_key = f"{prefix}_notices"
    if rows_key not in st.session_state:
        st.session_state[rows_key] = [dict(r) for r in (initial_rows or [])]
    if nonce_key not in st.session_state:
        st.session_state[nonce_key] = 0

    mode = st.radio("구간 입력 방법", [TM_MODE_QUICK, TM_MODE_TABLE], horizontal=True,
                    key=mode_key, label_visibility="collapsed")
    quick = str(mode).startswith("✍️")

    if quick:
        st.text_area("러닝머신 운동 한 줄 적기", key=f"{prefix}_text", height=120,
                     placeholder=TM_QUICK_HINT, label_visibility="collapsed",
                     help="한국어 문장이나 '4 1분, (11 1분 + 6 2분)x3, 12 13분' 같은 수식으로 적어도 돼요.")
        c1, c2 = st.columns([1.4, 1])
        with c1:
            parse_clicked = st.button("✨ 구간으로 변환", key=f"{prefix}_parse", type="primary",
                                      use_container_width=True)
        with c2:
            if st.button("🧹 초기화", key=f"{prefix}_quick_clear", use_container_width=True):
                st.session_state[rows_key] = []
                st.session_state[notices_key] = []
                st.session_state[nonce_key] = int(st.session_state[nonce_key]) + 1
                st.rerun()
        if parse_clicked:
            res = treadmill.parse_treadmill_text(st.session_state.get(f"{prefix}_text", ""))
            st.session_state[notices_key] = list(res.get("warnings") or []) + list(res.get("errors") or [])
            st.session_state[rows_key] = _tm_flat_rows(res.get("segments") or [])
            st.session_state[nonce_key] = int(st.session_state[nonce_key]) + 1
            st.rerun()
    else:
        df = _tm_rows_to_df(st.session_state.get(rows_key) or [])
        edited = st.data_editor(
            df, key=f"{prefix}_editor_{st.session_state[nonce_key]}", num_rows="dynamic",
            hide_index=True, use_container_width=True,
            column_config={
                treadmill.COL_LABEL: st.column_config.TextColumn(
                    "구간", max_chars=treadmill.LABEL_MAX_LEN, width="small",
                    help="예: 웜업 · 질주 · 회복 · 지속 · 쿨다운"),
                treadmill.COL_SPEED: st.column_config.NumberColumn(
                    "속도(km/h)", min_value=0.0, max_value=60.0, step=0.5, format="%.1f", width="small"),
                treadmill.COL_MIN: st.column_config.NumberColumn(
                    "시간(분)", min_value=0.0, max_value=120.0, step=0.5, format="%.1f", width="small"),
                treadmill.COL_INCLINE: st.column_config.NumberColumn(
                    "경사도(%)", min_value=-15.0, max_value=30.0, step=0.5, format="%.1f", width="small"),
                treadmill.COL_REPEAT: st.column_config.NumberColumn(
                    "반복", min_value=1, max_value=treadmill.MAX_REPEAT, step=1, width="small",
                    help="연속으로 같은 반복 횟수를 가진 구간들이 한 세트가 돼요 (예: 11×1분·6×2분 둘 다 3 → 그 세트를 3회 반복)"),
            },
        )
        new_rows = _tm_df_to_rows(edited)
        old_rows = list(st.session_state.get(rows_key) or [])
        if new_rows != old_rows:
            st.session_state[rows_key] = new_rows
        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("➕ 구간 추가", key=f"{prefix}_add", use_container_width=True):
                st.session_state[rows_key] = list(st.session_state.get(rows_key) or []) + [
                    {"label": "", "speed_kmh": 6.0, "duration_min": 1.0, "incline_pct": None, "repeat": 1}]
                st.session_state[nonce_key] = int(st.session_state[nonce_key]) + 1
                st.rerun()
        with b2:
            if st.button("➕ 인터벌 세트(×3)", key=f"{prefix}_interval", use_container_width=True):
                st.session_state[rows_key] = list(st.session_state.get(rows_key) or []) + [
                    {"label": "질주", "speed_kmh": 11.0, "duration_min": 1.0, "incline_pct": None, "repeat": 3},
                    {"label": "회복", "speed_kmh": 6.0, "duration_min": 2.0, "incline_pct": None, "repeat": 3},
                ]
                st.session_state[nonce_key] = int(st.session_state[nonce_key]) + 1
                st.rerun()
        with b3:
            if st.button("🧹 초기화", key=f"{prefix}_table_clear", use_container_width=True):
                st.session_state[rows_key] = []
                st.session_state[notices_key] = []
                st.session_state[nonce_key] = int(st.session_state[nonce_key]) + 1
                st.rerun()

    rows = list(st.session_state.get(rows_key) or [])
    for notice in (st.session_state.get(notices_key) or []):
        st.warning(notice)
    if rows:
        segs = treadmill.expand_segments(rows)
        stats = treadmill.segment_stats(segs, expanded=False)
        ui.md(ui.treadmill_summary_card(segs))
        if stats["errors"]:
            for err in stats["errors"][:4]:
                st.error(err)
        elif show_apply:
            if st.button("📏 거리·시간 칸에 적용", key=f"{prefix}_apply", use_container_width=True):
                sec = int(stats["total_sec"])
                st.session_state["run_dist"] = round(min(200.0, max(0.1, stats["total_km"])), 2)
                st.session_state["run_h"] = min(23, sec // 3600)
                st.session_state["run_m"] = (sec % 3600) // 60
                st.session_state["run_s"] = sec % 60
                st.session_state["tm_applied_note"] = (
                    f"아래 거리·시간 칸을 구간 합계(계산 거리 {stats['total_km']:.2f}km · "
                    f"{treadmill.fmt_clock(sec)})로 채웠어요. 계기판 실제 거리가 다르면 그대로 덮어써도 돼요.")
                st.rerun()
    return rows


# ---------------------------------------------------------------- 내 기록 수정·삭제
def _edit_time_of(run: dict) -> dt.time:
    """기록에 저장된 출발 시각('19:30') → time. 값이 이상하면 19:00."""
    try:
        return dt.time.fromisoformat(str(run.get("run_time") or "19:00"))
    except ValueError:
        return dt.time(19, 0)


def _run_edit_form(user: dict, run: dict, key_prefix: str) -> bool:
    """내가 올린 기록 수정 폼 — 날짜·거리·시간·코스·메모·지도 공개.

    저장하면 페이스가 다시 계산되고 EXP·포인트도 새 거리로 재정산된다(db.update_run).
    버튼을 부른 화면(feed / mine)마다 key_prefix를 달리해 폼이 서로 간섭하지 않게 한다.
    """
    rid = str(run["_id"])
    dur = int(run.get("duration_sec") or 0)
    hours, rem = divmod(dur, 3600)
    minutes, seconds = divmod(rem, 60)
    today = logic.now_kst().date()
    try:
        run_date = min(logic.parse_date(run.get("date")), today)
    except Exception:
        run_date = today
    cur_type = run_type_of(run)
    cur_type_label = run_type_label(cur_type)
    type_index = RUN_TYPE_OPTIONS.index(cur_type_label) if cur_type_label in RUN_TYPE_OPTIONS else 0
    # v3.3.0 — 저장된 러닝머신 구간·인터벌(있으면 보여주고 고치거나 지울 수 있게)
    cur_indoor = cur_type == RUN_TYPE_TREADMILL
    cur_segs = treadmill.segments_of(run) if cur_indoor else []
    orig_rows = _tm_flat_rows(cur_segs)
    seg_prefix = f"tme_{rid}"
    if cur_indoor:
        if cur_segs:
            ui.md(ui.treadmill_summary_card(cur_segs, compact=True, height=150,
                                            title="🧩 저장된 러닝머신 구간 · 인터벌"))
        # 내 기록 목록의 월별 expander 안에서도 열리므로 st.expander를 중첩하지 않고 바로 그린다
        st.caption("🧩 구간·인터벌 상세 기록 — 아래에서 고치거나 비울 수 있어요(저장을 눌러야 반영돼요).")
        _treadmill_segment_builder(seg_prefix, initial_rows=orig_rows, show_apply=False)
    with st.form(f"{key_prefix}_edit_form_{rid}"):
        type_pick = st.radio("러닝 유형", RUN_TYPE_OPTIONS, index=type_index, horizontal=True,
                             key=f"{key_prefix}_rtype_{rid}",
                             help="실내 · 러닝머신으로 바꾸면 지도 경로·공개 설정은 지워져요.")
        d1, d2 = st.columns(2)
        new_date = d1.date_input("날짜", value=run_date, max_value=today, format="YYYY-MM-DD",
                                 key=f"{key_prefix}_date_{rid}")
        new_time = d2.time_input("출발 시각", value=_edit_time_of(run), step=300,
                                 key=f"{key_prefix}_time_{rid}")
        k1, k2 = st.columns([1.2, 1])
        new_km = k1.number_input("거리 (km)", min_value=0.1, max_value=200.0,
                                 value=float(run.get("distance_km") or 0.1), step=0.01,
                                 format="%.2f", key=f"{key_prefix}_km_{rid}")
        with k2:
            st.caption(f'지금 페이스 {logic.fmt_pace(run.get("pace_sec"))}/km · 저장하면 다시 계산돼요')
        h1, h2, h3 = st.columns(3)
        new_h = h1.number_input("시", min_value=0, max_value=23, value=int(hours), step=1,
                                key=f"{key_prefix}_h_{rid}")
        new_m = h2.number_input("분", min_value=0, max_value=59, value=int(minutes), step=1,
                                key=f"{key_prefix}_m_{rid}")
        new_s = h3.number_input("초", min_value=0, max_value=59, value=int(seconds), step=5,
                                key=f"{key_prefix}_s_{rid}")
        c1, c2 = st.columns(2)
        new_course = c1.text_input("코스", value=run.get("course") or "",
                                   key=f"{key_prefix}_course_{rid}")
        new_memo = c2.text_input("한 줄 메모", value=run.get("memo") or "", max_chars=100,
                                 key=f"{key_prefix}_memo_{rid}")
        new_public = st.checkbox("🌍 지도에 경로 공개", value=bool(run.get("public")),
                                 key=f"{key_prefix}_public_{rid}",
                                 help="켜면 코스 지도의 '러너들의 GPX 기록'에도 이 기록이 보여요.")
        clear_segs = False
        if cur_indoor and cur_segs:
            clear_segs = st.checkbox("🧩 저장된 구간 기록 지우기", value=False,
                                     key=f"{key_prefix}_clearseg_{rid}",
                                     help="체크하고 저장하면 이 기록의 구간·인터벌 상세 기록만 지워요(거리·시간은 그대로).")
        submitted = st.form_submit_button("✏️ 수정 저장", type="primary", use_container_width=True)
    if not submitted:
        return False
    new_run_type = run_type_from_option(type_pick)
    # v3.3.0 — 구간 기록 변경분: 야외로 바꾸면 None(DB가 정리), 실내면 바뀐/새 구간만 전달
    segs_arg = None
    if new_run_type == RUN_TYPE_TREADMILL:
        rows_now = list(st.session_state.get(f"{seg_prefix}_rows") or [])
        if clear_segs:
            segs_arg = []
        elif rows_now != orig_rows:
            if rows_now:
                seg_errors = treadmill.validate_segments(rows_now)
                if seg_errors:
                    flash("구간 기록을 확인해 주세요: " + seg_errors[0], "error")
                    return False
                segs_arg = treadmill.storage_segments(rows_now)
            else:
                segs_arg = []
    with st.spinner("기록을 수정하고 페이스를 다시 계산하고 있어요..."):
        ok, msg = db.update_run(
            rid, user, new_date=new_date.isoformat(),
            distance_km=new_km, duration_sec=logic.parse_hms(new_h, new_m, new_s),
            course=new_course, memo=new_memo, run_time=new_time.strftime("%H:%M"),
            public=new_public, run_type=new_run_type, treadmill_segments=segs_arg)
    flash(msg, "success" if ok else "error")
    if ok:
        for k in (f"{seg_prefix}_rows", f"{seg_prefix}_text", f"{seg_prefix}_notices", f"{seg_prefix}_mode"):
            st.session_state.pop(k, None)
        st.session_state[f"{seg_prefix}_editor_nonce"] = int(
            st.session_state.get(f"{seg_prefix}_editor_nonce", 0)) + 1
        st.session_state.pop("edit_run_feed", None)
        st.session_state.pop("edit_run_mine", None)
        st.rerun()
    return ok


# ---------------------------------------------------------------- AI 코치 즉시 피드백
def _last_run_feedback(user: dict) -> None:
    rid = st.session_state.get("last_run_id")
    if not rid:
        return
    run = db.get_run(rid)
    if not run or str(run.get("user_id")) != user["id"]:
        st.session_state.pop("last_run_id", None)
        return
    runs = list(reversed(db.my_runs(user["id"], limit=60)))   # 오래된 → 최신
    feedback = coach.run_feedback(run, runs, db.get_goal(user["id"]))
    ui.md(ui.coach_feedback_card(feedback))
    points = db.route_points_of(run)
    if is_treadmill(run):
        # 실내 · 러닝머신은 지도 대신 실내 배지와 (있으면) 계기판 인증 사진을 보여 준다
        ui.md(ui.indoor_run_banner(run))
        photo = db.run_photo_bytes(rid) if run.get("has_proof_photo") else None
        if photo:
            st.image(photo, use_container_width=True)
            st.caption("📷 러닝머신 계기판 인증 사진")
    elif points:
        ui.md(ui.section("내가 달린 경로", f'{logic.fmt_km(run.get("distance_km"))}km · GPX 지도'))
        mapview.show(mapview.routes_map([{"points": points, "label": run.get("course") or "오늘 러닝"}],
                                        height=300), height=300)
        _gpx_download(run, key_prefix="last_run")
        # v3.4.0 — 저장된 경로를 Canvas 리플레이로 다시 보고 동영상으로도 저장
        with st.expander("🎬 경로 리플레이 · 다시 보기 (영상으로 저장도 돼요)"):
            _route_replay(run)
    c1, c2 = st.columns(2)
    with c1:
        if st.button("🤖 AI 코치 자세히 보기", key="last_run_coach", type="primary", use_container_width=True):
            st.session_state.pop("last_run_id", None)
            st.session_state["page"] = "coach"
            st.rerun()
    with c2:
        if st.button("닫기", key="last_run_close", use_container_width=True):
            st.session_state.pop("last_run_id", None)
            st.rerun()


# ---------------------------------------------------------------- 실시간 측정
def _live_run_section(user: dict) -> None:
    """📡 실시간 측정 — 주의사항 카드 + 측정 화면(전체 화면 오버레이) 열기.

    오버레이 자체는 utils/liverun.py가 부모 문서에 직접 심는다(Streamlit 버튼이 아니라
    브라우저 DOM이라 화면 전체를 덮고, 위치 권한·화면 잠금도 사용자 클릭 안에서 요청된다).
    여기서는 그 오버레이를 심는 컴포넌트와 '다시 열기'만 제공한다.
    """
    opened = bool(st.session_state.get("live_run_panel"))
    ui.md(ui.section("📡 실시간 측정", "휴대폰 GPS로 지금 달리는 거리·페이스를 재고 기록까지 자동 저장",
                     right='<span class="sj-chip volt">NEW</span>'))
    ui.md(liverun.notice_html())
    c1, c2 = st.columns([1.15, 1])
    with c1:
        if st.button("📡 실시간 측정 시작", key="live_run_open", type="primary",
                     use_container_width=True):
            st.session_state["live_run_panel"] = True
            st.session_state["live_run_nonce"] = int(st.session_state.get("live_run_nonce", 0)) + 1
            st.rerun()
    with c2:
        st.caption("화면 전체가 측정 화면으로 바뀌어요. 끝나면 거리·시간·경로가 저장되고 "
                   "EXP·포인트와 AI 코치 피드백이 바로 붙어요.")
    if opened:
        liverun.mount_panel(user, int(st.session_state.get("live_run_nonce", 0)))
        st.caption("측정 화면이 안 보이면 위의 '📡 실시간 측정 시작'을 다시 눌러 주세요.")


# ---------------------------------------------------------------- 🎬 경로 리플레이 (v3.4.0)
def _route_replay(run: dict) -> None:
    """저장된 경로를 Canvas 리플레이(utils/replay.py)로 다시 보여 준다 — 영상 저장도 여기서."""
    points = db.route_points_of(run)
    if len(points) < 2:
        st.caption(replay.TOO_SHORT_MESSAGE)
        return
    html = replay.replay_html(points, distance_km=run.get("distance_km"),
                              duration_sec=run.get("duration_sec"),
                              date_str=run.get("date") or "", course=run.get("course") or "",
                              autoplay=False)
    components.html(html, height=replay.DEFAULT_EMBED_HEIGHT, scrolling=False)


# ---------------------------------------------------------------- GPX 내려받기
def _gpx_download(run: dict, key_prefix: str = "run") -> None:
    """저장된 경로를 표준 GPX 1.1 파일로 내려받는 버튼(경로가 없으면 아무것도 그리지 않음)."""
    data = gpx.build_run_gpx(run)
    if not data:
        return
    st.download_button("📥 GPX 파일 다운로드", data=data, file_name=gpx.gpx_filename(run),
                       mime="application/gpx+xml", use_container_width=True,
                       key=f"gpxdl_{key_prefix}_{run.get('_id')}",
                       help="가밈·삼성헬스·스트라바에 그대로 올릴 수 있는 GPX 1.1 파일이에요.")


# ---------------------------------------------------------------- 기록 등록
def _gpx_uploader(user: dict) -> dict:
    """GPX 업로드 → 파싱 결과를 돌려준다(폼 기본값을 채우는 데 쓴다)."""
    uploader = st.file_uploader("GPX 파일 (선택 · 가민·삼성헬스·스트라바 표준)", type=["gpx", "xml", "gz"],
                               key="gpx_upload",
                               help="올리면 거리·시간·고도를 자동으로 채우고, [공개 공유]를 켜면 코스 지도에 경로가 올라가요.")
    if uploader is None:
        return {}
    raw = uploader.getvalue()
    key = f"{uploader.name}:{len(raw)}"
    if st.session_state.get("gpx_key") != key:
        info = gpx.parse_gpx(raw)
        st.session_state["gpx_key"] = key
        st.session_state["gpx_info"] = info
        if info.get("ok"):
            # 폼 위젯 기본값은 '새 파일'마다 한 번만 채운다(사용자가 고친 값을 덮지 않게)
            st.session_state["gpx_filled_key"] = key
            st.session_state["gpx_fill"] = info
            st.session_state["su_distance_gpx"] = min(200.0, max(0.1, round(info["distance_km"], 2)))
            sec = int(info.get("duration_sec") or 0)
            st.session_state["su_h_gpx"] = min(23, sec // 3600)
            st.session_state["su_m_gpx"] = (sec % 3600) // 60
            st.session_state["su_s_gpx"] = sec % 60
            # v3.3.0 — 거리·시간 입력칸이 key(run_dist/run_h/run_m/run_s)를 쓰므로 GPX 값도 바로 넣어 준다
            #   (시간 정보가 없는 GPX는 예전처럼 분 기본값 30을 유지)
            st.session_state["run_dist"] = st.session_state["su_distance_gpx"]
            st.session_state["run_h"] = min(23, sec // 3600) if sec > 0 else 0
            st.session_state["run_m"] = (sec % 3600) // 60 if sec > 0 else 30
            st.session_state["run_s"] = sec % 60
    info = st.session_state.get("gpx_info") or {}
    if info.get("ok"):
        ui.md(f"""
<div class="sj-card" style="padding:11px 13px">
  <div class="sj-row"><span class="sj-chip volt">✅ GPX 읽기 완료</span>
  <span class="sj-muted" style="font-size:11px">{gpx.gpx_summary(info)}</span></div>
</div>
""")
        mapview.show(mapview.routes_map([{"points": info["points"], "label": uploader.name}], height=260), height=260)
        st.caption("아래 폼의 거리·시간이 GPX 값으로 채워졌어요. 필요하면 고쳐서 저장하세요.")
    elif info.get("error"):
        st.error(info["error"])
    return info if info.get("ok") else {}


def _record_form(user: dict):
    ui.md(ui.section("러닝 기록", "야외는 GPX·GPS로, 실내 러닝머신은 계기판의 거리·시간으로 기록해요",
                     right='<span class="sj-chip cyan">🗺️ GPX · 🏠 러닝머신</span>'))
    type_pick = st.radio(
        "러닝 유형", RUN_TYPE_OPTIONS, horizontal=True, key="record_run_type",
        help="실내 · 러닝머신을 고르면 GPS·GPX 없이 거리·시간만으로 저장돼요.",
    )
    run_type = run_type_from_option(type_pick)
    indoor_run = run_type == RUN_TYPE_TREADMILL
    info = {} if indoor_run else _gpx_uploader(user)
    proof_file = None
    proof_nonce = int(st.session_state.get("proof_photo_nonce", 0))
    if indoor_run:
        ui.md(ui.indoor_guidance_card())
        proof_file = st.file_uploader(
            "계기판 인증 사진 (선택 · JPG · PNG · WEBP)", type=["jpg", "jpeg", "png", "webp"],
            key=f"run_proof_photo_{proof_nonce}",
            help="러닝머신 계기판 사진이 있으면 기록과 피드 카드에 함께 보여요.",
        )
        if proof_file is not None:
            st.image(proof_file.getvalue(), use_container_width=True,
                     caption="📷 계기판 인증 사진 미리보기")
        # v3.3.0 — 🧩 구간·인터벌 상세 기록(선택): 한 줄 빠른 입력 / 구간표 직접 편집 + 속도 프로파일 그래프
        with st.expander("🧩 구간·인터벌 상세 기록 (선택)", expanded=True):
            st.caption("오늘 러닝머신을 어떻게 뛰었는지 한 줄로 적거나, 구간표로 직접 적어 보세요. "
                       "구간을 넣으면 총 시간·계산 거리·평균 페이스와 속도 그래프를 바로 보여 주고, "
                       "[📏 거리·시간 칸에 적용]으로 아래 칸을 자동으로 채울 수 있어요.")
            _treadmill_segment_builder("tm", show_apply=True)
        if st.session_state.get("tm_applied_note"):
            st.caption("📏 " + str(st.session_state.get("tm_applied_note")))
    today = logic.now_kst().date()
    start_date = today
    run_time_default = dt.time(19, 0)
    if info.get("start_time"):
        try:
            started = dt.datetime.fromisoformat(info["start_time"]).astimezone(logic.KST)
            # 기기 시계 오차·타임존 표기 오류로 '내일'이 찍힌 GPX도 폼을 깨지 않게 오늘로 맞춘다
            start_date = min(started.date(), today)
            run_time_default = started.time().replace(second=0, microsecond=0)
        except Exception:
            start_date, run_time_default = today, dt.time(19, 0)
    distance_default = float(st.session_state.get("su_distance_gpx") or 5.0) if info else 5.0
    h_default = int(st.session_state.get("su_h_gpx") or 0) if info else 0
    m_default = int(st.session_state.get("su_m_gpx") or 30) if info else 30
    s_default = int(st.session_state.get("su_s_gpx") or 0) if info else 0
    # v3.3.0 — 거리·시간 입력칸은 key 기반 위젯. GPX·구간 적용이 먼저 넣어 두지 않았을 때만 기본값으로 채운다
    if "run_dist" not in st.session_state:
        st.session_state["run_dist"] = distance_default
    if "run_h" not in st.session_state:
        st.session_state["run_h"] = h_default
    if "run_m" not in st.session_state:
        st.session_state["run_m"] = m_default
    if "run_s" not in st.session_state:
        st.session_state["run_s"] = s_default
    with st.form("run_form", clear_on_submit=False):
        date_str = st.date_input("날짜", value=start_date, max_value=today, format="YYYY-MM-DD")
        c1, c2 = st.columns([1.2, 1])
        with c1:
            distance = st.number_input("거리 (km)", min_value=0.1, max_value=200.0,
                                       step=0.01, format="%.2f", key="run_dist")
        with c2:
            run_time = st.time_input("출발 시각", value=run_time_default, step=300,
                                     help="새벽/야간 러너 뱃지 판정에 쓰여요")
        ui.md('<div class="sj-muted" style="font-size:12px;margin-bottom:2px">걸린 시간</div>')
        h1, h2, h3 = st.columns(3)
        hours = h1.number_input("시", min_value=0, max_value=23, step=1, key="run_h")
        minutes = h2.number_input("분", min_value=0, max_value=59, step=1, key="run_m")
        seconds = h3.number_input("초", min_value=0, max_value=59, step=5, key="run_s")
        if indoor_run:
            choice = "자유 코스"
            custom = st.text_input("장소 · 러닝머신 이름 (선택)",
                                   placeholder="예: 헬스장 러닝머신, 집 트레드밀")
        else:
            course_names = [c["name"] + f" ({c['km']}km)" for c in COURSES]
            preset = st.session_state.get("preset_course")
            preset_idx = next((i + 1 for i, n in enumerate(course_names) if n.startswith(str(preset))), 0) if preset else 0
            choice = st.selectbox("코스", ["자유 코스"] + course_names, index=preset_idx)
            custom = st.text_input("코스 직접 입력 (선택)", placeholder="예: 수원천 야간런")
        memo = st.text_input("한 줄 메모 (선택)", placeholder="오늘 컨디션, 함께 뛴 사람 등", max_chars=100)
        c3, c4 = st.columns([1, 1])
        with c3:
            share = st.checkbox("톡방에 자동 공유", value=True)
        with c4:
            room = st.selectbox("공유할 톡방", ["전체톡", "번개모집톡"], label_visibility="collapsed")
        if indoor_run:
            share_public = False
            st.caption("🏠 실내 · 러닝머신 기록은 지도 경로·지도 공개 없이 저장돼요.")
        else:
            share_public = st.checkbox("🌍 지도에 경로 공개 (다른 러너가 내 코스를 보고 도전할 수 있어요)",
                                       value=bool(info), help="GPX 경로가 있을 때만 코스 지도에 표시돼요.")
        submitted = st.form_submit_button(
            "🏠 러닝머신 기록 저장" if indoor_run else "🏃 기록 저장",
            type="primary", use_container_width=True)
    st.caption("📡 휴대폰 GPS로 바로 재는 실시간 측정은 이 페이지 맨 아래에 있어요.")

    if not submitted:
        return
    if indoor_run:
        course = custom.strip() or "러닝머신"
    else:
        course = custom.strip() or ("" if choice == "자유 코스" else choice.split(" (")[0])
        if info and not course:
            course = (info.get("name") or "").strip()[:60]
    proof_raw = proof_file.getvalue() if (indoor_run and proof_file is not None) else None
    # v3.3.0 — 🧩 구간·인터벌 상세 기록 (실내에서만)
    tm_storage = None
    if indoor_run:
        tm_rows = list(st.session_state.get("tm_rows") or [])
        if tm_rows:
            seg_errors = treadmill.validate_segments(tm_rows)
            if seg_errors:
                flash("구간 기록을 확인해 주세요: " + seg_errors[0], "error")
                return
            tm_storage = treadmill.storage_segments(tm_rows) or None
    with st.spinner("러닝 기록을 저장하고 있어요..."):
        ok, msg, rid = db.save_run(
            user, date_str.strftime("%Y-%m-%d"), distance, hours, minutes, seconds,
            course=course, memo=memo, run_time=run_time.strftime("%H:%M"),
            share_chat=share, room=room,
            route_points=None if indoor_run else (info.get("points") if info else None),
            elevation_gain=0 if indoor_run else gpx.elevation_gain_of(info),
            share_public=False if indoor_run else share_public,
            source="manual" if indoor_run else ("gpx" if info else "manual"),
            gpx_name="" if indoor_run else (info.get("name", "") if info else ""),
            run_type=run_type,
            treadmill_segments=tm_storage,
        )
        if ok and proof_raw:
            p_ok, p_msg = db.add_run_photo(rid, user, proof_raw)
            msg = f"{msg} · {p_msg}" if p_ok else f"{msg} · ({p_msg})"
        new = db.evaluate_user_badges(user) if ok else []
    if ok:
        flash(msg + (f" · 새 뱃지 {len(new)}개!" if new else ""), "success")
        st.session_state["last_run_id"] = rid
        st.session_state.pop("gpx_key", None)
        st.session_state.pop("gpx_info", None)
        st.session_state.pop("gpx_fill", None)
        st.session_state.pop("preset_course", None)
        # v3.3.0 — 저장한 구간 입력과 거리·시간칸 상태를 비워 다음 기록은 새 기본값으로 시작
        for k in ("tm_rows", "tm_text", "tm_notices", "tm_mode", "tm_applied_note",
                  "run_dist", "run_h", "run_m", "run_s"):
            st.session_state.pop(k, None)
        st.session_state["tm_editor_nonce"] = int(st.session_state.get("tm_editor_nonce", 0)) + 1
        # v3.2.5 — 저장하면 ⚡ 피드 탭으로 넘어가 방금 남긴 기록을 배지와 함께 바로 보여 준다
        st.session_state["runs_open_tab"] = "feed"
        if proof_raw:
            st.session_state["proof_photo_nonce"] = proof_nonce + 1
        st.rerun()
    else:
        flash(msg, "error")


# ---------------------------------------------------------------- 러닝 피드
def _feed_tab(user: dict):
    uid = user["id"]
    ui.md(ui.section("⚡ 전체 러닝 피드", "다른 러너 기록에 🔥응원과 댓글을 남겨보세요",
                     right='<span class="sj-chip volt">LIVE</span>'))
    limit = int(st.session_state.get("feed_limit", 12))
    runs = db.feed_runs(limit=limit)
    if not runs:
        ui.md(ui.empty("⚡", "아직 피드가 비어 있어요. 첫 기록의 주인공이 되어보세요!"))
        return
    ids = [str(r["_id"]) for r in runs]
    cheers = db.run_cheer_counts(ids)
    comments = db.run_comment_counts(ids)
    my_cheers = db.run_cheers_by(ids, uid)
    for run in runs:
        rid = str(run["_id"])
        is_me = str(run.get("user_id")) == uid
        type_info = coach.classify_run(run.get("distance_km"), run.get("pace_sec"),
                                       run.get("duration_sec"))
        points = db.route_points_of(run)
        indoor = is_treadmill(run)
        photo_data = db.run_photo_bytes(rid) if (indoor and run.get("has_proof_photo")) else None
        ui.md(ui.run_feed_card(run, cheers.get(rid, 0), comments.get(rid, 0), rid in my_cheers,
                               is_me=is_me, type_info=type_info, has_route=bool(points)))
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            label = f"🔥 응원 {cheers.get(rid, 0)}"
            if st.button(label, key=f"cheer_{rid}", use_container_width=True,
                         type="primary" if rid in my_cheers else "secondary"):
                ok, msg, _n = db.toggle_run_cheer(rid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()
        with c2:
            if st.button(f"💬 댓글 {comments.get(rid, 0)}", key=f"cmt_toggle_{rid}", use_container_width=True):
                current = st.session_state.get("open_comment")
                st.session_state["open_comment"] = None if current == rid else rid
                st.rerun()
        with c3:
            if indoor:
                if photo_data is not None:
                    if st.button("📷 인증 사진", key=f"photo_toggle_{rid}", use_container_width=True):
                        current = st.session_state.get("open_photo")
                        st.session_state["open_photo"] = None if current == rid else rid
                        st.rerun()
            elif points and (run.get("public") or is_me):
                if st.button("🗺️ 경로", key=f"map_toggle_{rid}", use_container_width=True):
                    current = st.session_state.get("open_map")
                    st.session_state["open_map"] = None if current == rid else rid
                    st.rerun()
            elif run.get("course"):
                if st.button("🏃 이 코스 도전", key=f"feed_do_{rid}", use_container_width=True):
                    st.session_state["preset_course"] = run.get("course")
                    st.session_state["runs_open_tab"] = "record"
                    st.session_state["page"] = "runs"
                    st.rerun()
        with c4:
            if is_me:
                if st.button("✏️ 수정", key=f"edit_toggle_{rid}", use_container_width=True,
                             type="primary" if st.session_state.get("edit_run_feed") == rid else "secondary"):
                    current = st.session_state.get("edit_run_feed")
                    st.session_state["edit_run_feed"] = None if current == rid else rid
                    st.rerun()
        if is_me and st.session_state.get("edit_run_feed") == rid:
            _run_edit_form(user, run, "feed")
        if st.session_state.get("open_map") == rid and points:
            mapview.show(mapview.routes_map([{"points": points, "label": run.get("course") or "러닝"}],
                                            height=280), height=280)
            st.caption("공개된 경로만 지도로 볼 수 있어요.")
            # v3.4.0 — 저장된 경로를 Canvas 리플레이로 다시 보고 동영상으로도 저장
            with st.expander("🎬 경로 리플레이 · 다시 보기 (영상으로 저장도 돼요)"):
                _route_replay(run)
        if indoor and st.session_state.get("open_photo") == rid and photo_data is not None:
            st.image(photo_data, use_container_width=True)
            st.caption("📷 러닝머신 계기판 인증 사진")
        if st.session_state.get("open_comment") == rid:
            cmt_rows = db.list_run_comments(rid, limit=20)
            for cmt in cmt_rows:
                ui.md(f"""<div class="sj-li" style="margin-bottom:5px">{ui.avatar(cmt.get('nickname',''))}
<div style="flex:1;min-width:0"><div class="t">{ui.esc(cmt.get('nickname',''))}</div>
<div class="m">{ui.esc_br(cmt.get('text',''))}</div></div></div>""")
            with st.form(f"cmt_form_{rid}", clear_on_submit=True):
                text = st.text_input("댓글", placeholder="응원 한마디 (최대 300자)", max_chars=300,
                                     label_visibility="collapsed")
                if st.form_submit_button("댓글 남기기", use_container_width=True):
                    ok, msg = db.add_run_comment(rid, user, text)
                    flash(msg, "success" if ok else "error")
                    st.rerun()
        st.write("")
    if len(runs) >= limit:
        if st.button("피드 더 보기", key="feed_more", use_container_width=True):
            st.session_state["feed_limit"] = limit + 12
            st.rerun()


# ---------------------------------------------------------------- 러닝 카드
def _card_maker(user: dict, runs: list):
    if not runs:
        ui.md(ui.empty("🃏", "나의 러닝 카드로 만들 기록이 아직 없어요."))
        return
    options = {f'{r["date"]} · {logic.fmt_km(r["distance_km"])}km · {logic.fmt_pace(r.get("pace_sec"))}/km'
               + (' · 🏠 실내' if is_treadmill(r) else ''): r for r in runs}
    label = st.selectbox("나의 러닝 카드로 만들 기록", list(options.keys()), key="card_run_pick")
    run = options[label]
    theme = card.pace_theme(run.get("pace_sec"))
    st.caption(f"이 기록의 카드 테마 · {theme['name']} ({theme['ko']}) · {theme['range']}")
    cache_key = f"run_card_{run['_id']}"
    if st.button("🃏 나의 러닝 카드 만들기", key="make_story_card", type="primary", use_container_width=True):
        prog = db.get_progress(user["id"])
        month_km = sum(logic.to_float(r.get("distance_km"), 0) or 0
                       for r in runs if logic.in_month(r["date"]))
        streak = logic.streak_from_dates([r["date"] for r in runs])
        with st.spinner("나의 러닝 카드를 만들고 있어요..."):
            st.session_state[cache_key] = card.generate_story_card(run, user, prog, month_km, streak)
    if st.session_state.get(cache_key):
        png = st.session_state[cache_key]
        st.image(png, use_container_width=True)
        st.download_button("⬇️ 나의 러닝 카드 저장 (1080×1920)", data=png,
                           file_name=f"runday_{run['date']}_{run['distance_km']}km.png",
                           mime="image/png", use_container_width=True, type="primary")
        st.caption("페이스에 따라 5가지 테마(3분대 엘리트 · 4분대 패스트 · 5분대 템포 · "
                   "6분대 리커버리 · 7분대 이상 힐링)가 자동으로 바뀌어요. 스토리·단톡방에 바로 올릴 수 있는 1080×1920 크기예요.")


def render(user: dict):
    uid = user["id"]
    totals = db.user_totals(uid)
    month_km = sum(logic.to_float(r.get("distance_km"), 0) or 0
                   for r in db.my_runs(uid, limit=300) if logic.in_month(r["date"]))
    streak = db.compute_user_stats(db.user_profile(uid) or user)["current_streak"]

    ui.md(ui.hero("RUN FEED", "러닝 · ⚡ 피드", "다른 러너 기록을 보고 🔥응원하고, 내 기록도 바로 남겨보세요",
                        right=f'<span class="sj-chip volt">이번 달 {logic.fmt_km(month_km)}km</span>'))
    ui.md(ui.stats([
        ("누적 거리", f'{logic.fmt_km(totals["total_km"])}<span style="font-size:12px"> km</span>', f'{totals["run_count"]}회'),
        ("최고 페이스", logic.fmt_pace(totals["best_pace_sec"]), "3km 이상"),
        ("연속 기록", f'{streak}<span style="font-size:12px"> 일</span>', f'최장 {logic.fmt_km(totals["longest_km"])}km'),
    ], cols=3))

    _last_run_feedback(user)

    feats = db.get_features()

    # v3.2.5 — 러닝 화면은 ⚡ 피드가 첫 탭(기본 열림).
    # '러닝 기록하기' 버튼·코스 도전·저장 직후에는 ➕ 기록 탭이 먼저 열리도록 순서를 바꿔 준다.
    pref = st.session_state.pop("runs_open_tab", None)
    if pref:
        st.session_state["runs_tab_pref"] = pref
    pref = st.session_state.get("runs_tab_pref") or "feed"
    want_record = (pref == "record") or bool(st.session_state.get("preset_course"))
    # v3.3.0 — 내 기록 목록에서 ✏️ 수정·📷 사진 보기·🎬 리플레이를 누르면 rereun 뒤 탭이 첫 탭으로 돌아가
    #          버려서, 열려 있는 동안에는 🃏 러닝 카드 탭을 먼저 열어 화면이 바로 보이게 한다.
    want_mine = (not want_record) and bool(st.session_state.get("edit_run_mine")
                                            or st.session_state.get("open_mine_photo")
                                            or st.session_state.get("open_mine_replay"))

    RECORD_LABEL, FEED_LABEL, RANK_LABEL = "➕ 기록", "⚡ 피드", "🏆 랭킹"
    MINE_LABEL, HEAT_LABEL = "🃏 러닝 카드", "🔥 히트맵"
    labels: list[str] = []
    if feats.get("feed", True):
        labels.append(FEED_LABEL)
    labels.append(RECORD_LABEL)
    if feats.get("ranking", True):
        labels.append(RANK_LABEL)
    labels += [MINE_LABEL, HEAT_LABEL]
    if want_record:
        labels.remove(RECORD_LABEL)
        labels.insert(0, RECORD_LABEL)
    elif want_mine:
        labels.remove(MINE_LABEL)
        labels.insert(0, MINE_LABEL)
    by_label = dict(zip(labels, st.tabs(labels)))
    tab_log = by_label[RECORD_LABEL]
    tab_rank = by_label.get(RANK_LABEL)
    tab_feed = by_label.get(FEED_LABEL)
    tab_mine, tab_heat = by_label[MINE_LABEL], by_label[HEAT_LABEL]
    with tab_log:
        _record_form(user)

    if tab_rank is not None:
        with tab_rank:
            sub1, sub2, sub3, sub4, sub5, sub6 = st.tabs(
                ["이번 달 거리", "전체 거리", "이번 달 횟수", "전체 횟수", "최고 페이스", "레벨 · 포인트"])
            with sub1:
                _rank_block(db.ranking_month_distance(), "km", uid)
            with sub2:
                _rank_block(db.ranking_total_distance(), "km", uid)
            with sub3:
                _rank_block(db.ranking_month_count(), "runs", uid, suffix="회")
            with sub4:
                _rank_block(db.ranking_total_count(), "runs", uid, suffix="회")
            with sub5:
                st.caption("3km 이상 기록의 최고 페이스 기준이에요.")
                _rank_block(db.ranking_best_pace(), "pace_sec", uid, pace=True)
            with sub6:
                _rank_block(db.ranking_levels(), "level", uid, level=True)

    if tab_feed is not None:
        with tab_feed:
            _feed_tab(user)

    with tab_mine:
        ui.md(ui.section("나의 러닝 카드 · 기록 관리", "내 기록은 ✏️ 수정 · 🗑 삭제 · 🃏 카드로 저장",
                         right='<span class="sj-chip volt">1080×1920 PNG</span>'))
        runs = db.my_runs(uid, limit=300)[:60]
        _card_maker(user, runs[:40])
        st.write("")
        ui.md(ui.section("내 기록 목록", "수정하면 페이스·EXP가 다시 계산되고, 삭제하면 그 기록의 EXP를 돌려받지 않아요"))
        if runs:
            st.caption("내가 올린 기록만 수정·삭제할 수 있어요(다른 러너 기록은 서버에서도 막혀 있어요).")
        if not runs:
            ui.md(ui.empty("👟", "아직 기록이 없어요. 첫 1km를 남겨보세요!"))
        else:
            for month in sorted({r["date"][:7] for r in runs}, reverse=True)[:6]:
                month_runs = [r for r in runs if r["date"][:7] == month]
                m_km = sum(logic.to_float(r["distance_km"], 0) or 0 for r in month_runs)
                # v3.3.0 — ✏️ 수정·📷 사진 보기를 누른 기록이 있는 달은 rereun 후에도 펼쳐 둔다
                active_mine = {str(st.session_state.get("edit_run_mine") or ""),
                               str(st.session_state.get("open_mine_photo") or ""),
                               str(st.session_state.get("open_mine_replay") or "")}
                month_open = any(str(r["_id"]) in active_mine for r in month_runs)
                with st.expander(f'{logic.month_label(month)} · {len(month_runs)}회 · {logic.fmt_km(m_km)}km',
                                 expanded=month_open):
                    for r in month_runs:
                        indoor_tag = (f' <span class="sj-chip gold" style="margin-left:4px">'
                                      f'{TREADMILL_BADGE}</span>') if is_treadmill(r) else ""
                        photo_tag = ' · 📷' if r.get("has_proof_photo") else ""
                        # v3.3.0 — 러닝머신 구간·인터벌 기록이 있으면 압축 요약을 한 줄 보여 준다
                        seg_line = ""
                        if is_treadmill(r):
                            segs = treadmill.segments_of(r)
                            if segs:
                                seg_line = ('<div class="sj-muted" style="font-size:10.5px;margin-top:2px">'
                                            f'🧩 {ui.esc(treadmill.compress_summary(segs, expanded=False))}</div>')
                        ui.md(f"""
<div class="sj-li" style="margin-bottom:6px">
  <div style="text-align:center;min-width:44px">
    <div style="font-weight:900;font-size:15px">{logic.fmt_km(r['distance_km'])}</div>
    <div class="sj-muted" style="font-size:10px">km</div>
  </div>
  <div style="flex:1;min-width:0">
    <div class="t">{ui.esc(r['date'][5:])} · {logic.fmt_duration(r['duration_sec'])} · {logic.fmt_pace(r.get('pace_sec'))}/km{indoor_tag}{photo_tag}</div>
    <div class="m">{ui.esc(r.get('course') or '자유 코스')}{(' · ' + ui.esc(r['memo'])) if r.get('memo') else ''}</div>
    {seg_line}
  </div>
</div>""")
                        if is_treadmill(r) and r.get("has_proof_photo"):
                            photo = db.run_photo_bytes(r["_id"])
                            if photo:
                                if st.button("📷 계기판 인증 사진 보기", key=f"mphoto_{r['_id']}",
                                             use_container_width=True,
                                             type="primary" if st.session_state.get("open_mine_photo") == str(r["_id"]) else "secondary"):
                                    current = st.session_state.get("open_mine_photo")
                                    st.session_state["open_mine_photo"] = None if current == str(r["_id"]) else str(r["_id"])
                                    st.rerun()
                                if st.session_state.get("open_mine_photo") == str(r["_id"]):
                                    st.image(photo, use_container_width=True)
                                    st.caption("📷 러닝머신 계기판 인증 사진")
                        ec1, ec2 = st.columns(2)
                        with ec1:
                            if st.button("✏️ 수정", key=f"editm_{r['_id']}", use_container_width=True,
                                         type="primary" if st.session_state.get("edit_run_mine") == str(r["_id"]) else "secondary"):
                                current = st.session_state.get("edit_run_mine")
                                st.session_state["edit_run_mine"] = None if current == str(r["_id"]) else str(r["_id"])
                                st.rerun()
                        with ec2:
                            if st.button("🗑 삭제", key=f"delrun_{r['_id']}", use_container_width=True):
                                with st.spinner("기록을 삭제하고 있어요..."):
                                    ok, msg = db.delete_run(uid, str(r["_id"]))
                                flash(msg, "success" if ok else "error")
                                st.rerun()
                        _gpx_download(r, key_prefix="mine")
                        # v3.4.0 — 경로가 저장된 야외 기록은 Canvas 리플레이로 다시 보고 영상으로도 저장
                        if (not is_treadmill(r)) and len(db.route_points_of(r)) >= 2:
                            replay_open = st.session_state.get("open_mine_replay") == str(r["_id"])
                            if st.button("🎬 경로 리플레이", key=f"mreplay_{r['_id']}", use_container_width=True,
                                         type="primary" if replay_open else "secondary"):
                                current = st.session_state.get("open_mine_replay")
                                st.session_state["open_mine_replay"] = None if current == str(r["_id"]) else str(r["_id"])
                                st.rerun()
                            if replay_open:
                                _route_replay(r)
                        if st.session_state.get("edit_run_mine") == str(r["_id"]):
                            _run_edit_form(user, r, "mine")

    with tab_heat:
        ui.md(_heatmap(db.heatmap_days(uid, 14)))
        st.caption("오늘 기록을 남기면 칸이 밝아져요. 연속 기록은 뱃지로도 이어집니다.")

    # v3.2.5 — 실시간 측정 안내가 탭 위에 있어 ⚡ 피드가 첫 화면 밖으로 밀리지 않게, 페이지 맨 아래로 옮겼다
    st.write("")
    _live_run_section(user)
