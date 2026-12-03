# -*- coding: utf-8 -*-
"""홈 대시보드: 챌린지 현황, 출석, 오늘의 미션, 라이벌, MVP, 공지, 최근 활동."""
import datetime as dt

import streamlit as st

from utils import db, logic, ui
from utils.constants import COURSES, DEPT_COLORS, DEPT_ICONS, MISSION_BY_ID, course_map_url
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


def _dept_bars(depts: list[dict]) -> str:
    if not depts:
        return ui.empty("🏁", "이번 달 기록이 아직 없어요. 첫 달리기의 주인공이 되어보세요!")
    top = max(d["km"] for d in depts) or 1
    rows = []
    for d in depts:
        color = DEPT_COLORS.get(d["department"], "#B6FF3B")
        pct = d["km"] / top * 100
        rows.append(f"""
<div style="margin-bottom:9px">
  <div class="sj-row" style="margin-bottom:4px">
    <span style="font-size:12.5px;font-weight:800">{DEPT_ICONS.get(d['department'],'🏃')} {ui.esc(d['department'])}</span>
    <span style="font-size:12px;font-weight:900">{logic.fmt_km(d['km'])}km</span>
  </div>
  <div class="sj-bar"><i style="width:{pct:.1f}%;background:linear-gradient(90deg,{color},{color}99)"></i></div>
</div>""")
    return "".join(rows)


def _mission_block(user: dict):
    rec = db.get_daily_mission(user["id"])
    if not rec:
        st.markdown("""
<div class="sj-gacha">
  <div style="font-size:34px">🎰</div>
  <div style="font-weight:900;font-size:16px;margin-top:4px">오늘의 랜덤 미션</div>
  <div class="sj-muted" style="margin-bottom:10px">하루 한 번, 미션을 뽑고 +60 EXP / +30P 받아가세요</div>
</div>
""", unsafe_allow_html=True)
        if st.button("🎰 오늘의 미션 뽑기", type="primary", key="gacha_draw", use_container_width=True):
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
    st.markdown(ui.mission_card(mission, rec, status_html), unsafe_allow_html=True)
    st.caption(("완료! 내일 새로운 미션이 열려요." if done else f"진행 상황 · {detail}"))
    if not done:
        label = "✅ 미션 완료 인증" if (status or kind == "manual") else "아직 조건을 못 채웠어요"
        if st.button(label, key="mission_done", use_container_width=True,
                     type="primary" if status else "secondary", disabled=not status):
            ok, msg = db.complete_mission(user, manual=True)
            if ok:
                new = db.evaluate_user_badges(user)
                flash(msg + (f" · 새 뱃지 {len(new)}개 획득!" if new else ""), "success")
            else:
                flash(msg, "error")
            st.rerun()


def _rival_block(user: dict):
    rivals = db.my_rivals(user["id"])
    pending = db.pending_rival_requests(user["id"])
    active = [r for r in rivals if r["doc"].get("status") in ("진행중", "수락대기")]
    if active:
        r = next((x for x in active if x["doc"].get("status") == "진행중"), active[0])
        st.markdown(ui.duel_card(r, user["nickname"]), unsafe_allow_html=True)
        if r["doc"].get("status") == "수락대기":
            st.caption("상대의 수락을 기다리는 중이에요 · 클럽 탭에서 즉시 매칭으로 바꿀 수 있어요")
        if st.button("⚔️ 라이벌 상세 보기", key="home_rival_detail", use_container_width=True):
            st.session_state["page"] = "club"
            st.rerun()
    else:
        if pending:
            st.info(f"받은 라이벌 신청 {len(pending)}건이 있어요. 클럽 탭에서 수락해보세요!")
        st.markdown("""
<div class="sj-card">
  <div class="sj-row"><span class="sj-chip coral">⚔️ 1:1 라이벌</span><span class="sj-chip">이번 주 승부</span></div>
  <div style="font-weight:900;font-size:16px;margin-top:10px">이번 주 라이벌을 지목해보세요</div>
  <div class="sj-muted">같은 주(월~일) 누적 거리와 최고 페이스로 실시간 승부!</div>
</div>
""", unsafe_allow_html=True)
        if st.button("⚔️ 라이벌 지목하기", key="home_rival_pick", use_container_width=True):
            st.session_state["page"] = "club"
            st.session_state["club_section"] = "rival"
            st.rerun()


def render(user: dict):
    uid = user["id"]
    prog = db.get_progress(uid)
    totals = db.user_totals(uid)
    summary = db.club_summary()
    row = db.get_user_by_id(uid) or user
    stats = db.compute_user_stats(row)
    rv = db.rival_record(uid)

    checked = db.has_checked_in(uid)
    month_km = 0.0
    for r in db.my_runs(uid, limit=200):
        if logic.in_month(r["date"]):
            month_km += logic.to_float(r.get("distance_km"), 0) or 0

    st.markdown(ui.hero(
        logic.now_kst().strftime("%m.%d %a").upper().replace("MON", "월").replace("TUE", "화")
        .replace("WED", "수").replace("THU", "목").replace("FRI", "금").replace("SAT", "토").replace("SUN", "일"),
        f"{ui.esc(user['nickname'])}님, {_greeting()}",
        f"{prog['grade']['icon']} Lv.{prog['level']} {prog['grade']['name']} · {user['department']}",
        right=f'<span class="sj-chip volt">🔥 연속 {stats["current_streak"]}일</span>',
    ), unsafe_allow_html=True)

    # ---- 출석 + 오늘 상태 ----
    c1, c2 = st.columns([1, 1])
    with c1:
        if checked:
            st.button("✅ 오늘 출석 완료", key="home_attend_done", disabled=True, use_container_width=True)
        else:
            if st.button("📅 출석 체크 (+15 EXP)", key="home_attend", type="primary", use_container_width=True):
                ok, msg, _ = db.check_in(uid)
                flash(msg, "success" if ok else "info")
                if ok:
                    db.evaluate_user_badges(user)
                st.rerun()
    with c2:
        if st.button("🏃 러닝 기록하기", key="home_run", use_container_width=True):
            st.session_state["page"] = "runs"
            st.rerun()

    st.markdown(ui.stats([
        ("이번 달", f'{logic.fmt_km(month_km)}<span style="font-size:12px"> km</span>', f'전체 {logic.fmt_km(totals["total_km"])}km'),
        ("최고 페이스", f'{logic.fmt_pace(totals["best_pace_sec"])}', "3km 이상 기준"),
        ("포인트", f'{prog["points"]:,} P', f'총 {prog["total_exp"]:,} EXP'),
    ], cols=3), unsafe_allow_html=True)
    st.write("")

    # ---- 동호회 합산 챌린지 ----
    cp = summary["challenge_progress"]
    days_left = (logic.parse_date(summary["challenge"]["month"] + "-01") + dt.timedelta(days=32)).replace(day=1) - logic.now_kst().date()
    st.markdown(ui.section(
        "🏁 동호회 합산 챌린지",
        f'{logic.month_label(summary["challenge"]["month"])} · 목표 {logic.fmt_km(cp["target"])}km',
        right=f'<span class="sj-chip {"volt" if cp["done"] else "gold"}">{cp["pct"]:.1f}%</span>'),
        unsafe_allow_html=True)
    st.markdown(ui.progress(cp["ratio"], f'현재 {logic.fmt_km(cp["total"])}km',
                            f'{logic.fmt_km(cp["remaining"])}km 남음'), unsafe_allow_html=True)
    st.caption(f"남은 {max(0, days_left.days)}일 · 하루 평균 {logic.fmt_km(cp['remaining'] / max(1, days_left.days))}km씩 달리면 달성! "
               f"· 이번 달 {summary['run_count_month']}회 기록 · 멤버 {summary['members']}명 (접속 {summary['active']}명)")
    st.write("")

    # ---- 팀 대항전 ----
    st.markdown(ui.section("⚔️ 부서별 누적거리 대항전", "이번 달 부서 합산", right='<span class="sj-chip cyan">TOP 5</span>'),
                unsafe_allow_html=True)
    st.markdown(f'<div class="sj-card">{_dept_bars(summary["depts"][:6])}</div>', unsafe_allow_html=True)

    # ---- 오늘의 미션 ----
    st.markdown(ui.section("🎰 오늘의 랜덤 미션", "하루 1회 · 완료하면 +60 EXP / +30P"), unsafe_allow_html=True)
    _mission_block(user)

    # ---- 라이벌 ----
    _rival_block(user)

    # ---- 주간 MVP ----
    mvp = summary.get("mvp")
    if mvp:
        st.markdown(f"""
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
""", unsafe_allow_html=True)

    # ---- 다가오는 일정 ----
    events = db.upcoming_events(limit=2)
    if events:
        ev = events[0]
        tally = db.event_tally(str(ev["_id"]))
        mine = db.get_my_vote(str(ev["_id"]), uid)
        st.markdown(ui.section("📅 다가오는 모임", "", right='<span class="sj-chip volt">투표 열림</span>'), unsafe_allow_html=True)
        st.markdown(ui.event_card(ev, mine, tally, summary["members"]), unsafe_allow_html=True)
        if st.button("투표 · 참석자 보기", key="home_event_go", use_container_width=True):
            st.session_state["page"] = "events"
            st.rerun()

    # ---- 공지 ----
    notices = db.list_notices(limit=3)
    if notices:
        st.markdown(ui.section("📢 공지", ""), unsafe_allow_html=True)
        for n in notices:
            with st.expander(("📌 " if n.get("pinned") else "") + n["title"]):
                st.markdown(ui.esc(n.get("body", "")))
                st.caption(f'{n.get("created_by_name","")} · {n["created_at"].strftime("%m/%d %H:%M")}')

    # ---- 오늘의 추천 코스 ----
    course = COURSES[logic.now_kst().toordinal() % len(COURSES)]
    st.markdown(ui.section("🗺️ 오늘의 추천 코스", "수원 · 오산"), unsafe_allow_html=True)
    st.markdown(f"""
<div class="sj-card">
  <div class="sj-row">
    <div><div style="font-weight:900;font-size:16px">{ui.esc(course['name'])}</div>
    <div class="sj-muted">{ui.esc(course['area'])} · {course['km']}km · {ui.esc(course['level'])}</div></div>
    <span class="sj-chip cyan">{ui.esc(course['level'])}</span>
  </div>
  <div style="font-size:12.5px;color:#C9D3CD;margin-top:8px">{ui.esc(course['desc'])}</div>
  <div style="margin-top:8px"><a href="{ui.esc(course_map_url(course['map']))}" target="_blank">📍 지도에서 보기</a></div>
</div>
""", unsafe_allow_html=True)

    # ---- 최근 활동 ----
    feed = db.recent_activity(limit=6)
    if feed:
        st.markdown(ui.section("⚡ 최근 활동", ""), unsafe_allow_html=True)
        rows = []
        for f in feed:
            icon = {"run": "🏃", "event": "📅"}.get(f["type"], "•")
            rows.append(f"""<div class="sj-li">{ui.avatar(f['nickname'])}
<div style="flex:1;min-width:0"><div class="t">{ui.esc(f['nickname'])}</div>
<div class="m">{icon} {ui.esc(f['text'])} · {f['date']}</div></div></div>""")
        st.markdown(f'<div class="sj-list">{"".join(rows)}</div>', unsafe_allow_html=True)
