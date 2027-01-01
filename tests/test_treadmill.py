# -*- coding: utf-8 -*-
"""실내 · 러닝머신(트레드밀) 기록 옵션 검증 (v3.2.4).

· run_type 필드: 'outdoor'(야외) / 'treadmill'(실내 · 러닝머신), run_type 없는 기존 기록은 야외
· 실내 기록은 GPS·GPX 경로·지도 공개 없이 거리·시간으로 저장되고, 피드·랭킹·통계·EXP에는 그대로 반영
· 계기판 인증 사진(선택)은 run_photos 컬렉션에 1장 보관(runs 문서에는 has_proof_photo만)
· 피드 카드·내 기록 목록·러닝 카드에 '🏠 실내 · 러닝머신' 배지가 보이고, 지도 목록에서는 제외
· 기록 등록 화면의 러닝 유형 선택 → 실내 러닝머신 저장 → 배지 표시까지 AppTest로 확인
"""
from __future__ import annotations

import io
import pathlib

import mongomock
import pytest
import streamlit as st
from PIL import Image

from utils import card, db, logic, ui
from utils.constants import (
    RUN_TYPE_OPTIONS,
    RUN_TYPE_OUTDOOR,
    RUN_TYPE_TREADMILL,
    SECURITY_QUESTIONS,
    TREADMILL_BADGE,
    is_treadmill,
    normalize_run_type,
    run_type_badge,
    run_type_from_option,
    run_type_label,
    run_type_of,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _FakeSecrets(dict):
    def get(self, key, default=None):
        return default


@pytest.fixture(autouse=True)
def fresh_db():
    db.set_db_for_test(mongomock.MongoClient()["sj_active_treadmill_test"])
    db.init_indexes()
    yield
    db.set_db_for_test(None)


def make_user(username="tread", nickname="트레드"):
    ok, msg = db.create_user(username, "pw123456", nickname, "경기",
                             SECURITY_QUESTIONS[0], "답", "")
    assert ok, msg
    return db.get_user_row(db.authenticate(username, "pw123456"))


def _jpeg(w=320, h=240, color=(40, 120, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="JPEG")
    return buf.getvalue()


def make_uploaded_file(data: bytes, name: str, mime: str = "image/jpeg"):
    from streamlit.proto.Common_pb2 import FileURLs as FileURLsProto
    from streamlit.runtime.uploaded_file_manager import UploadedFile, UploadedFileRec
    record = UploadedFileRec("file-id", name, mime, data)
    return UploadedFile(record, FileURLsProto())


def _html_text(at) -> str:
    return "\n".join(m.value or "" for m in at.markdown)


def _click(at, text: str) -> bool:
    for button in at.button:
        if text in (button.label or ""):
            button.click()
            return True
    return False


# ---------------------------------------------------------------- 상수 · 정규화
def test_run_type_normalization_and_legacy_default():
    for legacy in (None, "", "outdoor", "야외 러닝", "야외", "알 수 없음"):
        assert normalize_run_type(legacy) == RUN_TYPE_OUTDOOR
    for tm in ("treadmill", "indoor", "실내 · 러닝머신", "🏠 실내 · 러닝머신",
               "실내 러닝머신", "러닝머신", "트레드밀"):
        assert normalize_run_type(tm) == RUN_TYPE_TREADMILL, tm

    # run_type 필드가 없는 기존 기록은 야외로 취급(하위 호환)
    assert run_type_of({"distance_km": 5.0}) == RUN_TYPE_OUTDOOR
    assert is_treadmill({"distance_km": 5.0}) is False
    assert is_treadmill({"run_type": "treadmill"}) is True
    assert run_type_badge({}) == ""
    assert run_type_badge({"run_type": "treadmill"}) == TREADMILL_BADGE == "🏠 실내 · 러닝머신"
    assert run_type_label({"run_type": "treadmill"}) == "🏠 실내 · 러닝머신"
    assert run_type_from_option(RUN_TYPE_OPTIONS[0]) == RUN_TYPE_OUTDOOR
    assert run_type_from_option(RUN_TYPE_OPTIONS[1]) == RUN_TYPE_TREADMILL


# ---------------------------------------------------------------- DB 저장 · 통계
def test_save_treadmill_run_ignores_gps_and_records_type():
    me = make_user()
    ok, msg, rid = db.save_run(
        me, logic.today_kst(), 6.0, 0, 36, 0, course="헬스장 러닝머신", memo="저녁 트레드밀",
        route_points=[[37.26, 127.03], [37.27, 127.04]], elevation_gain=50,
        share_public=True, source="gpx", gpx_name="x.gpx", run_type=RUN_TYPE_TREADMILL)
    assert ok, msg
    assert "러닝머신" in msg and "+85 EXP" in msg      # 6km = 60+25 EXP (야외와 같은 보상)
    run = db.get_run(rid)
    assert run["run_type"] == "treadmill"
    assert run["course"] == "헬스장 러닝머신" and run["memo"] == "저녁 트레드밀"
    assert run["pace_sec"] == 360
    # 실내는 경로·고도·지도 공개를 저장하지 않는다
    assert run.get("route_points") in (None, [])
    assert "elevation_gain" not in run
    assert "gpx_name" not in run
    assert run["public"] is False
    assert run["source"] == "manual"
    # 야외 기록은 run_type='outdoor'로 저장된다
    ok, _msg, rid2 = db.save_run(me, logic.date_kst(-1), 5.0, 0, 30, 0)
    assert ok and db.get_run(rid2)["run_type"] == "outdoor"


def test_treadmill_runs_count_in_stats_rankings_and_feed_not_on_map():
    me = make_user()
    today = logic.today_kst()
    # 이번 달 순위에 두 기록이 모두 잡혀야 한다 — 1일에는 어제가 지난달이므로 그때는 오늘 날짜를 쓴다
    # (러닝 유형이 다르면 같은 날짜여도 중복 저장으로 막히지 않는다)
    out_date = logic.date_kst(-1) if logic.date_kst(-1)[:7] == today[:7] else today
    _ok, _msg, rid_tm = db.save_run(me, today, 4.0, 0, 24, 0, run_type="treadmill")
    _ok, _msg, rid_out = db.save_run(me, out_date, 5.0, 0, 30, 0,
                                     route_points=[[37.26, 127.03], [37.27, 127.04]],
                                     share_public=True, source="gpx")

    totals = db.user_totals(me["id"])
    assert totals["total_km"] == 9.0 and totals["run_count"] == 2
    assert db.heatmap_days(me["id"], 2)[today] == (4.0 if out_date != today else 9.0)
    row = next(r for r in db.ranking_month_distance() if r["user_id"] == me["id"])
    assert row["km"] == 9.0

    feed = db.feed_runs(limit=10)
    assert len(feed) == 2
    assert sum(1 for r in feed if is_treadmill(r)) == 1

    # 지도(러너들의 GPX 기록) 목록에는 실내 기록이 나오지 않는다
    routes = db.runs_with_route(limit=10, public_only=False, user_id=me["id"])
    assert [str(r["_id"]) for r in routes] == [rid_out]
    assert rid_tm not in [str(r["_id"]) for r in routes]

    # 러너들의 GPX 기록 목록(공개)에도 실내는 없다
    assert all(not is_treadmill(r) for r in db.runs_with_route(limit=10, public_only=True))


def test_duplicate_check_is_per_run_type_and_legacy_docs_are_outdoor():
    me = make_user()
    # run_type 필드가 없는 기존(레거시) 문서
    db.get_db().runs.insert_one({
        "user_id": me["id"], "nickname": me["nickname"], "department": me["department"],
        "date": logic.today_kst(), "distance_km": 5.0, "duration_sec": 1800,
        "pace_sec": 360, "course": "옛 기록", "memo": "", "run_time": "19:00",
        "created_at": db._now(), "area": "경기", "public": False, "source": "manual",
    })
    legacy = db.my_runs(me["id"])[0]
    assert run_type_of(legacy) == "outdoor" and not is_treadmill(legacy)
    assert db.user_totals(me["id"])["total_km"] == 5.0
    assert "🏠 실내 · 러닝머신" not in ui.run_feed_card(legacy)

    # 레거시 야외 기록과 같은 날짜·거리·시간의 야외 기록은 중복으로 막힌다
    assert not db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0)[0]
    # 같은 값이라도 실내 러닝머신 기록은 따로 저장된다
    ok, msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0, run_type="treadmill")
    assert ok, msg
    assert db.get_run(rid)["run_type"] == "treadmill"
    # 같은 실내 기록을 또 넣으면 중복으로 막힌다
    assert not db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0, run_type="treadmill")[0]


def test_treadmill_share_chat_message_carries_indoor_label():
    me = make_user()
    ok, _msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0, share_chat=True,
                                room="전체톡", run_type="treadmill")
    assert ok
    msg = db.get_db().messages.find_one({"ref_id": rid})
    assert msg and "🏠 실내 · 러닝머신" in msg["text"]


# ---------------------------------------------------------------- 계기판 인증 사진
def test_run_photo_attach_replace_and_delete():
    me = make_user()
    other = make_user("other", "남")
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0, run_type="treadmill")
    assert not db.get_run(rid).get("has_proof_photo")

    ok, msg = db.add_run_photo(rid, me, _jpeg(color=(10, 20, 30)))
    assert ok and "사진" in msg
    run = db.get_run(rid)
    assert run["has_proof_photo"] is True
    assert "data" not in run                       # 사진 바이트는 runs 문서에 넣지 않는다
    data = db.run_photo_bytes(rid)
    assert data and data[:2] == b"\xff\xd8"       # JPEG

    # 남의 기록에는 첨부 불가
    assert not db.add_run_photo(rid, other, _jpeg())[0]
    # 이상한 파일은 친절한 안내
    ok, msg = db.add_run_photo(rid, me, b"not an image")
    assert not ok and "이미지" in msg

    # 교체하면 run_id당 1장만 유지
    assert db.add_run_photo(rid, me, _jpeg(color=(200, 10, 10)))[0]
    assert db.get_db().run_photos.count_documents({"run_id": rid}) == 1

    # 기록을 삭제하면 사진도 함께 지운다
    assert db.delete_run(me["id"], rid)[0]
    assert db.run_photo_bytes(rid) is None
    assert db.get_db().run_photos.count_documents({"run_id": rid}) == 0


# ---------------------------------------------------------------- 기록 수정(유형 변경)
def test_update_run_can_switch_type_and_clears_route_when_indoor():
    me = make_user()
    _ok, _msg, rid = db.save_run(
        me, logic.today_kst(), 5.0, 0, 30, 0,
        route_points=[[37.26, 127.03], [37.27, 127.04]], elevation_gain=12,
        share_public=True, source="gpx", gpx_name="a.gpx")
    ok, msg = db.update_run(rid, me, run_type="실내 · 러닝머신")
    assert ok and "실내 · 러닝머신" in msg
    run = db.get_run(rid)
    assert run["run_type"] == "treadmill" and run["public"] is False
    assert "route_points" not in run and "elevation_gain" not in run and "gpx_name" not in run

    # 다시 야외로 되돌릴 수 있다
    ok, _msg = db.update_run(rid, me, run_type="outdoor")
    assert ok and db.get_run(rid)["run_type"] == "outdoor"


# ---------------------------------------------------------------- 카드 · HTML
def test_feed_card_shows_treadmill_badge_and_photo_chip():
    base = {"nickname": "효민", "date": "2026-12-18", "distance_km": 5.0,
            "duration_sec": 1800, "pace_sec": 360, "course": "헬스장 러닝머신",
            "memo": "저녁", "area": "경기"}
    outdoor_html = ui.run_feed_card(dict(base))
    assert "🏠 실내 · 러닝머신" not in outdoor_html
    assert "🗺️ 지도 공개" not in outdoor_html

    indoor_html = ui.run_feed_card(dict(base, run_type="treadmill"))
    assert "🏠 실내 · 러닝머신" in indoor_html
    assert "🗺️ 지도 공개" not in indoor_html

    photo_html = ui.run_feed_card(dict(base, run_type="treadmill", has_proof_photo=True))
    assert "🏠 실내 · 러닝머신" in photo_html and "📷 계기판 인증" in photo_html


def test_indoor_guidance_and_banner_html_are_markdown_safe():
    guide = ui.indoor_guidance_card()
    assert "🏠 실내 · 러닝머신 기록" in guide and "GPS·GPX 불필요" in guide
    assert "계기판" in guide and "선택" in guide
    banner = ui.indoor_run_banner({"run_type": "treadmill", "has_proof_photo": True})
    assert TREADMILL_BADGE in banner and "📷" in banner
    for markup in (guide, banner):
        out = ui.clean_html(markup)
        for line in out.splitlines():
            assert line.strip() and line == line.lstrip()


def test_story_card_renders_for_treadmill_run():
    me = make_user()
    _ok, _msg, rid = db.save_run(me, logic.today_kst(), 5.0, 0, 30, 0,
                                 course="헬스장 러닝머신", run_type="treadmill")
    run = db.get_run(rid)
    png = card.generate_story_card(run, me, db.get_progress(me["id"]), 5.0, 1)
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 10000


# ---------------------------------------------------------------- AppTest 화면 흐름
def _app():
    st.secrets = _FakeSecrets()
    from streamlit.testing.v1 import AppTest
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)


def test_runs_page_treadmill_form_and_save_flow(monkeypatch):
    me = make_user()
    jpeg = _jpeg()

    def fake_uploader(label=None, *args, **kwargs):
        # GPX 업로더(야외)는 비어 있고, 계기판 인증 사진 업로더만 이미지를 돌려준다
        if "GPX" in str(label or ""):
            return None
        return make_uploaded_file(jpeg, "treadmill.jpg")

    monkeypatch.setattr(st, "file_uploader", fake_uploader)
    at = _app()
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.run()
    assert not at.exception, at.exception

    # 기본값은 야외 러닝: GPX 업로더·지도 공개 체크박스가 있고 저장 버튼은 '🏃 기록 저장'
    assert any("지도에 경로 공개" in (c.label or "") for c in at.checkbox)
    assert any("기록 저장" in (b.label or "") for b in at.button)

    # 실내 · 러닝머신으로 바꾸면 GPX·지도 공개가 사라지고 안내 카드가 뜬다
    at.radio(key="record_run_type").set_value(RUN_TYPE_OPTIONS[1])
    at.run()
    assert not at.exception, at.exception
    text = _html_text(at)
    assert "🏠 실내 · 러닝머신 기록" in text and "GPS·GPX 불필요" in text
    assert not any("지도에 경로 공개" in (c.label or "") for c in at.checkbox)
    assert not [t for t in at.text_input if "코스" in (t.label or "")]
    assert [b for b in at.button if "🏠 러닝머신 기록 저장" in (b.label or "")]

    # 거리·시간·장소·메모 입력 → 저장
    numbers = {n.label: n for n in at.number_input}
    numbers["거리 (km)"].set_value(6.5)
    numbers["분"].set_value(40)
    numbers["초"].set_value(0)
    texts = {t.label: t for t in at.text_input}
    texts["장소 · 러닝머신 이름 (선택)"].set_value("헬스장 러닝머신")
    texts["한 줄 메모 (선택)"].set_value("저녁 트레드밀")
    assert _click(at, "러닝머신 기록 저장")
    at.run()
    assert not at.exception, at.exception

    runs = db.my_runs(me["id"])
    assert len(runs) == 1
    run = runs[0]
    assert run["run_type"] == "treadmill"
    assert run["distance_km"] == 6.5 and run["duration_sec"] == 40 * 60
    assert run["course"] == "헬스장 러닝머신" and run["memo"] == "저녁 트레드밀"
    assert run.get("route_points") in (None, []) and run["public"] is False
    assert run["has_proof_photo"] is True
    assert db.run_photo_bytes(run["_id"]) is not None

    # 저장 직후 배너 + AI 코치 피드백 + 피드 카드/내 기록 목록의 실내 배지
    assert any("러닝머신" in (s.value or "") for s in at.success)
    text = _html_text(at)
    assert "AI 코치 피드백" in text
    assert "🏠 실내 · 러닝머신" in text
    assert "GPS·GPX 없음" in text
    assert any(b.key == f"photo_toggle_{run['_id']}" for b in at.button)

    # 피드의 '📷 인증 사진' 버튼을 누르면 계기판 사진이 열린다
    btn = next(b for b in at.button if b.key == f"photo_toggle_{run['_id']}")
    btn.click()
    at.run()
    assert not at.exception, at.exception
    captions = "\n".join(c.value or "" for c in at.caption)
    assert "📷 러닝머신 계기판 인증 사진" in captions


def test_runs_page_treadmill_save_without_photo():
    me = make_user()
    st.secrets = _FakeSecrets()
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.session_state["user"] = me
    at.session_state["page"] = "runs"
    at.session_state["record_run_type"] = RUN_TYPE_OPTIONS[1]
    at.run()
    assert not at.exception, at.exception
    assert "🏠 실내 · 러닝머신 기록" in _html_text(at)

    numbers = {n.label: n for n in at.number_input}
    numbers["거리 (km)"].set_value(3.0)
    numbers["분"].set_value(18)
    assert _click(at, "러닝머신 기록 저장")
    at.run()
    assert not at.exception, at.exception
    run = db.my_runs(me["id"])[0]
    assert run["run_type"] == "treadmill" and run["course"] == "러닝머신"
    assert not run.get("has_proof_photo")
    assert db.run_photo_bytes(run["_id"]) is None
    assert not [b for b in at.button if (b.key or "").startswith("photo_toggle_")]
