# -*- coding: utf-8 -*-
"""배포 환경 진단 패널 (?diag=1).

자동 로그인이 풀리는 문제를 실배포에서 확인하기 위한 최소 계측기다. 쿠키 **값**은 절대
보여 주지 않고 이름과 길이, 그리고 '요청 헤더 / 컴포넌트 / 폴백' 세 경로 중 어디로
읽히는지만 보여 준다. 평소 화면에는 나오지 않고 주소 뒤에 ?diag=1 을 붙였을 때만 뜬다.
"""
from __future__ import annotations

import streamlit as st

from utils.constants import APP_VERSION


def enabled() -> bool:
    try:
        return str(st.query_params.get("diag", "")).strip().lower() in {"1", "true", "on", "y"}
    except Exception:
        return False


def _names(value) -> dict:
    try:
        return {str(k): len(str(v)) for k, v in dict(value).items()}
    except Exception:
        return {}


def render() -> None:
    from utils import db, session

    try:
        from streamlit.runtime.scriptrunner_utils.script_run_context import get_script_run_ctx

        sid = str(getattr(get_script_run_ctx(), "session_id", "") or "")[:8]
    except Exception:
        sid = "?"

    runs = int(st.session_state.get("_diag_runs", 0) or 0) + 1
    st.session_state["_diag_runs"] = runs

    header = {}
    header_error = ""
    try:
        header = _names(st.context.cookies)
    except Exception as exc:  # noqa: BLE001
        header_error = f"{type(exc).__name__}: {exc}"

    widget = st.session_state.get(session._CM_WIDGET_KEY)
    widget_view = _names(widget) if isinstance(widget, dict) else "(미장착)"

    cached = (st.session_state.get(session._CM_CACHE_KEY) or {}).get("cm")
    cached_view = _names(getattr(cached, "cookies", {})) if cached is not None else "(없음)"

    cookie_header = ""
    try:
        cookie_header = str(st.context.headers.get("cookie", "") or "")
    except Exception:
        cookie_header = "(읽기 실패)"

    with st.container(border=True):
        st.caption(f"🔧 진단 패널 · RunEveryDay v{APP_VERSION}")
        st.json({
            "run": runs,
            "session": sid,
            "asked": st.query_params.get("diag"),
            "요청헤더_쿠키(이름:길이)": header,
            "요청헤더_에러": header_error or None,
            "요청헤더_Cookie줄_길이": len(cookie_header) if cookie_header else 0,
            "컴포넌트가_전달한_쿠키(이름:길이)": widget_view,
            "캐시된_매니저_쿠키(이름:길이)": cached_view,
            "컴포넌트_장착_시도": st.session_state.get(session._CM_READ_TRIES, 0),
            "세션쿠키이름": db.SESSION_COOKIE,
            "로그인됨": bool(st.session_state.get("user")),
            "만료토큰_표시": st.session_state.get(session._STALE_KEY, False),
        })
        c1, c2 = st.columns(2)
        with c1:
            if st.button("🔄 쿠키 다시 읽기", key="diag_reread", use_container_width=True):
                st.session_state[session._CM_READ_TRIES] = 0
                st.session_state.pop(session._CM_CACHE_KEY, None)
                st.session_state.pop(session._CM_WIDGET_KEY, None)
                st.rerun()
        with c2:
            if st.button("🍪 시험 쿠키 심기", key="diag_set", use_container_width=True):
                try:
                    cm = session.cookie_manager()
                    if cm is not None:
                        cm.set("sj_diag", "ok", path="/", max_age=600, same_site="lax")
                except Exception as exc:  # noqa: BLE001
                    st.error(f"시험 쿠키 실패: {type(exc).__name__}: {exc}")
        st.caption("시험 쿠키를 심은 뒤 새로고침하면, 다음 런의 '요청헤더/컴포넌트' 목록에 sj_diag 가 보이는지로 쓰기 경로를 판별한다.")
