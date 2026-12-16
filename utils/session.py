# -*- coding: utf-8 -*-
"""새로고침·뒤로가기·재접속에도 로그인이 유지되도록 하는 쿠키 세션.

- URL query param은 쓰지 않는다.
- 로그인 시 무작위 토큰을 발급하고, DB에는 SHA-256 해시와 만료시각만 저장한다.
- 브라우저 쿠키는 extra-streamlit-components의 CookieManager로 심는다.
  (Streamlit 컴포넌트는 앱과 같은 오리진에서 서빙되므로 1st-party 쿠키로 동작한다.)

읽기 순서 (stored_token)
  1) 요청 헤더의 쿠키(st.context.cookies) — 컴포넌트를 만들지 않아 가장 빠르고 안전하다.
  2) 이번 Streamlit 세션에서 이미 장착된 CookieManager가 전달한 값.
     컴포넌트 위젯 값은 session_state에 남으므로, 매 런 새 값을 그대로 읽을 수 있다.
     (예전에는 매니저 **객체**를 캐시해 두고 그 안의 값을 읽어서, 첫 런에서 받은 값이
      계속 낡은 채로 남는 문제가 있었다.)
  3) 세션당 최대 _CM_READ_MAX 번까지만 컴포넌트를 장착해 시도한다.
     런마다 새로 장착하면 '런→장착→값 전달→리런' 루프가 생기므로 장착 횟수를 제한한다.

쓰기 (save/clear → flush_pending)
  로그인·로그아웃 직후 st.rerun()을 부르면 그 런에서 만든 컴포넌트가 화면에 붙기 전에
  사라져 쿠키가 기록되지 않는다. 그래서 쓰기는 세션에 예약만 해 두고 다음 런의 시작
  (flush_pending)에서 CookieManager.set/delete + document.cookie 폴백으로 실제 기록한다.
"""
from __future__ import annotations

import datetime as dt
import uuid

import streamlit as st
import streamlit.components.v1 as components

from utils import db

_CM_CACHE_KEY = "_sj_cm_cache"          # {"cm": CookieManager} — 세션당 하나
_CM_READ_TRIES = "_sj_cm_read_tries"    # 폴백으로 컴포넌트를 장착해 본 횟수
_CM_READ_MAX = 2                        # 세션당 컴포넌트로 쿠키를 읽어보는 최대 횟수(리런 루프 방지)
_CM_WIDGET_KEY = "sj_cookie_manager"    # CookieManager 위젯 키 — session_state의 최신 쿠키 값
_RUN_ID_KEY = "_sj_run_id"
_SET_KEY = "_sj_cookie_set"
_DELETE_KEY = "_sj_cookie_delete"
_STALE_KEY = "_sj_stale_token"          # 쿠키는 있었지만 만료·무효였음(로그인 화면 안내용)
_REVOKED_KEY = "_sj_revoked_token"      # 이 브라우저에서 방금 로그아웃해 폐기한 토큰

_KST = dt.timezone(dt.timedelta(hours=9))


def begin_run() -> None:
    """런마다 컴포넌트 캐시를 새로 쓰도록 런 ID를 갱신한다."""
    st.session_state[_RUN_ID_KEY] = uuid.uuid4().hex


# ---------------------------------------------------------------- 컴포넌트(쿠키 읽기/쓰기)

def _widget_cookies() -> dict:
    """이번 세션에서 장착된 CookieManager가 전달한 최신 쿠키 값."""
    value = st.session_state.get(_CM_WIDGET_KEY)
    return value if isinstance(value, dict) else {}


def _make_manager():
    try:
        from extra_streamlit_components import CookieManager

        return CookieManager(key=_CM_WIDGET_KEY)
    except Exception:
        return None


def _sync(cm) -> None:
    """장착된 컴포넌트의 최신 값(session_state)을 매니저 객체에 다시 실어 준다.

    매니저 객체는 세션에 하나만 두고 재사용하므로, 이걸 하지 않으면 객체 안의 쿠키가
    첫 런 값에 머물러 새로고침 후 자동 로그인이 풀린다.
    """
    if cm is None:
        return
    fresh = _widget_cookies()
    if not fresh:
        return
    try:
        merged = dict(getattr(cm, "cookies", {}) or {})
        merged.update(fresh)
        cm.cookies = merged
    except Exception:
        pass


def cookie_manager():
    """세션당 하나만 만드는 CookieManager. 패키지가 없으면 None.

    CookieManager 컴포넌트는 화면에 붙을 때마다 쿠키 값을 위젯 값으로 밀어넣어
    Streamlit 리런을 유발한다. 예전처럼 런마다 새로 만들면 '런 → 컴포넌트 장착 →
    리런'이 끝없이 반복되는 루프가 생겨, 로그인 화면에서 탭·입력칸이 계속 비활성으로
    남는 문제가 있었다(2026-12-15 실배포에서 확인). 그래서 객체는 세션에 하나만 둔다.
    """
    cached = st.session_state.get(_CM_CACHE_KEY) or {}
    cm = cached.get("cm")
    if cm is not None:
        _sync(cm)
        return cm
    cm = _make_manager()
    st.session_state[_CM_CACHE_KEY] = {"cm": cm}
    if cm is not None:
        _sync(cm)
    return cm


# ---------------------------------------------------------------- 쿠키 쓰기

def _aware_utc(value) -> dt.datetime:
    """만료시각을 UTC aware datetime으로. (DB에는 KST naive로 저장돼 있다)"""
    if not isinstance(value, dt.datetime):
        return dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=db.SESSION_DAYS)
    if value.tzinfo is None:
        value = value.replace(tzinfo=_KST)
    return value.astimezone(dt.timezone.utc)


def _max_age_seconds(expires_at) -> int:
    try:
        delta = _aware_utc(expires_at) - dt.datetime.now(dt.timezone.utc)
        return max(0, int(delta.total_seconds()))
    except Exception:
        return 0


def _cookie_js(token: str, max_age_sec: int) -> str:
    """document.cookie 폴백.

    CookieManager를 못 쓰는 환경(컴포넌트 차단 등)을 위한 보조 수단이라, 쓸 수 있는
    document(자기 프레임 → 부모 → 최상위)에 모두 시도한다. max-age는 초 단위로 직접
    계산해 넘기므로 브라우저 시간대와 무관하게 만료가 정확하다.
    """
    name = db.SESSION_COOKIE
    return (
        "<script>(function(){try{"
        f"var NAME={name!r}, VAL={token!r}, AGE={int(max_age_sec)};"
        "var c=NAME+'='+(VAL?encodeURIComponent(VAL):'')+'; path=/; SameSite=Lax'"
        "+(AGE>0?('; max-age='+AGE):'; max-age=0')"
        "+(location.protocol==='https:'?'; Secure':'');"
        "var docs=[document];"
        "try{if(window.parent&&window.parent!==window)docs.push(window.parent.document);}catch(e){}"
        "try{if(window.top&&window.top!==window)docs.push(window.top.document);}catch(e){}"
        "for(var i=0;i<docs.length;i++){try{docs[i].cookie=c;}catch(e){}}"
        "}catch(e){}})();</script>"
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
        max_age = _max_age_seconds(expires_at)
    if cm is not None:
        if delete_action:
            try:
                cookies = dict(getattr(cm, "cookies", {}) or {})
                cookies.pop(db.SESSION_COOKIE, None)
                cm.cookies = cookies
            except Exception:
                pass
            try:
                cm.delete(db.SESSION_COOKIE)
            except Exception:
                pass
        if set_action:
            try:
                cm.set(db.SESSION_COOKIE, token, path="/",
                       expires_at=_aware_utc(expires_at), same_site="lax")
            except Exception:
                pass
    try:
        components.html(_cookie_js(token, max_age), height=0)
    except Exception:
        pass
    return cm


def _usable(value) -> str:
    """읽어 온 쿠키 값이 이번 세션에서 이미 폐기한 토큰이면 무시한다."""
    token = str(value or "")
    if not token or token == st.session_state.get(_REVOKED_KEY):
        return ""
    return token


def context_cookies_available() -> bool:
    """st.context.cookies(요청 헤더의 쿠키)를 읽을 수 있는 환경인지."""
    try:
        _ = st.context.cookies
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- 쿠키 읽기

def stored_token() -> str:
    """이번 요청에 실려온 세션 쿠키 값(위 docstring의 1→3 순서)."""
    # 1) 요청 헤더 — 컴포넌트를 만들지 않아 리런이 없다.
    try:
        token = _usable(st.context.cookies.get(db.SESSION_COOKIE))
        if token:
            return token
    except Exception:
        pass
    # 2) 이번 세션에서 컴포넌트가 이미 전달한 최신 값.
    token = _usable(_widget_cookies().get(db.SESSION_COOKIE))
    if token:
        return token
    # 3) 세션에 캐시된 매니저(테스트·구버전 호환).
    cached_cm = (st.session_state.get(_CM_CACHE_KEY) or {}).get("cm")
    if cached_cm is not None:
        try:
            token = _usable(cached_cm.get(db.SESSION_COOKIE))
            if token:
                return token
        except Exception:
            pass
    # 4) 폴백: 헤더로 못 읽는 환경(프록시가 쿠키를 떼는 경우 등)에서만, 세션당 몇 번만.
    tries = int(st.session_state.get(_CM_READ_TRIES, 0) or 0)
    if tries >= _CM_READ_MAX:
        return ""
    st.session_state[_CM_READ_TRIES] = tries + 1
    try:
        cm = cookie_manager()
        token = _usable(cm.get(db.SESSION_COOKIE) if cm else None)
        if token:
            return token
    except Exception:
        pass
    return ""


def had_stale_token() -> bool:
    """직전 restore()가 '쿠키는 있었지만 만료·무효'였는지."""
    return bool(st.session_state.get(_STALE_KEY))


def pop_stale_token() -> bool:
    return bool(st.session_state.pop(_STALE_KEY, False))


# ---------------------------------------------------------------- 세션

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
    st.session_state.pop(_STALE_KEY, None)
    save(token, expires_at)


def restore() -> bool:
    """쿠키 토큰으로 자동 로그인. 성공하면 True."""
    token = stored_token()
    if not token:
        st.session_state.pop(_STALE_KEY, None)
        return False
    user = db.user_by_session_token(token)
    if not user:
        # 쿠키는 왔는데 DB에 유효한 세션이 없다(만료·로그아웃·비밀번호 변경) → 안내용 표시
        st.session_state[_STALE_KEY] = True
        return False
    st.session_state.pop(_STALE_KEY, None)
    st.session_state["user"] = db.get_user_row(user)
    st.session_state["session_token"] = token
    st.session_state["page"] = "home"
    st.session_state["badge_checked_at"] = 0
    return True


def end() -> None:
    """로그아웃: DB 토큰 폐기 + 접속 현황에서 제거 + 쿠키 삭제 예약 + 세션 정리."""
    token = current_token()
    db.revoke_session(token)
    # '지금 M명 접속'이 로그아웃한 본인을 계속 세지 않도록 바로 지운다
    db.clear_presence((st.session_state.get("user") or {}).get("id"))
    if token:
        st.session_state[_REVOKED_KEY] = token
    clear()
    st.session_state.pop("session_token", None)
    st.session_state.pop("user", None)
    st.session_state["page"] = "home"
    st.session_state["_sj_suppress_expired_notice"] = True


def end_all(user_id) -> None:
    """비밀번호 변경/재설정: 그 회원의 모든 토큰을 폐기하고 이 브라우저 쿠키도 지운다."""
    db.revoke_all_sessions(user_id)
    db.clear_presence(user_id)
    token = current_token()
    if token:
        st.session_state[_REVOKED_KEY] = token
    clear()
    st.session_state.pop("session_token", None)
    st.session_state.pop("user", None)
    st.session_state["page"] = "home"
    st.session_state["_sj_suppress_expired_notice"] = True
