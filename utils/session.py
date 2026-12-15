# -*- coding: utf-8 -*-
"""새로고침·모바일 탭 전환에도 로그인이 유지되도록 하는 쿠키 세션.

- URL query param은 쓰지 않는다.
- 로그인 시 무작위 토큰을 발급하고, DB에는 SHA-256 해시와 만료시각만 저장한다.
- 브라우저 쿠키는 extra-streamlit-components의 CookieManager로 심는다.
  (Streamlit 컴포넌트는 앱과 같은 오리진에서 서빙되므로 1st-party 쿠키로 동작한다.)
- 중요한 점: 로그인/로그아웃 직후 st.rerun()을 부르면 그 런에서 만든 컴포넌트가
  화면에 붙기 전에 사라져 쿠키가 기록되지 않는다. 그래서 쓰기 작업은 세션에 예약만 해 두고
  다음 런의 시작(flush_pending)에서 실제로 기록한다.
- 읽기는 요청 헤더의 쿠키(st.context.cookies)를 먼저 보고, 없으면 컴포넌트에서 읽는다.
"""
from __future__ import annotations

import datetime as dt
import uuid

import streamlit as st
import streamlit.components.v1 as components

from utils import db

_CM_CACHE_KEY = "_sj_cm_cache"
_CM_READ_TRIES = "_sj_cm_read_tries"
_CM_READ_MAX = 2          # 세션당 컴포넌트로 쿠키를 읽어보는 최대 횟수(리런 루프 방지)
_RUN_ID_KEY = "_sj_run_id"
_SET_KEY = "_sj_cookie_set"
_DELETE_KEY = "_sj_cookie_delete"


def begin_run() -> None:
    """런마다 컴포넌트 캐시를 새로 쓰도록 런 ID를 갱신한다."""
    st.session_state[_RUN_ID_KEY] = uuid.uuid4().hex


def cookie_manager():
    """세션당 하나만 만드는 CookieManager. 패키지가 없으면 None.

    CookieManager 컴포넌트는 화면에 붙을 때마다 쿠키 값을 위젯 값으로 밀어넣어
    Streamlit 리런을 유발한다. 예전처럼 런마다 새로 만들면 '런 → 컴포넌트 장착 →
    리런'이 끝없이 반복되는 루프가 생겨, 로그인 화면에서 탭·입력칸이 계속 비활성으로
    남는 문제가 있었다(2026-12-15 실배포에서 확인). 그래서
      · 읽기는 요청 헤더(st.context.cookies)로만 하고,
      · 컴포넌트는 쿠키를 실제로 써야 할 때(로그인·로그아웃)만,
      · 객체는 세션에 하나만 만들어 재사용한다.
    """
    cached = st.session_state.get(_CM_CACHE_KEY)
    if cached is not None and cached.get("cm") is not None:
        return cached.get("cm")
    cm = None
    try:
        from extra_streamlit_components import CookieManager

        cm = CookieManager(key="sj_cookie_manager")
    except Exception:
        cm = None
    st.session_state[_CM_CACHE_KEY] = {"cm": cm}
    return cm


def _cookie_js(token: str, max_age_sec: int) -> str:
    """components.html 폴백용: 앱과 같은 오리진의 document.cookie에 직접 기록한다."""
    value = (f"{db.SESSION_COOKIE}={token}; path=/; max-age={int(max_age_sec)}; SameSite=Lax"
             if token else f"{db.SESSION_COOKIE}=; path=/; max-age=0; SameSite=Lax")
    return (
        "<script>(function(){var c=" + repr(value) + ";"
        "try{document.cookie=c;}catch(e){}"
        "try{if(window.parent&&window.parent!==window){window.parent.document.cookie=c;}}catch(e){}"
        "})();</script>"
    )


def flush_pending():
    """예약된 쿠키 쓰기(저장/삭제)를 이번 런에서 실행한다. 만든 매니저를 돌려준다."""
    set_action = st.session_state.pop(_SET_KEY, None)
    delete_action = st.session_state.pop(_DELETE_KEY, None)
    if not set_action and not delete_action:
        return None
    cm = cookie_manager()
    token, max_age, expires_at = "", 0, None
    if set_action:
        token, expires_at = set_action
        try:
            max_age = max(0, int((expires_at - dt.datetime.now()).total_seconds()))
        except Exception:
            max_age = 0
    try:
        if cm is not None:
            if delete_action:
                cm.delete(db.SESSION_COOKIE)
            if set_action:
                cm.set(db.SESSION_COOKIE, token, path="/", expires_at=expires_at, same_site="lax")
    except Exception:
        pass
    try:
        components.html(_cookie_js(token, max_age), height=0)
    except Exception:
        pass
    return cm


def context_cookies_available() -> bool:
    """st.context.cookies(요청 헤더의 쿠키)를 읽을 수 있는 환경인지."""
    try:
        _ = st.context.cookies
        return True
    except Exception:
        return False


def _cached_cookie_manager():
    cached = st.session_state.get(_CM_CACHE_KEY) or {}
    return cached.get("cm")


def stored_token() -> str:
    """이번 요청에 실려온 세션 쿠키 값.

    1) 요청 헤더(st.context.cookies)로 먼저 읽는다 — 컴포넌트를 만들지 않아 리런이 없다.
    2) 이미 만들어 둔 CookieManager가 있으면 그 값도 확인한다.
    3) 그래도 없으면 세션당 최대 2번까지만 컴포넌트를 장착해 본다.
       (예전에는 런마다 새로 장착해 '런→장착→값 전달→리런' 무한 루프가 생겼다)
    """
    try:
        value = st.context.cookies.get(db.SESSION_COOKIE)
        if value:
            return str(value)
    except Exception:
        pass
    cached_cm = _cached_cookie_manager()
    if cached_cm is not None:
        try:
            value = cached_cm.get(db.SESSION_COOKIE)
            if value:
                return str(value)
        except Exception:
            pass
    tries = int(st.session_state.get(_CM_READ_TRIES, 0) or 0)
    if tries >= _CM_READ_MAX:
        return ""
    st.session_state[_CM_READ_TRIES] = tries + 1
    try:
        cm = cookie_manager()
        value = cm.get(db.SESSION_COOKIE) if cm else None
        if value:
            return str(value)
    except Exception:
        pass
    return ""


def save(token: str, expires_at) -> None:
    """브라우저에 세션 쿠키를 심도록 예약한다(다음 런 시작에 기록)."""
    st.session_state[_SET_KEY] = (token, expires_at)
    st.session_state.pop(_DELETE_KEY, None)


def clear() -> None:
    st.session_state[_DELETE_KEY] = True
    st.session_state.pop(_SET_KEY, None)


def current_token() -> str:
    return st.session_state.get("session_token", "") or ""


def start(user: dict) -> None:
    """로그인 성공 시 새 세션을 만들고 쿠키 기록을 예약한다."""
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
    """로그아웃: DB 토큰 폐기 + 쿠키 삭제 예약 + 세션 정리."""
    db.revoke_session(current_token())
    clear()
    st.session_state.pop("session_token", None)
    st.session_state.pop("user", None)
    st.session_state["page"] = "home"
    st.session_state["_sj_suppress_expired_notice"] = True


def end_all(user_id) -> None:
    """비밀번호 변경/재설정: 그 회원의 모든 토큰을 폐기하고 이 브라우저 쿠키도 지운다."""
    db.revoke_all_sessions(user_id)
    clear()
    st.session_state.pop("session_token", None)
    st.session_state.pop("user", None)
    st.session_state["page"] = "home"
    st.session_state["_sj_suppress_expired_notice"] = True
