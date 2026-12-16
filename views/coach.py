# -*- coding: utf-8 -*-
"""🤖 AI 러닝 코치 — 컨디션·부하·예상 기록·오늘의 훈련·대회 로드맵."""
import datetime as dt

import streamlit as st

from utils import coach, db, logic, ui
from utils.constants import HOF_EVENTS
from utils.flash import flash


def _my_runs(user: dict, limit: int = 200) -> list:
    """오래된 → 최신 순(코치 엔진이 '최근 기록'을 뒤에서 읽는다)."""
    return list(reversed(db.my_runs(user["id"], limit=limit)))


def _goal_form(user: dict, goal: dict):
    joined = db.joined_goal_candidates(user["id"])
    with st.expander("🎯 목표 대회 설정 · 바꾸기", expanded=not goal):
        st.caption("대회를 정하면 남은 주차에 맞춰 기초 → 빌드업 → 피크 → 테이퍼링 로드맵을 바로 만들어 드려요.")
        options = {}
        for marathon in joined:
            dists = marathon.get("distances") or []
            key = "10k"
            for cand in dists:
                mapped = logic.hof_event_key(cand)
                if mapped:
                    key = mapped
                    break
            options[f'{marathon.get("title")} · {marathon.get("date")} (참가 신청함)'] = {
                "name": marathon.get("title"), "distance": key, "date": marathon.get("date")}
        with st.form("goal_form"):
            source = "직접 입력"
            if options:
                source = st.radio("목표 고르기", ["참가 신청한 대회", "직접 입력"], horizontal=True,
                                  key="goal_source")
            if source == "참가 신청한 대회" and options:
                pick = st.selectbox("대회", list(options.keys()), key="goal_pick")
                chosen = options[pick]
                g_name, g_key, g_date = chosen["name"], chosen["distance"], chosen["date"]
                st.caption(f"종목 자동 선택 · {g_key.upper()} · {g_date}")
                name_input = st.text_input("대회 이름 (수정 가능)", value=g_name or "")
                key_input = st.selectbox("종목", [e["key"] for e in HOF_EVENTS],
                                         index=[e["key"] for e in HOF_EVENTS].index(g_key),
                                         format_func=lambda k: dict((e["key"], e["label"]) for e in HOF_EVENTS)[k])
                date_input = st.date_input("대회 날짜", value=logic.parse_date(g_date),
                                           min_value=logic.now_kst().date())
            else:
                name_input = st.text_input("대회 이름 (선택)", placeholder="예: 2027 서울마라톤")
                key_input = st.selectbox("종목", [e["key"] for e in HOF_EVENTS],
                                         format_func=lambda k: dict((e["key"], e["label"]) for e in HOF_EVENTS)[k])
                date_input = st.date_input("대회 날짜", value=logic.now_kst().date() + dt.timedelta(weeks=8),
                                           min_value=logic.now_kst().date())
            submitted = st.form_submit_button("🎯 목표 잡고 로드맵 만들기", type="primary",
                                              use_container_width=True)
        if submitted:
            with st.spinner("목표와 로드맵을 만들고 있어요..."):
                ok, msg = db.set_goal(user["id"], name_input, key_input, date_input.strftime("%Y-%m-%d"))
            flash(msg, "success" if ok else "error")
            if ok:
                st.rerun()
        if goal:
            if st.button("목표 지우기", key="goal_clear", use_container_width=True):
                db.clear_goal(user["id"])
                flash("목표 대회를 지웠어요.")
                st.rerun()


def _recent_feedback(user: dict, runs: list, goal: dict):
    if not runs:
        ui.md(ui.empty("🤖", "기록이 쌓이면 코치가 매 러닝마다 피드백을 남겨요."))
        return
    for run in runs[-3:][::-1]:
        feedback = coach.run_feedback(run, runs, goal)
        ui.md(ui.coach_feedback_card(feedback))


def render(user: dict):
    runs = _my_runs(user)
    goal = db.get_goal(user["id"])
    condition = coach.weekly_condition(runs, goal=goal)
    load = condition["load"]
    status = condition["status"]
    recommendation = coach.today_recommendation(runs, goal)
    predictions = coach.predictions(runs)
    volume = coach.weekly_volume(runs, weeks=4)
    roadmap = coach.race_roadmap(goal, runs=runs) if goal else {"ok": False, "weeks": []}

    dday_chip = (f'<span class="sj-chip coral">D-{roadmap.get("days_left")}</span>'
                 if roadmap.get("ok") else '<span class="sj-chip gold">목표 미설정</span>')
    ui.md(ui.hero("AI COACH", "AI 러닝 코치", "기록·부하·목표를 읽고 오늘 뭘 해야 할지 알려줘요", right=dday_chip))

    # ---- 컨디션 + 오늘의 추천
    ui.md(ui.condition_card(condition))
    st.caption(f"{status.get('emoji','')} {status.get('advice','')}")
    ui.md(f"""
<div class="sj-card" style="border-color:rgba(182,255,59,.35)">
  <div class="sj-row">
    <div>
      <div class="sj-muted" style="font-size:11px">오늘의 추천 훈련</div>
      <div style="font-weight:900;font-size:16px;margin-top:3px">{ui.esc(recommendation.get('title',''))}</div>
      <div class="sj-muted" style="font-size:12px">{ui.esc(recommendation.get('detail',''))}</div>
    </div>
    <span class="sj-chip volt">{ui.esc(recommendation.get('chip',''))}</span>
  </div>
  <div class="sj-muted" style="font-size:11.5px;margin-top:7px">{ui.esc(recommendation.get('why',''))}</div>
</div>
""")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("🏃 지금 기록하러 가기", key="coach_go_runs", type="primary", use_container_width=True):
            st.session_state["page"] = "runs"
            st.rerun()
    with c2:
        if st.button("🗺️ 코스 찾기", key="coach_go_courses", use_container_width=True):
            st.session_state["page"] = "courses"
            st.rerun()

    st.write("")
    # ---- 목표 + 로드맵
    ui.md(ui.section("🎯 대회 로드맵", "목표를 정하면 주차별 훈련 계획이 자동으로 바뀝니다",
                     right='<span class="sj-chip gold">D-day</span>'))
    _goal_form(user, goal)
    if roadmap.get("ok"):
        ui.md(ui.roadmap_block(roadmap))
        current = roadmap.get("current") or {}
        sessions = coach.sessions_for_week(current, roadmap["goal"]["distance"])
        if sessions:
            rows = "".join(
                f'<div class="sj-li" style="margin-bottom:6px"><div style="text-align:center;min-width:26px;'
                f'font-weight:900;color:#B6FF3B">{s["day"]}</div>'
                f'<div style="flex:1;min-width:0"><div class="t">{ui.esc(s["title"])}</div>'
                f'<div class="m">{ui.esc(s["detail"])}</div></div></div>'
                for s in sessions)
            ui.md(ui.section("이번 주 세션", f'{current.get("week","-")}주차 · {current.get("phase_label","")}'))
            ui.md(f'<div class="sj-list">{rows}</div>')
    else:
        ui.md(ui.empty("🎯", roadmap.get("reason") or "대회 날짜와 종목을 정하면 주차별 로드맵이 바로 만들어져요."))

    st.write("")
    # ---- 예상 완주 기록
    ui.md(ui.section("⏱ 예상 완주 기록", "Riegel 공식 · 최근 기록에서 환산",
                     right='<span class="sj-chip cyan">FITNESS</span>'))
    ui.md(ui.prediction_grid(predictions))
    refs = [f'{p["label"]} {p["time_label"]}({p["source_km"]}km 기록 기준)'
            for p in predictions.values() if p.get("time_label")]
    st.caption(" · ".join(refs) if refs else "3km 이상 기록이 2~3개 쌓이면 예상 기록이 정확해져요.")

    st.write("")
    # ---- 4주 주행량
    ui.md(ui.section("📊 최근 4주 주행량", f'이번 주 {logic.fmt_km(volume[-1]["km"])}km · 지난주 {logic.fmt_km(volume[-2]["km"])}km',
                     right=f'<span class="sj-chip">4W</span>'))
    ui.md(f'<div class="sj-card">{coach.bar_rows([v["km"] for v in volume], [v["label"] for v in volume])}</div>')

    st.write("")
    # ---- 최근 기록 코치 피드백
    ui.md(ui.section("🗒 최근 러닝 코치 피드백", "기록마다 남긴 진단과 다음 스텝"))
    _recent_feedback(user, runs, goal)

    st.caption("RunEveryDay AI 코치는 데이터·스포츠과학 룰 기반이라 별도 유료 API 없이 즉시 동작해요. "
               "진단은 훈련 참고용이며, 통증이 있으면 휴식과 전문가 상담이 우선이에요.")
