# -*- coding: utf-8 -*-
"""🗺️ 러닝 코스 지도 — GPX 경로·핀 코스를 지도에서 구경하고, 좋아요/도전/공유."""
import streamlit as st

from utils import db, gpx, logic, mapview, ui
from utils.constants import COURSE_AREAS, COURSES
from utils.flash import flash

MAX_MAP_ROUTES = 8


def _routes_from_courses(courses: list) -> list:
    routes = []
    for course in courses[:MAX_MAP_ROUTES]:
        points = db._clean_route_points(course.get("route_points") or [])
        if len(points) >= 2:
            routes.append({"points": points, "label": f"{course.get('name')} · {logic.fmt_km(course.get('distance_km'))}km"})
    return routes


def _routes_from_runs(runs: list) -> list:
    routes = []
    for run in runs[:MAX_MAP_ROUTES]:
        points = db.route_points_of(run)
        if len(points) >= 2:
            routes.append({"points": points,
                           "label": f"{run.get('nickname')} · {logic.fmt_km(run.get('distance_km'))}km"})
    return routes


def _course_actions(user: dict, course: dict):
    cid = str(course["_id"])
    likes = list(course.get("likes") or [])
    c1, c2, c3 = st.columns([1, 1.4, 1])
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
            st.session_state["page"] = "runs"
            st.session_state["course_done_name"] = course.get("name")
            st.rerun()
    with c3:
        if course.get("has_route"):
            if st.button("🗺️ 지도", key=f"cmap_{cid}", use_container_width=True):
                current = st.session_state.get("open_course_map")
                st.session_state["open_course_map"] = None if current == cid else cid
                st.rerun()
        else:
            st.button("📍 핀 코스", key=f"cpin_{cid}", use_container_width=True, disabled=True)
    if st.session_state.get("open_course_map") == cid:
        points = db._clean_route_points(course.get("route_points") or [])
        mapview.show(mapview.routes_map([{"points": points, "label": course.get("name")}], height=300),
                     height=300)
    done = db.course_done_count(user["id"], course.get("name"))
    if done:
        st.caption(f"✅ 이 코스로 {done}번 달렸어요.")


def _map_tab(user: dict):
    ui.md(ui.section("코스 지도", "공유된 GPX 경로와 공개 러닝을 한눈에",
                     right='<span class="sj-chip cyan">🗺️ LIVE MAP</span>'))
    c1, c2 = st.columns(2)
    with c1:
        area = st.selectbox("지역", ["전체"] + COURSE_AREAS, key="course_area_filter")
    with c2:
        source = st.radio("지도에 표시", ["공유 코스", "공개 러닝", "둘 다"], horizontal=True,
                          key="course_map_source", label_visibility="collapsed")
    area_filter = "" if area == "전체" else area
    courses = db.list_courses(public_only=True, area=area_filter, limit=40)
    public_runs = db.runs_with_route(limit=20, public_only=True) if source != "공유 코스" else []
    routes = []
    if source in ("공유 코스", "둘 다"):
        routes += _routes_from_courses(courses)
    if source in ("공개 러닝", "둘 다"):
        routes += _routes_from_runs(public_runs)
    if routes:
        mapview.show(mapview.routes_map(routes[:MAX_MAP_ROUTES], height=420), height=420)
        st.caption(f"지도에 {min(len(routes), MAX_MAP_ROUTES)}개 경로를 표시했어요. 경로를 누르면 코스 이름이 보여요.")
    else:
        ui.md(ui.empty("🗺️", "아직 지도에 올라온 경로가 없어요. GPX를 올려 첫 코스를 공유해보세요!"))

    st.write("")
    ui.md(ui.section("코스 둘러보기", f"{len(courses)}개 공유 코스", right='<span class="sj-chip">🔥 좋아요</span>'))
    if not courses:
        ui.md(ui.empty("📍", "아직 공유된 코스가 없어요. [내 코스] 탭에서 첫 코스를 올려보세요."))
        return
    for course in courses:
        ui.md(ui.course_card(course, liked=user["id"] in (course.get("likes") or []),
                             is_me=course.get("user_id") == user["id"]))
        _course_actions(user, course)
        st.write("")

    # 추천 코스(핀) — 지역별 기본 코스도 지도 링크와 함께 보여준다
    with st.expander("📍 RunDay 추천 코스 (핀 코스)", expanded=False):
        for course in [c for c in COURSES if not area_filter or c["area"] == area_filter][:8]:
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
                st.session_state["page"] = "runs"
                st.rerun()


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
            area = st.selectbox("지역", COURSE_AREAS, index=0)
        with c2:
            km_default = round(info["distance_km"], 2) if info.get("ok") else 5.0
            distance = st.number_input("거리 (km)", min_value=0.1, max_value=300.0, value=float(km_default),
                                       step=0.1, format="%.1f")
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
                elevation_gain=info.get("elevation_gain", 0) if info.get("ok") else 0,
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
    total = len(db.list_courses(public_only=True, limit=200))
    my_public = len(db.list_courses(public_only=True, user_id=user["id"], limit=200))
    ui.md(ui.hero("COURSE MAP", "러닝 코스 지도", "GPX 경로와 핀 코스를 지도에서 구경하고, 그대로 도전해보세요",
                  right=f'<span class="sj-chip cyan">🗺️ {total}개 코스</span>'))
    ui.md(ui.stats([
        ("공유 코스", f'{total}<span style="font-size:12px">개</span>', "지도에 올라온 코스"),
        ("내 코스", f'{my_public}<span style="font-size:12px">개</span>', "내가 공유한 코스"),
        ("지도 공개 기록", f'{len(db.runs_with_route(limit=200, public_only=True))}<span style="font-size:12px">건</span>', "공개된 GPX 경로"),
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
