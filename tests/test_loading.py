# -*- coding: utf-8 -*-
"""전역 로딩 UI 회귀 테스트.

- 로더 HTML이 화면 코드 노출 없이(높이 0 iframe) 심어지는지
- 실행 상태 감시·디바운스·안전 타임아웃·입력창 제외 규칙이 코드에 살아 있는지
- AppTest로 앱을 그렸을 때 로더 iframe이 정확히 1개이고 마크다운으로 새지 않는지
"""
from __future__ import annotations

import json
from pathlib import Path

import mongomock
import pytest
import streamlit as st

from utils import db, loading
from utils.constants import SECURITY_QUESTIONS

ROOT = Path(__file__).resolve().parents[1]


def test_loader_html_has_overlay_and_message():
    html = loading.loader_html()
    assert "sj-loading-ui" in html
    assert "불러오는 중이에요..." in html
    assert "sjld-ring" in html
    assert "backdrop-filter:blur(3px)" in loading.CSS_SOURCE
    # 코드가 화면에 그대로 노출되지 않도록 iframe(srcdoc) 안에만 존재해야 한다
    assert html.strip().startswith("<!DOCTYPE html>")


def test_loader_watches_real_streamlit_running_state():
    code = loading.CONTROLLER_SOURCE
    assert 'data-testid="stApp"' in code
    assert "data-test-script-state" in code
    assert "'running'" in code
    assert '[data-testid="stStatusWidget"]' in code


def test_loader_debounce_and_safety_rules():
    code = loading.CONTROLLER_SOURCE
    for token in ("SHOW_DELAY=130", "HIDE_DELAY=140", "ARM_MS=3000", "MAX_MS=15000"):
        assert token in code, token
    # 입력창 포커스/타이핑(null)으로는 뜨지 않는다
    assert "addEventListener('focus'" not in code
    assert "addEventListener('input'" not in code
    # 오버레이는 클릭을 가로채지 않는다(혹시 남아도 앱을 막지 않게)
    assert "pointer-events:none" in loading.CSS_SOURCE
    # st.tabs 전환은 서버 실행이 없으므로 로딩을 띄우지 않는다
    assert 'button[data-baseweb="tab"]' in code
    # 실행이 끝난 뒤 짧게 유지하는 유예와 페이지 복귀 시 초기화
    assert "hideAt" in code
    assert "Escape" in code
    # CSS 주입 함수를 실제로 '호출'해야 한다(호출 없이 참조만 하면 스타일 없는 맨 div가 노출됨)
    assert "ensureStyle();" in code


def test_loader_code_is_json_safe_and_single_script():
    """srcdoc에 그대로 들어가므로 코드 안에 </script>가 섞이면 스크립트가 끊긴다."""
    html = loading.loader_html()
    body = html.split("<script>", 1)[1]
    script = body.split("</script>", 1)[0]
    assert script.count("<script") == 0
    decoder = json.JSONDecoder()
    for key in ("var STYLE_TEXT=", "var CARD_HTML=", "var CODE="):
        idx = script.index(key) + len(key)
        value, _end = decoder.raw_decode(script[idx:])
        assert isinstance(value, str) and value
    assert "</script" not in script


def test_loader_version_is_documented():
    assert loading.LOADER_VERSION.isdigit()


@pytest.fixture()
def seeded():
    st.secrets = type("S", (dict,), {"get": staticmethod(lambda k, d=None: d)})()
    db.set_db_for_test(mongomock.MongoClient()["sj_loading_test"])
    db.init_indexes()
    ok, msg = db.create_user("admin", "pw123456", "관리자", "신호처리팀",
                             SECURITY_QUESTIONS[0], "답", db.invite_code())
    assert ok, msg
    return db.get_user_row(db.get_db().users.find_one({"username": "admin"}))


def test_app_mounts_exactly_one_zero_height_loader_iframe(seeded):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=90)
    at.session_state["user"] = seeded
    at.run()
    assert not at.exception, at.exception

    frames = at.get("iframe")
    assert len(frames) == 1
    frame = frames[0]
    assert frame.proto.srcdoc.startswith("<!DOCTYPE html>")
    assert "sj-loading-ui" in frame.proto.srcdoc
    assert frame.proto.height == 0
    # 로더 코드가 마크다운 본문으로 새어 나오면 안 된다
    joined = "\n".join(m.value or "" for m in at.markdown)
    assert "sj-loading-ui" not in joined
    assert "data-test-script-state" not in joined
