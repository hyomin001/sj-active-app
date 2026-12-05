# -*- coding: utf-8 -*-
"""동호회 킬러 기능: 합산 챌린지 · 이번 달 개인 레이스 · 1:1 라이벌 · 뱃지 도감 · 코스 추천 · N빵 정산기."""
import datetime as dt

import streamlit as st

from utils import db, logic, ui
from utils.constants import (
    BADGE_BY_ID,
    BADGE_CATEGORIES,
    COURSES,
    course_map_url,
)
from utils.flash import flash


# ---------------------------------------------------------------- 챌린지
def _challenge_tab(user: dict):
    summary = db.club_summary()
    cp = summary["challenge_progress"]
    target = summary["challenge"]["target_km"]
    month = summary["challenge"]["month"]
    ui.md(ui.section("🏁 동호회 합산 챌린지",
                           f'{logic.month_label(month)} · 목표 {logic.fmt_km(target)}km',
                           right=f'<span class="sj-chip {"volt" if cp["done"] else "gold"}">{cp["pct"]:.1f}%</span>'))
    ui.md(ui.progress(cp["ratio"], f'{logic.fmt_km(cp["total"])}km 달성', f'{logic.fmt_km(cp["remaining"])}km 남음'))
    today = logic.now_kst().date()
    end = (logic.parse_date(month + "-01") + dt.timedelta(days=32)).replace(day=1)
    left = max(0, (end - today).days)
    st.caption(f"남은 {left}일 · 하루 {logic.fmt_km(cp['remaining'] / max(1, left))}km씩 · "
               f"이번 달 {summary['run_count_month']}회 · {summary['members']}명 참여")

    if db.get_features().get("race", True):
        ui.md(ui.section("🏇 이번 달 개인 레이스", "개인 누적 거리 순위 · 1위가 결승선",
                         right='<span class="sj-chip volt">TOP 10</span>'))
        ui.md(f'<div class="sj-card">{ui.race_track(db.ranking_month_distance(limit=10), user["id"])}</div>')

    mvp = db.weekly_mvp()
    if mvp:
        ui.md(ui.section("👑 이번 주 MVP", logic.week_label()))
        ui.md(f"""
<div class="sj-card" style="border-color:rgba(255,201,58,.35)">
  <div class="sj-row">
    <div style="display:flex;gap:10px;align-items:center">{ui.avatar(mvp['nickname'])}
      <div><div style="font-weight:900">{ui.esc(mvp['nickname'])} <span class="sj-chip gold">👑 MVP</span></div>
      <div class="sj-muted">{ui.esc(mvp['department'])} · {mvp['runs']}회 · 점수 {mvp['score']}</div></div></div>
    <div style="font-weight:900;font-size:19px">{logic.fmt_km(mvp['km'])}<span style="font-size:11px">km</span></div>
  </div>
</div>""")

    if user.get("is_admin"):
        with st.expander("🛠 챌린지 목표 설정 (관리자)"):
            with st.form("challenge_form"):
                new_target = st.number_input("이번 달 목표 (km)", min_value=10.0, max_value=100000.0,
                                             value=float(target), step=10.0)
                if st.form_submit_button("목표 저장", use_container_width=True):
                    db.set_challenge(new_target)
                    flash(f"이번 달 목표를 {logic.fmt_km(new_target)}km로 설정했어요.")
                    st.rerun()


# ---------------------------------------------------------------- 라이벌
def _rival_tab(user: dict):
    db.settle_past_rivals()
    rec = db.rival_record(user["id"])
    ui.md(ui.section("⚔️ 1:1 라이벌 대결",
                           "이번 주(월~일) 누적 거리 → 최고 페이스 순으로 승부",
                           right=f'<span class="sj-chip coral">{rec["win"]}승 {rec["lose"]}패 {rec["draw"]}무</span>'))

    pending = db.pending_rival_requests(user["id"])
    if pending:
        ui.md(ui.section("🔔 받은 라이벌 신청", f"{len(pending)}건 · 수락하면 이번 주 승부가 바로 시작",
                         right='<span class="sj-chip coral sj-alert">수락 대기</span>'))
    for p in pending:
        ui.md(f"""
<div class="sj-card" style="border-color:rgba(255,107,107,.4)">
  <div class="sj-row"><span class="sj-chip coral">받은 신청</span><span class="sj-muted">{logic.week_label()}</span></div>
  <div style="font-weight:900;font-size:16px;margin-top:8px">⚔️ {ui.esc(p['a_name'])}님이 라이벌을 신청했어요!</div>
  <div class="sj-muted">수락하면 이번 주 승부가 바로 시작됩니다.</div>
</div>""")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("✅ 수락", key=f"acc_{p['_id']}", type="primary", use_container_width=True):
                with st.spinner("라이벌 신청을 수락하고 있어요..."):
                    ok, msg = db.respond_rival(str(p["_id"]), user, True)
                flash(msg, "success" if ok else "error")
                st.rerun()
        with c2:
            if st.button("❌ 거절", key=f"rej_{p['_id']}", use_container_width=True):
                with st.spinner("라이벌 신청을 정리하고 있어요..."):
                    ok, msg = db.respond_rival(str(p["_id"]), user, False)
                flash(msg, "success" if ok else "error")
                st.rerun()

    rivals = db.my_rivals(user["id"])
    active = [r for r in rivals if r["doc"].get("status") in ("진행중", "수락대기")]
    if active:
        ui.md(ui.section("이번 주 대결", logic.week_label()))
        for r in active:
            ui.md(ui.duel_card(r, user["nickname"]))
            if r["doc"].get("status") == "수락대기":
                if r["is_challenger"]:
                    if st.button(f'⚡ {r["other_nickname"]}님과 즉시 매칭', key=f"imm_{r['doc']['_id']}",
                                 use_container_width=True):
                        with st.spinner("라이벌 매칭을 시작하고 있어요..."):
                            db.get_db().rivals.update_one({"_id": r["doc"]["_id"]},
                                                          {"$set": {"status": "진행중", "accepted_at": logic.now_kst().replace(tzinfo=None)}})
                        flash("즉시 매칭! 이번 주 승부가 시작됐어요.")
                        st.rerun()
                    st.caption("상대가 수락하면 자동으로 집계가 시작돼요. 기다리지 않으려면 즉시 매칭으로 바꿀 수 있어요.")
                else:
                    st.caption("위 '받은 라이벌 신청' 카드에서 수락하면 이번 주 승부가 시작돼요.")
    else:
        st.info("이번 주 라이벌이 아직 없어요. 아래에서 지목해보세요!")

    with st.expander("⚔️ 새 라이벌 지목", expanded=not active):
        members = [u for u in db.list_users() if str(u["_id"]) != user["id"]]
        if not members:
            st.caption("지목할 멤버가 없어요.")
        else:
            labels = {f'{u["nickname"]} · {u.get("department","")}': str(u["_id"]) for u in members}
            with st.form("rival_form"):
                target = st.selectbox("상대 선택", list(labels.keys()))
                mode = st.radio("매칭 방식", ["즉시 매칭 (바로 시작)", "정식 신청 (상대 수락 후 시작)"],
                                horizontal=True)
                if st.form_submit_button("⚔️ 지목하기", type="primary", use_container_width=True):
                    with st.spinner("라이벌을 지목하고 있어요..."):
                        ok, msg = db.pick_rival(user, labels[target], immediate=mode.startswith("즉시"))
                    flash(msg, "success" if ok else "error")
                    if ok:
                        st.rerun()
            st.caption("거리 차이가 0.1km 이내면 최고 페이스로 승부를 가려요. 주가 끝나면 자동 정산됩니다.")

    ui.md(ui.section("📜 라이벌 전적표", f'{rec["total"]}경기 · 승률 '
                           f'{(rec["win"]/rec["total"]*100 if rec["total"] else 0):.0f}%'))
    ui.md(ui.stats([("승", f'{rec["win"]}', "W"), ("패", f'{rec["lose"]}', "L"), ("무", f'{rec["draw"]}', "D")], 3))
    history = db.rival_history(user["id"], limit=20)
    if history:
        for h in history:
            cls = "volt" if h["result"] == "win" else ("coral" if h["result"] == "lose" else "gold")
            label = {"win": "승", "lose": "패", "draw": "무"}[h["result"]]
            ui.md(f"""
<div class="sj-li" style="margin-top:6px">
  <span class="sj-chip {cls}">{label}</span>
  <div style="flex:1"><div class="t">{ui.esc(h['opponent'])}</div>
  <div class="m">{h['week'][5:]} 주 · 나 {logic.fmt_km(h['my_km'])}km ({logic.fmt_pace(h['my_pace'])}) vs
  {logic.fmt_km(h['op_km'])}km ({logic.fmt_pace(h['op_pace'])})</div></div>
</div>""")
    else:
        ui.md(ui.empty("📜", "아직 정산된 대결이 없어요. 이번 주에 첫 승을 노려보세요!"))


# ---------------------------------------------------------------- 뱃지
def _badge_tab(user: dict):
    prog = db.get_progress(user["id"])
    badges = db.badge_list(user["id"])
    owned = [b for b in badges if b["owned"]]
    ui.md(ui.section("🎖️ 나의 등급", f'{prog["grade"]["icon"]} {prog["grade"]["name"]}',
                           right=f'<span class="sj-chip volt">뱃지 {len(owned)} / {len(badges)}</span>'))
    ui.md(f'<div class="sj-card">{ui.level_bar(prog)}</div>')
    st.caption(f'{prog["grade"]["desc"]} · 다음 등급은 Lv.{prog["grade"]["hi"] + 1}부터예요.')

    cats = ["전체"] + BADGE_CATEGORIES
    cat = st.selectbox("카테고리", cats, key="badge_cat")
    show = [b for b in badges if cat == "전체" or b["cat"] == cat]
    ui.md(ui.badge_grid(show))
    st.write("")
    with st.expander("📖 뱃지 획득 조건 보기"):
        for c in BADGE_CATEGORIES:
            items = [b for b in badges if b["cat"] == c]
            if not items:
                continue
            st.markdown(f'**{c}**')
            for b in items:
                mark = "✅" if b["owned"] else "🔒"
                st.markdown(f'{mark} {b["emoji"]} **{b["name"]}** — {b["desc"]}')
    st.caption("뱃지는 활동 즉시 자동으로 지급되고, 한 번 받으면 사라지지 않아요.")


# ---------------------------------------------------------------- 코스
def _course_tab(user: dict):
    ui.md(ui.section("🗺️ 번개 코스 추천", "수원(집) · 오산(회사) 근처 검증 코스"))
    area = st.radio("지역", ["전체", "수원", "오산", "동탄"], horizontal=True, key="course_area")
    courses = [c for c in COURSES if area == "전체" or c["area"] == area]
    for c in sorted(courses, key=lambda x: x["km"]):
        level_cls = {"쉬움": "volt", "보통": "gold", "어려움": "coral"}.get(c["level"], "")
        ui.md(f"""
<div class="sj-card">
  <div class="sj-row">
    <div><div style="font-weight:900;font-size:16px">{ui.esc(c['name'])}</div>
      <div class="sj-muted">{ui.esc(c['area'])} · 출발 {ui.esc(c['start'])}</div></div>
    <div style="text-align:right"><div style="font-weight:900;font-size:18px">{c['km']}<span style="font-size:11px">km</span></div>
      <span class="sj-chip {level_cls}">{ui.esc(c['level'])}</span></div>
  </div>
  <div style="font-size:12.5px;color:#C9D3CD;margin-top:8px">{ui.esc(c['desc'])}</div>
  <div style="margin-top:8px">{''.join(f'<span class="sj-chip" style="margin-right:4px">#{ui.esc(t)}</span>' for t in c['tags'])}</div>
  <div style="margin-top:8px"><a href="{ui.esc(course_map_url(c['map']))}" target="_blank">📍 카카오맵에서 보기</a></div>
</div>""")
        if st.button(f'🏃 {c["name"]}로 기록하기', key=f"crs_{c['id']}", use_container_width=True):
            st.session_state["page"] = "runs"
            st.session_state["preset_course"] = c["name"]
            st.rerun()


# ---------------------------------------------------------------- 정산기
def _settle_tab(user: dict):
    ui.md(ui.section("🧾 정모 N빵 정산기", "총 금액과 참석자만 고르면 1인당 금액과 카톡 문구 완성"))
    members = db.list_users()
    labels = {f'{u["nickname"]} · {u.get("department","")}': u["nickname"] for u in members}
    with st.form("settle_form"):
        title = st.text_input("모임 이름", placeholder="예: 12월 정기런 뒤풀이")
        c1, c2 = st.columns(2)
        with c1:
            total = st.number_input("총 금액 (원)", min_value=0, max_value=10_000_000, value=120000, step=1000)
        with c2:
            unit = st.selectbox("올림 단위", [1, 100, 1000], index=1,
                                format_func=lambda x: "1원 단위" if x == 1 else f"{x:,}원 단위")
        attendees = st.multiselect("참석자", list(labels.keys()), default=list(labels.keys()))
        account = st.text_input("입금 계좌 (선택)", placeholder="예: 카카오뱅크 3333-00-1234567")
        submitted = st.form_submit_button("계산하기", type="primary", use_container_width=True)
    if not submitted:
        return
    people = max(1, len(attendees))
    s = logic.settle(total, people, unit)
    text = logic.settlement_text(total, people, unit, title,
                                 [labels[a] for a in attendees], account)
    ui.md(ui.stats([
        ("총 금액", f'{s["total"]:,}<span style="font-size:12px">원</span>', f'{s["people"]}명'),
        ("1인당", f'{s["per_person"]:,}<span style="font-size:12px">원</span>', f'{unit:,}원 올림' if unit > 1 else "원 단위"),
        ("남는 금액", f'{s["diff"]:,}<span style="font-size:12px">원</span>', "간식비로!" if s["diff"] else "딱 맞음"),
    ], 3))
    st.write("")
    st.code(text, language=None)
    st.download_button("⬇️ 정산 문구 .txt 저장", data=text.encode("utf-8"),
                       file_name="sj_active_settlement.txt", mime="text/plain",
                       use_container_width=True)
    st.caption("위 문구를 복사해 카톡 단톡방에 붙여넣으면 끝!")


def render(user: dict):
    feats = db.get_features()
    pending_count = len(db.pending_rival_requests(user["id"])) if feats.get("rival", True) else 0
    alert = (f'<span class="sj-chip coral sj-alert">🔔 라이벌 신청 {pending_count}건</span> '
             if pending_count else "")
    ui.md(ui.hero("CLUB MODE", "클럽 하우스", "챌린지 · 라이벌 · 뱃지 · 코스 · 정산까지 한곳에서",
                        right=f'{alert}<span class="sj-chip volt">Lv.{db.get_progress(user["id"])["level"]}</span>'))
    sections = [("🏁 챌린지", _challenge_tab)]
    if feats.get("rival", True):
        sections.append(("⚔️ 라이벌", _rival_tab))
    sections += [("🎖️ 뱃지", _badge_tab), ("🗺️ 코스", _course_tab), ("🧾 정산기", _settle_tab)]
    if st.session_state.pop("club_section", None) == "rival":
        # 상단 알림·홈에서 "수락하러 가기"로 들어오면 라이벌 탭이 먼저 열리게 한다
        sections.sort(key=lambda s: 0 if s[1] is _rival_tab else 1)
    tabs = st.tabs([label for label, _fn in sections])
    for tab, (_label, fn) in zip(tabs, sections):
        with tab:
            fn(user)
