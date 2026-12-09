# -*- coding: utf-8 -*-
"""🏆 명예의 전당 — 공식 마라톤 대회 기록만 종목별 1·2·3위로 보여준다.

- 종목: 5KM · 10KM · Half · Full (공식 대회 거리 기준)
- 개인 러닝(연습·자유 러닝)은 집계하지 않는다. 회원이 올린 공식 대회 기록은
  운영진(관리자) 확인을 거쳐 전당에 오르고, 관리자가 올린 기록은 바로 인정된다.
- 한 사람이 같은 종목에 여러 기록을 올렸으면 가장 좋은 기록 하나만 포디움에 올라간다.
"""
import streamlit as st

from utils import db, logic, ui
from utils.constants import HOF_EVENT_BY_KEY, HOF_EVENT_KEYS, HOF_LABELS
from utils.flash import flash

STATUS_CHIP = {"approved": ("공식 인정", "volt"), "pending": ("운영진 확인 중", "gold"),
               "rejected": ("반려됨", "coral")}


def _km_label(key: str) -> str:
    km = HOF_EVENT_BY_KEY[key]["km"]
    return f"{km:g}km"


def _event_block(key: str, rows: list, count: int, me_uid: str) -> None:
    label = HOF_LABELS[key]
    if rows:
        body = "".join(
            ui.hof_row(r["rank"], r["nickname"], r["department"], r["time_label"],
                       r.get("race_name", ""), r.get("race_date", ""), r.get("pace_sec"),
                       is_me=str(r.get("user_id")) == str(me_uid))
            for r in rows
        )
    else:
        body = (f'<div class="sj-hof-empty">아직 {label} 공식 기록이 없어요 — '
                f'첫 기록의 주인공이 되어보세요!</div>')
    ui.md(
        f'<div class="sj-card sj-hof">'
        f'<div class="sj-row" style="margin-bottom:9px">'
        f'<div><div class="sj-h2" style="margin:0">🏆 {label}</div>'
        f'<div class="sj-muted" style="font-size:11px">{_km_label(key)} · 공식 대회 기록</div></div>'
        f'<span class="sj-chip {"gold" if count else ""}">공식 {count}명</span>'
        f'</div>{body}</div>'
    )


def _marathon_picker():
    """지난 대회 보드에 등록된 대회를 고르면 대회명·날짜·종목을 미리 채워준다."""
    today = logic.today_kst()
    past = [m for m in db.list_marathons(include_past=True, limit=100)
            if str(m.get("date") or "")[:10] < today]
    prefill = st.session_state.get("hof_prefill") or {}
    options = ["직접 입력"]
    mapping = {"직접 입력": {}}
    if prefill:
        label = f'선택한 대회 · {prefill.get("race_name", "")}'
        options.insert(0, label)
        mapping[label] = prefill
    for m in sorted(past, key=lambda x: str(x.get("date")), reverse=True):
        text = f'{m.get("title", "")} · {str(m.get("date"))[5:]}'
        dist = ", ".join(m.get("distances") or [])
        label = f"{text} ({dist})" if dist else text
        while label in mapping:
            label += " "
        options.append(label)
        mapping[label] = {"race_name": m.get("title", ""),
                          "race_date": str(m.get("date") or "")[:10],
                          "event": next((logic.hof_event_key(d) for d in (m.get("distances") or [])
                                         if logic.hof_event_key(d)), None),
                          "marathon_id": str(m.get("_id", ""))}
    choice = st.selectbox("지난 대회에서 선택 (선택)", options, key="hof_marathon_pick",
                          help="대회 일정 보드에 등록된 지난 대회를 고르면 대회명·날짜·종목이 자동으로 채워져요.")
    return mapping.get(choice) or {}


def _record_form(user: dict) -> None:
    pre = _marathon_picker()
    today = logic.now_kst().date()
    try:
        default_date = logic.parse_date(pre.get("race_date")) if pre.get("race_date") else today
    except Exception:
        default_date = today
    if default_date > today:
        default_date = today
    event_labels = [HOF_LABELS[k] for k in HOF_EVENT_KEYS]
    pre_event = pre.get("event") if pre.get("event") in HOF_EVENT_KEYS else "10k"
    with st.form("hof_form", clear_on_submit=True):
        c0, c1, c2 = st.columns([1, 1.5, 1])
        with c0:
            event_label = st.selectbox("종목", event_labels, index=event_labels.index(HOF_LABELS[pre_event]))
        with c1:
            race_name = st.text_input("대회명", value=pre.get("race_name", ""),
                                      placeholder="예: 2026 춘천마라톤")
        with c2:
            race_date = st.date_input("대회 날짜", value=default_date, max_value=today,
                                      format="YYYY-MM-DD")
        ui.md('<div class="sj-muted" style="font-size:12px;margin-bottom:2px">공식 기록 (칩 기록 기준)</div>')
        h1, h2, h3 = st.columns(3)
        hours = h1.number_input("시", min_value=0, max_value=9, value=0, step=1)
        minutes = h2.number_input("분", min_value=0, max_value=59, value=45, step=1)
        seconds = h3.number_input("초", min_value=0, max_value=59, value=0, step=5)
        proof = st.text_input("기록 증빙 링크 (선택)", placeholder="대회 기록 조회 페이지 · 결과 포스터 링크",
                              help="주최 측 공식 기록 페이지가 있으면 붙여 주세요. 운영진 확인에 도움이 돼요.")
        note = st.text_input("메모 (선택)", max_chars=100, placeholder="예: 첫 하프 완주")
        submitted = st.form_submit_button("🏆 공식 기록 등록", type="primary", use_container_width=True)
    if not submitted:
        return
    key = logic.hof_event_key(event_label)
    with st.spinner("공식 기록을 등록하고 있어요..."):
        ok, msg, _rid = db.add_race_record(
            user, key, race_name, race_date.isoformat(),
            hours=hours, minutes=minutes, seconds=seconds,
            proof_url=proof, note=note, marathon_id=pre.get("marathon_id", ""))
    st.session_state.pop("hof_prefill", None)
    flash(msg, "success" if ok else "error")
    if ok:
        st.rerun()


def _my_record_card(r: dict, user: dict) -> None:
    rid = str(r["_id"])
    key = logic.hof_event_key(r.get("event")) or ""
    label = HOF_LABELS.get(key, "?")
    status = r.get("status") or "approved"
    text, cls = STATUS_CHIP.get(status, ("공식 인정", "volt"))
    when = ""
    if r.get("race_date"):
        try:
            when = logic.parse_date(r["race_date"]).strftime("%Y.%m.%d")
        except Exception:
            when = str(r.get("race_date"))[:10]
    time_label = logic.fmt_record_time(r.get("time_sec"))
    pace = logic.fmt_pace(logic.calc_pace(r.get("time_sec"), HOF_EVENT_BY_KEY[key]["km"])) if key else "-"
    reason = ""
    if status == "rejected" and r.get("reject_reason"):
        reason = (f'<div class="m" style="color:#FF9E9E;margin-top:3px">'
                  f'반려 사유 · {ui.esc(r["reject_reason"])}</div>')
    note = (f'<div class="m" style="margin-top:3px">{ui.esc(r.get("note"))}</div>'
            if r.get("note") else "")
    approved = f' · 승인 {ui.esc(r["approved_by"])}' if r.get("approved_by") else ""
    ui.md(
        f'<div class="sj-card" style="padding:13px;margin-bottom:9px">'
        f'<div class="sj-row">'
        f'<div><span class="sj-chip">{label}</span> '
        f'<span class="sj-chip {cls}">{text}</span></div>'
        f'<div class="sj-hof-time">{ui.esc(time_label)}<small>{pace}/km</small></div>'
        f'</div>'
        f'<div class="t" style="font-weight:900;font-size:14px;margin-top:7px">🏁 {ui.esc(r.get("race_name", ""))}</div>'
        f'<div class="m" style="font-size:11px;color:#8A99A0">{ui.esc(when)}{approved}</div>'
        f'{note}{reason}</div>'
    )
    if st.button("🗑 삭제", key=f"hof_del_{rid}", use_container_width=True):
        st.session_state[f"hof_del_ok_{rid}"] = True
    if st.session_state.get(f"hof_del_ok_{rid}"):
        st.error("이 공식 기록을 정말 삭제할까요? 명예의 전당에서도 내려가요.")
        cc1, cc2 = st.columns(2)
        with cc1:
            if st.button("삭제 확정", key=f"hof_del_yes_{rid}", type="primary", use_container_width=True):
                with st.spinner("기록을 삭제하고 있어요..."):
                    ok, msg = db.delete_race_record(rid, user)
                st.session_state.pop(f"hof_del_ok_{rid}", None)
                flash(msg, "success" if ok else "error")
                st.rerun()
        with cc2:
            if st.button("그만두기", key=f"hof_del_no_{rid}", use_container_width=True):
                st.session_state.pop(f"hof_del_ok_{rid}", None)
                st.rerun()


def _my_section(user: dict) -> None:
    recs = db.my_race_records(user["id"])
    approved = [r for r in recs if (r.get("status") or "approved") == "approved"]
    pending = [r for r in recs if r.get("status") == "pending"]
    ui.md(ui.section("🎽 내 공식 기록", f"{len(recs)}건 · 인정 {len(approved)}건",
                     right='<span class="sj-chip gold">TOP 3 반영</span>' if approved else ""))
    if not recs:
        ui.md(ui.empty_action("🎽", "아직 올린 공식 기록이 없어요.",
                              "아래 [공식 기록 등록]에서 대회명·종목·기록을 넣으면 운영진 확인 후 전당에 올라가요."))
    if pending:
        st.info(f"운영진 확인 중인 기록이 {len(pending)}건 있어요. 확인되면 명예의 전당에 자동으로 반영됩니다.")
    for r in recs:
        _my_record_card(r, user)
    with st.expander("➕ 공식 기록 등록", expanded=not recs):
        st.caption("대회 주최 측이 공개한 공식 기록(칩·건 기록)을 넣어 주세요. "
                   "연습·자유 러닝 기록은 전당에 올라가지 않아요.")
        _record_form(user)


def render(user: dict):
    board = db.hall_of_fame(top=3)
    counts = db.hall_of_fame_counts()
    total = sum(counts.values())
    ui.md(ui.hero("HALL OF FAME", "명예의 전당",
                  "공식 마라톤 대회 기록만 · 5KM · 10KM · Half · Full 각 1·2·3위",
                  right=f'<span class="sj-chip gold">공식 기록 {total}명</span>'))

    if user.get("is_admin"):
        waiting = db.pending_race_record_count()
        if waiting:
            st.warning(f"🏆 운영진 확인을 기다리는 공식 기록이 {waiting}건 있어요.")
            if st.button("✅ 확인하러 가기 (관리자 페이지)", key="hof_go_admin",
                         type="primary", use_container_width=True):
                st.session_state["page"] = "admin"
                st.session_state["admin_section"] = "hof"
                st.rerun()

    if not any(board.values()):
        ui.md(ui.empty_action("🏆", "아직 공식 대회 기록이 없어요.",
                              "아래 [공식 기록 등록]에서 첫 기록을 올리면 이 자리에 이름이 올라갑니다."))

    for key in HOF_EVENT_KEYS:
        _event_block(key, board.get(key, []), counts.get(key, 0), user["id"])
        # 종목 카드 사이 간격은 카드 자체 margin으로 처리

    with st.expander("ℹ️ 어떤 기록이 명예의 전당에 올라가나요?"):
        st.markdown(
            "- **공식 마라톤 대회 기록만** 올라가요. 연습·자유 러닝, 러닝머신 기록은 집계하지 않아요.\n"
            "- 종목은 **5KM · 10KM · Half(21.0975km) · Full(42.195km)** 네 가지예요.\n"
            "- 회원이 올린 기록은 **운영진 확인 후** 전당에 반영되고, 그동안은 '운영진 확인 중'으로 표시돼요.\n"
            "- 같은 종목에 여러 기록을 올려도 **가장 좋은 기록 하나**만 순위에 들어가요(포디움에 한 사람이 한 번만).\n"
            "- 순위는 기록이 짧은 순이고, 같은 기록이면 대회 날짜가 이른 기록이 앞서요.\n"
            "- 기록은 **시:분:초**(예: `00:45:12`)로 표시되고, 옆에 평균 페이스도 함께 보여줘요."
        )

    ui.md('<div class="sj-divider"></div>')
    _my_section(user)
    st.caption("기록이 잘못 올라갔거나 대회 정보가 바뀌었으면 내 기록에서 삭제 후 다시 올리거나 운영진에게 알려주세요.")
