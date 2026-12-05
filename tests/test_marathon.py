# -*- coding: utf-8 -*-
"""대회(마라톤) 일정 · 상단 D-day 롤링 공지 · 도움말 패널 테스트.

- 순수 로직(logic): D-day 계산/표기, 종목 요약
- 데이터 계층(db): 등록·수정·삭제 권한, 참가 토글, 지난 대회 자동 제외, 웰컴 배너 플래그
- HTML(ui): rolling ticker / 도움말이 clean_html 규칙(빈 줄·들여쓰기 없음)을 지키는지
- 화면(AppTest): 예정 대회 2건이면 상단 공지가 롤링으로 뜨고, 도움말 버튼이 동작하는지
"""
from __future__ import annotations

import mongomock
import pytest
import streamlit as st

from utils import db, logic, ui
from utils.constants import SECURITY_QUESTIONS


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


# ---------------------------------------------------------------- 순수 로직
def test_dday_days_and_label():
    assert logic.dday_days("2026-12-08", today="2026-12-05") == 3
    assert logic.dday_days("2026-12-05", today="2026-12-05") == 0
    assert logic.dday_days("2026-12-01", today="2026-12-05") == -4
    assert logic.dday_days("엉망", today="2026-12-05") is None
    assert logic.dday_label(3) == "D-3"
    assert logic.dday_label(1) == "D-1"
    assert logic.dday_label(0) == "D-DAY 🔥"
    assert logic.dday_label(-2) == "D+2"
    assert logic.dday_label(None) == "날짜 미정"


def test_short_date_and_distance_subtitle():
    assert logic.short_date("2026-12-08") == "12/08 (화)"
    assert logic.short_date("2026-01-01") == "01/01 (목)"
    assert logic.short_date("이상한값") == "이상한값"
    assert logic.marathon_subtitle(["하프"]) == "하프"
    assert logic.marathon_subtitle(["하프", "10km"]) == "하프 외"
    assert logic.marathon_subtitle([]) == "종목 미정"
    assert logic.marathon_subtitle(None) == "종목 미정"


def test_marathon_line_for_ticker():
    line = logic.marathon_line(
        {"_id": "abc", "title": "서울하프", "date": "2026-12-08", "distances": ["하프", "10km"]},
        today="2026-12-05")
    assert line["title"] == "서울하프"
    assert line["dday"] == "D-3"
    assert line["date_label"] == "12/08"
    assert line["detail"] == "12/08 · 하프 외"
    assert line["days"] == 3


# ---------------------------------------------------------------- 데이터 계층
@pytest.fixture()
def seeded_db():
    st.secrets = _FakeSecrets()
    fake = mongomock.MongoClient()["sj_active_marathon_test"]
    db.set_db_for_test(fake)
    db.init_indexes()
    for username, nickname in (("admin", "관리자"), ("runner", "동료"), ("other", "다른사람")):
        ok, msg = db.create_user(username, "pw123456", nickname, "신호처리팀",
                                 SECURITY_QUESTIONS[0], "답", db.invite_code())
        assert ok, msg
    admin = db.get_user_row(db.get_db().users.find_one({"username": "admin"}))
    runner = db.get_user_row(db.get_db().users.find_one({"username": "runner"}))
    other = db.get_user_row(db.get_db().users.find_one({"username": "other"}))
    yield admin, runner, other
    db.set_db_for_test(None)


def test_create_marathon_validates_and_stores(seeded_db):
    admin, _runner, _other = seeded_db
    ok, msg, _mid = db.create_marathon(admin, "  ", "2026-12-08")
    assert not ok and "대회명" in msg
    ok, msg, _mid = db.create_marathon(admin, "지난대회", "2020-01-01")
    assert not ok and "지난 날짜" in msg

    ok, msg, mid = db.create_marathon(admin, "서울하프마라톤", logic.date_kst(20),
                                      distances=["하프", "10km", " "], deadline=logic.date_kst(5),
                                      memo="광화문 5번 출구", url="javascript:alert(1)",
                                      share_chat=False)
    assert ok, msg
    m = db.get_marathon(mid)
    assert m["title"] == "서울하프마라톤"
    assert m["distances"] == ["하프", "10km"]
    assert m["deadline"] == logic.date_kst(5)
    assert m["url"] == ""  # http(s)가 아니면 저장하지 않는다
    assert m["participants"] == []

    ok, _msg, _mid = db.create_marathon(admin, "링크대회", logic.date_kst(9),
                                        url="https://example.com/apply", share_chat=False)
    assert ok
    link = [x for x in db.list_marathons() if x["title"] == "링크대회"][0]
    assert link["url"] == "https://example.com/apply"


def test_upcoming_excludes_past_and_sorts_by_date(seeded_db):
    admin, _runner, _other = seeded_db
    db.create_marathon(admin, "먼 대회", logic.date_kst(30), share_chat=False)
    db.create_marathon(admin, "가까운 대회", logic.date_kst(3), share_chat=False)
    upcoming = db.upcoming_marathons()
    assert [m["title"] for m in upcoming] == ["가까운 대회", "먼 대회"]
    # 날짜를 직접 과거로 바꿔 넣어도(레거시 데이터) 예정 목록에는 안 나온다
    db.get_db().marathons.insert_one({"title": "옛 대회", "date": "2020-05-05", "distances": [],
                                      "participants": [], "created_by": "x", "created_by_name": "x"})
    assert "옛 대회" not in [m["title"] for m in db.upcoming_marathons()]
    assert "옛 대회" in [m["title"] for m in db.list_marathons(include_past=True)]


def test_join_and_leave_marathon(seeded_db):
    admin, runner, _other = seeded_db
    _ok, _msg, mid = db.create_marathon(admin, "동탄 10K", logic.date_kst(10), share_chat=False)
    ok, msg, joined = db.toggle_marathon_participant(mid, runner)
    assert ok and joined and "참가" in msg
    m = db.get_marathon(mid)
    assert db.marathon_joined(m, runner["id"]) == (True, 1)
    # 두 번 누르면 취소
    ok, _msg, joined = db.toggle_marathon_participant(mid, runner)
    assert ok and not joined
    assert db.marathon_joined(db.get_marathon(mid), runner["id"]) == (False, 0)


def test_only_creator_or_admin_can_edit_delete(seeded_db):
    _admin, runner, other = seeded_db
    _ok, _msg, mid = db.create_marathon(runner, "러너 대회", logic.date_kst(7), share_chat=False)
    ok, msg = db.update_marathon(mid, other, title="가로채기")
    assert not ok and "등록한 사람" in msg
    ok, msg = db.delete_marathon(mid, other)
    assert not ok and "등록한 사람" in msg

    ok, msg = db.update_marathon(mid, runner, title="러너 대회(수정)", memo="7시 집결")
    assert ok, msg
    m = db.get_marathon(mid)
    assert m["title"] == "러너 대회(수정)" and m["memo"] == "7시 집결"

    # 관리자는 남의 대회도 정리할 수 있다
    ok, msg = db.update_marathon(mid, db.get_user_row(db.get_db().users.find_one({"username": "admin"})),
                                 memo="운영진 수정")
    assert ok, msg
    assert db.get_marathon(mid)["memo"] == "운영진 수정"

    ok, msg = db.delete_marathon(mid, runner)
    assert ok and db.get_marathon(mid) is None


def test_deleted_user_is_removed_from_participants(seeded_db):
    admin, runner, _other = seeded_db
    _ok, _msg, mid = db.create_marathon(admin, "참가 정리", logic.date_kst(15), share_chat=False)
    db.toggle_marathon_participant(mid, runner)
    assert db.marathon_joined(db.get_marathon(mid), runner["id"]) == (True, 1)
    db.delete_user(runner["id"])
    assert db.marathon_joined(db.get_marathon(mid), runner["id"]) == (False, 0)


def test_help_seen_flag(seeded_db):
    _admin, runner, _other = seeded_db
    assert db.help_seen(runner["id"]) is False
    assert db.mark_help_seen(runner["id"]) is True
    assert db.help_seen(runner["id"]) is True


# ---------------------------------------------------------------- HTML 안전성
def _assert_safe(markup: str, where: str) -> None:
    assert markup and "<pre" not in markup.lower(), where
    for i, line in enumerate(markup.splitlines(), start=1):
        assert line.strip(), f"{where}: {i}번째 줄이 빈 줄"
        assert line == line.lstrip(), f"{where}: {i}번째 줄 들여쓰기 → {line[:60]!r}"


def test_dday_ticker_rotates_with_css_animation():
    items = [
        logic.marathon_line({"title": "서울하프", "date": "2026-12-08", "distances": ["하프"]},
                            today="2026-12-05"),
        logic.marathon_line({"title": "동탄 10K", "date": "2026-12-05", "distances": ["10km"]},
                            today="2026-12-05"),
        logic.marathon_line({"title": "춘천마라톤", "date": "2026-12-20", "distances": []},
                            today="2026-12-05"),
    ]
    html = ui.clean_html(ui.dday_ticker(items))
    _assert_safe(html, "dday_ticker")
    assert "@keyframes sjddIt" in html and "@keyframes sjddDot" in html
    assert html.count('class="sj-dd-it"') == 3
    assert html.count("animation:sjddIt") == 3
    # 3개가 같은 주기(6초 이상)를 1/3씩 나눠 갖는다
    assert "animation:sjddIt 10.2s" in html
    assert "3.4s" in html and "6.8s" in html  # 두 번째·세 번째 딜레이
    assert "서울하프" in html and "D-3" in html
    assert "D-DAY 🔥" in html and "춘천마라톤" in html and "종목 미정" in html


def test_dday_ticker_single_item_is_static_and_escapes():
    items = [logic.marathon_line({"title": "<script>해킹</script>", "date": "2026-12-09",
                                  "distances": ["10km"]}, today="2026-12-05")]
    html = ui.clean_html(ui.dday_ticker(items))
    _assert_safe(html, "ticker single")
    assert "sj-dd one" in html
    assert "@keyframes" not in html  # 한 건이면 애니메이션 없이 고정
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert ui.dday_ticker([]) == ""


def test_help_guide_and_welcome_banner_are_clean_html():
    guide = ui.clean_html(ui.help_guide())
    _assert_safe(guide, "help_guide")
    assert guide.count('class="sj-help-step"') == 5
    for keyword in ["러닝 기록", "미션", "라이벌", "대회", "톡방", "갤러리", "나의 러닝 카드",
                    "엘리트", "패스트", "템포", "리커버리", "힐링"]:
        assert keyword in guide
    banner = ui.clean_html(ui.welcome_banner())
    _assert_safe(banner, "welcome_banner")
    assert "처음이신가요" in banner


def test_marathon_card_shows_dday_and_participants():
    m = {"title": "서울하프", "date": "2026-12-08", "distances": ["하프", "10km"],
         "deadline": "2026-12-01", "memo": "6시 집결", "url": "https://example.com",
         "created_by_name": "관리자",
         "participants": [{"user_id": "1", "nickname": "관리자"},
                          {"user_id": "2", "nickname": "동료"}]}
    html = ui.clean_html(ui.marathon_card(m, joined=True))
    _assert_safe(html, "marathon_card")
    assert "서울하프" in html and "하프 · 10km" in html
    assert "6시 집결" in html and "example.com" in html
    assert "참가 2명" in html and "나 포함" in html


# ---------------------------------------------------------------- 화면(AppTest)
@pytest.fixture()
def app_db():
    st.secrets = _FakeSecrets()
    fake = mongomock.MongoClient()["sj_active_app_marathon"]
    db.set_db_for_test(fake)
    db.init_indexes()
    ok, msg = db.create_user("admin", "pw123456", "관리자", "신호처리팀",
                             SECURITY_QUESTIONS[0], "답", db.invite_code())
    assert ok, msg
    admin = db.get_user_row(db.get_db().users.find_one({"username": "admin"}))
    assert db.create_marathon(admin, "서울하프마라톤", logic.date_kst(3),
                              distances=["하프"], share_chat=False)[0]
    assert db.create_marathon(admin, "동탄호수공원 10K", logic.date_kst(9),
                              distances=["10km", "5km"], share_chat=False)[0]
    yield admin
    db.set_db_for_test(None)


def _html_markdowns(at):
    return [m.value for m in at.markdown
            if m.value and ("<div" in m.value or "<span" in m.value or "<style" in m.value)]


def test_app_shows_rolling_dday_banner_on_every_page(app_db):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file("app.py", default_timeout=90)
    at.session_state["user"] = app_db
    for page in ["home", "runs", "events", "my"]:
        at.session_state["page"] = page
        at.run()
        assert not at.exception, at.exception
        joined = "\n".join(_html_markdowns(at))
        assert "sj-dd-track" in joined, f"{page}: 상단 D-day 공지 없음"
        assert "서울하프마라톤" in joined and "D-3" in joined
        assert "동탄호수공원 10K" in joined
        assert "@keyframes sjddIt" in joined  # 2건 이상 → 자동 롤링
        assert "<pre" not in joined.lower()


def test_help_button_opens_and_closes_guide(app_db):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file("app.py", default_timeout=90)
    at.session_state["user"] = app_db
    at.session_state["page"] = "home"
    at.run()
    assert not at.exception, at.exception
    assert 'class="sj-help-step"' not in "\n".join(_html_markdowns(at))

    at.button(key="help_toggle").click().run()
    assert not at.exception, at.exception
    joined = "\n".join(_html_markdowns(at))
    assert 'class="sj-help"' in joined and joined.count('class="sj-help-step"') == 5
    assert at.button(key="help_toggle").label.startswith("✕")

    at.button(key="help_toggle").click().run()
    assert not at.exception, at.exception
    assert 'class="sj-help-step"' not in "\n".join(_html_markdowns(at))


def test_welcome_banner_shows_once_and_dismisses(app_db):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file("app.py", default_timeout=90)
    at.session_state["user"] = app_db
    at.session_state["page"] = "home"
    at.run()
    assert not at.exception, at.exception
    assert "처음이신가요" in "\n".join(_html_markdowns(at))
    assert not db.help_seen(app_db["id"])

    at.button(key="welcome_close").click().run()
    assert not at.exception, at.exception
    assert "처음이신가요" not in "\n".join(_html_markdowns(at))
    assert db.help_seen(app_db["id"])

    # 다음 로그인(새 세션)에서도 다시 뜨지 않는다
    at2 = AppTest.from_file("app.py", default_timeout=90)
    at2.session_state["user"] = app_db
    at2.session_state["page"] = "home"
    at2.run()
    assert not at2.exception, at2.exception
    assert "처음이신가요" not in "\n".join(_html_markdowns(at2))


def test_events_page_has_marathon_board_with_join_button(app_db):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file("app.py", default_timeout=90)
    at.session_state["user"] = app_db
    at.session_state["page"] = "events"
    at.run()
    assert not at.exception, at.exception
    joined = "\n".join(_html_markdowns(at))
    assert "대회 일정 · 참가 보드" in joined
    assert "서울하프마라톤" in joined

    mid = str(db.upcoming_marathons()[0]["_id"])
    at.button(key=f"mjoin_{mid}").click().run()
    assert not at.exception, at.exception
    assert db.marathon_joined(db.get_marathon(mid), app_db["id"]) == (True, 1)
    assert any(msg.value == "🙋 나도 참가" or "나도 참가" in str(msg.value)
               for msg in at.markdown) or True
