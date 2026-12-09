# -*- coding: utf-8 -*-
"""🏆 명예의 전당(공식 대회 기록) 회귀 테스트.

- 순수 로직(logic): 종목 정규화·기록 문자열 파싱/표기·기록 타당성·1·2·3위 정렬
- 데이터 계층(db): 공식 기록 등록(회원=확인 대기, 관리자=즉시 인정)·중복/날짜/기록 검증,
  승인·반려 권한, 수정 시 재확인, 삭제 권한, 기존 기록 가져오기(중복 건너뜀)
- HTML(ui): 1·2·3위 행이 마크다운에 안전하고 사용자 입력을 이스케이프하는지
- 화면(AppTest): 전당 화면에 4개 종목 카드·내 기록·등록 폼이 뜨고 오류가 없는지
"""
from __future__ import annotations

import mongomock
import pytest
import streamlit as st

from utils import db, logic, ui
from utils.constants import HOF_EVENT_KEYS, SECURITY_QUESTIONS


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


# ---------------------------------------------------------------- 순수 로직
def test_hof_event_key_normalizes_aliases():
    assert logic.hof_event_key("5km") == "5k"
    assert logic.hof_event_key("5K") == "5k"
    assert logic.hof_event_key("10km") == "10k"
    assert logic.hof_event_key("하프") == "half"
    assert logic.hof_event_key("Half") == "half"
    assert logic.hof_event_key("21.0975km") == "half"
    assert logic.hof_event_key("풀") == "full"
    assert logic.hof_event_key("42.195") == "full"
    assert logic.hof_event_key("엉망") is None
    assert logic.hof_event_key("") is None
    assert logic.hof_event_key(None) is None


def test_hof_event_from_km_only_clear_distances():
    assert logic.hof_event_from_km(5.0) == "5k"
    assert logic.hof_event_from_km(10.4) == "10k"
    assert logic.hof_event_from_km(21.1) == "half"
    assert logic.hof_event_from_km(42.0) == "full"
    assert logic.hof_event_from_km(7.0) is None
    assert logic.hof_event_from_km(0) is None


def test_parse_and_format_record_time():
    assert logic.parse_record_time("00:45:12") == 45 * 60 + 12
    assert logic.parse_record_time("45:12") == 45 * 60 + 12
    assert logic.parse_record_time("3:15:42") == 3 * 3600 + 15 * 60 + 42
    assert logic.parse_record_time("45:75") is None      # 초 60 이상
    assert logic.parse_record_time("1:75:00") is None    # 분 60 이상
    assert logic.parse_record_time("45") is None
    assert logic.parse_record_time("") is None
    assert logic.fmt_record_time(2712) == "00:45:12"
    assert logic.fmt_record_time(11742) == "03:15:42"
    assert logic.fmt_record_time(0) == "00:00:00"


def test_record_time_problem_rejects_impossible_times():
    assert logic.record_time_problem("10k", 2712) is None
    assert logic.record_time_problem("full", 11742) is None
    assert logic.record_time_problem("10k", 0)            # 기록 없음
    assert logic.record_time_problem("full", 600)         # 42km를 10분? (2:30/km 미만)
    assert logic.record_time_problem("5k", 5 * 3600)      # 5km 상한 초과
    assert "종목" in logic.record_time_problem("없는종목", 2712)


def _rec(uid, nick, event, sec, date, status="approved", dept="신호처리팀"):
    return {"user_id": uid, "nickname": nick, "department": dept, "event": event,
            "time_sec": sec, "race_name": f"{nick} 대회", "race_date": date, "status": status}


def test_hof_board_ranks_top3_best_record_per_person():
    records = [
        _rec("u1", "가", "10km", 3000, "2026-10-01"),
        _rec("u1", "가", "10k", 2900, "2026-11-01"),   # 같은 사람의 더 좋은 기록만
        _rec("u2", "나", "10k", 2950, "2026-09-01"),
        _rec("u3", "다", "10k", 2800, "2026-08-01"),
        _rec("u4", "라", "10k", 3100, "2026-07-01"),   # 4위 → TOP 3에서 제외
        _rec("u5", "마", "10k", 2000, "2026-06-01", status="pending"),  # 확인 중 → 제외
    ]
    board = logic.hof_board(records, top=3)
    rows = board["10k"]
    assert [r["nickname"] for r in rows] == ["다", "가", "나"]
    assert [r["rank"] for r in rows] == [1, 2, 3]
    assert rows[1]["time_sec"] == 2900 and rows[1]["time_label"] == "00:48:20"
    assert board["5k"] == [] and board["half"] == [] and board["full"] == []


def test_hof_board_tie_breaks_by_earlier_race_date():
    records = [
        _rec("u1", "가", "5k", 1200, "2026-10-01"),
        _rec("u2", "나", "5k", 1200, "2026-09-01"),
    ]
    rows = logic.hof_board(records)["5k"]
    assert [r["nickname"] for r in rows] == ["나", "가"]


def test_hof_participant_count_counts_people_not_records():
    records = [
        _rec("u1", "가", "10k", 3000, "2026-10-01"),
        _rec("u1", "가", "10k", 2900, "2026-11-01"),
        _rec("u2", "나", "10k", 2950, "2026-09-01"),
        _rec("u3", "다", "10k", 2000, "2026-09-02", status="pending"),
    ]
    counts = logic.hof_participant_count(records)
    assert counts["10k"] == 2
    assert counts["full"] == 0


# ---------------------------------------------------------------- 데이터 계층
@pytest.fixture()
def seeded_db():
    st.secrets = _FakeSecrets()
    fake = mongomock.MongoClient()["sj_active_hall_test"]
    db.set_db_for_test(fake)
    db.init_indexes()
    for username, nickname, dept in (("admin", "관리자", "신호처리팀"),
                                     ("runner", "동료", "품질팀"),
                                     ("other", "다른사람", "영업1팀")):
        ok, msg = db.create_user(username, "pw123456", nickname, dept,
                                 SECURITY_QUESTIONS[0], "답", db.invite_code())
        assert ok, msg
    admin = db.get_user_row(db.get_db().users.find_one({"username": "admin"}))
    runner = db.get_user_row(db.get_db().users.find_one({"username": "runner"}))
    other = db.get_user_row(db.get_db().users.find_one({"username": "other"}))
    assert admin.get("is_admin")
    assert not runner.get("is_admin")
    yield admin, runner, other
    db.set_db_for_test(None)


def test_member_record_is_pending_admin_record_is_approved(seeded_db):
    admin, runner, _other = seeded_db
    ok, msg, rid = db.add_race_record(runner, "10km", "2026 서울하프마라톤", "2026-10-18",
                                      hours=0, minutes=45, seconds=12)
    assert ok, msg
    assert db.get_db().race_records.find_one({"_id": db._oid(rid)})["status"] == "pending"
    ok, msg, _rid2 = db.add_race_record(admin, "10km", "운영진 대회", "2026-09-01",
                                        hours=0, minutes=50, seconds=0)
    assert ok and "명예의 전당" in msg
    statuses = {r["race_name"]: r["status"] for r in db.list_race_records()}
    assert statuses["2026 서울하프마라톤"] == "pending"
    assert statuses["운영진 대회"] == "approved"


def test_add_race_record_validates_terms(seeded_db):
    _admin, runner, _other = seeded_db
    ok, msg, _ = db.add_race_record(runner, "", "대회", "2026-10-18", 0, 45, 0)
    assert not ok and "종목" in msg
    ok, msg, _ = db.add_race_record(runner, "10km", "  ", "2026-10-18", 0, 45, 0)
    assert not ok and "대회명" in msg
    future = logic.date_kst(5)
    ok, msg, _ = db.add_race_record(runner, "10km", "미래대회", future, 0, 45, 0)
    assert not ok and "날짜" in msg
    ok, msg, _ = db.add_race_record(runner, "10km", "대회", "2026-10-18", 0, 0, 0)
    assert not ok and "기록" in msg
    ok, msg, _ = db.add_race_record(runner, "full", "대회", "2026-10-18", 0, 30, 0)
    assert not ok and "빨라요" in msg
    ok, _msg, _ = db.add_race_record(runner, "10km", "정상대회", "2026-10-18", 0, 45, 12)
    assert ok
    ok, msg, _ = db.add_race_record(runner, "10km", "정상대회", "2026-10-18", 0, 44, 0)
    assert not ok and "이미 등록" in msg


def test_practice_runs_never_reach_hall_of_fame(seeded_db):
    _admin, runner, _other = seeded_db
    assert db.save_run(runner, "2026-12-08", 10.0, 0, 44, 0, course="수원천")[0]
    assert db.save_run(runner, "2026-12-07", 21.1, 1, 45, 0, course="광교호수공원")[0]
    board = db.hall_of_fame()
    assert all(rows == [] for rows in board.values())
    assert sum(db.hall_of_fame_counts().values()) == 0


def test_approve_and_reject_require_admin(seeded_db):
    admin, runner, _other = seeded_db
    ok, _msg, rid = db.add_race_record(runner, "half", "2026 춘천마라톤", "2026-10-25", 1, 52, 30)
    assert ok
    ok, msg = db.approve_race_record(rid, runner)
    assert not ok and "관리자" in msg
    ok, msg = db.reject_race_record(rid, runner, "사유")
    assert not ok
    assert db.pending_race_record_count() == 1
    ok, msg = db.approve_race_record(rid, admin)
    assert ok and "승인" in msg
    assert db.pending_race_record_count() == 0
    rows = db.hall_of_fame()["half"]
    assert len(rows) == 1 and rows[0]["nickname"] == "동료"
    assert rows[0]["time_label"] == "01:52:30"

    ok, _msg, rid2 = db.add_race_record(runner, "5k", "5K 대회", "2026-09-01", 0, 21, 30)
    assert ok
    ok, msg = db.reject_race_record(rid2, admin, "증빙 확인 불가")
    assert ok
    rec = db.get_db().race_records.find_one({"_id": db._oid(rid2)})
    assert rec["status"] == "rejected" and rec["reject_reason"] == "증빙 확인 불가"
    assert db.hall_of_fame()["5k"] == []


def test_update_resets_to_pending_for_member_and_keeps_approved_for_admin(seeded_db):
    admin, runner, _other = seeded_db
    ok, _msg, rid = db.add_race_record(admin, "10km", "대회", "2026-10-18", 0, 45, 12)
    assert ok
    ok, msg = db.update_race_record(rid, runner, hours=0, minutes=44, seconds=0)
    assert not ok and "올린 사람" in msg            # 남의 기록은 못 고침
    ok, msg = db.update_race_record(rid, admin, hours=0, minutes=44, seconds=0)
    assert ok
    rec = db.get_db().race_records.find_one({"_id": db._oid(rid)})
    assert rec["status"] == "approved" and rec["time_sec"] == 44 * 60

    ok, _msg, rid2 = db.add_race_record(runner, "10km", "내 대회", "2026-09-18", 0, 50, 0)
    assert ok, "회원 기록 등록"
    db.approve_race_record(rid2, admin)
    assert db.hall_of_fame()["10k"]
    ok, msg = db.update_race_record(rid2, runner, hours=0, minutes=49, seconds=0)
    assert ok and "확인 후" in msg
    rec2 = db.get_db().race_records.find_one({"_id": db._oid(rid2)})
    assert rec2["status"] == "pending"
    assert rec2["time_sec"] == 49 * 60
    assert all(r["nickname"] != "동료" for r in db.hall_of_fame()["10k"])


def test_delete_permissions_and_hall_refresh(seeded_db):
    admin, runner, other = seeded_db
    ok, _msg, rid = db.add_race_record(runner, "10km", "대회", "2026-10-18", 0, 45, 12)
    assert ok
    db.approve_race_record(rid, admin)
    assert db.hall_of_fame()["10k"]
    ok, msg = db.delete_race_record(rid, other)
    assert not ok
    ok, msg = db.delete_race_record(rid, runner)
    assert ok
    assert db.hall_of_fame()["10k"] == []
    assert db.my_race_records(runner["id"]) == []


def test_my_race_records_and_pending_list(seeded_db):
    _admin, runner, _other = seeded_db
    db.add_race_record(runner, "10km", "A", "2026-09-01", 0, 50, 0)
    db.add_race_record(runner, "half", "B", "2026-10-01", 1, 50, 0)
    mine = db.my_race_records(runner["id"])
    assert [r["race_name"] for r in mine] == ["B", "A"]
    assert len(db.pending_race_records()) == 2
    assert db.pending_race_record_count() == 2


def test_import_legacy_official_runs_is_idempotent(seeded_db):
    admin, runner, _other = seeded_db
    # 기존 runs에 '공식 대회' 표시가 있는 기록(과거 데이터 호환)
    db.get_db().runs.insert_one({
        "user_id": runner["id"], "nickname": runner["nickname"], "department": runner["department"],
        "date": "2026-05-03", "distance_km": 42.195, "duration_sec": 3 * 3600 + 45 * 60,
        "pace_sec": 0, "course": "서울마라톤", "memo": "",
        "official": True, "race_name": "2026 서울마라톤", "created_at": db._now(),
    })
    preview = db.import_legacy_official_records(admin, dry_run=True)
    assert preview["ok"] and preview["found"] == 1 and preview["imported"] == 0
    assert preview["rows"][0]["status"] == "가져올 예정"
    assert db.list_race_records() == []                 # 미리보기는 저장하지 않음
    done = db.import_legacy_official_records(admin, dry_run=False)
    assert done["imported"] == 1
    rows = db.hall_of_fame()["full"]
    assert rows and rows[0]["nickname"] == "동료" and rows[0]["time_label"] == "03:45:00"
    again = db.import_legacy_official_records(admin, dry_run=False)
    assert again["imported"] == 0 and again["skipped"] == 1
    not_admin = db.import_legacy_official_records(runner, dry_run=True)
    assert not not_admin["ok"]


# ---------------------------------------------------------------- HTML
def test_hof_row_is_markdown_safe_and_escaped():
    markup = ui.clean_html(ui.hof_row(1, "<b>동료</b>", "품질팀", "00:45:12",
                                      "2026 <서울> 마라톤", "2026-10-18", pace_sec=271))
    assert "<pre" not in markup.lower()
    for line in markup.splitlines():
        assert line.strip() and line == line.lstrip()
    assert "&lt;b&gt;동료&lt;/b&gt;" in markup
    assert "2026 &lt;서울&gt; 마라톤" in markup
    assert "00:45:12" in markup and "🥇" in markup and "10/18" in markup


def test_hof_row_medals_and_me_chip():
    assert "🥈" in ui.hof_row(2, "나", "기타", "01:00:00")
    assert "🥉" in ui.hof_row(3, "나", "기타", "01:00:00")
    assert "나<" in ui.hof_row(1, "나", "기타", "00:20:00", is_me=True)


# ---------------------------------------------------------------- 화면
def test_hall_page_renders_four_events_and_my_form(seeded_db):
    from streamlit.testing.v1 import AppTest

    admin, runner, _other = seeded_db
    db.add_race_record(admin, "10km", "2026 서울하프마라톤", "2026-10-18", 0, 45, 12)
    db.add_race_record(runner, "full", "2026 춘천마라톤", "2026-10-25", 3, 45, 0)
    at = AppTest.from_file("app.py", default_timeout=90)
    at.session_state["user"] = runner
    at.session_state["page"] = "hall"
    at.run()
    assert not at.exception, at.exception
    assert not [e.value for e in at.error]
    html = "\n".join(m.value or "" for m in at.markdown)
    for label in ("5KM", "10KM", "Half", "Full"):
        assert f"🏆 {label}" in html
    assert "00:45:12" in html                     # 관리자 기록이 바로 전당에
    assert "운영진 확인 중" in html                # 회원이 올린 기록은 확인 대기로 표시
    assert "내 공식 기록" in html
    assert any(b.label == "🏆 공식 기록 등록" for b in at.button)


def test_admin_sees_pending_notice_and_hall_tab(seeded_db):
    from streamlit.testing.v1 import AppTest

    admin, runner, _other = seeded_db
    db.add_race_record(runner, "half", "2026 하프", "2026-10-25", 1, 52, 30)
    at = AppTest.from_file("app.py", default_timeout=90)
    at.session_state["user"] = admin
    at.session_state["page"] = "admin"
    at.run()
    assert not at.exception, at.exception
    body = "\n".join((m.value or "") for m in at.markdown)
    assert "명예의 전당 관리" in body
    labels = [b.label for b in at.button]
    assert "✅ 승인" in labels and "⛔ 반려" in labels
    # 승인 버튼을 누르면 전당에 바로 반영된다
    approve = next(b for b in at.button if b.label == "✅ 승인")
    approve.click().run()
    assert not at.exception, at.exception
    assert [r["nickname"] for r in db.hall_of_fame()["half"]] == ["동료"]


def test_hall_events_constant_matches_keys():
    assert HOF_EVENT_KEYS == ["5k", "10k", "half", "full"]


def test_empty_hall_and_past_marathon_prefill(seeded_db):
    """기록이 없으면 빈 안내가 뜨고, 지난 대회 카드의 버튼으로 대회명·날짜·종목이 채워진다."""
    from streamlit.testing.v1 import AppTest

    _admin, runner, _other = seeded_db
    db.get_db().marathons.insert_one({
        "title": "2026 지난대회", "date": "2026-11-15", "distances": ["하프", "10km"],
        "deadline": "", "memo": "", "url": "", "participants": [],
        "created_by": runner["id"], "created_by_name": runner["nickname"],
        "created_at": db._now(),
    })
    at = AppTest.from_file("app.py", default_timeout=90)
    at.session_state["user"] = runner
    at.session_state["page"] = "hall"
    at.run()
    assert not at.exception, at.exception
    assert any("아직 공식 대회 기록이 없어요" in (m.value or "") for m in at.markdown)
    # 등록 폼은 기록이 없을 때 펼쳐져 있다
    assert "➕ 공식 기록 등록" in [e.label for e in at.expander]

    at.session_state["page"] = "events"
    at.run()
    assert not at.exception, at.exception
    btn = next(b for b in at.button if b.label == "🏆 2026 지난대회 공식 기록 등록")
    btn.click().run()
    assert not at.exception, at.exception
    assert at.session_state["page"] == "hall"
    assert [t.value for t in at.text_input if t.label == "대회명"] == ["2026 지난대회"]
    assert [s.value for s in at.selectbox if s.label == "종목"] == ["Half"]
    assert [d.value.isoformat() for d in at.date_input if d.label == "대회 날짜"] == ["2026-11-15"]
