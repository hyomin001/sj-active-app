# -*- coding: utf-8 -*-
"""새로고침·모바일 탭 전환에도 로그인이 유지되도록 하는 쿠키 세션.

- URL query param은 쓰지 않는다.
- 로그인 시 무작위 토큰을 발급하고, DB에는 SHA-256 해시와 만료시각만 저장한다.
- 브라우저 쿠키는 extra-streamlit-components의 CookieManager로 심는다.
  (Streamlit 컴포넌트는 앱과 같은 오리진에서 서빙되므로 1st-party 쿠키로 동작한다.)
- 읽기는 요청 헤더의 쿠키(st.context.cookies)를 먼저 보고, 없으면 컴포넌트에서 읽는다.
"""
from __future__ import annotations

import streamlit as st

from utils import db


def cookie_manager():
    """CookieManager 인스턴스. 패키지가 없으면 None(로그인 유지는 조용히 생략)."""
    try:
        from extra_streamlit_components import CookieManager

        return CookieManager(key="sj_cookie_manager")
    except Exception:
        return None


def stored_token() -> str:
    """이번 요청에 실려온 세션 쿠키 값."""
    try:
        value = st.context.cookies.get(db.SESSION_COOKIE)
        if value:
            return str(value)
    except Exception:
        pass
    try:
        cm = cookie_manager()
        value = cm.get(db.SESSION_COOKIE) if cm else None
        if value:
            return str(value)
    except Exception:
        pass
    return ""


def save(token: str, expires_at) -> None:
    """브라우저에 세션 쿠키를 심는다(만료는 DB 세션과 같은 시각)."""
    try:
        cm = cookie_manager()
        if cm is None:
            return
        cm.set(db.SESSION_COOKIE, token, path="/", expires_at=expires_at, same_site="lax")
    except Exception:
        pass


def clear() -> None:
    try:
        cm = cookie_manager()
        if cm is None:
            return
        cm.delete(db.SESSION_COOKIE)
    except Exception:
        pass


def current_token() -> str:
    return st.session_state.get("session_token", "") or ""


def start(user: dict) -> None:
    """로그인 성공 시 새 세션을 만들고 쿠키를 심는다."""
    token, expires_at = db.create_session(user["id"])
    st.session_state["session_token"] = token
    save(token, expires_at)


def restore() -> bool:
    """쿠키 토큰으로 자동 로그인. 성공하면 True."""
    token = stored_token()
    if not token:
        return False
    user = db.user_by_session_token(token)
    if not user:
        return False
    st.session_state["user"] = db.get_user_row(user)
    st.session_state["session_token"] = token
    st.session_state["page"] = "home"
    st.session_state["badge_checked_at"] = 0
    return True


def end() -> None:
    """로그아웃: DB 토큰 폐기 + 쿠키 삭제 + 세션 정리."""
    db.revoke_session(current_token())
    clear()
    st.session_state.pop("session_token", None)
    st.session_state.pop("user", None)
    st.session_state["page"] = "home"


def end_all(user_id) -> None:
    """비밀번호 변경/재설정: 그 회원의 모든 토큰을 폐기하고 이 브라우저 쿠키도 지운다."""
    db.revoke_all_sessions(user_id)
    clear()
    st.session_state.pop("session_token", None)
    st.session_state.pop("user", None)
    st.session_state["page"] = "home"
