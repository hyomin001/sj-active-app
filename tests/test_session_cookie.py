# -*- coding: utf-8 -*-
"""쿠키 세션 회귀 테스트 — 로그인 화면 리런 루프 방지.

증상(2026-12-15 실배포에서 확인): 로그인 화면에서 탭·입력칸이 계속 [disabled]로 남고
"Bad message format" 대화상자가 반복됐다. 원인은 extra-streamlit-components의
CookieManager 컴포넌트를 **런마다 새로 만들어** 화면에 붙이는 바람에
'런 → 컴포넌트 장착 → 쿠키 값 전달 → 리런'이 끝없이 반복된 것.

수정: 쿠키 읽기는 요청 헤더(st.context.cookies)로만 하고, 컴포넌트는 쿠키를 실제로
써야 할 때(로그인·로그아웃)만, 세션당 하나만 만든다.
"""
from __future__ import annotations

import mongomock
import pytest
import streamlit as st

from utils import db, session
from utils.constants import SECURITY_QUESTIONS


@pytest.fixture(autouse=True)
def clean_session_state():
    """테스트끼리 세션 상태(쿠키 시도 횟수·캐시)가 새지 않게 초기화."""
    keys = (session._CM_READ_TRIES, session._CM_CACHE_KEY, session._CM_WIDGET_KEY, session._RUN_ID_KEY,
            session._SET_KEY, session._DELETE_KEY, session._STALE_KEY, session._REVOKED_KEY,
            "user", "session_token", "page")
    for key in keys:
        st.session_state.pop(key, None)
    yield
    for key in keys:
        st.session_state.pop(key, None)


@pytest.fixture(autouse=True)
def fresh_db():
    db.set_db_for_test(mongomock.MongoClient()["sj_active_cookie_test"])
    db.init_indexes()
    yield
    db.set_db_for_test(None)


class _FakeCM:
    def __init__(self, value=""):
        self.value = value

    def get(self, key):
        return self.value

    def set(self, *a, **k):
        return True

    def delete(self, *a, **k):
        return True


def test_stored_token_reads_context_cookies_first(monkeypatch):
    """요청 헤더에 쿠키가 있으면 컴포넌트를 만들지 않는다(리런 루프 원인 제거)."""
    made = []
    monkeypatch.setattr(session, "cookie_manager", lambda: made.append(1) or _FakeCM("tok"))
    monkeypatch.setattr(type(st.context), "cookies",
                        property(lambda self: {db.SESSION_COOKIE: "from-header"}))
    assert session.stored_token() == "from-header"
    assert made == []


def test_stored_token_component_fallback_is_bounded(monkeypatch):
    """헤더에 쿠키가 없을 때 컴포넌트 시도는 세션당 2회까지만 (무한 리런 방지)."""
    made = []

    def fake_cm():
        made.append(1)
        return _FakeCM("")

    monkeypatch.setattr(session, "cookie_manager", lambda: fake_cm())
    monkeypatch.setattr(type(st.context), "cookies", property(lambda self: {}))
    for _ in range(10):
        session.begin_run()
        assert session.stored_token() == ""
    assert len(made) <= session._CM_READ_MAX, f"컴포넌트를 {len(made)}번 장착함"


def test_stored_token_picks_up_value_from_cached_component(monkeypatch):
    """한 번 장착한 컴포넌트가 값을 갖고 오면 다음 런에서 로그인 토큰으로 읽힌다."""
    monkeypatch.setattr(type(st.context), "cookies", property(lambda self: {}))
    cm = _FakeCM("")
    monkeypatch.setattr(session, "cookie_manager", lambda: cm)
    session.begin_run()
    assert session.stored_token() == ""          # 첫 런: 값이 아직 없다
    cm.value = "tok-from-component"              # 컴포넌트가 값을 전달
    session.begin_run()
    assert session.stored_token() == "tok-from-component"


def test_cookie_manager_is_created_once_per_session(monkeypatch):
    """같은 세션에서 여러 번 불러도 CookieManager는 하나만 만든다."""
    created = []

    class _CM(_FakeCM):
        def __init__(self):
            created.append(1)
            super().__init__()

    import extra_streamlit_components as esc
    monkeypatch.setattr(esc, "CookieManager", lambda **kwargs: _CM())
    st.session_state.pop("_sj_cm_cache", None)
    session.begin_run()
    first = session.cookie_manager()
    session.begin_run()          # 새 런(= 새 스크립트 실행)에서도 재사용
    second = session.cookie_manager()
    assert first is second
    assert len(created) == 1


def test_begin_run_still_rotates_run_id():
    session.begin_run()
    first = st.session_state[session._RUN_ID_KEY]
    session.begin_run()
    assert st.session_state[session._RUN_ID_KEY] != first


def test_login_restore_roundtrip_with_context_cookies(monkeypatch):
    ok, msg = db.create_user("cookieuser", "pw123456", "쿠키러너", "수원 러너",
                             SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    user = db.get_db().users.find_one({"username": "cookieuser"})
    token, _expires = db.create_session(str(user["_id"]))

    class _CtxCookies(dict):
        pass

    monkeypatch.setattr(session, "context_cookies_available", lambda: True)
    monkeypatch.setattr(type(st.context), "cookies", property(lambda self: _CtxCookies({db.SESSION_COOKIE: token})))
    assert session.restore() is True
    assert st.session_state["user"]["nickname"] == "쿠키러너"


# ---------------------------------------------------------------------------
# 2026-12-16: 실배포에서 '뒤로가기·새로고침 후 자동 로그인 풀림' 재발 방지
#   · 요청 헤더로 못 읽는 환경(Streamlit Cloud 프록시)에서는 컴포넌트가 전달한
#     최신 값을 session_state에서 읽는다(객체 캐시는 낡기 때문에 쓰지 않는다).
#   · 로그인 화면이 쿠키 읽기 횟수를 두 번 쓰지 않는다.
#   · 로그아웃한 토큰은 위젯 값에 남아 있어도 다시 쓰지 않는다.
# ---------------------------------------------------------------------------


def test_stored_token_reads_latest_widget_value_without_component(monkeypatch):
    """헤더로 못 읽어도, 컴포넌트가 이미 전달한 값(session_state)이 있으면 그걸 쓴다."""
    made = []
    monkeypatch.setattr(session, "cookie_manager", lambda: made.append(1) or _FakeCM(""))
    monkeypatch.setattr(type(st.context), "cookies", property(lambda self: {}))
    st.session_state[session._CM_WIDGET_KEY] = {db.SESSION_COOKIE: "tok-from-widget"}
    assert session.stored_token() == "tok-from-widget"
    assert made == [], "이미 값이 있는데 컴포넌트를 또 장착함"


def test_restore_after_reload_uses_widget_value_when_header_is_empty():
    """Streamlit Cloud에서 헤더 쿠키가 비어 와도 새로고침 후 자동 로그인이 살아나야 한다."""
    ok, msg = db.create_user("reloaduser", "pw123456", "새로고침러너", "수원 러너",
                             SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    user = db.get_db().users.find_one({"username": "reloaduser"})
    token, _ = db.create_session(str(user["_id"]))

    st.session_state[session._CM_WIDGET_KEY] = {db.SESSION_COOKIE: token}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(type(st.context), "cookies", property(lambda self: {}))
        assert session.stored_token() == token
        assert session.restore() is True
    assert st.session_state["user"]["nickname"] == "새로고침러너"


def test_restored_manager_object_gets_fresh_widget_values(monkeypatch):
    """세션에 캐시한 매니저 객체도 새 위젯 값으로 갱신된다(예전엔 첫 런 값에 머물렀다)."""
    import extra_streamlit_components as esc

    class _CM(_FakeCM):
        def __init__(self):
            super().__init__("")
            self.cookies = {}

    monkeypatch.setattr(esc, "CookieManager", lambda **kwargs: _CM())
    st.session_state.pop(session._CM_CACHE_KEY, None)
    first = session.cookie_manager()
    st.session_state[session._CM_WIDGET_KEY] = {db.SESSION_COOKIE: "tok-later"}
    again = session.cookie_manager()
    assert again is first
    assert first.cookies.get(db.SESSION_COOKIE) == "tok-later"


def test_auth_screen_does_not_burn_the_second_read(monkeypatch):
    """restore() 실패 후 로그인 화면이 쿠키를 또 읽어 시도 횟수를 낭비하지 않는다."""
    made = []

    def fake_cm():
        made.append(1)
        return _FakeCM("")

    monkeypatch.setattr(session, "cookie_manager", fake_cm)
    monkeypatch.setattr(type(st.context), "cookies", property(lambda self: {}))
    assert session.restore() is False          # 첫 런: 폴백 1회 장착
    assert session.pop_stale_token() is False   # 로그인 화면 안내는 저장된 플래그만 본다
    assert len(made) == 1, f"첫 런에서 컴포넌트를 {len(made)}번 장착함"


def test_logout_token_is_not_reused_from_widget_state(monkeypatch):
    """로그아웃한 토큰은 컴포넌트 위젯 값에 남아 있어도 저장 토큰으로 취급하지 않는다."""
    ok, msg = db.create_user("logoutuser", "pw123456", "로그아웃러너", "수원 러너",
                             SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    user = db.get_db().users.find_one({"username": "logoutuser"})
    token, _ = db.create_session(str(user["_id"]))
    st.session_state["session_token"] = token
    st.session_state[session._CM_WIDGET_KEY] = {db.SESSION_COOKIE: token}
    monkeypatch.setattr(type(st.context), "cookies", property(lambda self: {}))
    session.end()
    assert session.stored_token() == ""
    assert session.restore() is False


def test_flush_pending_writes_utc_expiry_cookie_and_js_fallback(monkeypatch):
    """로그인 예약 쓰기: 컴포넌트 set(UTC offset) + document.cookie 폴백이 함께 나간다."""
    calls = {}

    class _CM(_FakeCM):
        def set(self, cookie, val, **kwargs):      # noqa: A003
            calls["set"] = (cookie, val, kwargs)
            return True

        def delete(self, *a, **k):
            calls["delete"] = (a, k)
            return True

    cm = _CM("")
    monkeypatch.setattr(session, "cookie_manager", lambda: cm)
    html = []
    monkeypatch.setattr(session.components, "html", lambda body, height=0: html.append(body))

    import datetime as dt

    expires = dt.datetime(2027, 1, 15, 9, 0, 0)   # DB는 KST naive로 저장한다
    session.save("tok-123", expires)
    session.flush_pending()

    name, val, kwargs = calls["set"]
    assert (name, val) == (db.SESSION_COOKIE, "tok-123")
    assert kwargs["expires_at"].tzinfo is not None
    assert kwargs["expires_at"].utcoffset() == dt.timedelta(0)
    assert html and "sj_session" in html[0]
    assert "max-age=" in html[0]


def test_flush_pending_delete_clears_component_and_js(monkeypatch):
    calls = {}

    class _CM(_FakeCM):
        def __init__(self):
            super().__init__("")
            self.cookies = {db.SESSION_COOKIE: "old"}

        def delete(self, cookie, **kwargs):
            calls["delete"] = cookie
            return True

    monkeypatch.setattr(session, "cookie_manager", lambda: _CM())
    html = []
    monkeypatch.setattr(session.components, "html", lambda body, height=0: html.append(body))
    session.clear()
    session.flush_pending()
    assert calls["delete"] == db.SESSION_COOKIE
    assert html and "max-age=0" in html[0]
