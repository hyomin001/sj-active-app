# -*- coding: utf-8 -*-
"""일정(정모/번개) · 대회 참가 보드(AI 코치 로드맵 연동) · 다중 투표 + 일반 투표."""
import datetime as dt

import streamlit as st

from utils import coach, db, logic, ui
from utils.constants import MARATHON_DISTANCES, AFTERPARTY_OPTIONS, COURSES, EVENT_TYPES, RSVP_OPTIONS
from utils.flash import flash


def _date_options(days: int = 56):
    """오늘부터 8주간의 모든 날짜 후보. 평일·주말 구분 없이 빠지는 날이 없게 만든다."""
    today = logic.now_kst().date()
    out = {}
    for i in range(days + 1):
        d = today + dt.timedelta(days=i)
        wd = ["월", "화", "수", "목", "금", "토", "일"][d.weekday()]
        out[f"{d.month}/{d.day}({wd})"] = d.isoformat()
    return out


def _merge_options(picked, custom: str) -> list:
    """목록에서 고른 값 + 직접 입력한 값(쉼표 구분)을 합친다."""
    out = [p.strip() for p in picked if p and p.strip()]
    for token in (custom or "").replace("，", ",").split(","):
        token = token.strip()
        if token and token not in out:
            out.append(token)
    return out


def _create_form(user: dict):
    today = logic.now_kst().date()
    opts = _date_options()
    with st.form("event_form", clear_on_submit=True):
        title = st.text_input("제목", placeholder="예: 12월 정기런 & 뒤풀이")
        c1, c2 = st.columns(2)
        with c1:
            type_ = st.selectbox("종류", EVENT_TYPES)
        with c2:
            date_label = st.selectbox("기본 날짜", list(opts.keys()), index=1)
        c3, c4 = st.columns([1, 1.4])
        with c3:
            time_str = st.time_input("시간", value=dt.time(19, 0), step=300)
        with c4:
            place = st.text_input("장소", placeholder="예: 광교호수공원 카페거리")
        desc = st.text_area("설명", placeholder="코스, 준비물, 뒤풀이 계획 등", height=80)
        ui.md('<div class="sj-muted" style="font-size:12px">다중 투표 항목 (선택하지 않으면 기본 날짜·코스만 투표)</div>')
        date_choices = st.multiselect("날짜 후보 (오늘~8주)", list(opts.keys()), default=[date_label],
                                      help="목록에 없는 날짜는 아래 '다른 날짜 직접 추가'로 넣을 수 있어요.")
        extra_date = st.date_input("다른 날짜 직접 추가 (선택)", value=None,
                                   min_value=today, max_value=today + dt.timedelta(days=365),
                                   format="YYYY-MM-DD",
                                   help="8주 이후 날짜 등, 위 목록에 없는 날을 직접 고를 수 있어요.")
        course_choices = st.multiselect(
            "코스 후보", [c["name"] for c in COURSES], default=["수원천 러닝코스"],
            help="목록에서 고르고, 목록에 없는 코스는 바로 아래에서 직접 입력할 수 있어요.")
        course_custom = st.text_input(
            "코스 직접 입력 (선택)", placeholder="예: 동탄호수공원 10km, 기숙사 1.3km 루프 (쉼표로 여러 개)",
            key="ev_course_custom")
        after_choices = st.multiselect(
            "뒤풀이 메뉴 후보", AFTERPARTY_OPTIONS,
            help="목록에서 고르고, 목록에 없는 메뉴는 바로 아래에서 직접 입력할 수 있어요.")
        after_custom = st.text_input(
            "뒤풀이 메뉴 직접 입력 (선택)", placeholder="예: 뼈해장국, 소바, 고기 (쉼표로 여러 개)",
            key="ev_after_custom")
        share = st.checkbox("번개모집톡에 자동 공유", value=True)
        submitted = st.form_submit_button("📅 일정 등록", type="primary", use_container_width=True)
    if not submitted:
        return
    date_options = [opts[d] for d in date_choices]
    if extra_date:
        date_options.append(extra_date.isoformat())
    date_options = list(dict.fromkeys(date_options))  # 중복 제거(순서 유지)
    with st.spinner("일정을 등록하고 있어요..."):
        ok, msg, eid = db.create_event(
            user, title, type_, opts[date_label], time_str.strftime("%H:%M"), place, desc,
            date_options=date_options,
            course_options=_merge_options(course_choices, course_custom),
            afterparty_options=_merge_options(after_choices, after_custom),
            share_chat=share,
        )
    flash(msg, "success" if ok else "error")
    if ok:
        st.rerun()


def _tally_html(ev: dict, tally: dict) -> str:
    rows = []
    rsvp = tally.get("rsvp", {})
    picks = tally.get("tally", {})
    for label, key, cls in (("📅 날짜", "date_options", "volt"), ("🏃 코스", "course_options", "cyan"),
                            ("🍻 뒤풀이", "afterparty_options", "gold")):
        opts = ev.get(key) or []
        if not opts:
            continue
        chips = []
        for o in opts:
            names = picks.get(o, [])
            disp = f"{o[5:7]}/{o[8:10]}" if key == "date_options" and len(o) == 10 else o
            chips.append(f'<span class="sj-chip {cls if names else ""}">{ui.esc(disp)} {len(names)}</span>')
        rows.append(f'<div style="margin:6px 0"><span class="sj-muted" style="font-size:11px;margin-right:6px">{label}</span>'
                    f'{" ".join(chips)}</div>')
    names_html = ""
    for status, cls in (("참석", "volt"), ("미정", "gold"), ("불참", "coral")):
        people = rsvp.get(status, [])
        if people:
            names_html += (f'<div style="margin-top:6px"><span class="sj-chip {cls}">{status} {len(people)}</span> '
                           f'<span class="sj-muted" style="font-size:11.5px">{ui.esc(", ".join(people))}</span></div>')
    return "".join(rows) + names_html


def _vote_area(ev: dict, user: dict, eid: str):
    """일정 상세 안쪽: 명단 + 투표 폼 + 참석 체크/삭제 버튼."""
    tally = db.event_tally(eid)
    mine = db.get_my_vote(eid, user["id"])
    ui.md(_tally_html(ev, tally))
    ui.md('<div class="sj-divider"></div>')
    with st.form(f"vote_{eid}"):
        date_opts = ev.get("date_options") or []
        course_opts = ev.get("course_options") or []
        after_opts = ev.get("afterparty_options") or []
        picks = {}
        if date_opts:
            labels = {f"{o[5:7]}/{o[8:10]} ({['월','화','수','목','금','토','일'][logic.parse_date(o).weekday()]})": o
                      for o in date_opts}
            current = [k for k, v in labels.items() if v in (mine or {}).get("picks", {}).get("date_options", [])]
            sel = st.multiselect("가능한 날짜", list(labels.keys()), default=current)
            picks["date_options"] = [labels[s] for s in sel]
        if course_opts:
            current = (mine or {}).get("picks", {}).get("course_options", [])
            sel = st.multiselect("원하는 코스", course_opts,
                                 default=[c for c in course_opts if c in current])
            picks["course_options"] = sel
        if after_opts:
            current = (mine or {}).get("picks", {}).get("afterparty_options", [])
            sel = st.multiselect("뒤풀이 메뉴", after_opts,
                                 default=[a for a in after_opts if a in current])
            picks["afterparty_options"] = sel
        current_rsvp = (mine or {}).get("rsvp", "참석")
        rsvp = st.radio("참석 여부", RSVP_OPTIONS, index=RSVP_OPTIONS.index(current_rsvp),
                        horizontal=True)
        if st.form_submit_button("투표 저장 (+20 EXP)", type="primary", use_container_width=True):
            with st.spinner("투표를 저장하고 있어요..."):
                ok, msg = db.cast_vote(eid, user, picks, rsvp)
            flash(msg, "success" if ok else "error")
            st.rerun()

    c1, c2 = st.columns(2)
    with c1:
        if ev["date"] <= logic.today_kst():
            if st.button("✅ 참석 완료 체크 (+30 EXP)", key=f"att_{eid}", use_container_width=True):
                with st.spinner("참석을 기록하고 있어요..."):
                    ok, msg = db.check_event_attendance(eid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()
    with c2:
        if ev["created_by"] == user["id"] or user.get("is_admin"):
            if st.button("🗑 일정 삭제", key=f"delev_{eid}", use_container_width=True):
                with st.spinner("일정을 삭제하고 있어요..."):
                    ok, msg = db.delete_event(eid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()


def _event_block(ev: dict, user: dict, in_past: bool = False):
    eid = str(ev["_id"])
    tally = db.event_tally(eid)
    mine = db.get_my_vote(eid, user["id"])
    ui.md(ui.event_card(ev, mine, tally, 0))
    if ev.get("description"):
        st.caption(ev["description"])
    if in_past:
        # 지난 모임은 이미 expander 안이므로 여기서 또 expander를 열지 않는다(중첩 금지)
        ui.md('<div class="sj-divider"></div>')
        _vote_area(ev, user, eid)
    else:
        with st.expander("🗳️ 투표 · 참석자 명단", expanded=ev["date"] >= logic.today_kst()):
            _vote_area(ev, user, eid)


# ---------------------------------------------------------------- 일반 투표
def _poll_create_form(user: dict):
    today = logic.now_kst().date()
    with st.form("poll_form", clear_on_submit=True):
        title = st.text_input("투표 제목", placeholder="예: 12월 정기런 뒤풀이 메뉴")
        options_text = st.text_area("선택지 (한 줄에 하나, 2~10개)", height=110,
                                    placeholder="삼겹살\n치킨\n소바")
        c1, c2 = st.columns(2)
        with c1:
            multiple = st.checkbox("복수 선택 허용", value=False,
                                   help="끄면 한 사람이 하나만 고를 수 있어요.")
        with c2:
            anonymous = st.checkbox("익명 투표", value=True,
                                    help="누가 무엇을 골랐는지는 저장·표시하지 않아요(1인 1표는 유지).")
        c3, c4 = st.columns(2)
        with c3:
            deadline_date = st.date_input("마감 날짜", value=today + dt.timedelta(days=3),
                                          format="YYYY-MM-DD")
        with c4:
            deadline_time = st.time_input("마감 시각", value=dt.time(21, 0), step=300)
        no_deadline = st.checkbox("마감 없음 (수동으로 닫을 때까지)", value=False)
        share = st.checkbox("번개모집톡에 자동 공지", value=True)
        submitted = st.form_submit_button("🗳️ 투표 만들기", type="primary", use_container_width=True)
    if not submitted:
        return
    options = [line.strip() for line in (options_text or "").splitlines() if line.strip()]
    closes_at = None if no_deadline else dt.datetime.combine(deadline_date, deadline_time)
    with st.spinner("투표를 만들고 있어요..."):
        ok, msg, _pid = db.create_poll(user, title, options, multiple=multiple, anonymous=anonymous,
                                       closes_at=closes_at, share_chat=share)
    flash(msg, "success" if ok else "error")
    if ok:
        st.rerun()


def _poll_block(p: dict, user: dict):
    pid = str(p["_id"])
    res = db.poll_results(p)
    closed = res["closed"]
    voted = db.poll_voted(p, user["id"])
    deadline = p.get("closes_at").strftime("%m/%d %H:%M") if p.get("closes_at") else "마감 없음"
    meta = (f"{'익명' if p.get('anonymous') else '실명'} · "
            f"{'복수 선택' if p.get('multiple') else '택 1'} · 마감 {deadline}")
    status_chip = ('<span class="sj-chip coral">마감</span>' if closed
                   else '<span class="sj-chip volt">진행 중</span>')
    ui.md(f"""
<div class="sj-card">
  <div class="sj-row">{status_chip}<span class="sj-muted" style="font-size:11px">{ui.esc(meta)}</span></div>
  <div style="font-weight:900;font-size:16px;margin-top:8px">{ui.esc(p.get('title',''))}</div>
  <div class="sj-muted" style="font-size:11.5px;margin-top:4px">만든 사람 {ui.esc(p.get('created_by_name',''))} · 참여 {res['voters']}명</div>
</div>""")
    if p.get("description"):
        st.caption(p["description"])
    for row in res["rows"]:
        ui.md(ui.progress(row["pct"] / 100.0, f"{row['text']} · {row['count']}표", f"{row['pct']:.0f}%"))
    if not p.get("anonymous") and p.get("vote_records"):
        names = []
        for rec in p["vote_records"][-30:]:
            picked = ", ".join(p["options"][i] for i in rec.get("choices", []) if i < len(p["options"]))
            names.append(f"{rec.get('nickname','?')}({picked})")
        st.caption("누가 골랐나 · " + " · ".join(names))

    if closed:
        st.caption("마감된 투표예요. 결과만 볼 수 있어요.")
    elif voted:
        st.caption("✅ 투표 완료 — 1인 1표로 한 번만 참여할 수 있어요.")
    else:
        with st.form(f"poll_vote_{pid}"):
            if p.get("multiple"):
                picks = st.multiselect("선택 (여러 개 가능)", p.get("options") or [])
            else:
                picks = [st.selectbox("선택", p.get("options") or [], index=None,
                                      placeholder="선택지를 골라주세요")]
            if st.form_submit_button("투표하기", type="primary", use_container_width=True):
                with st.spinner("투표를 저장하고 있어요..."):
                    ok, msg = db.vote_poll(pid, user, [x for x in picks if x])
                flash(msg, "success" if ok else "error")
                if ok:
                    st.rerun()

    if p["created_by"] == user["id"] or user.get("is_admin"):
        with st.expander("🛠 투표 관리 · 미투표자 명단"):
            non = db.poll_non_voters(p)
            if non:
                ui.md(f'<div class="sj-muted" style="font-size:12px">아직 투표하지 않은 회원 {len(non)}명</div>')
                ui.md(" ".join(f'<span class="sj-chip">{ui.esc(n["nickname"])}</span>' for n in non))
            else:
                st.caption("모든 회원이 투표했어요. 🎉")
            st.caption("익명 투표는 누가 무엇을 골랐는지 저장하지 않지만, 누가 참여하지 않았는지는 확인할 수 있어요.")
            c1, c2 = st.columns(2)
            with c1:
                if not closed:
                    if st.button("🔒 지금 마감", key=f"close_poll_{pid}", use_container_width=True):
                        with st.spinner("투표를 마감하고 있어요..."):
                            ok, msg = db.close_poll(pid, user)
                        flash(msg, "success" if ok else "error")
                        st.rerun()
            with c2:
                if st.button("🗑 투표 삭제", key=f"del_poll_{pid}", use_container_width=True):
                    st.session_state[f"confirm_del_poll_{pid}"] = True
            if st.session_state.get(f"confirm_del_poll_{pid}"):
                st.error("정말 삭제할까요? 투표 결과도 함께 사라져요.")
                if st.button("삭제 확정", key=f"del_poll_ok_{pid}", type="primary"):
                    with st.spinner("투표를 삭제하고 있어요..."):
                        ok, msg = db.delete_poll(pid, user)
                    st.session_state.pop(f"confirm_del_poll_{pid}", None)
                    flash(msg, "success" if ok else "error")
                    st.rerun()


def _events_section(user: dict):
    events = db.list_events()
    today = logic.today_kst()
    upcoming = [e for e in events if e["date"] >= today]
    past = [e for e in events if e["date"] < today]

    if not upcoming:
        ui.md(ui.empty_action("📅", "예정된 모임이 없어요.",
                              "위 [➕ 새 일정 만들기]에서 날짜·코스를 정하면 동료들이 투표로 참석을 알려줘요."))
    for ev in upcoming:
        _event_block(ev, user)

    if past:
        ui.md(ui.section("지난 모임", f"{len(past)}건"))
        for ev in past[:10]:
            with st.container(border=True):
                ui.md(f'<div class="sj-row"><span class="sj-chip">{ev["date"][5:]}</span>'
                      f'<span class="sj-muted" style="font-size:11px">{ui.esc(ev["type"])}</span></div>')
                _event_block(ev, user, in_past=True)


def _polls_section(user: dict):
    ui.md(ui.section("🗳️ 일반 투표", "택 1 · 복수 선택 · 익명 · 마감 시각"))
    with st.expander("➕ 새 투표 만들기"):
        _poll_create_form(user)
    polls = db.list_polls(include_closed=True, limit=30)
    if not polls:
        ui.md(ui.empty_action("🗳️", "아직 투표가 없어요.",
                              "위 [➕ 새 투표 만들기]에서 선택지를 줄줄이 적으면 바로 투표를 받을 수 있어요."))
        return
    for p in polls:
        _poll_block(p, user)
        st.write("")


# ---------------------------------------------------------------- 대회(마라톤) 일정 & 참가
def _merge_distances(picked, custom: str) -> list:
    return _merge_options(picked, custom)


def _marathon_form(user: dict, expanded: bool = False):
    today = logic.now_kst().date()
    with st.expander("➕ 대회 등록", expanded=expanded):
        with st.form("marathon_form", clear_on_submit=True):
            title = st.text_input("대회명", placeholder="예: 2027 서울하프마라톤")
            c1, c2 = st.columns(2)
            with c1:
                date_pick = st.date_input("대회 날짜", value=today + dt.timedelta(days=30),
                                          min_value=today, format="YYYY-MM-DD")
            with c2:
                deadline = st.date_input("접수 마감일 (선택)", value=None, min_value=today,
                                         format="YYYY-MM-DD")
            picks = st.multiselect("코스 / 종목", MARATHON_DISTANCES, default=["10km"],
                                   help="여러 개 골라도 되고, 목록에 없는 종목은 바로 아래에 직접 적을 수 있어요.")
            custom = st.text_input("종목 직접 입력 (선택)", placeholder="예: 30km, 트레일 (쉼표로 여러 개)",
                                   key="mara_custom")
            memo = st.text_input("메모 (선택)", placeholder="예: 6시반 광화문역 5번 출구 집결 · 목표 1:45",
                                 max_chars=300)
            url = st.text_input("접수 · 안내 링크 (선택)", placeholder="https://")
            share = st.checkbox("번개모집톡에 자동 공유", value=True)
            submitted = st.form_submit_button("🏁 대회 등록", type="primary", use_container_width=True)
        if not submitted:
            return
        with st.spinner("대회를 등록하고 있어요..."):
            ok, msg, _mid = db.create_marathon(
                user, title, date_pick.strftime("%Y-%m-%d"),
                distances=_merge_distances(picks, custom),
                deadline=deadline.strftime("%Y-%m-%d") if deadline else None,
                memo=memo, url=url, share_chat=share)
        flash(msg, "success" if ok else "error")
        if ok:
            st.rerun()


def _marathon_edit_form(m: dict, user: dict):
    mid = str(m["_id"])
    today = logic.now_kst().date()
    try:
        current_date = logic.parse_date(m.get("date"))
    except Exception:
        current_date = today
    try:
        current_deadline = logic.parse_date(m.get("deadline")) if m.get("deadline") else None
    except Exception:
        current_deadline = None
    with st.form(f"marathon_edit_{mid}"):
        title = st.text_input("대회명", value=m.get("title", ""))
        c1, c2 = st.columns(2)
        with c1:
            date_pick = st.date_input("대회 날짜", value=current_date,
                                      min_value=min(today, current_date), format="YYYY-MM-DD")
        with c2:
            deadline = st.date_input("접수 마감일 (선택)", value=current_deadline,
                                     min_value=today, format="YYYY-MM-DD")
        picks = st.multiselect("코스 / 종목", sorted(set(MARATHON_DISTANCES + (m.get("distances") or []))),
                               default=m.get("distances") or [])
        custom = st.text_input("종목 직접 추가 (선택)", key=f"mara_edit_custom_{mid}",
                               placeholder="예: 30km (쉼표로 여러 개)")
        memo = st.text_input("메모 (선택)", value=m.get("memo", ""), max_chars=300)
        url = st.text_input("접수 · 안내 링크 (선택)", value=m.get("url", ""), placeholder="https://")
        c3, c4 = st.columns(2)
        with c3:
            save = st.form_submit_button("💾 저장", type="primary", use_container_width=True)
        with c4:
            cancel = st.form_submit_button("취소", use_container_width=True)
    if cancel:
        st.session_state.pop("edit_marathon", None)
        st.rerun()
    if save:
        with st.spinner("대회 정보를 저장하고 있어요..."):
            ok, msg = db.update_marathon(mid, user, title=title,
                                         date_str=date_pick.strftime("%Y-%m-%d"),
                                         distances=_merge_distances(picks, custom),
                                         deadline=deadline.strftime("%Y-%m-%d") if deadline else "",
                                         memo=memo, url=url)
        flash(msg, "success" if ok else "error")
        if ok:
            st.session_state.pop("edit_marathon", None)
            st.rerun()


def _marathon_block(m: dict, user: dict):
    mid = str(m["_id"])
    joined, _count = db.marathon_joined(m, user["id"])
    owner = m.get("created_by") == user["id"] or user.get("is_admin")
    ui.md(ui.marathon_card(m, joined))
    cols = st.columns([1.5, 1, 1]) if owner else st.columns([1.5, 1])
    with cols[0]:
        label = "✅ 참가 중 · 취소" if joined else "🙋 나도 참가"
        if st.button(label, key=f"mjoin_{mid}", use_container_width=True,
                     type="secondary" if joined else "primary"):
            with st.spinner("참가 상태를 바꾸고 있어요..."):
                ok, msg, now_joined = db.toggle_marathon_participant(mid, user)
                goal_msg = ""
                if ok and now_joined:
                    # 참가를 누르면 그 대회를 목표로 잡고 AI 코치 로드맵을 바로 만들어 준다
                    event_key = next((logic.hof_event_key(d) for d in (m.get("distances") or [])
                                      if logic.hof_event_key(d)), None)
                    race_date = str(m.get("date") or "")[:10]
                    if event_key and race_date >= logic.today_kst():
                        okg, goal_msg = db.set_goal(user["id"], m.get("title", ""), event_key, race_date)
                        if okg:
                            st.session_state["roadmap_marathon"] = mid
            flash(msg + (f" · {goal_msg}" if goal_msg else ""), "success" if ok else "error")
            st.rerun()
    if st.session_state.get("roadmap_marathon") == mid:
        goal = db.get_goal(user["id"])
        road = coach.race_roadmap(goal, runs=db.my_runs(user["id"], limit=120)) if goal else {"ok": False}
        if road.get("ok"):
            ui.md(ui.roadmap_block(road))
            sessions = coach.sessions_for_week(road.get("current"), road["goal"]["distance"])
            if sessions:
                ui.md("".join(
                    f'<div class="sj-li" style="margin-bottom:6px"><div style="min-width:26px;text-align:center;'
                    f'font-weight:900;color:#B6FF3B">{s["day"]}</div>'
                    f'<div style="flex:1;min-width:0"><div class="t">{ui.esc(s["title"])}</div>'
                    f'<div class="m">{ui.esc(s["detail"])}</div></div></div>' for s in sessions))
            c1, c2 = st.columns(2)
            with c1:
                if st.button("🤖 AI 코치에서 자세히", key=f"road_coach_{mid}", type="primary",
                             use_container_width=True):
                    st.session_state.pop("roadmap_marathon", None)
                    st.session_state["page"] = "coach"
                    st.rerun()
            with c2:
                if st.button("닫기", key=f"road_close_{mid}", use_container_width=True):
                    st.session_state.pop("roadmap_marathon", None)
                    st.rerun()
    if owner:
        with cols[1]:
            if st.button("✏️ 수정", key=f"medit_{mid}", use_container_width=True):
                st.session_state["edit_marathon"] = mid
        with cols[2]:
            if st.button("🗑 삭제", key=f"mdel_{mid}", use_container_width=True):
                st.session_state[f"confirm_del_mara_{mid}"] = True
    if st.session_state.get("edit_marathon") == mid:
        _marathon_edit_form(m, user)
    if st.session_state.get(f"confirm_del_mara_{mid}"):
        st.error(f"'{m.get('title', '')}' 대회를 정말 삭제할까요? 참가 표시도 함께 사라져요.")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("삭제 확정", key=f"mdel_ok_{mid}", type="primary", use_container_width=True):
                with st.spinner("대회를 삭제하고 있어요..."):
                    ok, msg = db.delete_marathon(mid, user)
                st.session_state.pop(f"confirm_del_mara_{mid}", None)
                flash(msg, "success" if ok else "error")
                st.rerun()
        with c2:
            if st.button("그만두기", key=f"mdel_no_{mid}", use_container_width=True):
                st.session_state.pop(f"confirm_del_mara_{mid}", None)
                st.rerun()


def _hof_prefill_from_marathon(m: dict) -> dict:
    """지난 대회 카드에서 '공식 기록 등록'으로 넘길 때 채울 값(명예의 전당)."""
    event = next((logic.hof_event_key(d) for d in (m.get("distances") or [])
                  if logic.hof_event_key(d)), None)
    return {"race_name": m.get("title", ""), "race_date": str(m.get("date") or "")[:10],
            "event": event, "marathon_id": str(m.get("_id", ""))}


def _marathons_section(user: dict):
    today = logic.today_kst()
    all_m = db.list_marathons(include_past=True, limit=100)
    upcoming = [m for m in all_m if str(m.get("date"))[:10] >= today]
    past = [m for m in all_m if str(m.get("date"))[:10] < today]
    next_dd = ""
    if upcoming:
        line = logic.marathon_line(upcoming[0])
        next_dd = f'<span class="sj-chip volt">다음 대회 {ui.esc(line["dday"])}</span>'
    ui.md(ui.section("🏁 대회 일정 · 참가 보드",
                     "등록하면 화면 맨 위에 D-day 공지로 자동으로 떠요", right=next_dd))
    _marathon_form(user, expanded=not upcoming)
    if not upcoming:
        ui.md(ui.empty_action("🏁", "아직 등록된 대회가 없어요.",
                              "위 [➕ 대회 등록]에서 대회명·날짜만 넣으면 3초 만에 끝나고, 참가 표시로 함께 뛸 동료를 모을 수 있어요."))
    for m in upcoming:
        _marathon_block(m, user)
    if past:
        with st.expander(f"🕰 지난 대회 {len(past)}건"):
            for m in sorted(past, key=lambda x: str(x.get("date")), reverse=True)[:10]:
                joined, _c = db.marathon_joined(m, user["id"])
                ui.md(ui.marathon_card(m, joined))
                if st.button(f'🏆 {m.get("title", "")} 공식 기록 등록',
                             key=f'hof_from_mara_{m["_id"]}', use_container_width=True):
                    st.session_state["hof_prefill"] = _hof_prefill_from_marathon(m)
                    st.session_state["page"] = "hall"
                    st.rerun()
            st.caption("대회를 완주했다면 공식 기록(칩 기록)을 명예의 전당에 올려보세요. 버튼을 누르면 대회명·날짜가 미리 채워져요.")
    ui.md('<div class="sj-divider"></div>')


def render(user: dict):
    upcoming_count = len(db.list_events(include_past=False))
    open_polls = len([p for p in db.list_polls(include_closed=False, limit=50)])
    ui.md(ui.hero("MEET UP", "일정 & 투표", "정모·번개·대회를 만들고, 날짜·코스·뒤풀이를 한 번에 투표",
                  right=(f'<span class="sj-chip volt">예정 {upcoming_count}건</span> '
                         f'<span class="sj-chip cyan">투표 {open_polls}개</span> '
                         f'<span class="sj-chip gold">🏁 대회 {len(db.upcoming_marathons(limit=99))}건</span>')))

    _marathons_section(user)

    tab_event, tab_poll = st.tabs(["📅 일정", "🗳️ 일반 투표"])
    with tab_event:
        with st.expander("➕ 새 일정 만들기", expanded=upcoming_count == 0):
            _create_form(user)
        _events_section(user)
    with tab_poll:
        _polls_section(user)
