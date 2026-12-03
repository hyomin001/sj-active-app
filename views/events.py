# -*- coding: utf-8 -*-
"""일정(정모/번개) · 다중 투표 · 참석자 명단."""
import datetime as dt

import streamlit as st

from utils import db, logic, ui
from utils.constants import AFTERPARTY_OPTIONS, COURSES, EVENT_TYPES, RSVP_OPTIONS
from utils.flash import flash


def _date_options():
    today = logic.now_kst().date()
    out = {}
    for i in range(1, 22):
        d = today + dt.timedelta(days=i)
        wd = ["월", "화", "수", "목", "금", "토", "일"][d.weekday()]
        out[f"{d.month}/{d.day}({wd})"] = d.isoformat()
    return out


def _create_form(user: dict):
    opts = _date_options()
    with st.form("event_form", clear_on_submit=True):
        title = st.text_input("제목", placeholder="예: 12월 정기런 & 뒤풀이")
        c1, c2 = st.columns(2)
        with c1:
            type_ = st.selectbox("종류", EVENT_TYPES)
        with c2:
            date_label = st.selectbox("기본 날짜", list(opts.keys()))
        c3, c4 = st.columns([1, 1.4])
        with c3:
            time_str = st.time_input("시간", value=dt.time(19, 0), step=300)
        with c4:
            place = st.text_input("장소", placeholder="예: 광교호수공원 카페거리")
        desc = st.text_area("설명", placeholder="코스, 준비물, 뒤풀이 계획 등", height=80)
        st.markdown('<div class="sj-muted" style="font-size:12px">다중 투표 항목 (선택하지 않으면 기본 날짜·코스만 투표)</div>',
                    unsafe_allow_html=True)
        date_choices = st.multiselect("날짜 후보", list(opts.keys()), default=[date_label])
        course_choices = st.multiselect("코스 후보", [c["name"] for c in COURSES],
                                        default=["수원천 러닝코스"])
        after_choices = st.multiselect("뒤풀이 메뉴 후보", AFTERPARTY_OPTIONS)
        share = st.checkbox("번개모집톡에 자동 공유", value=True)
        submitted = st.form_submit_button("📅 일정 등록", type="primary", use_container_width=True)
    if not submitted:
        return
    ok, msg, eid = db.create_event(
        user, title, type_, opts[date_label], time_str.strftime("%H:%M"), place, desc,
        date_options=[opts[d] for d in date_choices],
        course_options=course_choices,
        afterparty_options=after_choices,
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
            disp = o[5:] if key == "date_options" and len(o) == 10 else o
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


def _event_block(ev: dict, user: dict):
    eid = str(ev["_id"])
    tally = db.event_tally(eid)
    mine = db.get_my_vote(eid, user["id"])
    st.markdown(ui.event_card(ev, mine, tally, 0), unsafe_allow_html=True)
    if ev.get("description"):
        st.caption(ev["description"])
    with st.expander("🗳️ 투표 · 참석자 명단", expanded=ev["date"] >= logic.today_kst()):
        st.markdown(_tally_html(ev, tally), unsafe_allow_html=True)
        st.markdown('<div class="sj-divider"></div>', unsafe_allow_html=True)
        with st.form(f"vote_{eid}"):
            date_opts = ev.get("date_options") or []
            course_opts = ev.get("course_options") or []
            after_opts = ev.get("afterparty_options") or []
            picks = {}
            if date_opts:
                labels = {o[5:] + f" ({['월','화','수','목','금','토','일'][logic.parse_date(o).weekday()]})": o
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
                ok, msg = db.cast_vote(eid, user, picks, rsvp)
                flash(msg, "success" if ok else "error")
                st.rerun()

        c1, c2 = st.columns(2)
        with c1:
            if ev["date"] <= logic.today_kst():
                if st.button("✅ 참석 완료 체크 (+30 EXP)", key=f"att_{eid}", use_container_width=True):
                    ok, msg = db.check_event_attendance(eid, user)
                    flash(msg, "success" if ok else "error")
                    st.rerun()
        with c2:
            if ev["created_by"] == user["id"] or user.get("is_admin"):
                if st.button("🗑 일정 삭제", key=f"delev_{eid}", use_container_width=True):
                    ok, msg = db.delete_event(eid, user)
                    flash(msg, "success" if ok else "error")
                    st.rerun()


def render(user: dict):
    events = db.list_events()
    today = logic.today_kst()
    upcoming = [e for e in events if e["date"] >= today]
    past = [e for e in events if e["date"] < today]

    st.markdown(ui.hero("MEET UP", "일정 & 투표", "정모·번개를 만들고, 날짜·코스·뒤풀이를 한 번에 투표",
                        right=f'<span class="sj-chip volt">예정 {len(upcoming)}건</span>'),
                unsafe_allow_html=True)

    with st.expander("➕ 새 일정 만들기", expanded=not upcoming):
        _create_form(user)

    if not upcoming:
        st.markdown(ui.empty("📅", "예정된 모임이 없어요. 번개 러닝을 제안해보세요!"), unsafe_allow_html=True)
    for ev in upcoming:
        _event_block(ev, user)

    if past:
        st.markdown(ui.section("지난 모임", f"{len(past)}건"), unsafe_allow_html=True)
        for ev in past[:10]:
            with st.expander(f'{ev["date"][5:]} · {ev["type"]} · {ev["title"]}'):
                _event_block(ev, user)
