# -*- coding: utf-8 -*-
"""SJ Active — 삼지전자 러닝 & 운동 동호회 웹앱 (Streamlit 단일 엔트리).

pages/ 폴더 대신 st.session_state["page"] 값으로 화면을 골라 그리는 SPA 구조다.
Streamlit Cloud에서 main file path = app.py 로 배포하면 된다.
"""
import datetime as dt

import streamlit as st
import streamlit.components.v1 as components  # noqa: F401  (확장용)

from utils import db, logic, session, ui
from utils.constants import APP_VERSION, DEPARTMENTS, SECURITY_QUESTIONS
from utils.flash import flash, show_flashes

st.set_page_config(page_title="SJ Active · 삼지전자 러닝 동호회", page_icon="🏃",
                   layout="centered", initial_sidebar_state="collapsed")

ui.apply_theme()


@st.cache_resource(show_spinner="SJ Active를 준비하고 있어요...")
def _boot():
    db.init_indexes()
    return True


def _auth_screen():
    show_flashes()
    just_logged_out = st.session_state.pop("_sj_suppress_expired_notice", False)
    if not just_logged_out and session.stored_token():
        st.info("이 기기의 이전 로그인 세션이 만료됐어요. 다시 로그인해주세요.")
    ui.md("""
<div style="text-align:center;padding:26px 0 8px">
  <div style="display:inline-flex;align-items:center;gap:9px">
    <span class="sj-dot"></span>
    <span style="font-weight:900;letter-spacing:.22em;font-size:22px">SJ ACTIVE</span>
  </div>
  <div class="sj-muted" style="margin-top:6px;letter-spacing:.04em">삼지전자 러닝 & 운동 동호회</div>
  <div style="margin-top:12px">
    <span class="sj-chip volt">🏃 러닝 기록</span>
    <span class="sj-chip cyan">⚔️ 라이벌</span>
    <span class="sj-chip gold">🎰 미션</span>
    <span class="sj-chip coral">🎖️ Lv.1~100</span>
  </div>
</div>""")

    tab_login, tab_signup, tab_forgot = st.tabs(["로그인", "회원가입", "비밀번호 찾기"])

    with tab_login:
        with st.form("login_form"):
            username = st.text_input("아이디", placeholder="예: hyomin")
            password = st.text_input("비밀번호", type="password")
            submitted = st.form_submit_button("로그인", type="primary", use_container_width=True)
        if submitted:
            locked = db.locked_minutes("login", username)
            if locked:
                st.error(f"로그인 시도가 너무 많아요. 약 {locked}분 후 다시 시도해주세요.")
            else:
                user = db.authenticate(username, password)
                if user:
                    row = db.get_user_row(user)
                    st.session_state["user"] = row
                    st.session_state["page"] = "home"
                    st.session_state["badge_checked_at"] = 0
                    session.start(row)  # 쿠키 세션 발급(새로고침해도 로그인 유지)
                    st.rerun()
                else:
                    left = db.locked_minutes("login", username)
                    if left:
                        st.error(f"로그인에 5번 실패해 {left}분 동안 잠겼어요. 잠시 후 다시 시도해주세요.")
                    else:
                        st.error("아이디 또는 비밀번호가 일치하지 않아요.")

    with tab_signup:
        st.caption("동호회 운영진에게 받은 초대코드가 필요해요.")
        with st.form("signup_form"):
            su_username = st.text_input("아이디", placeholder="영문·숫자 3자 이상", key="su_username")
            su_nickname = st.text_input("닉네임", placeholder="랭킹·톡방에 표시돼요 (16자 이내)", key="su_nickname")
            c1, c2 = st.columns(2)
            with c1:
                su_pw = st.text_input("비밀번호", type="password", key="su_pw")
            with c2:
                su_pw2 = st.text_input("비밀번호 확인", type="password", key="su_pw2")
            su_dept = st.selectbox("소속팀 / 부서", DEPARTMENTS + ["직접 입력"], key="su_dept")
            su_dept_custom = ""
            if su_dept == "직접 입력":
                su_dept_custom = st.text_input("부서 직접 입력", placeholder="예: 품질팀", key="su_dept_custom")
            su_code = st.text_input("초대코드", placeholder="운영진에게 받은 코드", key="su_code")
            su_q = st.selectbox("비밀번호 찾기 질문", SECURITY_QUESTIONS, key="su_q")
            su_a = st.text_input("질문 답변", placeholder="대소문자 구분 없이 확인해요", key="su_a")
            submitted2 = st.form_submit_button("회원가입", type="primary", use_container_width=True)
        if submitted2:
            if su_pw != su_pw2:
                st.error("비밀번호가 서로 달라요.")
            elif not su_a.strip():
                st.error("비밀번호 찾기 답변을 입력해주세요.")
            else:
                dept = (su_dept_custom.strip() or "기타") if su_dept == "직접 입력" else su_dept
                ok, msg = db.create_user(su_username, su_pw, su_nickname, dept, su_q, su_a, su_code)
                if ok:
                    user = db.authenticate(su_username, su_pw)
                    if user:
                        row = db.get_user_row(user)
                        st.session_state["user"] = row
                        st.session_state["page"] = "home"
                        session.start(row)
                        flash(f"{su_nickname}님, SJ Active에 오신 걸 환영해요! 🏃")
                        st.rerun()
                else:
                    st.error(msg)

    with tab_forgot:
        st.caption("아이디를 입력하면 가입할 때 설정한 보안 질문이 나와요.")
        f_username = st.text_input("아이디", key="f_username")
        question = db.get_security_question(f_username) if f_username.strip() else None
        if f_username.strip() and not question:
            st.info("보안 질문이 없거나 없는 계정이에요. 운영진에게 문의해주세요.")
        elif question:
            with st.form("forgot_form"):
                st.markdown(f"**Q. {question}**")
                answer = st.text_input("답변", key="f_answer")
                npw = st.text_input("새 비밀번호 (6자 이상)", type="password", key="f_npw")
                npw2 = st.text_input("새 비밀번호 확인", type="password", key="f_npw2")
                submitted3 = st.form_submit_button("비밀번호 재설정", use_container_width=True)
            if submitted3:
                if npw != npw2:
                    st.error("새 비밀번호가 서로 달라요.")
                else:
                    ok, msg = db.reset_password_with_security(f_username, answer, npw)
                    if ok:
                        session.clear()
                        st.success(msg)
                    else:
                        st.error(msg)

    ui.md("""
<div style="text-align:center;margin-top:22px" class="sj-muted">
  <span style="font-size:11px">동호회 전용 앱이에요 · 데이터는 MongoDB(sj_active)에만 저장됩니다</span>
</div>""")


NAV = [
    ("home", "🏠", "홈"),
    ("runs", "🏃", "러닝"),
    ("events", "📅", "일정"),
    ("chat", "💬", "톡방"),
    ("gallery", "📸", "갤러리"),
    ("plaza", "🎋", "광장"),
    ("club", "⚔️", "클럽"),
    ("my", "👤", "MY"),
]


def _nav(user: dict):
    current = st.session_state.get("page", "home")
    with st.container(key="mainnav"):
        cols = st.columns(len(NAV))
        for col, (key, icon, label) in zip(cols, NAV):
            with col:
                if st.button(f"{icon}\n{label}" if False else f"{icon} {label}",
                             key=f"nav_{key}", use_container_width=True,
                             type="primary" if current == key else "secondary"):
                    st.session_state["page"] = key
                    st.rerun()


def render_app(user: dict):
    page = st.session_state.get("page", "home")
    if page == "runs":
        from views import runs
        runs.render(user)
    elif page == "events":
        from views import events
        events.render(user)
    elif page == "chat":
        from views import chat
        chat.render(user)
    elif page == "gallery":
        from views import gallery
        gallery.render(user)
    elif page == "plaza":
        from views import plaza
        plaza.render(user)
    elif page == "club":
        from views import club
        club.render(user)
    elif page == "my":
        from views import my
        my.render(user)
    elif page == "admin":
        from views import admin
        admin.render(user)
    else:
        from views import home
        home.render(user)


def main():
    session.begin_run()
    try:
        _boot()
    except Exception as exc:
        st.error("데이터베이스에 연결하지 못했어요. Streamlit Secrets의 MONGO_URI / MONGO_DB_NAME 을 확인해주세요.")
        st.code(str(exc))
        st.stop()

    # 로그인/로그아웃 때 예약된 쿠키 쓰기를 이번 렌더에서 실제로 실행한다
    session.flush_pending()

    if not st.session_state.get("user"):
        # 쿠키 세션이 있으면 자동 로그인(새로고침·모바일 탭 전환 대응)
        if not session.restore():
            _auth_screen()
            return

    fresh = db.get_user_by_id(st.session_state["user"]["id"])
    if not fresh:
        # 탈퇴·삭제된 계정이면 세션도 정리
        session.end()
        _auth_screen()
        return
    user = db.get_user_row(fresh)
    st.session_state["user"] = user
    db.touch_presence(user)

    # 지난 주 라이벌 자동 정산 + 뱃지 자동 지급(5분에 한 번)
    if st.session_state.get("badge_checked_at", 0) < (dt.datetime.now().timestamp() - 300):
        try:
            db.settle_past_rivals()
            new_badges = db.evaluate_user_badges(user)
            st.session_state["badge_checked_at"] = dt.datetime.now().timestamp()
            if new_badges:
                names = ", ".join(f'{b["emoji"]} {b["name"]}' for b in new_badges[:3])
                flash(f"새 뱃지 획득! {names}" + (" 외" if len(new_badges) > 3 else ""))
        except Exception:
            pass

    prog = db.get_progress(user["id"])
    unread = db.praise_unread_count(user["id"])
    pending_rivals = db.pending_rival_requests(user["id"])
    ui.md(ui.appbar(user, prog, unread, len(pending_rivals)))
    if pending_rivals:
        names = ", ".join(str(p.get("a_name", "회원")) for p in pending_rivals[:3])
        more = " 외" if len(pending_rivals) > 3 else ""
        if st.button(f"🔔 라이벌 신청 {len(pending_rivals)}건 · {names}{more} — 수락하러 가기",
                     key="appbar_rival_go", type="primary", use_container_width=True):
            st.session_state["page"] = "club"
            st.session_state["club_section"] = "rival"
            st.rerun()
    _nav(user)
    show_flashes()

    try:
        render_app(user)
    except Exception as exc:
        st.error("화면을 그리는 중 문제가 생겼어요. 새로고침 해보시고, 계속되면 운영진에게 알려주세요.")
        with st.expander("오류 상세"):
            st.code(f"{type(exc).__name__}: {exc}")

    ui.md(f"""
<div style="text-align:center;margin-top:26px;color:#5E6C72;font-size:10.5px">
  SJ ACTIVE · 삼지전자 러닝 & 운동 동호회 · made for runners 🏃 · v{APP_VERSION}
</div>""")


main()
