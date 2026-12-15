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
    for key in (session._CM_READ_TRIES, session._CM_CACHE_KEY, session._RUN_ID_KEY, "user", "session_token"):
        st.session_state.pop(key, None)
    yield
    for key in (session._CM_READ_TRIES, session._CM_CACHE_KEY, session._RUN_ID_KEY, "user", "session_token"):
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
