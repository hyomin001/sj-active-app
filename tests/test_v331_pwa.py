# -*- coding: utf-8 -*-
"""RunEveryDay v3.3.1 — 홈 화면 앱(PWA) 설치 · 친구 공유 안내 검증.

· 상수: APP_INSTALL_URL(설치·공유 페이지) · APP_WEB_URL · 설치 2줄 안내
· ui.install_card(): 설치 페이지 링크·갤럭시/아이폰 안내·앱 아이콘, f-string 자리표시자 누출 없음
· AppTest: 로그인 전 화면과 로그인 후 화면 모두에 접이식 '📲 앱 설치' 안내 + 복사용 링크
· 정적 자산: assets/icon-192.png(파비콘) · static/ 아이콘 · enableStaticServing
· 기존 화면·기존 테스트에 영향 없음(로그인·홈 렌더, DB에 아무것도 쓰지 않음)
"""
from __future__ import annotations

import pathlib

import mongomock
import pytest
import streamlit as st

from utils import db, ui
from utils.constants import (
    APP_INSTALL_STEPS_ANDROID,
    APP_INSTALL_STEPS_IOS,
    APP_INSTALL_URL,
    APP_VERSION,
    APP_WEB_URL,
    SECURITY_QUESTIONS,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


@pytest.fixture(scope="module")
def seeded():
    st.secrets = _FakeSecrets()
    fake = mongomock.MongoClient()["sj_active_v331_test"]
    db.set_db_for_test(fake)
    db.init_indexes()
    ok, msg = db.create_user("pwa331", "pw123456", "관리자", "수원 러너",
                             SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    admin = db.get_user_row(db.get_db().users.find_one({"username": "pwa331"}))
    yield admin
    db.set_db_for_test(None)


def _app():
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


def _html_text(at) -> str:
    return "\n".join(m.value or "" for m in at.markdown)


def test_version_is_v331():
    # v3.3.1(PWA 설치·공유) 기능은 그대로 — 버전은 이어지는 v3.4.1(경로 리플레이 영상 길이 수정)
    assert APP_VERSION == "3.4.1"


def test_install_urls():
    assert APP_INSTALL_URL == "https://dopahyomin.site/runeveryday/"
    assert APP_INSTALL_URL.startswith("https://")
    assert APP_WEB_URL == "https://sj-active.streamlit.app/"
    # 설치 안내 2줄: 갤럭시(크롬) / 아이폰(사파리)
    assert "크롬" in APP_INSTALL_STEPS_ANDROID and "홈 화면" in APP_INSTALL_STEPS_ANDROID
    assert "사파리" in APP_INSTALL_STEPS_IOS and "홈 화면에 추가" in APP_INSTALL_STEPS_IOS


def test_install_card_html():
    html = ui.clean_html(ui.install_card())
    assert APP_INSTALL_URL in html
    assert f'href="{APP_INSTALL_URL}"' in html
    assert 'target="_blank"' in html
    assert "rel=\"noopener\"" in html
    assert "홈 화면" in html
    assert "갤럭시" in html and "아이폰" in html
    assert "app/static/icon-192.png" in html
    # f-string 자리표시자 누출 금지
    assert "{" not in html and "}" not in html


def test_app_icon_assets_and_static_serving():
    icon = ROOT / "assets" / "icon-192.png"
    assert icon.is_file() and icon.stat().st_size > 5_000
    assert icon.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    for name in ("icon-192.png", "icon-512.png", "apple-touch-icon.png", "favicon.ico"):
        p = ROOT / "static" / name
        assert p.is_file() and p.stat().st_size > 1_000, name
    cfg = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert "enableStaticServing = true" in cfg


def test_login_screen_has_install_expander(seeded):
    at = _app()
    at.run()
    assert not at.exception, at.exception
    labels = [e.label or "" for e in at.expander]
    assert any("📲 홈 화면에 앱으로 설치 · 친구에게 공유" in label for label in labels)
    # 접어 둔 안내 안에도 링크·복사용 주소가 들어 있다(펼치지 않아도 위젯 트리에 존재)
    codes = [c.value for c in at.code]
    assert APP_INSTALL_URL in codes
    text = _html_text(at)
    assert APP_INSTALL_URL in text
    assert "설치·공유 페이지 열기" in text
    # 로그인 화면의 기존 문구는 그대로
    assert "RUNEVERYDAY" in text
    # DB에는 아무것도 새로 쓰지 않는다(회원 1명 그대로)
    assert db.total_user_count() == 1


def test_logged_in_footer_has_install_expander(seeded):
    at = _app()
    at.session_state["user"] = seeded
    at.session_state["page"] = "home"
    at.run()
    assert not at.exception, at.exception
    labels = [e.label or "" for e in at.expander]
    assert "📲 앱 설치 · 친구에게 공유" in labels
    codes = [c.value for c in at.code]
    assert APP_INSTALL_URL in codes
    text = _html_text(at)
    assert APP_INSTALL_URL in text
    assert f"v{APP_VERSION}" in text
    assert db.total_user_count() == 1
