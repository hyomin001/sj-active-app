# -*- coding: utf-8 -*-
"""관리자 페이지: 회원, 운동 기록, 톡방·광장·사진, 일정·투표, 공지·신고 관리."""
import streamlit as st

from utils import db, logic, ui
from utils.constants import DEFAULT_INVITE_CODE, is_treadmill
from utils.flash import flash


# ---------------------------------------------------------------- 회원
def _members(user: dict):
    users = db.list_users()
    ui.md(ui.section("👥 회원 관리", f"{len(users)}명"))
    for u in users:
        prog = logic.level_info(u.get("exp", 0))
        label = (f'{u["nickname"]} · {u.get("department","")} · Lv.{prog["level"]} '
                 f'({u.get("points",0):,}P)')
        with st.expander(label):
            st.caption(f'@{u["username"]} · 가입 {u["created_at"].strftime("%Y-%m-%d")} · '
                       f'#{u.get("join_order","?")} · EXP {u.get("exp",0):,} · '
                       f'뱃지 {len(db.owned_badge_ids(str(u["_id"])))}개')
            c1, c2 = st.columns(2)
            with c1:
                if st.button("🔑 비밀번호 초기화", key=f"reset_{u['_id']}", use_container_width=True):
                    with st.spinner("임시 비밀번호를 만들고 있어요..."):
                        temp = db.admin_reset_password(str(u["_id"]))
                    st.session_state[f"temp_pw_{u['_id']}"] = temp
            with c2:
                if st.button("🗑 회원 삭제", key=f"deluser_{u['_id']}", use_container_width=True):
                    st.session_state[f"confirm_del_{u['_id']}"] = True
            if st.session_state.get(f"temp_pw_{u['_id']}"):
                st.warning("임시 비밀번호는 이 화면에서만 보입니다. 본인에게 안전하게 전달하세요.")
                st.code(st.session_state[f"temp_pw_{u['_id']}"])
            if st.session_state.get(f"confirm_del_{u['_id']}"):
                st.error("정말 삭제할까요? 기록·사진·메시지가 모두 사라집니다.")
                if st.button("삭제 확정", key=f"deluser_ok_{u['_id']}", type="primary"):
                    with st.spinner("회원을 삭제하고 있어요..."):
                        db.delete_user(str(u["_id"]))
                    flash(f'{u["nickname"]} 회원을 삭제했어요.')
                    st.rerun()

            st.markdown("**EXP · 포인트 수동 조정**")
            with st.form(f"adjust_{u['_id']}"):
                a1, a2 = st.columns(2)
                exp_delta = a1.number_input("EXP 증감", min_value=-100000, max_value=100000,
                                            value=0, step=10, key=f"adj_exp_{u['_id']}")
                point_delta = a2.number_input("포인트 증감", min_value=-100000, max_value=100000,
                                              value=0, step=10, key=f"adj_pt_{u['_id']}")
                reason = st.text_input("사유 (선택)", placeholder="예: 기록 오류 보정",
                                       key=f"adj_reason_{u['_id']}")
                if st.form_submit_button("조정 적용", use_container_width=True):
                    with st.spinner("EXP·포인트를 조정하고 있어요..."):
                        ok, msg = db.admin_adjust_user(str(u["_id"]), user, exp_delta, point_delta, reason)
                    flash(msg, "success" if ok else "error")
                    if ok:
                        st.rerun()
            st.caption("조정 내역은 EXP 기록에 'admin_adjust'로 남고, 잔액은 0 미만으로 내려가지 않아요.")


# ---------------------------------------------------------------- 운동 기록
def _runs(user: dict):
    ui.md(ui.section("🏃 운동 기록 관리", "모든 회원 기록 검색 · 수정 · 삭제"))
    st.caption("수정하면 페이스가 다시 계산되고, 바뀐 거리에 맞춰 받은 EXP·포인트가 재정산돼요. "
               "삭제하면 그 기록으로 받은 EXP·포인트를 회수합니다. 지도 공개(public)는 기록 수정에서 바로 바꿀 수 있어요.")
    c1, c2 = st.columns([2, 1])
    with c1:
        keyword = st.text_input("검색", placeholder="닉네임 · 아이디 · 코스 · 메모",
                                key="adm_run_kw")
    with c2:
        period = st.selectbox("기간", ["최근 30일", "최근 7일", "전체"], key="adm_run_period")
    start = ""
    if period != "전체":
        start = logic.date_kst(-30 if period == "최근 30일" else -7)

    runs = db.admin_list_runs(user, keyword=keyword, start=start, limit=60)
    st.caption(f"검색 결과 {len(runs)}건 · 최근 60건까지 표시")
    if not runs:
        ui.md(ui.empty("🏃", "조건에 맞는 기록이 없어요."))
        return

    for r in runs:
        rid = str(r["_id"])
        dur = int(r.get("duration_sec") or 0)
        hours, rem = divmod(dur, 3600)
        minutes, seconds = divmod(rem, 60)
        title = (f'{r.get("date","")} · {r.get("nickname","?")} · '
                 f'{logic.fmt_km(r.get("distance_km"))}km · {logic.fmt_duration(dur)} · '
                 f'{logic.fmt_pace(r.get("pace_sec"))}/km')
        with st.expander(title):
            with st.form(f"adm_run_form_{rid}"):
                d1, d2 = st.columns(2)
                new_date = d1.date_input("날짜", value=logic.parse_date(r["date"]),
                                         max_value=logic.now_kst().date(), format="YYYY-MM-DD",
                                         key=f"rd_{rid}")
                new_km = d2.number_input("거리 (km)", min_value=0.1, max_value=200.0,
                                         value=float(r.get("distance_km") or 0.1), step=0.01,
                                         format="%.2f", key=f"rk_{rid}")
                h1, h2, h3 = st.columns(3)
                new_h = h1.number_input("시", min_value=0, max_value=23, value=int(hours), step=1,
                                        key=f"rh_{rid}")
                new_m = h2.number_input("분", min_value=0, max_value=59, value=int(minutes), step=1,
                                        key=f"rm_{rid}")
                new_s = h3.number_input("초", min_value=0, max_value=59, value=int(seconds), step=5,
                                        key=f"rs_{rid}")
                new_course = st.text_input("코스", value=r.get("course") or "", key=f"rc_{rid}")
                new_memo = st.text_input("메모", value=r.get("memo") or "", key=f"rmemo_{rid}")
                # v3.2.5 — 관리자도 기록의 지도 공개(public)를 켜고 끌 수 있다
                indoor = is_treadmill(r)
                new_public = st.checkbox(
                    "🌍 지도에 경로 공개", value=bool(r.get("public")) and not indoor,
                    key=f"rpub_{rid}", disabled=indoor,
                    help="켜면 🗺️ 코스 → 🏃 러너들의 GPX 기록에 이 기록의 경로가 올라가요(경로가 있는 야외 기록만).")
                if indoor:
                    st.caption("🏠 실내 · 러닝머신 기록은 지도에 공개할 수 없어요.")
                if st.form_submit_button("수정 저장", type="primary", use_container_width=True):
                    with st.spinner("기록을 수정하고 EXP를 재정산하고 있어요..."):
                        ok, msg = db.admin_update_run(
                            rid, user, distance_km=new_km,
                            duration_sec=logic.parse_hms(new_h, new_m, new_s),
                            new_date=new_date.isoformat(), course=new_course, memo=new_memo,
                            public=new_public)
                    flash(msg, "success" if ok else "error")
                    if ok:
                        st.rerun()
            st.caption(f'기록 시각 {r.get("created_at").strftime("%Y-%m-%d %H:%M") if r.get("created_at") else "-"}'
                       + (f' · 수정 {r["edited_by"]}' if r.get("edited_by") else ""))
            if st.button("🗑 이 기록 삭제", key=f"adm_delrun_{rid}", use_container_width=True):
                with st.spinner("기록을 삭제하고 있어요..."):
                    ok, msg = db.admin_delete_run(rid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()


# ---------------------------------------------------------------- 톡방
def _chat(user: dict):
    ui.md(ui.section("💬 톡방 메시지 관리", "최근 메시지 조회 · 삭제"))
    st.caption("관리자는 모든 회원의 메시지를 삭제할 수 있어요. 삭제하면 그 메시지로 받은 EXP·포인트도 회수됩니다.")
    room = st.selectbox("톡방", ["전체", "전체톡", "번개모집톡"], key="adm_chat_room")
    msgs = db.list_recent_messages(None if room == "전체" else room, limit=40)
    if not msgs:
        ui.md(ui.empty("💬", "메시지가 없어요."))
        return
    for m in reversed(msgs):
        c1, c2 = st.columns([4, 1])
        with c1:
            kind = "" if m.get("kind") == "text" else " · 시스템"
            when = m["created_at"].strftime("%m/%d %H:%M") if m.get("created_at") else ""
            body = ui.esc_br((m.get("text") or "")[:90])
            ui.md(f'<div class="sj-li"><div style="flex:1;min-width:0">'
                  f'<div class="t">{ui.esc(m.get("room",""))} · {ui.esc(m.get("nickname",""))}</div>'
                  f'<div class="m">{when}{kind} · {body}</div></div></div>')
        with c2:
            if st.button("삭제", key=f"adm_delmsg_{m['_id']}", use_container_width=True):
                ok, msg = db.delete_message(str(m["_id"]), user)
                flash(msg, "success" if ok else "error")
                st.rerun()


# ---------------------------------------------------------------- 대나무숲
def _bamboo_admin(user: dict):
    posts = db.list_bamboo(limit=20)
    ui.md(ui.section("🎋 대나무숲 글·댓글 관리", f"최근 {len(posts)}건"))
    if not posts:
        ui.md(ui.empty("🎋", "대나무숲 글이 없어요."))
        return
    for p in posts:
        pid = str(p["_id"])
        head = f'{p.get("alias","익명")} · {p["created_at"].strftime("%m/%d %H:%M")} · {(p.get("text") or "")[:26]}'
        with st.expander(head):
            ui.md(f'<div class="sj-post"><div class="body">{ui.esc_br(p.get("text",""))}</div>'
                  f'<div class="foot">❤️ {len(p.get("likes") or [])} · 💬 {len(p.get("comments") or [])}</div></div>')
            for c in p.get("comments") or []:
                cid = str(c.get("_id"))
                c1, c2 = st.columns([4, 1])
                with c1:
                    ui.md(f'<div class="sj-comment"><b>{ui.esc(c.get("nickname",""))}</b> '
                          f'{ui.esc(c.get("text",""))}</div>')
                with c2:
                    if st.button("삭제", key=f"adm_bc_{pid}_{cid}", use_container_width=True):
                        ok, msg = db.delete_bamboo_comment(pid, cid, user)
                        flash(msg, "success" if ok else "error")
                        st.rerun()
            if st.button("🗑 글 삭제", key=f"adm_bd_{pid}", type="primary", use_container_width=True):
                ok, msg = db.delete_bamboo(pid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()
    st.caption("대나무숲은 화면에 익명 별칭만 보이지만, 관리자는 운영 목적으로 글·댓글을 삭제할 수 있어요.")


# ---------------------------------------------------------------- 갤러리
def _gallery_admin(user: dict):
    photos = db.list_photos(limit=24)
    stats = db.photo_storage_stats()
    ui.md(ui.section("📸 갤러리 사진 관리", f'최근 {len(photos)}장 · 전체 {stats["count"]}장'))
    if not photos:
        ui.md(ui.empty("📸", "사진이 없어요."))
        return
    for p in photos:
        pid = str(p["_id"])
        c1, c2 = st.columns([4, 1])
        with c1:
            caption = p.get("caption") or "(설명 없음)"
            st.caption(f'{p.get("date","")} · {p.get("nickname","")} · {p.get("meet_tag") or "자유"} · {caption}')
        with c2:
            if st.button("🗑 삭제", key=f"adm_delphoto_{pid}", use_container_width=True):
                ok, msg = db.delete_photo(pid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()
    st.caption("사진을 삭제하면 올릴 때 받은 EXP·포인트도 회수됩니다. 용량이 부족하면 아래 '사진 저장 용량'에서 정리하세요.")


# ---------------------------------------------------------------- 투표
def _polls(user: dict):
    polls = db.list_polls(limit=10)
    ui.md(ui.section("🗳️ 투표 관리", f"{len(polls)}건"))
    if not polls:
        ui.md(ui.empty("🗳️", "아직 투표가 없어요."))
        return
    for p in polls:
        pid = str(p["_id"])
        res = db.poll_results(p)
        tally = " / ".join(f'{row["text"]} {row["count"]}표' for row in res["rows"])
        created = p["created_at"].strftime("%m/%d") if p.get("created_at") else ""
        ui.md(f'<div class="sj-card"><div class="sj-row">'
              f'<span class="sj-chip {"coral" if res["closed"] else "volt"}">'
              f'{"마감" if res["closed"] else "진행 중"}</span>'
              f'<span class="sj-muted">{created} · {res["voters"]}명 참여</span></div>'
              f'<div style="font-weight:900;margin-top:6px">{ui.esc(p.get("title",""))}</div>'
              f'<div class="sj-muted">{ui.esc(tally)}</div></div>')
        c1, c2 = st.columns(2)
        with c1:
            if not res["closed"]:
                if st.button("⏹ 마감", key=f"adm_close_{pid}", use_container_width=True):
                    ok, msg = db.close_poll(pid, user)
                    flash(msg, "success" if ok else "error")
                    st.rerun()
        with c2:
            if st.button("🗑 삭제", key=f"adm_delpoll_{pid}", use_container_width=True):
                ok, msg = db.delete_poll(pid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()


# ---------------------------------------------------------------- 사진 용량
def _photo_storage():
    """사진 총 용량 게이지 + 오래된 사진 정리."""
    stats = db.photo_storage_stats()
    used = stats["total_bytes"] / 1024 / 1024
    limit = stats["limit_bytes"] / 1024 / 1024
    ui.md(ui.section("📸 사진 저장 용량", f"{used:.1f}MB / {limit:.0f}MB · {stats['count']}장"))
    ui.md(ui.progress(min(1.0, stats["ratio"]), f'{stats["pct"]:.1f}% 사용',
                      "정리 필요" if stats["over"] else "여유 있음"))
    if stats["over"]:
        st.error("설정한 사진 용량을 넘었어요. 오래된 사진부터 자동 정리되지만, 관리자 정리를 권장해요.")
    elif stats["warn"]:
        st.warning("사진 용량이 80%를 넘었어요. 오래된 사진을 정리해주세요.")
    with st.expander("🧹 사진 용량 정리"):
        st.caption("좋아요가 많은 사진과 관리자가 고정(📌)한 사진은 남기고, 오래된 사진부터 지워 한도의 85%까지 줄여요.")
        keep_likes = st.number_input("좋아요가 이 개수 이상인 사진은 보존", min_value=0, max_value=50,
                                     value=3, step=1, key="clean_keep_likes")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("미리보기", key="clean_preview_btn", use_container_width=True):
                st.session_state["clean_preview"] = db.cleanup_photos(keep_likes=int(keep_likes), dry_run=True)
        with c2:
            if st.button("정리 실행", key="clean_run_btn", type="primary", use_container_width=True):
                with st.spinner("사진을 정리하고 있어요..."):
                    res = db.cleanup_photos(keep_likes=int(keep_likes))
                flash(f'{res["deleted"]}장 정리 · {res["freed_bytes"] / 1024 / 1024:.1f}MB 확보')
                st.rerun()
        preview = st.session_state.get("clean_preview")
        if preview:
            st.caption(f'정리 대상 {preview["deleted"]}장 · {preview["freed_bytes"] / 1024 / 1024:.1f}MB '
                       f'· 보존 {preview["skipped"]}장')


def _features(user: dict):
    """랭킹·라이벌·레이스·코스·AI 코치·피드 표시 ON/OFF (기본값 ON)."""
    ui.md(ui.section("⚙️ 화면 표시 설정", "회칙: 기록은 개인 간 경쟁보다 본인 향상 중심"))
    feats = db.get_features()
    with st.form("feature_form"):
        values = {}
        for key, label in db.FEATURE_KEYS.items():
            values[key] = st.checkbox(f"{label} 표시", value=feats.get(key, True), key=f"feat_{key}")
        if st.form_submit_button("설정 저장", use_container_width=True):
            for key, on in values.items():
                db.set_feature(key, on)
            flash("화면 표시 설정을 저장했어요.")
            st.rerun()
    st.caption("끄면 홈·클럽·러닝 화면에서 해당 영역이 숨겨져요. 기록·뱃지·EXP는 그대로 유지됩니다.")


# ---------------------------------------------------------------- 공지
def _notices(user: dict):
    ui.md(ui.section("📢 공지 관리", ""))
    with st.form("notice_form", clear_on_submit=True):
        title = st.text_input("제목")
        body = st.text_area("내용", height=90)
        pinned = st.checkbox("상단 고정")
        if st.form_submit_button("공지 등록", type="primary", use_container_width=True):
            ok, msg = db.add_notice(user, title, body, pinned)
            flash(msg, "success" if ok else "error")
            if ok:
                st.rerun()
    for n in db.list_notices(limit=30):
        c1, c2 = st.columns([4, 1])
        with c1:
            st.markdown(f'{"📌 " if n.get("pinned") else ""}**{ui.esc(n["title"])}** · '
                        f'{n["created_at"].strftime("%m/%d")}')
        with c2:
            if st.button("삭제", key=f"delnotice_{n['_id']}", use_container_width=True):
                db.delete_notice(str(n["_id"]))
                st.rerun()


# ---------------------------------------------------------------- 신고
def _reports(user: dict):
    reports = db.list_reports()
    open_cnt = len([r for r in reports if r.get("status") != "처리완료"])
    ui.md(ui.section("🚨 신고 · 게시글 관리", f"미처리 {open_cnt}건"))
    if not reports:
        st.caption("접수된 신고가 없어요.")
        return
    for r in reports[:40]:
        tag = "사진" if r["target_type"] == "photo" else "대나무숲"
        preview = ""
        if r["target_type"] == "photo":
            p = db.get_db().photos.find_one({"_id": db._oid(r["target_id"])}, {"caption": 1, "nickname": 1})
            if p:
                preview = f'사진 · {p.get("nickname","")} · {p.get("caption","")}'
        else:
            b = db.get_db().bamboo.find_one({"_id": db._oid(r["target_id"])}, {"text": 1})
            if b:
                preview = "대나무숲 · " + b.get("text", "")[:80]
        ui.md(f"""
<div class="sj-post">
  <div class="sj-row"><span class="sj-chip coral">{tag} 신고</span>
  <span class="sj-muted" style="font-size:10.5px">{r['created_at'].strftime('%m/%d %H:%M')} · {ui.esc(r.get('status',''))}</span></div>
  <div style="font-size:13px;margin-top:6px">사유: {ui.esc(r.get('reason') or '(없음)')}</div>
  <div class="sj-muted" style="font-size:11.5px;margin-top:4px">{ui.esc(preview)}</div>
</div>
""")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("🗑 게시글 삭제", key=f"rdel_{r['_id']}", use_container_width=True):
                if r["target_type"] == "photo":
                    db.delete_photo(r["target_id"], user)
                else:
                    db.delete_bamboo(r["target_id"], user)
                db.resolve_report(str(r["_id"]))
                flash("게시글을 삭제하고 신고를 처리완료로 바꿨어요.")
                st.rerun()
        with c2:
            if r.get("status") != "처리완료":
                if st.button("✅ 처리완료", key=f"rres_{r['_id']}", use_container_width=True):
                    db.resolve_report(str(r["_id"]))
                    st.rerun()


# ---------------------------------------------------------------- 일정
def _events_admin(user: dict):
    events = db.list_events(limit=60)
    ui.md(ui.section("📅 일정 관리", f"{len(events)}건"))
    if not events:
        st.caption("등록된 일정이 없어요.")
    for ev in events:
        c1, c2 = st.columns([4, 1])
        with c1:
            ui.md(f'{ev["date"][5:]} · {ev["type"]} · **{ui.esc(ev["title"])}** '
                  f'<span class="sj-muted">({ui.esc(ev.get("place") or "장소 미정")})</span>')
        with c2:
            if st.button("삭제", key=f"adelev_{ev['_id']}", use_container_width=True):
                ok, msg = db.delete_event(str(ev["_id"]), user)
                flash(msg, "success" if ok else "error")
                st.rerun()


# ---------------------------------------------------------------- 명예의 전당
def _hall_admin(user: dict):
    """회원이 올린 공식 대회 기록 승인·반려 + 승인된 기록 수정·삭제 + 기존 기록 가져오기."""
    from utils.constants import HOF_EVENT_KEYS, HOF_LABELS

    waiting = db.pending_race_records()
    approved = db.list_race_records(status="approved")
    ui.md(ui.section("🏆 명예의 전당 관리",
                     f"확인 대기 {len(waiting)}건 · 공식 인정 {len(approved)}건"))
    st.caption("회원이 올린 기록을 확인해 승인하면 명예의 전당에 바로 반영돼요. "
               "관리자가 직접 올린 기록은 확인한 것으로 보고 자동 승인됩니다.")

    if not waiting:
        ui.md(ui.empty("✅", "확인을 기다리는 공식 기록이 없어요."))
    for r in waiting:
        rid = str(r["_id"])
        key = logic.hof_event_key(r.get("event")) or ""
        label = HOF_LABELS.get(key, "?")
        posted = r.get("created_at").strftime("%m/%d %H:%M") if r.get("created_at") else ""
        proof = r.get("proof_url") or ""
        proof_html = (f'<div class="m"><a href="{ui.esc(proof)}" target="_blank">🔗 증빙 링크</a></div>'
                      if proof.startswith("http") else "")
        note_html = f'<div class="m">📝 {ui.esc(r.get("note"))}</div>' if r.get("note") else ""
        ui.md(
            f'<div class="sj-card" style="border-color:rgba(255,201,58,.35)">'
            f'<div class="sj-row"><span class="sj-chip gold">{label}</span>'
            f'<span class="sj-hof-time">{ui.esc(logic.fmt_record_time(r.get("time_sec")))}</span></div>'
            f'<div style="font-weight:900;margin-top:6px">{ui.esc(r.get("nickname", ""))} · {ui.esc(r.get("department", ""))}</div>'
            f'<div class="sj-muted">🏁 {ui.esc(r.get("race_name", ""))} · {ui.esc(str(r.get("race_date", ""))[:10])} · 신청 {posted}</div>'
            f'{note_html}{proof_html}</div>'
        )
        with st.form(f"hof_review_{rid}"):
            reason = st.text_input("반려 사유 (반려할 때만)", key=f"hof_reason_{rid}",
                                   placeholder="예: 공식 기록 조회가 되지 않아요")
            c1, c2 = st.columns(2)
            approve = c1.form_submit_button("✅ 승인", type="primary", use_container_width=True)
            reject = c2.form_submit_button("⛔ 반려", use_container_width=True)
        if approve:
            with st.spinner("기록을 승인하고 있어요..."):
                ok, msg = db.approve_race_record(rid, user)
            flash(msg, "success" if ok else "error")
            st.rerun()
        if reject:
            with st.spinner("기록을 반려하고 있어요..."):
                ok, msg = db.reject_race_record(rid, user, reason)
            flash(msg, "success" if ok else "error")
            st.rerun()

    st.write("")
    status_label = st.selectbox("기록 목록", ["공식 인정", "확인 대기", "반려", "전체"], key="hof_adm_status")
    status = {"공식 인정": "approved", "확인 대기": "pending", "반려": "rejected"}.get(status_label)
    rows = db.list_race_records(status=status, limit=200)
    st.caption(f"{status_label} {len(rows)}건")
    if not rows:
        ui.md(ui.empty("🏆", "해당하는 기록이 없어요."))
    for r in rows:
        rid = str(r["_id"])
        key = logic.hof_event_key(r.get("event")) or "5k"
        head = (f'{HOF_LABELS.get(key, "?")} · {r.get("nickname", "?")} · '
                f'{logic.fmt_record_time(r.get("time_sec"))} · {r.get("race_name", "")}')
        with st.expander(head):
            with st.form(f"hof_edit_{rid}"):
                event_label = st.selectbox("종목", [HOF_LABELS[k] for k in HOF_EVENT_KEYS],
                                           index=HOF_EVENT_KEYS.index(key), key=f"hof_ev_{rid}")
                c1, c2 = st.columns([1.4, 1])
                name = c1.text_input("대회명", value=r.get("race_name", ""), key=f"hof_nm_{rid}")
                try:
                    cur_date = logic.parse_date(r.get("race_date"))
                except Exception:
                    cur_date = logic.now_kst().date()
                date_pick = c2.date_input("대회 날짜", value=cur_date,
                                          max_value=logic.now_kst().date(), format="YYYY-MM-DD",
                                          key=f"hof_dt_{rid}")
                dur = int(r.get("time_sec") or 0)
                hh, rem = divmod(dur, 3600)
                mm, ss = divmod(rem, 60)
                t1, t2, t3 = st.columns(3)
                h_in = t1.number_input("시", min_value=0, max_value=9, value=hh, step=1, key=f"hof_h_{rid}")
                m_in = t2.number_input("분", min_value=0, max_value=59, value=mm, step=1, key=f"hof_m_{rid}")
                s_in = t3.number_input("초", min_value=0, max_value=59, value=ss, step=5, key=f"hof_s_{rid}")
                proof = st.text_input("증빙 링크", value=r.get("proof_url", ""), key=f"hof_pf_{rid}")
                note = st.text_input("메모", value=r.get("note", ""), key=f"hof_nt_{rid}")
                if st.form_submit_button("💾 수정 저장", type="primary", use_container_width=True):
                    with st.spinner("기록을 수정하고 있어요..."):
                        ok, msg = db.update_race_record(
                            rid, user, event=logic.hof_event_key(event_label), race_name=name,
                            race_date=date_pick.isoformat(), hours=h_in, minutes=m_in,
                            seconds=s_in, proof_url=proof, note=note)
                    flash(msg, "success" if ok else "error")
                    if ok:
                        st.rerun()
            st.caption(f'올린 사람 {r.get("nickname","")} · 상태 {r.get("status","")}'
                       + (f' · 승인 {r["approved_by"]}' if r.get("approved_by") else "")
                       + (f' · 반려 사유 {r["reject_reason"]}' if r.get("reject_reason") else ""))
            if st.button("🗑 기록 삭제", key=f"hof_adm_del_{rid}", use_container_width=True):
                with st.spinner("기록을 삭제하고 있어요..."):
                    ok, msg = db.delete_race_record(rid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()

    with st.expander("🧩 기존 러닝 기록에서 공식 대회 기록 가져오기"):
        st.caption("runs 컬렉션에 '공식 대회' 표시(official/race_name 등)가 있는 기록을 찾아 전당으로 옮겨요. "
                   "이미 옮겼거나 같은 기록이 있으면 건너뜁니다.")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("미리보기", key="hof_legacy_preview", use_container_width=True):
                st.session_state["hof_legacy_result"] = db.import_legacy_official_records(user, dry_run=True)
        with c2:
            if st.button("가져오기 실행", key="hof_legacy_run", type="primary", use_container_width=True):
                with st.spinner("기존 기록을 확인하고 있어요..."):
                    st.session_state["hof_legacy_result"] = db.import_legacy_official_records(user, dry_run=False)
                st.rerun()
        res = st.session_state.get("hof_legacy_result")
        if res:
            if not res.get("ok"):
                st.error(res.get("error", "실행할 수 없어요."))
            else:
                st.caption(f'대상 {res["found"]}건 · 가져옴 {res["imported"]}건 · 건너뜀 {res["skipped"]}건'
                           + (" · 미리보기(저장 안 함)" if res.get("dry_run") else ""))
                for row in res.get("rows", [])[:30]:
                    ui.md(f'<div class="sj-li"><div style="flex:1;min-width:0">'
                          f'<div class="t">{ui.esc(row["nickname"])} · {ui.esc(row["event"])} {ui.esc(row["time"])}</div>'
                          f'<div class="m">{ui.esc(row["race_name"])} · {ui.esc(row["race_date"])} · {ui.esc(row["status"])}</div>'
                          f'</div></div>')


def render(user: dict):
    if not user.get("is_admin"):
        st.error("관리자만 접근할 수 있는 페이지예요.")
        return
    ui.md(ui.hero("ADMIN", "관리자 페이지", "회원 · 기록 · 톡방 · 광장 · 일정을 관리합니다",
                  right='<span class="sj-chip coral">운영진 전용</span>'))

    if db.invite_required() and db.invite_code().strip().upper() == DEFAULT_INVITE_CODE.strip().upper():
        st.warning("비공개 모드인데 초대코드가 기본값 그대로예요. Streamlit Secrets의 CLUB_INVITE_CODE를 "
                   "원하는 코드로 바꿔주세요. 기본값을 아는 사람은 누구나 가입할 수 있어요.")

    db_stats = {
        "members": db.get_db().users.count_documents({}),
        "runs": db.get_db().runs.count_documents({}),
        "photos": db.get_db().photos.count_documents({}),
        "messages": db.get_db().messages.count_documents({}),
        "reports": db.get_db().reports.count_documents({"status": {"$ne": "처리완료"}}),
    }
    summary = db.club_summary()
    ui.md(ui.stats([
        ("회원", f'{db_stats["members"]}', f'접속 {summary["active"]}'),
        ("이번 달", f'{logic.fmt_km(summary["total_month_km"])}km', f'{summary["run_count_month"]}회'),
        ("사진", f'{db_stats["photos"]}', f'톡 {db_stats["messages"]}'),
        ("미처리 신고", f'{db_stats["reports"]}', "확인 필요"),
    ], 4))
    st.write("")

    invite_on = db.invite_required()
    ui.md(f'<div class="sj-card"><div class="sj-row">'
          f'<span class="sj-chip {"coral" if invite_on else "volt"}">🔑 가입 방식</span>'
          f'<span style="font-weight:900;letter-spacing:.02em">'
          f'{"비공개(초대코드 필요)" if invite_on else "오픈 가입(누구나 바로)"}</span></div>'
          f'<div class="sj-muted" style="margin-top:6px">'
          f'{"신규 회원은 초대코드(대소문자 무관)를 입력해야 가입할 수 있어요." if invite_on else "초대코드 없이 누구나 가입할 수 있어요."} '
          f'코드 값은 Streamlit Secrets의 CLUB_INVITE_CODE에서 바꿉니다.</div></div>')
    with st.expander("🔑 초대코드 필수로 바꾸기 · 오픈 가입으로 되돌리기"):
        st.caption("RunEveryDay 기본값은 오픈 가입이에요. 지인끼리만 쓰고 싶을 때만 초대코드를 켜세요.")
        want_invite = st.toggle("초대코드가 있어야 가입 가능", value=invite_on, key="admin_invite_toggle")
        if st.button("가입 방식 저장", key="admin_invite_save", use_container_width=True):
            ok, msg = db.set_invite_required(want_invite)
            flash(msg, "success" if ok else "error")
            st.rerun()
        st.caption(f"현재 코드 · {db.invite_code()}")

    with st.expander("🏁 챌린지 목표 설정"):
        ch = db.get_challenge()
        with st.form("admin_challenge"):
            tgt = st.number_input("이번 달 합산 목표 (km)", min_value=10.0, max_value=100000.0,
                                  value=float(ch["target_km"]), step=10.0)
            if st.form_submit_button("목표 저장", use_container_width=True):
                db.set_challenge(tgt)
                flash(f"이번 달 목표를 {logic.fmt_km(tgt)}km로 설정했어요.")
                st.rerun()

    _features(user)
    _photo_storage()
    st.write("")

    labels = ["👥 회원", "🏃 기록", "🏆 전당", "💬 소통", "📅 일정·투표", "📢 공지·신고"]
    if st.session_state.pop("admin_section", None) == "hof":
        # 명예의 전당 화면의 '확인하러 가기'로 들어오면 전당 탭이 먼저 열리게 한다
        labels = ["🏆 전당"] + [x for x in labels if x != "🏆 전당"]
    by_label = dict(zip(labels, st.tabs(labels)))
    with by_label["👥 회원"]:
        _members(user)
    with by_label["🏃 기록"]:
        _runs(user)
    with by_label["🏆 전당"]:
        _hall_admin(user)
    with by_label["💬 소통"]:
        s1, s2, s3 = st.tabs(["💬 톡방", "🎋 대나무숲", "📸 갤러리"])
        with s1:
            _chat(user)
        with s2:
            _bamboo_admin(user)
        with s3:
            _gallery_admin(user)
    with by_label["📅 일정·투표"]:
        _events_admin(user)
        st.write("")
        _polls(user)
    with by_label["📢 공지·신고"]:
        _notices(user)
        st.write("")
        _reports(user)

    st.caption("데이터는 MongoDB Atlas의 sj_active DB에만 저장됩니다. 공개 저장소에 백업 JSON을 올리지 마세요.")
