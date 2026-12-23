# -*- coding: utf-8 -*-
"""홈 대시보드: AI 코치 요약, 챌린지 현황, 출석, 오늘의 미션, 라이벌, MVP, 공지, 최근 활동."""
import datetime as dt

import streamlit as st

from utils import coach, db, logic, ui
from utils.constants import COURSES, MISSION_BY_ID, area_label, course_map_url
from utils.flash import flash


def _greeting() -> str:
    h = logic.now_kst().hour
    if h < 6:
        return "새벽 러닝, 멋져요"
    if h < 12:
        return "좋은 아침이에요"
    if h < 18:
        return "오늘도 달려볼까요"
    return "수고 많은 하루였어요"


def _mission_block(user: dict):
    rec = db.get_daily_mission(user["id"])
    if not rec:
        ui.md("""
<div class="sj-gacha">
  <div style="font-size:34px">🎰</div>
  <div style="font-weight:900;font-size:16px;margin-top:4px">오늘의 랜덤 미션</div>
  <div class="sj-muted" style="margin-bottom:10px">하루 한 번, 미션을 뽑고 +60 EXP / +30P 받아가세요</div>
</div>
""")
        if st.button("🎰 오늘의 미션 뽑기", type="primary", key="gacha_draw", use_container_width=True):
            with st.spinner("오늘의 미션을 뽑고 있어요..."):
                ok, msg, _ = db.draw_mission(user["id"])
            flash(msg, "success" if ok else "info")
            st.rerun()
        return

    mission = MISSION_BY_ID.get(rec.get("mission_id"))
    if not mission:
        return
    kind, _v = logic.mission_requirement(mission.get("verify", "manual"))
    if kind == "manual":
        status, detail = True, "직접 인증 미션"
    else:
        status, detail = db.verify_mission(user, rec)
    done = bool(rec.get("done_at"))
    status_html = (f'<span class="sj-chip volt">달성 ✅</span>' if status and not done else
                   (f'<span class="sj-chip coral">조건 미충족</span>' if not status else ""))
    ui.md(ui.mission_card(mission, rec, status_html))
    st.caption(("완료! 내일 새로운 미션이 열려요." if done else f"진행 상황 · {detail}"))
    if not done:
        label = "✅ 미션 완료 인증" if (status or kind == "manual") else "아직 조건을 못 채웠어요"
        if st.button(label, key="mission_done", use_container_width=True,
                     type="primary" if status else "secondary", disabled=not status):
            with st.spinner("미션 완료를 확인하고 있어요..."):
                ok, msg = db.complete_mission(user, manual=True)
                new = db.evaluate_user_badges(user) if ok else []
            if ok:
                flash(msg + (f" · 새 뱃지 {len(new)}개 획득!" if new else ""), "success")
            else:
                flash(msg, "error")
            st.rerun()


def _rival_block(user: dict):
    rivals = db.my_rivals(user["id"])
    pending = db.pending_rival_requests(user["id"])
    active = [r for r in rivals if r["doc"].get("status") in ("진행중", "수락대기")]
    if pending:
        names = ", ".join(str(p.get("a_name", "회원")) for p in pending[:3])
        st.warning(f"🔔 받은 라이벌 신청 {len(pending)}건 · {names} — 수락하면 이번 주 승부가 바로 시작돼요.")
        if st.button("✅ 받은 라이벌 신청 확인 · 수락하러 가기", key="home_rival_accept",
                     type="primary", use_container_width=True):
            st.session_state["page"] = "club"
            st.session_state["club_section"] = "rival"
            st.rerun()
    if active:
        r = next((x for x in active if x["doc"].get("status") == "진행중"), active[0])
        ui.md(ui.duel_card(r, user["nickname"]))
        if r["doc"].get("status") == "수락대기":
            if r["is_challenger"]:
                st.caption("상대의 수락을 기다리는 중이에요 · 클럽 → 라이벌에서 즉시 매칭으로 바꿀 수 있어요")
            else:
                st.caption("내가 수락하면 이번 주 승부가 시작돼요 · 클럽 → 라이벌에서 수락하세요")
        if st.button("⚔️ 라이벌 상세 보기", key="home_rival_detail", use_container_width=True):
            st.session_state["page"] = "club"
            st.rerun()
    else:
        ui.md("""<div class="sj-card">
  <div class="sj-row"><span class="sj-chip coral">⚔️ 1:1 라이벌</span><span class="sj-chip">이번 주 승부</span></div>
  <div style="font-weight:900;font-size:16px;margin-top:10px">이번 주 라이벌을 지목해보세요</div>
  <div class="sj-muted">같은 주(월~일) 누적 거리와 최고 페이스로 실시간 승부!</div>
</div>
""")
        if st.button("⚔️ 라이벌 지목하기", key="home_rival_pick", use_container_width=True):
            st.session_state["page"] = "club"
            st.session_state["club_section"] = "rival"
            st.rerun()


def render(user: dict):
    uid = user["id"]
    row = db.user_profile(uid) or user
    prog = db.get_progress(uid, row)
    totals = db.user_totals(uid)
    summary = db.club_summary()
    stats = db.compute_user_stats(row)
    rv = db.rival_record(uid)

    checked = db.has_checked_in(uid)
    month_km = 0.0
    for r in db.my_runs(uid, limit=200):
        if logic.in_month(r["date"]):
            month_km += logic.to_float(r.get("distance_km"), 0) or 0

    ui.md(ui.hero(
        logic.now_kst().strftime("%m.%d %a").upper().replace("MON", "월").replace("TUE", "화")
        .replace("WED", "수").replace("THU", "목").replace("FRI", "금").replace("SAT", "토").replace("SUN", "일"),
        f"{ui.esc(user['nickname'])}님, {_greeting()}",
        f"{prog['grade']['icon']} Lv.{prog['level']} {prog['grade']['name']} · {ui.esc(user['department'])}",
        right=f'<span class="sj-chip volt">🔥 연속 {stats["current_streak"]}일</span>',
    ))

    # ---- 출석 + 오늘 상태 ----
    c1, c2 = st.columns([1, 1])
    with c1:
        if checked:
            st.button("✅ 오늘 출석 완료", key="home_attend_done", disabled=True, use_container_width=True)
        else:
            if st.button("📅 출석 체크 (+15 EXP)", key="home_attend", type="primary", use_container_width=True):
                with st.spinner("출석을 기록하고 있어요..."):
                    ok, msg, _ = db.check_in(uid)
                    if ok:
                        db.evaluate_user_badges(user)
                flash(msg, "success" if ok else "info")
                st.rerun()
    with c2:
        if st.button("🏃 러닝 기록하기", key="home_run", use_container_width=True):
            st.session_state["runs_open_tab"] = "record"
            st.session_state["page"] = "runs"
            st.rerun()

    # ---- AI 코치 요약 (컨디션·오늘의 추천·D-day) ----
    my_runs = list(reversed(db.my_runs(uid, limit=120)))
    goal = db.get_goal(uid)
    condition = coach.weekly_condition(my_runs, goal=goal)
    recommendation = coach.today_recommendation(my_runs, goal)
    road = coach.race_roadmap(goal, runs=my_runs) if goal else {"ok": False}
    dday = (f'<span class="sj-chip coral">🎯 D-{road["days_left"]}</span>' if road.get("ok") else "")
    ui.md(f"""
<div class="sj-card" style="border-color:rgba(56,225,255,.3);background:linear-gradient(135deg,rgba(56,225,255,.09),rgba(19,26,30,.96))">
  <div class="sj-row">
    <div>
      <div class="sj-muted" style="font-size:11px">🤖 AI 코치 · 이번 주 컨디션 {condition['score']}/100</div>
      <div style="font-weight:900;font-size:15.5px;margin-top:3px">{ui.esc(recommendation.get('title',''))}</div>
      <div class="sj-muted" style="font-size:11.5px">{ui.esc(recommendation.get('detail',''))}</div>
    </div>
    <div style="display:flex;gap:5px;flex-wrap:wrap;justify-content:flex-end">
      {dday}<span class="sj-chip">{ui.esc(condition.get('label',''))}</span>
    </div>
  </div>
</div>
""")
    hc1, hc2 = st.columns(2)
    with hc1:
        if st.button("🤖 AI 코치 자세히", key="home_coach", type="primary", use_container_width=True):
            st.session_state["page"] = "coach"
            st.rerun()
    with hc2:
        if st.button("🗺️ 코스 지도", key="home_courses", use_container_width=True):
            st.session_state["page"] = "courses"
            st.rerun()

    ui.md(ui.stats([
        ("이번 달", f'{logic.fmt_km(month_km)}<span style="font-size:12px"> km</span>', f'전체 {logic.fmt_km(totals["total_km"])}km'),
        ("최고 페이스", f'{logic.fmt_pace(totals["best_pace_sec"])}', "3km 이상 기준"),
        ("포인트", f'{prog["points"]:,} P', f'총 {prog["total_exp"]:,} EXP'),
    ], cols=3))
    st.write("")

    # ---- 처음 온 회원: 기록 0건이면 빈 화면 대신 첫걸음 안내 ----
    if not totals["run_count"]:
        ui.md(ui.empty_action("👟", "아직 기록이 한 건도 없어요.",
                              "1km라도 좋아요. 첫 기록을 남기면 EXP와 '첫 발걸음' 뱃지가 바로 붙어요."))
        if st.button("🏃 첫 기록 올리기", key="home_first_run", type="primary", use_container_width=True):
            st.session_state["runs_open_tab"] = "record"
            st.session_state["page"] = "runs"
            st.rerun()

    # ---- ⚡ 러닝 피드 미리보기 (v3.2.5) — 다른 러너들의 최근 기록을 홈에서 먼저 본다 ----
    _feed_preview(user)

    # ---- 전체 합산 챌린지 ----
    cp = summary["challenge_progress"]
    days_left = (logic.parse_date(summary["challenge"]["month"] + "-01") + dt.timedelta(days=32)).replace(day=1) - logic.now_kst().date()
    ui.md(ui.section(
        "🏁 전체 합산 챌린지",
        f'{logic.month_label(summary["challenge"]["month"])} · 목표 {logic.fmt_km(cp["target"])}km',
        right=f'<span class="sj-chip {"volt" if cp["done"] else "gold"}">{cp["pct"]:.1f}%</span>'))
    ui.md(ui.progress(cp["ratio"], f'현재 {logic.fmt_km(cp["total"])}km',
                            f'{logic.fmt_km(cp["remaining"])}km 남음'))
    st.caption(f"남은 {max(0, days_left.days)}일 · 하루 평균 {logic.fmt_km(cp['remaining'] / max(1, days_left.days))}km씩 달리면 달성! "
               f"· 이번 달 {summary['run_count_month']}회 기록 · 멤버 {summary['members']}명 (접속 {summary['active']}명)")
    st.write("")

    # ---- 개인 레이스 트랙 (관리자 설정으로 숨길 수 있어요) ----
    feats = db.get_features()
    if feats.get("race", True):
        ui.md(ui.section("🏇 이번 달 개인 레이스", "지역 대항 대신 개인 누적 거리 순위 · 1위가 결승선",
                         right='<span class="sj-chip volt">TOP 10</span>'))
        ui.md(f'<div class="sj-card">{ui.race_track(db.ranking_month_distance(limit=10), uid)}</div>')

    # ---- 오늘의 미션 ----
    ui.md(ui.section("🎰 오늘의 랜덤 미션", "하루 1회 · 완료하면 +60 EXP / +30P"))
    _mission_block(user)

    # ---- 라이벌 ----
    if feats.get("rival", True):
        _rival_block(user)

    # ---- 주간 MVP ----
    mvp = summary.get("mvp")
    if mvp:
        ui.md(f"""
<div class="sj-card" style="border-color:rgba(255,201,58,.35);background:linear-gradient(135deg,rgba(255,201,58,.12),rgba(19,26,30,.95))">
  <div class="sj-row">
    <span class="sj-chip gold">👑 이번 주 MVP</span>
    <span class="sj-muted" style="font-size:11px">{logic.week_label()}</span>
  </div>
  <div class="sj-row" style="margin-top:10px">
    <div style="display:flex;align-items:center;gap:10px">
      {ui.avatar(mvp['nickname'])}
      <div>
        <div style="font-weight:900;font-size:16px">{ui.esc(mvp['nickname'])} <span class="sj-chip volt">왕관</span></div>
        <div class="sj-muted">{ui.esc(mvp['department'])} · {mvp['runs']}회 달리기</div>
      </div>
    </div>
    <div style="text-align:right"><div style="font-weight:900;font-size:20px">{logic.fmt_km(mvp['km'])}<span style="font-size:12px">km</span></div>
    <div class="sj-muted" style="font-size:11px">MVP 점수 {mvp['score']}</div></div>
  </div>
</div>
""")

    # ---- 다가오는 일정 ----
    events = db.upcoming_events(limit=2)
    if events:
        ev = events[0]
        tally = db.event_tally(str(ev["_id"]))
        mine = db.get_my_vote(str(ev["_id"]), uid)
        ui.md(ui.section("📅 다가오는 모임", "", right='<span class="sj-chip volt">투표 열림</span>'))
        ui.md(ui.event_card(ev, mine, tally, summary["members"]))
        if st.button("투표 · 참석자 보기", key="home_event_go", use_container_width=True):
            st.session_state["page"] = "events"
            st.rerun()

    # ---- 다가오는 대회(D-day) ----
    marathons = db.upcoming_marathons(limit=3)
    if marathons:
        ui.md(ui.section("🏁 다가오는 대회", "등록된 대회는 화면 맨 위 공지에도 자동으로 떠요",
                         right=f'<span class="sj-chip volt">{logic.marathon_line(marathons[0])["dday"]}</span>'))
        for m in marathons:
            joined, _cnt = db.marathon_joined(m, uid)
            ui.md(ui.marathon_card(m, joined))
        if st.button("🏁 대회 일정 · 참가 보기", key="home_marathon_go", use_container_width=True):
            st.session_state["page"] = "events"
            st.rerun()

    # ---- 공지 ----
    notices = db.list_notices(limit=3)
    if notices:
        ui.md(ui.section("📢 공지", ""))
        for n in notices:
            with st.expander(("📌 " if n.get("pinned") else "") + n["title"]):
                st.markdown(ui.esc(n.get("body", "")))
                st.caption(f'{n.get("created_by_name","")} · {n["created_at"].strftime("%m/%d %H:%M")}')

    # ---- 오픈 레이스 바로가기 ----
    live = [c for c in db.list_challenges(include_closed=False, limit=6)
            if db.challenge_state(c)["state"] == "live"]
    if live:
        ch = live[0]
        rows = db.challenge_leaderboard(ch, limit=3)
        ui.md(ui.section("🏁 진행 중인 오픈 레이스", f"{len(live)}개 열려 있어요",
                         right='<span class="sj-chip coral">LIVE</span>'))
        ui.md(ui.challenge_card(ch, db.challenge_state(ch),
                                joined=uid in (ch.get("participants") or []), rows=rows,
                                is_owner=ch.get("creator_id") == uid))
        if st.button("🏁 오픈 레이스 참가 · 순위 보기", key="home_open_race", use_container_width=True):
            st.session_state["page"] = "club"
            st.session_state["club_section"] = "race"
            st.rerun()

    # ---- 오늘의 추천 코스 ----
    course = COURSES[logic.now_kst().toordinal() % len(COURSES)]
    ui.md(ui.section("🗺️ 오늘의 추천 코스", "전국 시·도별 검증 코스 · 코스 지도에서 더 보기"))
    ui.md(f"""
<div class="sj-card">
  <div class="sj-row">
    <div><div style="font-weight:900;font-size:16px">{ui.esc(course['name'])}</div>
    <div class="sj-muted">{ui.esc(area_label(course['area']))} · {course['km']}km · {ui.esc(course['level'])}</div></div>
    <span class="sj-chip cyan">{ui.esc(course['level'])}</span>
  </div>
  <div style="font-size:12.5px;color:#C9D3CD;margin-top:8px">{ui.esc(course['desc'])}</div>
  <div style="margin-top:8px"><a href="{ui.esc(course_map_url(course['map']))}" target="_blank">📍 지도에서 보기</a></div>
</div>
""")


def _feed_preview(user: dict, limit: int = 4):
    """⚡ 러닝 피드 미리보기 — 최근 기록 3~4건 + ‘⚡ 전체 피드 보기 →’ 버튼."""
    uid = user["id"]
    ui.md(ui.section("⚡ 러닝 피드", "다른 러너들의 최근 러닝 기록 · 🔥 응원과 💬 댓글로 함께 달려요",
                     right='<span class="sj-chip volt">LIVE</span>'))
    if st.button("⚡ 전체 피드 보기 →", key="home_feed_go", type="primary", use_container_width=True,
                 help="전체 러닝 피드에서 🔥응원 · 💬 댓글을 남기고 경로 지도도 볼 수 있어요"):
        st.session_state["runs_open_tab"] = "feed"
        st.session_state.pop("preset_course", None)
        st.session_state["page"] = "runs"
        st.rerun()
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
        type_info = coach.classify_run(run.get("distance_km"), run.get("pace_sec"),
                                       run.get("duration_sec"))
        points = db.route_points_of(run)
        ui.md(ui.run_feed_card(run, cheers.get(rid, 0), comments.get(rid, 0), rid in my_cheers,
                               is_me=str(run.get("user_id")) == uid, type_info=type_info,
                               has_route=bool(points)))
    st.caption("응원(🔥)과 댓글(💬)은 ⚡ 전체 피드에서 남길 수 있어요 — 피드 카드의 버튼을 눌러 보세요.")

