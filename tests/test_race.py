# -*- coding: utf-8 -*-
"""개인 레이스 트랙(경주마 그래픽) HTML 테스트."""
from utils import ui

ROWS = [
    {"user_id": "u1", "nickname": "효민", "department": "신호처리팀", "km": 42.1, "rank": 1},
    {"user_id": "u2", "nickname": "동료<러너>", "department": "품질팀", "km": 21.0, "rank": 2},
    {"user_id": "u3", "nickname": "제로", "department": "기타", "km": 0.0, "rank": 3},
]


def _clean(html: str) -> str:
    out = ui.clean_html(html)
    for line in out.splitlines():
        assert line.strip() and line == line.lstrip()
    assert "<pre" not in out.lower()
    return out


def test_race_track_renders_every_lane():
    html = _clean(ui.race_track(ROWS, me_id="u1"))
    assert html.startswith('<div class="sj-race">')
    assert html.count('class="sj-lane') == 3
    assert html.count('class="fin"') == 3
    for nick in ["효민", "동료&lt;러너&gt;", "제로"]:
        assert nick in html
    assert '<script' not in html


def test_race_track_positions_and_gap():
    html = ui.race_track(ROWS, me_id="u1")
    assert "left:95.0%" in html   # 1위는 결승선 바로 앞
    assert "left:49.9%" in html   # 21.0 / 42.1
    assert "left:5.0%" in html    # 0km도 왼쪽 끝에 보이게
    assert "<em>선두</em>" in html
    assert "<em>+21.1</em>" in html
    assert 'class="sj-lane me"' in html


def test_race_track_character_is_stable_per_member():
    assert ui.runner_character("abc") == ui.runner_character("abc")
    assert ui.runner_character("abc") in ui.RUNNER_CHARACTERS
    chars = {ui.runner_character(uid) for uid in ["u1", "u2", "u3", "u4", "u5", "u6"]}
    assert len(chars) > 1


def test_race_track_empty_state():
    html = ui.race_track([], me_id="u1")
    assert "sj-empty" in html
    assert "🏇" in html


def test_race_track_limits_rows():
    rows = [{"user_id": f"u{i}", "nickname": f"러너{i}", "km": 30 - i, "rank": i} for i in range(1, 21)]
    html = ui.race_track(rows, limit=10)
    assert html.count('class="sj-lane"') + html.count('class="sj-lane me"') == 10


def test_race_track_characters_do_not_repeat_in_one_screen():
    import re
    rows = [
        {"user_id": "6a1f0c2b8e4d5f6a7b8c9d0e", "nickname": "A", "km": 12.0, "rank": 1},
        {"user_id": "6a1f0c2b8e4d5f6a7b8c9d0f", "nickname": "B", "km": 9.0, "rank": 2},
        {"user_id": "6a1f0c2b8e4d5f6a7b8c9d10", "nickname": "C", "km": 4.5, "rank": 3},
        {"user_id": "6a1f0c2b8e4d5f6a7b8c9d11", "nickname": "D", "km": 2.0, "rank": 4},
    ]
    html = ui.race_track(rows, me_id="u1")
    chars = re.findall(r'left:[\d.]+%">([^<]+)<', html)
    assert len(chars) == 4
    assert len(set(chars)) == 4
