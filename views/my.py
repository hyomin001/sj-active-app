# -*- coding: utf-8 -*-
"""마이페이지: 프로필 카드, 성장 그래프, 뱃지 요약, 계정 설정."""
import streamlit as st

from utils import card, db, logic, session, ui
from utils.constants import (
    BADGES,
    DEPARTMENTS,
    EXP_RULES,
    LEGACY_DEPT_RENAMES,
    LEGACY_DEPARTMENTS,
    PROVINCES,
    REGIONS,
    SECURITY_QUESTIONS,
    region_choices,
)
from utils.flash import flash


def _settings(user: dict):
    ui.md(ui.section("⚙️ 계정 설정", ""))
    with st.expander("✏️ 닉네임 · 지역(시·도) 변경", expanded=False):
        with st.form("profile_form"):
            nick = st.text_input("닉네임", value=user["nickname"], max_chars=16)
            # 옛 동호회 소속으로 저장된 회원이면 RunEveryDay에서는 지역/크루로 바꿀 수 있다고 알려 준다(강제 변경 없음).
            if user["department"] in LEGACY_DEPT_RENAMES:
                st.caption(f"ℹ️ '{user['department']}'은(는) 예전 동호회 소속 이름이에요. RunEveryDay에서는 지역(시·도)로 "
                           f"자유롭게 바꿀 수 있어요(예: '{LEGACY_DEPT_RENAMES[user['department']]}' → '경기').")
            elif user["department"] in DEPARTMENTS or user["department"] in LEGACY_DEPARTMENTS:
                st.caption(f"ℹ️ '{user['department']}'은(는) 예전 동호회 시절 소속이에요. 아래에서 지역(시·도)로 바꿀 수 있어요.")
            known = user["department"] in REGIONS
            dept = st.selectbox("지역 (시·도) / 크루", region_choices(),
                                index=REGIONS.index(user["department"]) if known else len(REGIONS),
                                help=f"전국 시·도 {len(PROVINCES)}곳 중에서 고르세요. 예전 크루 이름도 그대로 고를 수 있어요.")
            dept_custom = ""
            if dept == "직접 입력":
                dept_custom = st.text_input("지역 직접 입력", value="" if known else user["department"])
            if st.form_submit_button("저장", use_container_width=True):
                dept = db.normalize_region(dept_custom) if dept == "직접 입력" else dept
                with st.spinner("프로필을 저장하고 있어요..."):
                    ok1, m1 = db.change_nickname(user["id"], nick)
                    ok2, m2 = db.change_department(user["id"], dept)
                    if ok1 or ok2:
                        st.session_state["user"] = db.refresh_user_session(user)
                flash(m1 if not ok1 else m2, "success" if (ok1 and ok2) else "error")
                if ok1 or ok2:
                    st.rerun()

    with st.expander("🔒 비밀번호 변경"):
        with st.form("pw_form", clear_on_submit=True):
            cur = st.text_input("현재 비밀번호", type="password")
            new = st.text_input("새 비밀번호 (6자 이상)", type="password")
            new2 = st.text_input("새 비밀번호 확인", type="password")
            if st.form_submit_button("변경", use_container_width=True):
                if new != new2:
                    flash("새 비밀번호가 서로 달라요.", "error")
                else:
                    with st.spinner("비밀번호를 변경하고 있어요..."):
                        ok, msg = db.change_password(user["id"], cur, new)
                        if ok:
                            # 비밀번호 변경 → 저장된 모든 로그인 세션과 쿠키를 폐기하고 다시 로그인
                            session.end_all(user["id"])
                    flash(msg, "success" if ok else "error")
                st.rerun()

    with st.expander("❓ 비밀번호 찾기 보안 질문"):
        with st.form("sec_form"):
            q = st.selectbox("질문", SECURITY_QUESTIONS)
            a = st.text_input("답변")
            if st.form_submit_button("저장", use_container_width=True):
                with st.spinner("보안 질문을 저장하고 있어요..."):
                    ok, msg = db.set_security_question(user["id"], q, a)
                flash(msg, "success" if ok else "error")
                st.rerun()

    with st.expander("🚪 로그아웃 · 탈퇴"):
        if st.button("로그아웃", use_container_width=True):
            flash("로그아웃했어요. 다음에 또 만나요! 👋")
            session.end()
            st.rerun()
        st.caption("탈퇴하면 기록·사진·톡방 메시지가 모두 삭제됩니다. 되돌릴 수 없어요.")
        with st.form("delete_form"):
            pw = st.text_input("비밀번호", type="password", key="del_pw")
            confirm = st.text_input("확인을 위해 '탈퇴'라고 입력", key="del_confirm")
            if st.form_submit_button("회원 탈퇴", use_container_width=True):
                if confirm.strip() != "탈퇴":
                    flash("'탈퇴'라고 정확히 입력해주세요.", "error")
                    st.rerun()
                else:
                    with st.spinner("회원 탈퇴를 처리하고 있어요..."):
                        ok, msg = db.delete_own_account(user["id"], pw)
                    if ok:
                        session.end()
                        flash(msg, "success")
                        st.rerun()
                    flash(msg, "error")
                    st.rerun()


def render(user: dict):
    uid = user["id"]
    row = db.user_profile(uid) or user
    prog = db.get_progress(uid)
    stats = db.compute_user_stats(row)
    badges = db.badge_list(uid)
    owned = [b for b in badges if b["owned"]]
    grade = prog["grade"]

    ui.md(f"""
<div class="sj-card" style="background:linear-gradient(135deg,rgba(182,255,59,.14),rgba(56,225,255,.05) 60%,rgba(19,26,30,.95));border-color:rgba(182,255,59,.22)">
  <div class="sj-row">
    <div style="display:flex;gap:12px;align-items:center">
      <div class="sj-me">{ui.esc(user['nickname'][:1])}</div>
      <div>
        <div style="font-weight:900;font-size:20px">{ui.esc(user['nickname'])}</div>
        <div class="sj-muted">{ui.esc(user['department'])} · @{ui.esc(user['username'])}</div>
        <div style="margin-top:5px"><span class="sj-chip volt">{grade['icon']} Lv.{prog['level']} {ui.esc(grade['name'])}</span></div>
      </div>
    </div>
    <div style="text-align:right">
      <div style="font-weight:900;font-size:22px">{prog['points']:,}<span style="font-size:11px">P</span></div>
      <div class="sj-muted" style="font-size:10.5px">보유 포인트</div>
    </div>
  </div>
  <div style="margin-top:14px">{ui.level_bar(prog)}</div>
</div>""")

    ui.md(ui.stats([
        ("누적 거리", f'{logic.fmt_km(stats["total_km"])}<span style="font-size:12px"> km</span>', f'{stats["run_count"]}회'),
        ("최고 페이스", logic.fmt_pace(stats["best_pace_sec"]), f'최장 {logic.fmt_km(stats["longest_km"])}km'),
        ("연속 기록", f'{stats["current_streak"]}<span style="font-size:12px"> 일</span>', f'최장 {stats["max_streak"]}일'),
        ("뱃지", f'{len(owned)}<span style="font-size:12px"> / {len(badges)}</span>', "수집 현황"),
    ], 4))
    st.write("")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("📅 오늘 출석 체크", key="my_attend", use_container_width=True,
                     disabled=db.has_checked_in(uid)):
            with st.spinner("출석을 기록하고 있어요..."):
                ok, msg, _ = db.check_in(uid)
                if ok:
                    db.evaluate_user_badges(user)
            flash(msg, "success" if ok else "info")
            st.rerun()
    with c2:
        if st.button("🎰 오늘의 미션", key="my_mission", use_container_width=True):
            st.session_state["page"] = "home"
            st.rerun()

    # ---- 성장 그래프 ----
    series = db.growth_series(uid, 30)
    total30 = sum(d["exp"] for d in series)
    ui.md(ui.section("📈 최근 30일 성장", f'+{total30:,} EXP'))
    st.bar_chart({"EXP": [d["exp"] for d in series]}, height=150, color="#B6FF3B")
    st.caption(f'미션 {stats["mission_done"]}회 · 출석 {stats["attendance_count"]}회 · '
               f'라이벌 {stats["rival_wins"]}승 · 칭찬 {stats["praise_received"]}통 받음')

    # ---- 뱃지 요약 ----
    ui.md(ui.section("🎖️ 뱃지 컬렉션", f'{len(owned)} / {len(BADGES)} 획득',
                           right=f'<span class="sj-chip gold">{len(owned)/len(BADGES)*100:.0f}%</span>'))
    recent = sorted(owned, key=lambda b: b.get("earned_at") or logic.now_kst().replace(tzinfo=None),
                    reverse=True)[:8]
    if recent:
        ui.md(ui.badge_grid(recent))
    else:
        ui.md(ui.empty("🔒", "아직 뱃지가 없어요. 첫 러닝 기록으로 '첫 발걸음'을 받아보세요!"))
    if st.button("🎖️ 뱃지 도감 전체 보기", key="my_badge_all", use_container_width=True):
        st.session_state["page"] = "club"
        st.rerun()

    # ---- 프로필 카드 ----
    ui.md(ui.section("🃏 프로필 카드", "내 레벨·전적을 1080x1920 카드로"))
    with st.expander("카드 미리보기 · 저장"):
        if st.button("🃏 프로필 카드 생성", key="make_level_card", type="primary",
                     use_container_width=True):
            st.session_state["level_card_png"] = card.generate_level_card(
                user, prog, stats, len(owned), len(BADGES))
        if st.session_state.get("level_card_png"):
            png = st.session_state["level_card_png"]
            st.image(png, use_container_width=True)
            st.download_button("⬇️ 프로필 카드 저장", data=png,
                               file_name=f"runday_profile_Lv{prog['level']}.png", mime="image/png",
                               use_container_width=True, type="primary")

    # ---- EXP 규칙 ----
    with st.expander("📘 EXP · 포인트 적립 규칙"):
        st.caption("레벨이 오를수록 다음 레벨에 필요한 EXP가 조금씩 늘어나요. Lv.100이 만렙!")
        for name, desc, exp, pt in EXP_RULES:
            ui.md(f'**{name}** · {exp} EXP / {pt} P  \n<span style="color:#8A99A0;font-size:12px">{desc}</span>')
        st.markdown(f'현재 레벨 필요 EXP: **{prog["exp_in_level"]} / {prog["exp_needed"]}**'
                    if not prog["is_max"] else "**MAX LEVEL**")

    if user.get("is_admin"):
        if st.button("🛠 관리자 페이지", key="my_admin", use_container_width=True):
            st.session_state["page"] = "admin"
            st.rerun()

    _settings(user)
