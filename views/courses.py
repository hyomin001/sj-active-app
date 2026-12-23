# -*- coding: utf-8 -*-
"""🗺️ COURSE MAP (러닝 코스 지도) — 전국 시·도별 공유 코스와 러너들의 GPX 기록을
지도·목록으로 나눠 보고, 카드의 [🗺️ 지도에서 보기]로 지도를 그 코스에 맞춘다."""
import streamlit as st

from utils import db, gpx, logic, mapview, ui
from utils.constants import COURSES, PROVINCES, default_region_for, province_matches
from utils.coursemap import (SOURCE_COURSES, SOURCE_RUNS, SOURCES, filter_courses, filter_runs,
                             find_entry, progress_limits, route_entry, routes_of)
from utils.flash import flash

ALL = "전체"
PAGE_STEP = 12


# ---------------------------------------------------------------- 지도에 그릴 항목
def _course_entries(courses: list) -> list:
    """공유 코스 → 지도 항목(GPX 경로가 있는 코스만)."""
    entries = []
    for course in courses:
        label = f'{course.get("name")} · {logic.fmt_km(course.get("distance_km"))}km'
        entry = route_entry("course", course, course.get("name") or "코스",
                            db.route_points_of(course), label)
        if entry:
            entries.append(entry)
    return entries


def _run_entries(runs: list) -> list:
    """공개 GPX 기록 → 지도 항목."""
    entries = []
    for run in runs:
        name = run.get("course") or "자유 코스"
        label = f'{run.get("nickname")} · {name} · {logic.fmt_km(run.get("distance_km"))}km'
        entry = route_entry("run", run, name, db.route_points_of(run), label)
        if entry:
            entries.append(entry)
    return entries


def _focus() -> str:
    return str(st.session_state.get("course_focus") or "")


def _map_block(entries: list) -> None:
    """상단 지도 — [지도에서 보기]로 고른 코스가 있으면 그 코스만 확대해서 보여준다."""
    focus = _focus()
    target = find_entry(entries, focus)
    routes = routes_of(entries, focus)
    if not routes:
        ui.md(ui.empty("🗺️", "이 조건에는 지도에 그릴 경로가 아직 없어요. 다른 시·도를 골라 보거나, "
                              "GPX를 올려 첫 코스를 공유해 보세요!"))
        return
    mapview.show(mapview.routes_map(routes, height=430), height=430)
    if target:
        c1, c2 = st.columns([2.4, 1])
        with c1:
            st.caption(f'🎯 「{target["name"]}」에 지도를 맞췄어요 · {target["label"]}')
        with c2:
            if st.button("🗺️ 지도 전체 보기", key="course_focus_clear", use_container_width=True):
                st.session_state.pop("course_focus", None)
                st.rerun()
    else:
        st.caption(f"지도에 {len(routes)}개 경로를 표시했어요. 아래 카드의 [🗺️ 지도에서 보기]를 누르면 "
                   f"그 코스 위치로 바로 줌인돼요.")


# ---------------------------------------------------------------- 필터
def _filters() -> tuple:
    """전국 시·도 필터 + 코스명/지역 검색 + 공유 코스 / GPX 기록 전환."""
    c1, c2 = st.columns([1, 1.6])
    with c1:
        province = st.selectbox("시·도", [ALL] + PROVINCES, key="course_province_filter")
    with c2:
        query = st.text_input("검색", placeholder="🔎 코스명 · 지역 · 작성자 검색",
                              key="course_query", label_visibility="collapsed")
    source = st.radio("지도에 표시", SOURCES, horizontal=True, key="course_source_v2",
                      label_visibility="collapsed")
    return province, (query or "").strip(), source


def _counts_line(province: str, query: str, courses: int, runs: int) -> str:
    place = "전국" if province == ALL else province
    line = f"📌 공유 코스 {courses}개 · 🏃 GPX 기록 {runs}건 · {place}"
    if query:
        line += f' · 🔎 "{query}" 검색'
    return line


# ---------------------------------------------------------------- 공유 코스 목록
def _course_actions(user: dict, course: dict, entry_id: str):
    cid = str(course["_id"])
    likes = list(course.get("likes") or [])
    c1, c2, c3 = st.columns([1, 1.4, 1.2])
    with c1:
        liked = user["id"] in likes
        if st.button(f"{'🔥' if liked else '🤍'} {len(likes)}", key=f"clike_{cid}", use_container_width=True,
                     type="primary" if liked else "secondary"):
            ok, msg, _n = db.toggle_course_like(cid, user)
            flash(msg, "success" if ok else "error")
            st.rerun()
    with c2:
        if st.button("🏃 이 코스 도전하기", key=f"cdo_{cid}", use_container_width=True):
            st.session_state["preset_course"] = course.get("name")
            st.session_state["runs_open_tab"] = "record"
            st.session_state["page"] = "runs"
            st.session_state["course_done_name"] = course.get("name")
            st.rerun()
    with c3:
        if entry_id:
            if st.button("🗺️ 지도에서 보기", key=f"cfocus_{cid}", use_container_width=True,
                         type="primary" if _focus() == entry_id else "secondary"):
                st.session_state["course_focus"] = None if _focus() == entry_id else entry_id
                st.rerun()
        else:
            st.button("📍 핀 코스", key=f"cpin_{cid}", use_container_width=True, disabled=True)


def _course_list(user: dict, courses: list, entries: list) -> None:
    ui.md(ui.section("공유 코스", f"{len(courses)}개 · 지역 배지·거리·난이도·작성자",
                     right='<span class="sj-chip">🔥 좋아요</span>'))
    if not courses:
        ui.md(ui.empty("📍", "조건에 맞는 공유 코스가 없어요. [📍 내 코스 · 공유] 탭에서 첫 코스를 올려보세요."))
        return
    shown = min(len(courses), int(st.session_state.get("course_show", PAGE_STEP) or PAGE_STEP))
    focus = _focus()
    routed = {entry["id"] for entry in entries}
    for course in courses[:shown]:
        cid = str(course["_id"])
        entry_id = f"course:{cid}"
        ui.md(ui.course_card(course, liked=user["id"] in (course.get("likes") or []),
                             is_me=course.get("user_id") == user["id"]))
        _course_actions(user, course, entry_id if entry_id in routed else "")
        if entry_id not in routed:
            st.caption("핀 코스(경로 없음) — GPX 경로가 있는 코스만 지도에 표시할 수 있어요.")
        elif focus == entry_id:
            st.caption("🎯 위 지도에 이 코스를 맞춰 두었어요.")
        done = db.course_done_count(user["id"], course.get("name"))
        if done:
            st.caption(f"✅ 이 코스로 {done}번 달렸어요.")
        st.write("")
    if shown < len(courses):
        if st.button(f"코스 더 보기 ({len(courses) - shown}개)", key="course_more", use_container_width=True):
            st.session_state["course_show"] = progress_limits(len(courses), shown, PAGE_STEP)
            st.rerun()


# ---------------------------------------------------------------- 러너들의 GPX 기록 목록
def _run_list(user: dict, runs: list, entries: list) -> None:
    ui.md(ui.section("러너들의 GPX 기록", f"{len(runs)}건 · 공개된 경로만",
                     right='<span class="sj-chip cyan">🏃 RUNNERS</span>'))
    if not runs:
        ui.md(ui.empty("🏃", "조건에 맞는 공개 GPX 기록이 없어요. 기록을 올릴 때 "
                              "[🌍 지도에 경로 공개]를 켜면 여기에 나타나요."))
        return
    shown = min(len(runs), int(st.session_state.get("run_show", PAGE_STEP) or PAGE_STEP))
    focus = _focus()
    routed = {entry["id"] for entry in entries}
    for run in runs[:shown]:
        rid = str(run["_id"])
        entry_id = f"run:{rid}"
        ui.md(ui.gpx_record_card(run, is_me=str(run.get("user_id")) == user["id"]))
        c1, c2 = st.columns(2)
        with c1:
            if entry_id in routed:
                if st.button("🗺️ 지도에서 보기", key=f"rfocus_{rid}", use_container_width=True,
                             type="primary" if focus == entry_id else "secondary"):
                    st.session_state["course_focus"] = None if focus == entry_id else entry_id
                    st.rerun()
        with c2:
            if run.get("course"):
                if st.button("🏃 이 코스로 기록", key=f"rdo_{rid}", use_container_width=True):
                    st.session_state["preset_course"] = run.get("course")
                    st.session_state["runs_open_tab"] = "record"
                    st.session_state["page"] = "runs"
                    st.rerun()
        if focus == entry_id:
            st.caption("🎯 위 지도에 이 기록의 경로를 표시하고 있어요.")
        st.write("")
    if shown < len(runs):
        if st.button(f"기록 더 보기 ({len(runs) - shown}건)", key="course_run_more", use_container_width=True):
            st.session_state["run_show"] = progress_limits(len(runs), shown, PAGE_STEP)
            st.rerun()


def _pin_courses(province: str, query: str) -> None:
    """RunEveryDay 추천 코스(핀) — 지역별 기본 코스도 시·도 필터에 맞춰 보여준다."""
    picks = [c for c in COURSES if province_matches(c["area"], province)
             and (not query or query in c["name"] or query in c["area"])][:8]
    with st.expander(f"📍 RunEveryDay 추천 코스 (핀 코스) · {len(picks)}개", expanded=False):
        if not picks:
            st.caption("이 시·도에 등록된 추천 코스는 아직 없어요. 직접 코스를 공유해보세요!")
            return
        for course in picks:
            ui.md(f"""
<div class="sj-li" style="margin-bottom:6px">
  <div style="text-align:center;min-width:42px">
    <div style="font-weight:900;font-size:15px">{course['km']}</div><div class="sj-muted" style="font-size:10px">km</div>
  </div>
  <div style="flex:1;min-width:0"><div class="t">{ui.esc(course['name'])}</div>
  <div class="m">{ui.esc(course['area'])} · {ui.esc(course['level'])} · {ui.esc(course['start'])}</div></div>
</div>""")
            if st.button(f"🏃 {course['name']}로 기록", key=f"pin_{course['id']}", use_container_width=True):
                st.session_state["preset_course"] = course["name"]
                st.session_state["runs_open_tab"] = "record"
                st.session_state["page"] = "runs"
                st.rerun()


def _map_tab(user: dict):
    ui.md(ui.section("코스 지도", "전국 시·도로 골라 보고, 카드에서 지도로 바로 찾아가세요",
                     right='<span class="sj-chip cyan">🗺️ LIVE MAP</span>'))
    province, query, source = _filters()
    all_courses = db.list_courses(public_only=True, limit=300)
    public_runs = db.runs_with_route(limit=300, public_only=True)
    courses = filter_courses(all_courses, province, query)
    runs = filter_runs(public_runs, province, query)
    st.caption(_counts_line(province, query, len(courses), len(runs)))

    entries = _course_entries(courses) if source == SOURCE_COURSES else _run_entries(runs)
    _map_block(entries)
    st.write("")
    if source == SOURCE_COURSES:
        _course_list(user, courses, entries)
    else:
        _run_list(user, runs, entries)

    st.write("")
    _pin_courses(province, query)


# ---------------------------------------------------------------- 내 코스 · 공유
def _share_tab(user: dict):
    ui.md(ui.section("내 코스 공유", "GPX를 올리면 경로까지 지도에 올라가요",
                     right='<span class="sj-chip volt">+ 코스</span>'))
    uploaded = st.file_uploader("GPX 파일 (선택)", type=["gpx", "xml", "gz"], key="course_gpx",
                               help="가민·삼성헬스·스트라바 등에서 내려받은 .gpx 파일")
    info = {}
    if uploaded is not None:
        raw = uploaded.getvalue()
        key = f"{uploaded.name}:{len(raw)}"
        if st.session_state.get("course_gpx_key") != key:
            st.session_state["course_gpx_key"] = key
            try:
                st.session_state["course_gpx_info"] = gpx.parse_gpx(raw)
            except Exception as exc:                       # 파서가 예상 못 한 파일도 화면을 깨지 않게
                st.session_state["course_gpx_info"] = {"ok": False, "error": f"GPX를 읽지 못했어요: {exc}"}
        info = st.session_state.get("course_gpx_info") or {}
        if info.get("ok"):
            ui.md(f'<div class="sj-card" style="padding:11px 13px"><div class="sj-row">'
                  f'<span class="sj-chip volt">✅ GPX 읽기 완료</span>'
                  f'<span class="sj-muted" style="font-size:11px">{gpx.gpx_summary(info)}</span></div></div>')
            mapview.show(mapview.routes_map([{"points": info["points"], "label": uploaded.name}], height=260), height=260)
        elif info.get("error"):
            st.error(info["error"])

    with st.form("course_form"):
        name = st.text_input("코스 이름", placeholder="예: 수원천 야간런 5km",
                             value=(info.get("name") or "") if info.get("ok") else "")
        c1, c2 = st.columns(2)
        with c1:
            area_default = default_region_for(user.get("department"))
            area = st.selectbox("지역 (시·도)", PROVINCES, index=PROVINCES.index(area_default),
                                help="전국 시·도에서 고르면 코스 지도에서 그 지역으로 모아 볼 수 있어요.")
        with c2:
            km_default = round(info["distance_km"], 2) if info.get("ok") else 5.0
            distance = st.number_input("거리 (km)", min_value=0.1, max_value=300.0, value=float(km_default),
                                       step=0.01, format="%.2f")
        start_note = st.text_input("출발지 메모 (선택)", placeholder="예: 매교동 수원천 시작점")
        description = st.text_area("코스 설명 (선택)", placeholder="어떤 코스인지 한두 줄로 소개해 주세요",
                                   max_chars=400, height=80)
        public = st.checkbox("지도에 공개 (다른 러너도 볼 수 있어요)", value=True)
        submitted = st.form_submit_button("📍 코스 공유하기", type="primary", use_container_width=True)

    if submitted:
        with st.spinner("코스를 공유하고 있어요..."):
            ok, msg, _cid = db.create_course(
                user, name, area=area, start_note=start_note, description=description,
                distance_km=distance, route_points=info.get("points") if info.get("ok") else None,
                elevation_gain=gpx.elevation_gain_of(info),
                public=public, source="gpx" if info.get("ok") else "manual")
        flash(msg, "success" if ok else "error")
        if ok:
            st.session_state.pop("course_gpx_key", None)
            st.session_state.pop("course_gpx_info", None)
            st.rerun()

    st.write("")
    ui.md(ui.section("GPX로 달린 내 기록을 코스로 공유", "방금 달린 경로를 그대로 코스로 올릴 수 있어요"))
    runs_with_route = db.runs_with_route(limit=20, public_only=False, user_id=user["id"])
    if not runs_with_route:
        st.caption("경로가 저장된 내 기록이 아직 없어요. [러닝] → [➕ 기록]에서 GPX와 함께 저장하면 여기에 나타나요.")
    else:
        options = {f'{r["date"]} · {logic.fmt_km(r["distance_km"])}km · {r.get("course") or "자유 코스"}': r
                   for r in runs_with_route}
        pick = st.selectbox("공유할 기록", list(options.keys()), key="course_from_run_pick")
        run = options[pick]
        if st.button("이 기록을 코스로 공유", key="course_from_run", use_container_width=True):
            with st.spinner("코스를 만들고 있어요..."):
                ok, msg, _cid = db.create_course(
                    user, run.get("course") or f'{run["date"]} 러닝',
                    area=run.get("area") or "", start_note=run.get("memo") or "",
                    distance_km=run.get("distance_km"), route_points=db.route_points_of(run),
                    elevation_gain=run.get("elevation_gain", 0), public=True,
                    run_id=str(run["_id"]), source="gpx")
            flash(msg, "success" if ok else "error")
            if ok:
                st.rerun()

    st.write("")
    mine = db.list_courses(public_only=False, user_id=user["id"], limit=40)
    ui.md(ui.section("내가 공유한 코스", f"{len(mine)}개"))
    if not mine:
        ui.md(ui.empty("📍", "아직 공유한 코스가 없어요."))
        return
    for course in mine:
        ui.md(ui.course_card(course, liked=user["id"] in (course.get("likes") or []), is_me=True))
        c1, c2 = st.columns(2)
        with c1:
            if st.button("🏃 도전", key=f"myc_do_{course['_id']}", use_container_width=True):
                st.session_state["preset_course"] = course.get("name")
                st.session_state["runs_open_tab"] = "record"
                st.session_state["page"] = "runs"
                st.rerun()
        with c2:
            if st.button("🗑 코스 삭제", key=f"myc_del_{course['_id']}", use_container_width=True):
                ok, msg = db.delete_course(str(course["_id"]), user)
                flash(msg, "success" if ok else "error")
                st.rerun()
        st.write("")


def render(user: dict):
    feats = db.get_features()
    total = len(db.list_courses(public_only=True, limit=300))
    my_public = len(db.list_courses(public_only=True, user_id=user["id"], limit=300))
    public_runs = db.runs_with_route(limit=300, public_only=True)
    ui.md(ui.hero("COURSE MAP", "러닝 코스 지도", "전국 시·도의 코스와 GPX 경로를 지도에서 찾고, 그대로 도전해보세요",
                  right=f'<span class="sj-chip cyan">🗺️ {total}개 코스</span>'))
    ui.md(ui.stats([
        ("공유 코스", f'{total}<span style="font-size:12px">개</span>', "지도에 올라온 코스"),
        ("내 코스", f'{my_public}<span style="font-size:12px">개</span>', "내가 공유한 코스"),
        ("지도 공개 기록", f'{len(public_runs)}<span style="font-size:12px">건</span>', "공개된 GPX 경로"),
    ], cols=3))
    st.write("")
    if not feats.get("courses", True):
        ui.md(ui.empty("🚧", "코스 지도 기능이 잠시 꺼져 있어요."))
        return
    tab_map, tab_share = st.tabs(["🗺️ 코스 지도", "📍 내 코스 · 공유"])
    with tab_map:
        _map_tab(user)
    with tab_share:
        _share_tab(user)
