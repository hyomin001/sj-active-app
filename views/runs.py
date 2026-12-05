# -*- coding: utf-8 -*-
"""러닝 기록 · 랭킹 · 나의 러닝 카드 · 14주 히트맵."""
import datetime as dt

import streamlit as st

from utils import card, db, logic, ui
from utils.constants import COURSES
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


def _record_form(user: dict):
    with st.form("run_form", clear_on_submit=False):
        date_str = st.date_input("날짜", value=logic.now_kst().date(), max_value=logic.now_kst().date(),
                                 format="YYYY-MM-DD")
        c1, c2 = st.columns([1.2, 1])
        with c1:
            distance = st.number_input("거리 (km)", min_value=0.1, max_value=200.0, value=5.0, step=0.1,
                                       format="%.1f")
        with c2:
            run_time = st.time_input("출발 시각", value=dt.time(19, 0), step=300,
                                     help="새벽/야간 러너 뱃지 판정에 쓰여요")
        ui.md('<div class="sj-muted" style="font-size:12px;margin-bottom:2px">걸린 시간</div>')
        h1, h2, h3 = st.columns(3)
        hours = h1.number_input("시", min_value=0, max_value=23, value=0, step=1)
        minutes = h2.number_input("분", min_value=0, max_value=59, value=30, step=1)
        seconds = h3.number_input("초", min_value=0, max_value=59, value=0, step=5)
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
        submitted = st.form_submit_button("🏃 기록 저장", type="primary", use_container_width=True)

    if not submitted:
        return
    course = custom.strip() or ("" if choice == "자유 코스" else choice.split(" (")[0])
    with st.spinner("러닝 기록을 저장하고 있어요..."):
        ok, msg, rid = db.save_run(
            user, date_str.strftime("%Y-%m-%d"), distance, hours, minutes, seconds,
            course=course, memo=memo, run_time=run_time.strftime("%H:%M"),
            share_chat=share, room=room,
        )
        new = db.evaluate_user_badges(user) if ok else []
    if ok:
        flash(msg + (f" · 새 뱃지 {len(new)}개!" if new else ""), "success")
        st.session_state["last_run_id"] = rid
        st.rerun()
    else:
        flash(msg, "error")


def _card_maker(user: dict):
    runs = db.my_runs(user["id"], limit=40)
    if not runs:
        ui.md(ui.empty("🃏", "나의 러닝 카드로 만들 기록이 아직 없어요."))
        return
    options = {f'{r["date"]} · {logic.fmt_km(r["distance_km"])}km · {logic.fmt_pace(r.get("pace_sec"))}/km': r
               for r in runs}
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
                           file_name=f"sjactive_{run['date']}_{run['distance_km']}km.png",
                           mime="image/png", use_container_width=True, type="primary")
        st.caption("페이스에 따라 5가지 테마(3분대 엘리트 · 4분대 패스트 · 5분대 템포 · "
                   "6분대 리커버리 · 7분대 이상 힐링)가 자동으로 바뀌어요. 스토리·단톡방에 바로 올릴 수 있는 1080×1920 크기예요.")


def render(user: dict):
    uid = user["id"]
    totals = db.user_totals(uid)
    month_km = sum(logic.to_float(r.get("distance_km"), 0) or 0
                   for r in db.my_runs(uid, limit=300) if logic.in_month(r["date"]))
    streak = db.compute_user_stats(db.get_user_by_id(uid) or user)["current_streak"]

    ui.md(ui.hero("RUN LOG", "러닝 기록", "기록하면 EXP·포인트가 쌓이고 랭킹이 바뀝니다",
                        right=f'<span class="sj-chip volt">이번 달 {logic.fmt_km(month_km)}km</span>'))
    ui.md(ui.stats([
        ("누적 거리", f'{logic.fmt_km(totals["total_km"])}<span style="font-size:12px"> km</span>', f'{totals["run_count"]}회'),
        ("최고 페이스", logic.fmt_pace(totals["best_pace_sec"]), "3km 이상"),
        ("연속 기록", f'{streak}<span style="font-size:12px"> 일</span>', f'최장 {logic.fmt_km(totals["longest_km"])}km'),
    ], cols=3))

    feats = db.get_features()
    labels = ["➕ 기록"]
    if feats.get("ranking", True):
        labels.append("🏆 랭킹")
    labels += ["🃏 러닝 카드", "🔥 히트맵"]
    tabs = st.tabs(labels)
    tab_log = tabs[0]
    idx = 1
    tab_rank = None
    if feats.get("ranking", True):
        tab_rank = tabs[idx]
        idx += 1
    tab_mine, tab_heat = tabs[idx], tabs[idx + 1]
    with tab_log:
        ui.md(ui.section("오늘의 러닝", "거리·시간을 넣으면 페이스는 자동 계산"))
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

    with tab_mine:
        ui.md(ui.section("나의 러닝 카드", "1080×1920 PNG · 페이스별 5가지 테마"))
        _card_maker(user)
        st.write("")
        runs = db.my_runs(uid, limit=60)
        if not runs:
            ui.md(ui.empty("👟", "아직 기록이 없어요. 첫 1km를 남겨보세요!"))
        else:
            for month in sorted({r["date"][:7] for r in runs}, reverse=True)[:6]:
                month_runs = [r for r in runs if r["date"][:7] == month]
                m_km = sum(logic.to_float(r["distance_km"], 0) or 0 for r in month_runs)
                with st.expander(f'{logic.month_label(month)} · {len(month_runs)}회 · {logic.fmt_km(m_km)}km'):
                    for r in month_runs:
                        ui.md(f"""
<div class="sj-li" style="margin-bottom:6px">
  <div style="text-align:center;min-width:44px">
    <div style="font-weight:900;font-size:15px">{logic.fmt_km(r['distance_km'])}</div>
    <div class="sj-muted" style="font-size:10px">km</div>
  </div>
  <div style="flex:1;min-width:0">
    <div class="t">{ui.esc(r['date'][5:])} · {logic.fmt_duration(r['duration_sec'])} · {logic.fmt_pace(r.get('pace_sec'))}/km</div>
    <div class="m">{ui.esc(r.get('course') or '자유 코스')}{(' · ' + ui.esc(r['memo'])) if r.get('memo') else ''}</div>
  </div>
</div>""")
                        if st.button("🗑 삭제", key=f"delrun_{r['_id']}"):
                            with st.spinner("기록을 삭제하고 있어요..."):
                                ok, msg = db.delete_run(uid, str(r["_id"]))
                            flash(msg, "success" if ok else "error")
                            st.rerun()

    with tab_heat:
        ui.md(_heatmap(db.heatmap_days(uid, 14)))
        st.caption("오늘 기록을 남기면 칸이 밝아져요. 연속 기록은 뱃지로도 이어집니다.")
