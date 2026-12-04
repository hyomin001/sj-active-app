# -*- coding: utf-8 -*-
"""HTML 렌더링 회귀 테스트.

st.markdown(..., unsafe_allow_html=True)에 넣은 여러 줄 HTML은 CommonMark 규칙으로 다시
파싱된다. f-string 보간값이 비어 공백만 남은 줄(빈 줄)이 생기거나 4칸 이상 들여쓰기 줄이
있으면 HTML 블록이 끊겨서 `<div class="sj-bubble">TEST</div>` 같은 태그가 코드블록/본문으로
그대로 노출된다(데스크핑 #4019). ui.md()가 그런 줄을 미리 없애고, 이 테스트가 그 불변식을 지킨다.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from utils import ui

ROOT = Path(__file__).resolve().parents[1]


def _assert_markdown_safe(markup: str, where: str = "") -> None:
    """마크다운 파서가 코드블록으로 만들 수 있는 형태(빈 줄·들여쓰기)가 없어야 한다."""
    assert "<pre" not in markup.lower(), f"{where}: <pre> 태그가 들어감"
    for i, line in enumerate(markup.splitlines(), start=1):
        assert line.strip(), f"{where}: {i}번째 줄이 빈 줄(HTML 블록이 끊김)"
        assert line == line.lstrip(), f"{where}: {i}번째 줄이 들여쓰기됨 → {line[:60]!r}"


def test_clean_html_strips_indent_and_blank_lines():
    raw = '\n<div class="sj-card">\n  <span>가</span>\n    \n    <div>나</div>\n</div>\n'
    out = ui.clean_html(raw)
    _assert_markdown_safe(out, "clean_html")
    assert out.splitlines() == [
        '<div class="sj-card">',
        "<span>가</span>",
        "<div>나</div>",
        "</div>",
    ]


def test_clean_html_keeps_single_line_and_ignores_none():
    assert ui.clean_html('<div class="x">a</div>') == '<div class="x">a</div>'
    assert ui.clean_html(None) == ""


# ---------------------------------------------------------------- 공용 HTML 조각
USER = {"nickname": "효민", "department": "신호처리팀"}
LEVEL = {"level": 7, "grade": {"icon": "🏃", "name": "러너"},
         "exp_in_level": 30, "exp_needed": 120, "progress": 0.25,
         "total_exp": 950, "points": 120, "is_max": False}


def _snippets():
    return {
        "appbar_unread0": ui.appbar(USER, LEVEL, 0),
        "appbar_unread3": ui.appbar(USER, LEVEL, 3),
        "hero_plain": ui.hero("RUN LOG", "러닝 기록", "설명", right='<span class="sj-chip">x</span>'),
        "hero_empty_right": ui.hero("RUN LOG", "러닝 기록", ""),
        "stats": ui.stats([("이번 달", "10.4<span>km</span>", "전체 82.5km"), ("포인트", "12 P")]),
        "progress": ui.progress(0.42, "42%", "남음"),
        "level_bar": ui.level_bar(LEVEL),
        "badge_grid": ui.badge_grid([{"name": "첫 발걸음", "emoji": "👟", "desc": "d", "owned": True},
                                     {"name": "장거리", "emoji": "🏅", "desc": "d", "owned": False}]),
        "leader_row": ui.leader_row(1, "효민", "신호처리팀", "10.4<span>km</span>", "아침", True, level=7),
        "empty": ui.empty("🏁", "기록이 없어요"),
        "section": ui.section("제목", "부제", right="<span class='sj-chip'>x</span>"),
        "event_card_no_vote": ui.event_card({"type": "정기모임", "date": "2026-12-12", "time": "19:00",
                                             "title": "12월 정기런", "place": ""},
                                            None, {"rsvp": {"참석": ["가"], "미정": []}}, 3),
        "event_card_my_vote": ui.event_card({"type": "정기모임", "date": "2026-12-12", "time": "19:00",
                                             "title": "12월 정기런", "place": "광교"},
                                            {"rsvp": "참석"}, {"rsvp": {"참석": ["가"]}}, 3),
        "chat_me": ui.chat_bubble({"text": "TEST", "nickname": "효민", "kind": "text"}, True),
        "chat_other": ui.chat_bubble({"text": "안녕\n두 줄", "nickname": "동료", "kind": "text"}, False),
        "chat_sys": ui.chat_bubble({"text": "🏃 10.4km 완주", "kind": "run"}, True),
        "duel_card": ui.duel_card({"mine": {"km": 12.0, "best_pace": 300},
                                   "other": {"km": 9.5, "best_pace": 310},
                                   "other_nickname": "동료", "result": "win"}, "효민"),
        "mission_card": ui.mission_card({"title": "5km 달리기", "desc": "d", "emoji": "🎯"}, {"done_at": None},
                                        '<span class="sj-chip">진행</span>'),
    }


@pytest.mark.parametrize("name", sorted(_snippets()))
def test_snippet_is_not_markdown_code_block(name):
    _assert_markdown_safe(ui.clean_html(_snippets()[name]), name)


def test_chat_bubble_keeps_own_message_inside_bubble():
    out = ui.clean_html(ui.chat_bubble({"text": "TEST", "nickname": "효민", "kind": "text"}, True))
    assert '<div class="sj-bubble">TEST</div>' in out.splitlines()


def test_appbar_chip_not_split_when_badge_empty():
    out = ui.clean_html(ui.appbar(USER, LEVEL, 0)).splitlines()
    assert '<div class="sj-userchip">' in out
    idx = out.index('<div class="sj-userchip">')
    assert out[idx + 1].startswith('<span class="sj-lv">')


# ---------------------------------------------------------------- 소스 가드
def test_no_view_bypasses_ui_md():
    """화면 코드는 unsafe_allow_html 마크다운을 직접 부르지 않고 ui.md()만 쓴다."""
    targets = [ROOT / "app.py"] + sorted((ROOT / "views").glob("*.py"))
    offenders = []
    for path in targets:
        text = path.read_text(encoding="utf-8")
        if "unsafe_allow_html" in text:
            offenders.append(path.name)
    assert not offenders, f"ui.md() 대신 st.markdown(unsafe_allow_html=True)를 직접 쓴 파일: {offenders}"


def test_ui_helper_only_place_using_raw_markdown():
    """ui.py에서 HTML 마크다운은 md() 안에서 clean_html을 거쳐 한 번만 호출된다."""
    tree = ast.parse((ROOT / "utils" / "ui.py").read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "markdown"]
    assert len(calls) == 1
    assert ast.unparse(calls[0]).startswith("st.markdown(clean_html(")
