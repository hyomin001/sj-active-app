# -*- coding: utf-8 -*-
"""대나무숲(익명 게시판) & 비밀 칭찬 쪽지."""
import streamlit as st

from utils import db, logic, ui
from utils.flash import flash


def _bamboo(user: dict):
    ui.md(ui.section("🎋 대나무숲", "다른 회원에게는 작성자가 보이지 않아요"))
    with st.form("bamboo_form", clear_on_submit=True):
        text = st.text_area("하고 싶은 말", placeholder="익명으로 편하게 남겨보세요. 서로 존중하는 말로!",
                            height=90, max_chars=600)
        if st.form_submit_button("익명으로 남기기 (+10 EXP)", type="primary", use_container_width=True):
            with st.spinner("글을 남기고 있어요..."):
                ok, msg = db.add_bamboo(user, text)
                if ok:
                    db.evaluate_user_badges(user)
            flash(msg, "success" if ok else "error")
            if ok:
                st.rerun()

    posts = db.list_bamboo(limit=40)
    if not posts:
        ui.md(ui.empty("🎋", "아직 글이 없어요. 첫 번째 이야기를 남겨보세요!"))
        return
    for p in posts:
        pid = str(p["_id"])
        likes = p.get("likes", [])
        comments = p.get("comments", [])
        liked = user["id"] in likes
        ui.md(f"""
<div class="sj-post">
  <div class="sj-row">
    <span class="an">🎋 {ui.esc(p.get('alias','익명'))}</span>
    <span class="sj-muted" style="font-size:10.5px">{p['created_at'].strftime('%m/%d %H:%M')}</span>
  </div>
  <div class="body">{ui.esc_br(p['text'])}</div>
  <div class="foot">❤️ {len(likes)} · 💬 {len(comments)}</div>
</div>""")
        c1, c2 = st.columns([1, 1])
        with c1:
            if st.button(f'{"❤️ 좋아요" if not liked else "💔 취소"} {len(likes)}', key=f"blike_{pid}",
                         use_container_width=True):
                db.toggle_bamboo_like(pid, user["id"])
                st.rerun()
        with c2:
            if st.button(f"💬 댓글 {len(comments)}", key=f"bcmt_{pid}", use_container_width=True):
                st.session_state[f"bshow_{pid}"] = not st.session_state.get(f"bshow_{pid}", False)
                st.rerun()
        if st.session_state.get(f"bshow_{pid}"):
            for c in comments:
                cid = str(c.get("_id"))
                if c.get("user_id") == user["id"] or user.get("is_admin"):
                    cc1, cc2 = st.columns([4, 1])
                    with cc1:
                        ui.md(f'<div class="sj-comment"><b>{ui.esc(c["nickname"])}</b> {ui.esc(c["text"])}</div>')
                    with cc2:
                        if st.button("삭제", key=f"bcdel_{pid}_{cid}", use_container_width=True):
                            ok, msg = db.delete_bamboo_comment(pid, cid, user)
                            flash(msg, "success" if ok else "error")
                            st.rerun()
                else:
                    ui.md(f'<div class="sj-comment"><b>{ui.esc(c["nickname"])}</b> {ui.esc(c["text"])}</div>')
            with st.form(f"bcmt_form_{pid}", clear_on_submit=True):
                txt = st.text_input("익명 댓글", placeholder="익명으로 댓글 남기기",
                                    label_visibility="collapsed")
                anon = st.checkbox("익명으로 달기", value=True)
                if st.form_submit_button("댓글 등록", use_container_width=True) and txt.strip():
                    ok, msg = db.add_bamboo_comment(pid, user, txt, anonymous=anon)
                    if not ok:
                        flash(msg, "error")
                    st.rerun()
        if p.get("author_id") == user["id"] or user.get("is_admin"):
            label = "🗑 글 삭제" if p.get("author_id") == user["id"] else "🗑 글 삭제 (관리자)"
            if st.button(label, key=f"bdel_{pid}", use_container_width=True):
                ok, msg = db.delete_bamboo(pid, user)
                flash(msg, "success" if ok else "error")
                st.rerun()
        st.write("")
    st.caption("글·댓글에는 익명 별칭만 보입니다. 다만 운영자(DB 접근 권한자)는 기술적으로 작성자를 확인할 수 있어요.")


def _praise(user: dict):
    unread = db.praise_unread_count(user["id"])
    ui.md(ui.section("💌 비밀 칭찬 쪽지", "화면에는 보낸 사람이 표시되지 않아요",
                           right=f'<span class="sj-chip coral">받은 쪽지 {unread}</span>'))

    members = [u for u in db.member_directory() if str(u["_id"]) != user["id"]]
    if members:
        labels = {f'{u["nickname"]} · {u.get("department","")}': str(u["_id"]) for u in members}
        with st.form("praise_form", clear_on_submit=True):
            target = st.selectbox("누구에게", list(labels.keys()))
            text = st.text_area("칭찬 한마디", placeholder="예: 오늘 페이스 미쳤어요! 같이 뛰어서 즐거웠어요 🙌",
                                height=80, max_chars=300)
            if st.form_submit_button("💌 익명으로 보내기 (+15 EXP)", type="primary",
                                     use_container_width=True):
                with st.spinner("칭찬 쪽지를 보내고 있어요..."):
                    ok, msg = db.send_praise(user, labels[target], text)
                    if ok:
                        db.evaluate_user_badges(user)
                flash(msg, "success" if ok else "error")
                if ok:
                    st.rerun()
    else:
        st.info("아직 다른 러너가 없어요. 함께 뛸 친구를 초대해보세요!")

    inbox = db.praise_inbox(user["id"], limit=50)
    ui.md(ui.section("📬 내가 받은 칭찬", f"총 {len(inbox)}통"))
    if not inbox:
        ui.md(ui.empty("💌", "아직 받은 칭찬이 없어요. 먼저 다른 러너를 칭찬해보면 어떨까요?"))
    else:
        if st.button("모두 읽음 처리", key="praise_read", use_container_width=True):
            db.mark_praise_read(user["id"])
            st.rerun()
        for p in inbox:
            new = p.get("read_at") is None
            ui.md(f"""
<div class="sj-post" style="border-color:{'rgba(255,107,107,.35)' if new else 'rgba(255,255,255,.08)'}">
  <div class="sj-row">
    <span class="an">💌 익명의 칭찬</span>
    <span class="sj-muted" style="font-size:10.5px">{p['created_at'].strftime('%m/%d')} {'· NEW' if new else ''}</span>
  </div>
  <div class="body">{ui.esc_br(p['text'])}</div>
</div>""")
    st.caption(f"내가 보낸 칭찬 {db.praise_sent_count(user['id'])}통 · 받은 칭찬은 뱃지 '인싸 러너'에 반영돼요.")


def render(user: dict):
    ui.md(ui.hero("PLAZA", "광장", "익명 대나무숲과 비밀 칭찬으로 서로를 응원해요",
                        right=f'<span class="sj-chip cyan">🎋 다른 회원에게는 익명</span>'))
    t1, t2 = st.tabs(["🎋 대나무숲", "💌 비밀 칭찬"])
    with t1:
        _bamboo(user)
    with t2:
        _praise(user)
