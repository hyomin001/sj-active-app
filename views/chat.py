# -*- coding: utf-8 -*-
"""동호회 톡방: 전체톡 / 번개모집톡 (카톡 스타일 말풍선 + 자동 새로고침)."""
import streamlit as st

from utils import db, logic, ui
from utils.constants import CHAT_ROOMS
from utils.flash import flash


def _level_label(uid: str, users: dict) -> str:
    info = users.get(uid)
    if not info:
        return ""
    lv = logic.level_info(info.get("exp", 0))["level"]
    return f'<span class="sj-lv" style="font-size:9px;padding:1px 5px">Lv.{lv}</span>'


def _messages_html(msgs: list, uid: str) -> str:
    if not msgs:
        return ui.empty("💬", "아직 대화가 없어요. 첫 메시지를 남겨보세요!")
    umap = db.users_map([m["user_id"] for m in msgs])
    parts, last_date = [], None
    for m in msgs:
        d = m["created_at"].strftime("%Y-%m-%d")
        if d != last_date:
            label = "오늘" if d == logic.today_kst() else d[5:].replace("-", "/")
            parts.append(f'<div class="sj-sys" style="background:rgba(255,255,255,.04);border-color:rgba(255,255,255,.08);color:#7D8C92">{label}</div>')
            last_date = d
        parts.append(ui.chat_bubble(m, m["user_id"] == uid, _level_label(m["user_id"], umap)))
    return f'<div class="sj-chat">{"".join(parts)}</div>'


def _room(room: str, user: dict):
    st.caption("5초마다 자동 새로고침돼요 · 새 메시지는 아래에 쌓입니다")

    # 톡방 메시지는 실시간이 중요해 캐시하지 않는다. 대신 한 번만 읽어 화면·관리 목록에 함께 쓴다.
    msgs = db.list_messages(room, 100)
    recent = msgs[-60:]

    def draw():
        ui.md(_messages_html(recent, user["id"]))

    # 메시지 영역만 fragment로 자동 갱신(입력 중인 글자가 지워지지 않도록 입력창은 밖에 둔다)
    if hasattr(st, "fragment"):
        @st.fragment(run_every="5s")
        def _auto():
            draw()
        _auto()
    else:
        draw()

    c1, c2 = st.columns([1, 3])
    with c1:
        if st.button("🔄 새로고침", key=f"refresh_{room}", use_container_width=True):
            st.rerun()
    with c2:
        with st.form(f"chat_form_{room}", clear_on_submit=True):
            text = st.text_input("메시지", placeholder="메시지를 입력하고 Enter",
                                 label_visibility="collapsed")
            sent = st.form_submit_button("보내기", use_container_width=True, type="primary")
        if sent and text.strip():
            with st.spinner("메시지를 보내고 있어요..."):
                ok, msg = db.send_message(room, user, text)
            if not ok:
                flash(msg, "error")
            st.rerun()

    with st.expander("🗑 내 메시지 관리"):
        mine = [m for m in msgs if m["user_id"] == user["id"]][-10:][::-1]
        if not mine:
            st.caption("삭제할 내 메시지가 없어요.")
        else:
            labels = {f'{m["created_at"].strftime("%m/%d %H:%M")} · {m["text"][:24]}': m for m in mine}
            pick = st.selectbox("메시지 선택", list(labels.keys()), key=f"delpick_{room}")
            if st.button("선택한 메시지 삭제", key=f"delmsg_{room}"):
                with st.spinner("메시지를 삭제하고 있어요..."):
                    ok, msg = db.delete_message(str(labels[pick]["_id"]), user)
                flash(msg, "success" if ok else "error")
                st.rerun()

    if user.get("is_admin"):
        with st.expander("🛠 관리자 · 메시지 삭제"):
            st.caption("관리자는 모든 회원의 메시지를 삭제할 수 있어요. "
                       "삭제하면 그 메시지로 받은 EXP·포인트도 함께 회수됩니다.")
            room_msgs = list(reversed(msgs))
            if not room_msgs:
                st.caption("이 톡방에 삭제할 메시지가 없어요.")
            else:
                options = []
                for m in room_msgs:
                    when = m["created_at"].strftime("%m/%d %H:%M") if m.get("created_at") else ""
                    body = (m.get("text") or "").replace("\n", " ")[:24]
                    options.append(f'{when} · {m.get("nickname","")} · {body}')
                pick = st.selectbox("메시지 선택", range(len(room_msgs)),
                                    format_func=lambda i: options[i], key=f"adm_pick_{room}")
                if st.button("선택한 메시지 삭제", key=f"adm_delmsg_{room}", type="primary",
                             use_container_width=True):
                    ok, msg = db.delete_message(str(room_msgs[pick]["_id"]), user)
                    flash(msg, "success" if ok else "error")
                    st.rerun()


def render(user: dict):
    ui.md(ui.hero("CLUB CHAT", "동호회 톡방", "전체톡에서 수다, 번개모집톡에서 러닝 약속 잡기",
                        right=f'<span class="sj-chip volt">🟢 {db.active_user_count()}명 접속 중</span>'))
    t1, t2 = st.tabs(["💬 전체톡", "⚡ 번개모집톡"])
    with t1:
        _room(CHAT_ROOMS[0], user)
    with t2:
        _room(CHAT_ROOMS[1], user)
