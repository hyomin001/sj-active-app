# -*- coding: utf-8 -*-
"""활동 사진 갤러리: 업로드(자동 리사이즈/압축) · 모임 태그 필터 · 좋아요 · 댓글 · 신고."""
import datetime as dt

import streamlit as st

from utils import db, logic, ui
from utils.flash import flash


def _upload_form(user: dict):
    tags = db.photo_tags() + ["정기모임", "번개", "자유런"]
    tag_opts = ["태그 없음"] + sorted(set(tags))
    with st.form("photo_form", clear_on_submit=True):
        file = st.file_uploader("사진 선택 (JPG · PNG · WEBP)", type=["jpg", "jpeg", "png", "webp"])
        caption = st.text_input("한 줄 설명", placeholder="예: 광교호수공원 아침런! 날씨 미쳤다", max_chars=120)
        c1, c2 = st.columns(2)
        with c1:
            tag = st.selectbox("모임 태그", tag_opts)
        with c2:
            date_str = st.date_input("날짜", value=logic.now_kst().date(), format="YYYY-MM-DD")
        submitted = st.form_submit_button("📸 갤러리에 올리기 (+25 EXP)", type="primary",
                                          use_container_width=True)
    if not submitted:
        return
    if not file:
        flash("사진을 선택해주세요.", "error")
        return
    with st.spinner("사진을 올리고 있어요..."):
        ok, msg, _ = db.add_photo(user, file.read(), caption,
                                  "" if tag == "태그 없음" else tag, date_str.strftime("%Y-%m-%d"))
        if ok:
            db.evaluate_user_badges(user)
    flash(msg, "success" if ok else "error")
    if ok:
        st.rerun()


def _photo_card(p: dict, user: dict):
    pid = str(p["_id"])
    likes = p.get("likes", [])
    comments = p.get("comments", [])
    with st.container(border=True):
        data = db.photo_bytes(pid)
        if data:
            st.image(data, use_container_width=True)
        if p.get("caption"):
            ui.md(f'<div style="font-weight:800;font-size:13.5px">{ui.esc(p["caption"])}</div>')
        st.caption(f'{p.get("meet_tag") or "자유"} · {p["date"][5:]} · {p["nickname"]} '
                   f'({p.get("department","")})')
        c1, c2 = st.columns(2)
        with c1:
            liked = user["id"] in likes
            if st.button(f'{"❤️" if liked else "🤍"} {len(likes)}', key=f"like_{pid}",
                         use_container_width=True):
                db.toggle_photo_like(pid, user["id"])
                st.rerun()
        with c2:
            if st.button(f"💬 {len(comments)}", key=f"cmt_toggle_{pid}", use_container_width=True):
                st.session_state[f"show_cmt_{pid}"] = not st.session_state.get(f"show_cmt_{pid}", False)
                st.rerun()
        if user.get("is_admin"):
            pinned = bool(p.get("pinned"))
            if st.button(("📌 고정 해제" if pinned else "📌 사진 고정"), key=f"pin_{pid}",
                         use_container_width=True):
                ok, msg = db.set_photo_pinned(pid, user, not pinned)
                flash(msg, "success" if ok else "error")
                st.rerun()
        if p["user_id"] == user["id"] or user.get("is_admin"):
            label = "🗑 내 사진 삭제" if p["user_id"] == user["id"] else "🗑 사진 삭제 (관리자)"
            if st.button(label, key=f"delphoto_{pid}", use_container_width=True):
                with st.spinner("사진을 삭제하고 있어요..."):
                    ok, msg = db.delete_photo(pid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()

        if st.session_state.get(f"show_cmt_{pid}"):
            for c in comments:
                cid = str(c.get("_id"))
                if c.get("user_id") == user["id"] or user.get("is_admin"):
                    cc1, cc2 = st.columns([4, 1])
                    with cc1:
                        ui.md(f'<div class="sj-comment"><b>{ui.esc(c["nickname"])}</b> {ui.esc(c["text"])}</div>')
                    with cc2:
                        if st.button("삭제", key=f"pcdel_{pid}_{cid}", use_container_width=True):
                            ok, msg = db.delete_photo_comment(pid, cid, user)
                            flash(msg, "success" if ok else "error")
                            st.rerun()
                else:
                    ui.md(f'<div class="sj-comment"><b>{ui.esc(c["nickname"])}</b> {ui.esc(c["text"])}</div>')
            with st.form(f"cmt_{pid}", clear_on_submit=True):
                txt = st.text_input("댓글", placeholder="따뜻한 한마디", label_visibility="collapsed")
                if st.form_submit_button("댓글 등록", use_container_width=True) and txt.strip():
                    ok, msg = db.add_photo_comment(pid, user, txt)
                    if not ok:
                        flash(msg, "error")
                    st.rerun()
            with st.expander("🚨 신고"):
                reason = st.text_input("신고 사유", key=f"reason_{pid}")
                if st.button("신고 접수", key=f"report_{pid}"):
                    ok, msg = db.add_report(user, "photo", pid, reason)
                    flash(msg, "success")
                    st.rerun()


def render(user: dict):
    tags = ["전체"] + db.photo_tags()

    ui.md(ui.hero("PHOTO WALL", "활동 사진 갤러리", "정모·번개 사진을 올리고 함께한 순간을 남겨요",
                        right=f'<span class="sj-chip volt">📸 {db.get_db().photos.count_documents({})}장</span>'))

    with st.expander("📸 사진 올리기", expanded=False):
        _upload_form(user)
        st.caption("업로드 시 최대 1080px로 줄이고 JPEG 품질 75로 압축해 용량을 아껴요.")

    all_photos = db.list_photos(limit=300)
    c1, c2, c3 = st.columns(3)
    with c1:
        tag = st.selectbox("모임 태그", tags, key="gal_tag")
    with c2:
        months = ["전체"] + sorted({p["date"][:7] for p in all_photos}, reverse=True)
        month = st.selectbox("월", months, key="gal_month")
    with c3:
        dates = ["전체"] + sorted({p["date"] for p in all_photos}, reverse=True)
        date_pick = st.selectbox("날짜", dates, key="gal_date",
                                 format_func=lambda d: d if d == "전체" else d[5:])

    photos = db.list_photos("" if tag == "전체" else tag,
                            "" if month == "전체" else month,
                            "" if date_pick == "전체" else date_pick, limit=60)
    if not photos:
        ui.md(ui.empty_action("🖼️", "조건에 맞는 사진이 없어요.",
                              "위 [📸 사진 올리기]를 열어 첫 사진을 올려보세요. 정모·번개 사진이 모이면 추억이 쌓여요."))
        return

    cols = st.columns(2)
    for i, p in enumerate(photos):
        with cols[i % 2]:
            _photo_card(p, user)
