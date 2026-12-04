# -*- coding: utf-8 -*-
"""관리자 페이지: 회원 관리, 공지, 신고/게시글 관리, 일정 관리, 초대코드 확인."""
import streamlit as st

from utils import db, logic, ui
from utils.constants import DEFAULT_INVITE_CODE, DEPARTMENTS
from utils.flash import flash


def _members():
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
                    db.delete_user(str(u["_id"]))
                    flash(f'{u["nickname"]} 회원을 삭제했어요.')
                    st.rerun()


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
                res = db.cleanup_photos(keep_likes=int(keep_likes))
                flash(f'{res["deleted"]}장 정리 · {res["freed_bytes"] / 1024 / 1024:.1f}MB 확보')
                st.rerun()
        preview = st.session_state.get("clean_preview")
        if preview:
            st.caption(f'정리 대상 {preview["deleted"]}장 · {preview["freed_bytes"] / 1024 / 1024:.1f}MB '
                       f'· 보존 {preview["skipped"]}장')


def _features(user: dict):
    """랭킹·라이벌·레이스 표시 ON/OFF (기본값 ON)."""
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
</div>""")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("🗑 게시글 삭제", key=f"rdel_{r['_id']}", use_container_width=True):
                if r["target_type"] == "photo":
                    db.get_db().photos.delete_one({"_id": db._oid(r["target_id"])})
                else:
                    db.get_db().bamboo.delete_one({"_id": db._oid(r["target_id"])})
                db.resolve_report(str(r["_id"]))
                flash("게시글을 삭제하고 신고를 처리완료로 바꿨어요.")
                st.rerun()
        with c2:
            if r.get("status") != "처리완료":
                if st.button("✅ 처리완료", key=f"rres_{r['_id']}", use_container_width=True):
                    db.resolve_report(str(r["_id"]))
                    st.rerun()


def _events_admin(user: dict):
    events = db.list_events(limit=60)
    ui.md(ui.section("📅 일정 관리", f"{len(events)}건"))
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


def render(user: dict):
    if not user.get("is_admin"):
        st.error("관리자만 접근할 수 있는 페이지예요.")
        return
    ui.md(ui.hero("ADMIN", "관리자 페이지", "회원 · 공지 · 신고 · 일정을 관리합니다",
                        right='<span class="sj-chip coral">운영진 전용</span>'))

    if db.invite_code().strip().upper() == DEFAULT_INVITE_CODE.strip().upper():
        st.warning("초대코드가 기본값 그대로예요. Streamlit Secrets의 CLUB_INVITE_CODE를 동호회 전용 코드로 바꿔주세요. "
                   "기본값을 아는 사람은 누구나 가입할 수 있어요.")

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

    ui.md(f'<div class="sj-card"><div class="sj-row"><span class="sj-chip cyan">🔑 초대코드</span>'
                f'<span style="font-weight:900;letter-spacing:.12em">{ui.esc(db.invite_code())}</span></div>'
                f'<div class="sj-muted" style="margin-top:6px">신규 회원은 이 코드(대소문자 무관)를 입력해야 가입할 수 있어요. '
                f'변경은 Streamlit Secrets의 CLUB_INVITE_CODE에서.</div></div>')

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

    t1, t2, t3, t4 = st.tabs(["👥 회원", "📢 공지", "🚨 신고", "📅 일정"])
    with t1:
        _members()
    with t2:
        _notices(user)
    with t3:
        _reports(user)
    with t4:
        _events_admin(user)

    st.caption("데이터는 MongoDB Atlas의 sj_active DB에만 저장됩니다. 공개 저장소에 백업 JSON을 올리지 마세요.")
