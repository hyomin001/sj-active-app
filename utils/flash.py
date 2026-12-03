# -*- coding: utf-8 -*-
"""화면 전환(rerun) 후에도 한 번 보여줄 알림 메시지."""
import streamlit as st

_ICONS = {"success": "✅", "error": "⚠️", "info": "ℹ️", "warning": "🔔"}


def flash(message: str, kind: str = "success"):
    st.session_state.setdefault("_sj_flash", []).append((kind, message))


def show_flashes():
    items = st.session_state.pop("_sj_flash", [])
    for kind, message in items:
        if kind == "success":
            st.success(message)
        elif kind == "error":
            st.error(message)
        elif kind == "warning":
            st.warning(message)
        else:
            st.info(message)


def toast(message: str, icon: str = "✅"):
    try:
        st.toast(message, icon=icon)
    except Exception:
        flash(message)
