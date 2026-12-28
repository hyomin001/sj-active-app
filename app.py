# -*- coding: utf-8 -*-
"""RunEveryDay — 누구나 함께 뛰는 오픈 러닝 플랫폼 (Streamlit 단일 엔트리).

pages/ 폴더 대신 st.session_state["page"] 값으로 화면을 골라 그리는 SPA 구조다.
Streamlit Cloud에서 main file path = app.py 로 배포하면 된다.
"""
import datetime as dt
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components  # noqa: F401  (확장용)

from utils import db, logic, session, ui, liverun
from utils import diag
from utils.constants import (APP_NAME, APP_TAGLINE, APP_VERSION, APP_INSTALL_URL,
                             region_choices, SECURITY_QUESTIONS)
from utils.flash import flash, show_flashes

# v3.3.1 — 브라우저 탭 파비콘도 RunEveryDay 앱 아이콘으로(주소창·홈 화면 추가 시 같은 아이콘)
_APP_ICON = Path(__file__).resolve().parent / "assets" / "icon-192.png"
st.set_page_config(page_title="RunEveryDay · 오픈 러닝 플랫폼",
                   page_icon=str(_APP_ICON) if _APP_ICON.exists() else "🏃",
                   layout="centered", initial_sidebar_state="collapsed")

ui.apply_theme()


@st.cache_resource(show_spinner="RunEveryDay를 준비하고 있어요...")
def _boot():
    db.init_indexes()
    return True


def _presence_counts() -> tuple[int, int]:
    """헤더·로그인 화면의 '가입 N명 · 지금 M명 접속'. DB가 혼들려도 화면은 그대로 뜨게 0으로 넘긴다."""
    try:
        return db.total_user_count(), db.active_user_count()
    except Exception:
        return 0, 0


def _auth_screen():
    show_flashes()
    just_logged_out = st.session_state.pop("_sj_suppress_expired_notice", False)
    # 쿠키는 있었는데 DB에 유효한 세션이 없었다면(만료·로그아웃·비밀번호 변경) 안내.
    # (예전에는 여기서 session.stored_token()을 또 불러 첫 런의 쿠키 읽기 횟수를 낭비했다)
    stale = session.pop_stale_token()
    if not just_logged_out and stale:
        st.info("이 기기의 이전 로그인 세션이 만료됐어요. 다시 로그인해주세요.")
    # 첫 방문자도 활성도를 바로 볼 수 있게 로그인 전 화면 상단에도 접속자 배지를 보여준다
    auth_total, auth_active = _presence_counts()
    auth_live = ui.presence_badge(auth_total, auth_active)
    ui.md(f"""
<div style="text-align:center;padding:26px 0 8px">
  <div style="display:inline-flex;align-items:center;gap:9px">
    <span class="sj-dot"></span>
    <span style="font-weight:900;letter-spacing:.22em;font-size:22px">RUNEVERYDAY</span>
  </div>
  <div class="sj-muted" style="margin-top:6px;letter-spacing:.04em">{APP_TAGLINE}</div>
  <div style="margin-top:12px">
    <span class="sj-chip volt">🤖 AI 코치</span>
    <span class="sj-chip cyan">🗺️ 코스 지도</span>
    <span class="sj-chip gold">🏁 오픈 레이스</span>
    <span class="sj-chip coral">🎖️ Lv.1~100</span>
  </div>
  <div style="margin-top:10px">{auth_live}</div>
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
                with st.spinner("로그인 정보를 확인하고 있어요..."):
                    user = db.authenticate(username, password)
                    row = db.get_user_row(user) if user else None
                if user and row:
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
        _invite_on = db.invite_required()
        st.caption("초대코드 없이 바로 가입할 수 있어요. 함께 뛸 이름만 정하면 끝!" if not _invite_on
                   else "지금은 초대코드가 필요한 비공개 모드예요. 운영진에게 코드를 받아 주세요.")
        with st.form("signup_form"):
            su_username = st.text_input("아이디", placeholder="영문·숫자 3자 이상", key="su_username")
            su_nickname = st.text_input("닉네임", placeholder="피드·랭킹에 표시돼요 (16자 이내)", key="su_nickname")
            c1, c2 = st.columns(2)
            with c1:
                su_pw = st.text_input("비밀번호", type="password", key="su_pw")
            with c2:
                su_pw2 = st.text_input("비밀번호 확인", type="password", key="su_pw2")
            su_dept = st.selectbox("지역 (시·도) / 크루", region_choices(), key="su_dept",
                                   help="서울·경기·부산… 전국 시·도에서 고르면 지역별 코스·레이스에서 함께 보여요. "
                                        "예전 크루 이름도 그대로 고를 수 있고, 목록에 없으면 '직접 입력'을 골라 주세요.")
            su_dept_custom = ""
            if su_dept == "직접 입력":
                su_dept_custom = st.text_input("지역 직접 입력", placeholder="예: 화성시 매교동", key="su_dept_custom")
            su_code = st.text_input("초대코드 (선택)", placeholder="비공개 모드일 때만 필요해요", key="su_code") if _invite_on else ""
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
                with st.spinner("회원가입을 처리하고 있어요..."):
                    ok, msg = db.create_user(su_username, su_pw, su_nickname, dept, su_q, su_a, su_code)
                    user = db.authenticate(su_username, su_pw) if ok else None
                    row = db.get_user_row(user) if user else None
                if ok:
                    if row:
                        st.session_state["user"] = row
                        st.session_state["page"] = "home"
                        session.start(row)
                        flash(f"{su_nickname}님, RunEveryDay에 오신 걸 환영해요! 🏃")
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
                    with st.spinner("비밀번호를 다시 설정하고 있어요..."):
                        ok, msg = db.reset_password_with_security(f_username, answer, npw)
                    if ok:
                        session.clear()
                        st.success(msg)
                    else:
                        st.error(msg)

    ui.md(f"""
<div style="text-align:center;margin-top:22px" class="sj-muted">
  <span style="font-size:11px">{APP_NAME} · {APP_TAGLINE} · 데이터는 MongoDB(sj_active)에만 저장됩니다</span>
</div>""")
    with st.expander("❓ 처음 오셨나요? 로그인 · 회원가입 안내"):
        st.markdown("""
- **누구나 가입할 수 있어요.** 초대코드는 기본으로 필요 없어요(운영진이 비공개 모드로 바꾸면 필요).
- **회원가입** 탭에서 아이디·닉네임·비밀번호와 지역/크루를 정하면 바로 시작돼요.
- 비밀번호를 잊었다면 **비밀번호 찾기** 탭에서 가입할 때 고른 보안 질문에 답하면 돼요.
- 로그인하면 화면 위에 **❓도움말** 버튼이 있어요. AI 코치·코스 지도·오픈 레이스까지 한 번에 볼 수 있어요.
""")
    _install_guide("📲 홈 화면에 앱으로 설치 · 친구에게 공유")


def _install_guide(label: str = "📲 앱 설치 · 친구에게 공유") -> None:
    """v3.3.1 — 폰 홈 화면 앱(PWA) 설치·친구 공유 안내(접어 둔 상태, 방해되지 않게).

    펼치면 설치 카드(갤럭시·아이폰 2줄 안내 + 페이지 링크)와 친구에게 보낼 주소의
    복사용 코드 블록(Streamlit 코드 블록의 복사 버튼으로 링크 복사)이 나온다.
    """
    with st.expander(label):
        ui.md(ui.install_card())
        st.caption("🔗 친구에게 보낼 링크 · 오른쪽 위 복사 버튼을 누르면 그대로 복사돼요")
        st.code(APP_INSTALL_URL, language=None)


NAV = [
    ("home", "🏠", "홈"),
    ("runs", "🏃", "러닝"),
    ("courses", "🗺️", "코스"),
    ("coach", "🤖", "AI 코치"),
    ("events", "📅", "일정"),
    ("hall", "🏆", "명예전당"),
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
                    if key == "runs":
                        # v3.2.5 — 하단 내비 '🏃 러닝'은 ⚡ 피드 탭으로 열린다
                        st.session_state["runs_open_tab"] = "feed"
                        st.session_state.pop("preset_course", None)
                    st.session_state["page"] = key
                    st.rerun()


def render_app(user: dict):
    page = st.session_state.get("page", "home")
    if page == "runs":
        from views import runs
        runs.render(user)
    elif page == "courses":
        from views import courses
        courses.render(user)
    elif page == "coach":
        from views import coach as coach_view
        coach_view.render(user)
    elif page == "events":
        from views import events
        events.render(user)
    elif page == "hall":
        from views import hall
        hall.render(user)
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
    if diag.enabled():
        diag.render()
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

    # ---- 실시간 측정을 마치고 URL에 결과를 싣고 돌아온 경우: 페이지와 무관하게 먼저 저장 ----
    try:
        liverun.handle_return(user)
    except Exception:
        pass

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

    prog = db.get_progress(user["id"], fresh)
    unread = db.praise_unread_count(user["id"])
    pending_rivals = db.pending_rival_requests(user["id"])
    # touch_presence는 바로 위에서 이미 했으므로 '지금 M명'에 본인도 포함된다
    total_users, active_users = _presence_counts()
    ui.md(ui.appbar(user, prog, unread, len(pending_rivals),
                    total_users=total_users, active_users=active_users))
    if pending_rivals:
        names = ", ".join(str(p.get("a_name", "회원")) for p in pending_rivals[:3])
        more = " 외" if len(pending_rivals) > 3 else ""
        if st.button(f"🔔 라이벌 신청 {len(pending_rivals)}건 · {names}{more} — 수락하러 가기",
                     key="appbar_rival_go", type="primary", use_container_width=True):
            st.session_state["page"] = "club"
            st.session_state["club_section"] = "rival"
            st.rerun()

    # ---- 상단 대회 D-day 롤링 공지(예정 대회가 있으면 어느 화면에서나 자동 노출) ----
    try:
        upcoming_marathons = db.upcoming_marathons(limit=6)
    except Exception:
        upcoming_marathons = []
    if upcoming_marathons:
        ui.md(ui.dday_ticker([logic.marathon_line(m) for m in upcoming_marathons]))

    # ---- 도움말 · ⚡ 피드 · 대회 일정 바로가기 (처음 온 동료도 바로 쓸 수 있게 항상 보이는 버튼) ----
    # v3.2.5 — ‘⚡ 피드’ 바로가기를 맨 앞에 두어 어느 화면에서든한 번에 러닝 피드로 갈 수 있게
    help_open = bool(st.session_state.get("help_open"))
    cur_page = st.session_state.get("page", "home")
    hc1, hc2, hc3 = st.columns(3)
    with hc1:
        if st.button("⚡ 피드", key="top_feed_go", use_container_width=True,
                     type="primary" if cur_page == "runs" else "secondary",
                     help="다른 러너들의 최근 러닝 기록을 보고 🔥응원 · 댓글을 남겨요"):
            st.session_state["runs_open_tab"] = "feed"
            st.session_state.pop("preset_course", None)
            st.session_state["page"] = "runs"
            st.rerun()
    with hc2:
        if st.button("🏁 대회 일정", key="top_marathon_go", use_container_width=True):
            st.session_state["page"] = "events"
            st.rerun()
    with hc3:
        if st.button("✕ 도움말 닫기" if help_open else "❓ 도움말", key="help_toggle",
                     use_container_width=True, type="secondary"):
            st.session_state["help_open"] = not help_open
            st.rerun()

    if help_open:
        ui.md(ui.help_guide())
        go1, go2 = st.columns(2)
        with go1:
            if st.button("🏃 러닝 기록하러 가기", key="help_go_runs", use_container_width=True):
                st.session_state["help_open"] = False
                st.session_state["runs_open_tab"] = "record"
                st.session_state["page"] = "runs"
                st.rerun()
            if st.button("🤖 AI 코치 보기", key="help_go_coach", use_container_width=True):
                st.session_state["help_open"] = False
                st.session_state["page"] = "coach"
                st.rerun()
            if st.button("⚔️ 라이벌 찾기", key="help_go_rival", use_container_width=True):
                st.session_state["help_open"] = False
                st.session_state["page"] = "club"
                st.session_state["club_section"] = "rival"
                st.rerun()
        with go2:
            if st.button("🗺️ 코스 지도 보기", key="help_go_courses", use_container_width=True):
                st.session_state["help_open"] = False
                st.session_state["page"] = "courses"
                st.rerun()
            if st.button("📅 일정 · 대회 보기", key="help_go_events", use_container_width=True):
                st.session_state["help_open"] = False
                st.session_state["page"] = "events"
                st.rerun()
            if st.button("💬 톡방 가기", key="help_go_chat", use_container_width=True):
                st.session_state["help_open"] = False
                st.session_state["page"] = "chat"
                st.rerun()

    # ---- 첫 로그인 웰컴 배너(닫으면 다시 보지 않음) ----
    if st.session_state.get("page", "home") == "home" and not db.help_seen(user["id"], fresh):
        ui.md(ui.welcome_banner())
        wc1, wc2 = st.columns([1.3, 1])
        with wc1:
            if st.button("👀 도움말 보기", key="welcome_help", type="primary", use_container_width=True):
                db.mark_help_seen(user["id"])
                st.session_state["help_open"] = True
                st.rerun()
        with wc2:
            if st.button("닫기", key="welcome_close", use_container_width=True):
                db.mark_help_seen(user["id"])
                st.rerun()

    _nav(user)
    show_flashes()

    try:
        render_app(user)
    except Exception as exc:
        st.error("화면을 그리는 중 문제가 생겼어요. 새로고침 해보시고, 계속되면 운영진에게 알려주세요.")
        with st.expander("오류 상세"):
            st.code(f"{type(exc).__name__}: {exc}")

    _install_guide()

    ui.md(f"""
<div style="text-align:center;margin-top:26px;color:#5E6C72;font-size:10.5px">
  RUNEVERYDAY · 누구나 함께 뛰는 오픈 러닝 플랫폼 · made for runners 🏃 · v{APP_VERSION}
</div>""")


main()
