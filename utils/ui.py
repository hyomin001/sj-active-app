# -*- coding: utf-8 -*-
"""RunEveryDay 공용 UI: 테마 CSS와 재사용 HTML 조각.

화면 코드(app.py, views/*.py)는 ui.md(ui.xxx(...))로 쓴다(들여쓰기 때문에 HTML이 코드블록으로 깨지지 않게).
사용자 입력이 들어가는 곳은 반드시 html.escape를 거친다.
"""
from __future__ import annotations

import hashlib
import html

import streamlit as st

from utils import loading, logic, treadmill
from utils.constants import (TREADMILL_BADGE, APP_INSTALL_URL, APP_INSTALL_STEPS_ANDROID,
                             APP_INSTALL_STEPS_IOS, area_label, is_treadmill)

VOLT = "#B6FF3B"
CYAN = "#38E1FF"
CORAL = "#FF6B6B"
GOLD = "#FFC93A"
MUTED = "#8A99A0"

BASE_CSS = """
<style>
:root{
  --bg:#0A0D10; --surface:#131A1E; --surface2:#182126; --line:rgba(255,255,255,.08);
  --text:#F2F5EF; --muted:#8A99A0; --volt:#B6FF3B; --cyan:#38E1FF; --coral:#FF6B6B; --gold:#FFC93A;
}
html, body, .stApp, [data-testid="stAppViewContainer"]{
  background: radial-gradient(1200px 700px at 85% -10%, rgba(182,255,59,.10), transparent 60%),
              radial-gradient(900px 600px at -10% 110%, rgba(56,225,255,.08), transparent 55%),
              #0A0D10 !important;
  color: var(--text);
}
[data-testid="stHeader"], [data-testid="stToolbar"], footer, #MainMenu { display:none !important; }
[data-testid="stSidebar"], [data-testid="collapsedControl"] { display:none !important; }
.block-container{
  max-width: 760px !important;
  padding-top: 1.1rem !important;
  padding-bottom: 7.2rem !important;
}
* { box-sizing: border-box !important; }
h1,h2,h3,h4,h5 { color: var(--text) !important; letter-spacing:-.02em; }
p, li, span, label, div { color: inherit; }
a { color: var(--volt); text-decoration: none; }
hr { border-color: var(--line) !important; }
[data-testid="stCaptionContainer"], .stCaption { color: var(--muted) !important; font-size: 12.5px !important; }
div[data-testid="stMarkdownContainer"] p { overflow-wrap:anywhere; }

/* ---------- Streamlit 기본 요소 다크/스포티 스킨 ---------- */
.stButton > button, .stFormSubmitButton > button, .stDownloadButton > button{
  border-radius: 14px !important; border: 1px solid var(--line) !important;
  background: #182126 !important; color: var(--text) !important;
  font-weight: 700 !important; min-height: 44px; transition: all .15s ease;
  padding: 8px 10px !important;
}
.stButton > button:hover, .stFormSubmitButton > button:hover, .stDownloadButton > button:hover{
  border-color: rgba(182,255,59,.55) !important; color: var(--volt) !important;
  transform: translateY(-1px);
}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"]{
  background: linear-gradient(135deg, #C8FF55, #9BE81F) !important;
  color: #0B1206 !important; border: none !important;
  box-shadow: 0 8px 24px rgba(182,255,59,.18);
}
.stButton > button[kind="primary"]:hover{ color:#0B1206 !important; filter:brightness(1.05); }

div[data-testid="stTextInput"] input, div[data-testid="stNumberInput"] input,
div[data-testid="stDateInput"] input, div[data-testid="stTimeInput"] input,
div[data-testid="stTextArea"] textarea, div[data-baseweb="select"] > div{
  background: #141C20 !important; border-color: var(--line) !important;
  color: var(--text) !important; border-radius: 12px !important;
}
div[data-testid="stTextInput"] input:focus, div[data-testid="stTextArea"] textarea:focus{
  border-color: rgba(182,255,59,.6) !important;
}
div[data-baseweb="select"] span { color: var(--text) !important; }
div[data-testid="stFileUploader"] section{
  background:#141C20 !important; border:1px dashed rgba(255,255,255,.16) !important; border-radius:16px !important;
}
div[data-testid="stExpander"]{
  background: #11181C !important; border: 1px solid var(--line) !important; border-radius: 16px !important;
  overflow: hidden;
}
div[data-testid="stExpander"] summary{ padding: 12px 14px !important; font-weight: 700; }
/* v3.3.1 — 설치·공유 링크 복사용 코드 블록: 좁은 폭에서도 복사 버튼과 안 겹치게 */
div[data-testid="stCode"] pre{ padding-right: 46px !important; }
div[data-testid="stCode"] code{ font-size: 12px !important; }
div[data-baseweb="tab-list"]{ gap: 6px; background: transparent; overflow-x:auto; scrollbar-width:none; }
div[data-baseweb="tab-list"]::-webkit-scrollbar{ display:none; }
button[data-baseweb="tab"]{
  background:#141C20 !important; border-radius: 999px !important; padding: 8px 14px !important;
  color: var(--muted) !important; font-size: 13.5px !important; border:1px solid var(--line) !important;
}
button[data-baseweb="tab"][aria-selected="true"]{
  background: rgba(182,255,59,.14) !important; color: var(--volt) !important;
  border-color: rgba(182,255,59,.4) !important;
}
div[data-testid="stAlert"]{ border-radius: 14px !important; }
div[data-testid="stMetric"]{ background:#131A1E; border:1px solid var(--line); border-radius:16px; padding:12px; }

/* ---------- 상단 앱바 / 하단 내비 ---------- */
.sj-appbar{ display:flex; align-items:center; justify-content:space-between; gap:10px; margin: 0 0 14px 0; }
.sj-brand{ display:flex; align-items:center; gap:9px; flex:0 0 auto; }
.sj-dot{ width:11px; height:11px; border-radius:50%; background:var(--volt); box-shadow:0 0 14px rgba(182,255,59,.9); }
.sj-logo{ font-weight:900; letter-spacing:.16em; font-size:15px; }
.sj-sub{ font-size:10.5px; color:var(--muted); letter-spacing:.04em; margin-top:1px; }
.sj-userchip{
  display:flex; align-items:center; gap:7px; background:#141C20; border:1px solid var(--line);
  border-radius:999px; padding:6px 11px 6px 7px; font-size:12px; white-space:nowrap;
  flex:0 0 auto;
}
.sj-lv{ background:rgba(182,255,59,.16); color:var(--volt); font-weight:900; border-radius:999px;
  padding:3px 8px; font-size:11px; }
/* 가운데 접속자 배지 — 왼쪽 RUNEVERYDAY 로고와 오른쪽 유저칩 사이에 온다. */
.sj-live{ flex:1 1 auto; display:flex; align-items:center; justify-content:center; min-width:0; }
.sj-live-badge{
  display:inline-flex; align-items:center; gap:6px; white-space:nowrap;
  background:rgba(182,255,59,.10); border:1px solid rgba(182,255,59,.30); color:var(--volt);
  border-radius:999px; padding:5px 11px; font-size:11.5px; font-weight:800; letter-spacing:.01em;
}
.sj-live-dot{ width:6px; height:6px; border-radius:50%; background:var(--volt);
  box-shadow:0 0 9px rgba(182,255,59,.9); animation:sj-live-pulse 1.8s ease-in-out infinite; }
@keyframes sj-live-pulse{ 0%,100%{ opacity:1; transform:scale(1); } 50%{ opacity:.4; transform:scale(.75); } }

div[class*="st-key-mainnav"]{
  position: fixed !important; left: 50% !important; transform: translateX(-50%) !important;
  bottom: 10px !important; width: min(750px, calc(100vw - 16px)) !important;
  z-index: 999 !important; background: rgba(10,13,16,.93) !important;
  border: 1px solid rgba(255,255,255,.09) !important; border-radius: 20px !important;
  padding: 6px !important; box-shadow: 0 12px 34px rgba(0,0,0,.55) !important;
  backdrop-filter: blur(16px) !important;
}
/* 하단 내비는 어떤 폭에서도 절대 세로로 쌓이지 않는다(모바일에서 8줄로 쌓이던 문제) */
div[class*="st-key-mainnav"] div[data-testid="stHorizontalBlock"]{
  display: flex !important; flex-direction: row !important; flex-wrap: nowrap !important;
  gap: 3px !important; overflow-x: auto !important; scrollbar-width: none !important;
  -webkit-overflow-scrolling: touch;
}
div[class*="st-key-mainnav"] div[data-testid="stHorizontalBlock"]::-webkit-scrollbar{ display: none !important; }
div[class*="st-key-mainnav"] div[data-testid="stColumn"]{
  min-width: 0 !important; width: auto !important; flex: 1 1 0 !important; max-width: none !important;
}
div[class*="st-key-mainnav"] div[data-testid="stColumn"] > div{ min-width: 0 !important; }
div[class*="st-key-mainnav"] .stButton, div[class*="st-key-mainnav"] .stButton > button{
  width: 100% !important;
}
div[class*="st-key-mainnav"] .stButton > button{
  min-height: 52px !important; border-radius: 14px !important; font-size: 10.5px !important;
  padding: 3px 2px !important; line-height: 1.15 !important; background: transparent !important;
  border: 1px solid transparent !important; color: #9AA8AE !important; white-space: nowrap !important;
}
div[class*="st-key-mainnav"] .stButton > button:hover{ background: rgba(255,255,255,.05) !important; }
div[class*="st-key-mainnav"] .stButton > button[kind="primary"]{
  background: rgba(182,255,59,.16) !important; color: var(--volt) !important;
  border: 1px solid rgba(182,255,59,.45) !important; box-shadow: none;
}

/* ---------- 모바일(≤768px) ---------- */
@media (max-width: 768px){
  .block-container{
    padding-left: .7rem !important; padding-right: .7rem !important;
    padding-top: .7rem !important; padding-bottom: 5.8rem !important;
  }
  .sj-appbar{ flex-wrap: wrap; gap: 6px; row-gap: 5px; margin-bottom: 10px; }
  .sj-brand{ min-width: 0; flex:1 1 auto; }
  /* 좁은 폭: 로고·유저칩을 첫 줄에 두고 접속자 배지는 둘째 줄 가운데로 내린다(겹침 방지) */
  .sj-live{ order:3; flex:1 1 100%; justify-content:center; }
  .sj-live-badge{ padding:4px 10px; font-size:10.5px; gap:5px; }
  .sj-logo{ font-size: 13.5px; letter-spacing: .12em; }
  .sj-sub{ font-size: 9.5px; }
  .sj-userchip{ padding: 4px 9px 4px 6px; font-size: 11px; flex-wrap: wrap; justify-content: flex-end; }
  .sj-hero{ padding: 15px; border-radius: 20px; margin-bottom: 11px; }
  .sj-hero .sj-row{ flex-wrap: wrap; }
  .sj-h1{ font-size: 21px; margin: 4px 0 2px; }
  .sj-h2{ font-size: 16px; }
  .sj-muted{ font-size: 11.5px; }
  .sj-card{ padding: 13px; border-radius: 17px; }
  .sj-row{ gap: 6px; }
  .sj-stat{ padding: 10px 11px; }
  .sj-stat .v{ font-size: 17px; }
  .sj-me{ width: 52px; height: 52px; font-size: 20px; }
  div[class*="st-key-mainnav"]{
    bottom: 6px !important; width: calc(100vw - 10px) !important;
    padding: 4px !important; border-radius: 16px !important; overflow: visible !important;
  }
  /* 모바일: 탭 8개를 한 줄에 욱여넣어 줄이면(flex: 1 1 0) scrollWidth == clientWidth 가 되어
     overflow-x: auto 가 아무 일도 하지 않는다 — 그래서 손가락 드래그가 먹히지 않았다.
     탭 폭을 고정하고(flex: 0 0 60px) 가로 스크롤 컨테이너로 만든다. */
  div[class*="st-key-mainnav"] div[data-testid="stHorizontalBlock"]{
    flex-wrap: nowrap !important; justify-content: flex-start !important;
    gap: 2px !important; overflow-x: auto !important; overflow-y: hidden !important;
    -webkit-overflow-scrolling: touch !important; touch-action: pan-x !important;
    overscroll-behavior-x: contain !important; scrollbar-width: none !important;
    padding: 0 180px 0 0 !important;  /* 우측 하단 플로팅 배지 · < Manage app 버튼(약 140~160px)이 마지막 탭을 덮지 않게 */
  }
  div[class*="st-key-mainnav"] div[data-testid="stHorizontalBlock"]::-webkit-scrollbar{
    display: none !important; height: 0 !important;
  }
  div[class*="st-key-mainnav"] div[data-testid="stColumn"]{
    flex: 0 0 60px !important; width: 60px !important; min-width: 60px !important; max-width: 60px !important;
  }
  div[class*="st-key-mainnav"] .stButton > button{
    min-height: 46px !important; font-size: 9.5px !important; border-radius: 11px !important;
    padding: 2px 1px !important; letter-spacing: -.2px !important; white-space: nowrap !important;
  }
  div[class*="st-key-mainnav"] .stButton > button p{
    font-size: 9.5px !important; line-height: 1.1 !important; text-align: center !important;
    white-space: nowrap !important; word-break: keep-all !important; overflow-wrap: normal !important;
  }
}

/* ---------- 카드/공통 ---------- */
.sj-card{ background: linear-gradient(180deg, rgba(24,33,38,.95), rgba(17,24,28,.95));
  border:1px solid var(--line); border-radius:20px; padding:16px; margin-bottom:12px; }
.sj-hero{ position:relative; overflow:hidden; border-radius:24px; padding:20px;
  background: linear-gradient(135deg, rgba(182,255,59,.18), rgba(56,225,255,.06) 55%, rgba(19,26,30,.9));
  border:1px solid rgba(182,255,59,.24); margin-bottom:14px; }
.sj-hero:after{ content:""; position:absolute; width:260px; height:260px; border-radius:50%;
  right:-90px; top:-110px; background: radial-gradient(circle, rgba(182,255,59,.22), transparent 70%); }
.sj-eyebrow{ font-size:11px; letter-spacing:.16em; color:var(--volt); font-weight:900; text-transform:uppercase; }
.sj-h1{ font-size:26px; font-weight:900; letter-spacing:-.03em; margin:6px 0 2px; }
.sj-h2{ font-size:18px; font-weight:900; margin:0 0 8px; }
.sj-muted{ color:var(--muted); font-size:12.5px; }
.sj-row{ display:flex; align-items:center; justify-content:space-between; gap:10px; }
.sj-grid{ display:grid; gap:10px; }
.sj-g2{ grid-template-columns: repeat(2, minmax(0,1fr)); }
.sj-g3{ grid-template-columns: repeat(3, minmax(0,1fr)); }
.sj-g4{ grid-template-columns: repeat(4, minmax(0,1fr)); }
@media (max-width: 520px){ .sj-g4{ grid-template-columns: repeat(2, minmax(0,1fr)); } }
.sj-stat{ background:#141C20; border:1px solid var(--line); border-radius:16px; padding:12px 13px; }
.sj-stat .k{ font-size:10.5px; color:var(--muted); letter-spacing:.06em; font-weight:700; }
.sj-stat .v{ font-size:20px; font-weight:900; margin-top:3px; letter-spacing:-.02em; }
.sj-stat .s{ font-size:11px; color:var(--muted); margin-top:2px; }
.sj-chip{ display:inline-flex; align-items:center; gap:5px; background:rgba(255,255,255,.06);
  border:1px solid var(--line); border-radius:999px; padding:3px 9px; font-size:11px; font-weight:700; color:#D6DED8; }
.sj-chip.volt{ background:rgba(182,255,59,.13); color:var(--volt); border-color:rgba(182,255,59,.35); }
.sj-chip.cyan{ background:rgba(56,225,255,.12); color:var(--cyan); border-color:rgba(56,225,255,.3); }
.sj-chip.gold{ background:rgba(255,201,58,.13); color:var(--gold); border-color:rgba(255,201,58,.32); }
.sj-chip.coral{ background:rgba(255,107,107,.12); color:var(--coral); border-color:rgba(255,107,107,.3); }
/* 눈에 띄는 알림 배지(라이벌 신청 도착) */
.sj-alert{ background:rgba(255,107,107,.22) !important; border-color:rgba(255,107,107,.75) !important;
  color:#FFE1E1 !important; font-weight:900 !important; animation: sjAlert 1.8s ease-in-out infinite; }
@keyframes sjAlert{ 0%,100%{ box-shadow:0 0 0 0 rgba(255,107,107,.55); } 50%{ box-shadow:0 0 0 6px rgba(255,107,107,0); } }
.sj-bar{ height:9px; border-radius:999px; background:rgba(255,255,255,.08); overflow:hidden; }
.sj-bar > i{ display:block; height:100%; border-radius:999px;
  background: linear-gradient(90deg, #8FE81C, #C9FF63); box-shadow:0 0 12px rgba(182,255,59,.4); }
.sj-bar.cyan > i{ background: linear-gradient(90deg,#1FB6D8,#6FEBFF); box-shadow:0 0 12px rgba(56,225,255,.35); }
.sj-divider{ height:1px; background:var(--line); margin:12px 0; }
.sj-empty{ text-align:center; padding:34px 12px; color:var(--muted); font-size:13px;
  border:1px dashed rgba(255,255,255,.12); border-radius:18px; }
.sj-empty .e{ font-size:30px; display:block; margin-bottom:6px; }
.sj-avatar{ width:38px; height:38px; border-radius:50%; display:flex; align-items:center; justify-content:center;
  font-weight:900; color:#0B1206; background:linear-gradient(135deg,#C8FF55,#5BA800); flex:0 0 auto; font-size:15px; }
.sj-avatar.cy{ background:linear-gradient(135deg,#7FEBFF,#1B9DB8); }
.sj-list{ display:flex; flex-direction:column; gap:8px; }
.sj-li{ display:flex; align-items:center; gap:11px; background:#141C20; border:1px solid var(--line);
  border-radius:15px; padding:10px 12px; }
.sj-li .t{ font-weight:800; font-size:13.5px; }
.sj-li .m{ font-size:11px; color:var(--muted); margin-top:1px; }
.sj-rank{ font-weight:900; font-size:14px; width:30px; text-align:center; color:var(--muted); }
.sj-rank.g1{ color:#FFD447; } .sj-rank.g2{ color:#D7E0E6; } .sj-rank.g3{ color:#E0A06A; }
/* ---------- 명예의 전당 ---------- */
.sj-hof-row{ display:flex; align-items:center; gap:10px; padding:10px 12px; border-radius:15px;
  background:#141C20; border:1px solid var(--line); }
.sj-hof-row + .sj-hof-row{ margin-top:7px; }
.sj-hof-row.r1{ background:linear-gradient(135deg, rgba(255,201,58,.16), rgba(20,28,32,.96));
  border-color:rgba(255,201,58,.45); box-shadow:0 6px 18px rgba(255,201,58,.08); }
.sj-hof-row.r2{ border-color:rgba(215,224,230,.34); }
.sj-hof-row.r3{ border-color:rgba(224,160,106,.38); }
.sj-hof-medal{ width:26px; text-align:center; font-size:18px; flex:0 0 auto; }
.sj-hof-row .t{ font-weight:900; font-size:14px; display:flex; align-items:center; gap:5px; flex-wrap:wrap; }
.sj-hof-row .m{ font-size:11px; color:var(--muted); margin-top:1px; }
.sj-hof-row .r{ font-size:11px; color:#9FB0A5; margin-top:2px; overflow:hidden;
  text-overflow:ellipsis; white-space:nowrap; }
.sj-hof-time{ text-align:right; font-weight:900; font-size:18px; letter-spacing:-.5px;
  white-space:nowrap; font-variant-numeric:tabular-nums; flex:0 0 auto; }
.sj-hof-row.r1 .sj-hof-time{ color:var(--gold); }
.sj-hof-time small{ display:block; font-size:9.5px; font-weight:700; color:var(--muted);
  letter-spacing:0; margin-top:1px; }
.sj-hof-empty{ font-size:12px; color:var(--muted); padding:14px 12px; text-align:center;
  border:1px dashed rgba(255,255,255,.12); border-radius:14px; }
@media (max-width: 768px){
  .sj-hof-row{ padding:9px 10px; gap:8px; }
  .sj-hof-medal{ width:22px; font-size:16px; }
  .sj-hof-row .t{ font-size:13px; }
  .sj-hof-time{ font-size:16px; }
}
.sj-me{ width:64px; height:64px; border-radius:50%; background:linear-gradient(135deg,#C8FF55,#4E9400);
  color:#0B1206; display:flex; align-items:center; justify-content:center; font-weight:900; font-size:24px; }

/* ---------- 뱃지 ---------- */
.sj-badges{ display:grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap:8px; }
@media (max-width: 520px){ .sj-badges{ grid-template-columns: repeat(3, minmax(0,1fr)); } }
.sj-badge{ text-align:center; border-radius:16px; padding:12px 6px 10px; border:1px solid var(--line);
  background:#131A1E; position:relative; }
.sj-badge .e{ font-size:26px; filter:grayscale(1) opacity(.25); }
.sj-badge .n{ font-size:10.5px; font-weight:800; color:var(--muted); margin-top:5px; }
.sj-badge.owned{ background:linear-gradient(180deg, rgba(182,255,59,.13), rgba(19,26,30,.9));
  border-color: rgba(182,255,59,.32); }
.sj-badge.owned .e{ filter:none; }
.sj-badge.owned .n{ color:var(--text); }
.sj-badge .lock{ position:absolute; right:7px; top:6px; font-size:10px; color:var(--muted); }

/* ---------- 톡방 ---------- */
.sj-chat{ display:flex; flex-direction:column; gap:10px; padding:4px 2px 8px; }
.sj-msg{ display:flex; gap:8px; align-items:flex-end; }
.sj-msg.me{ flex-direction:row-reverse; }
.sj-msg > div:not(.sj-time):not(.sj-avatar){ max-width:78%; min-width:0; }
.sj-msg .who{ font-size:10.5px; color:var(--muted); margin-bottom:3px; }
.sj-bubble{ max-width:100%; padding:9px 12px; border-radius:16px 16px 16px 5px;
  background:#1B2429; border:1px solid var(--line); font-size:13.5px; line-height:1.45;
  white-space:pre-wrap; word-break:break-word; }
.sj-msg.me .sj-bubble{ background:linear-gradient(135deg,#C8FF55,#A6EE2C); color:#0B1206;
  border:none; border-radius:16px 16px 5px 16px; font-weight:600; }
.sj-time{ font-size:9.5px; color:#6C7A80; margin:0 3px 2px; }
.sj-sys{ text-align:center; font-size:11px; color:#9FB0A5; background:rgba(182,255,59,.07);
  border:1px solid rgba(182,255,59,.16); border-radius:999px; padding:5px 10px; margin:2px auto; max-width:92%; }

/* ---------- 일정/투표 ---------- */
.sj-event{ border-radius:20px; border:1px solid var(--line); background:linear-gradient(180deg,#161F23,#11181C);
  padding:15px; margin-bottom:12px; }
.sj-event .d{ font-size:11px; color:var(--volt); font-weight:900; letter-spacing:.08em; }
.sj-event .t{ font-size:17px; font-weight:900; margin:4px 0; }
.sj-vote-row{ display:flex; flex-direction:column; gap:7px; }
.sj-vote-opt{ display:flex; justify-content:space-between; font-size:12px; padding:7px 10px;
  background:#11181C; border-radius:10px; border:1px solid var(--line); }
.sj-rsvp{ display:flex; gap:6px; flex-wrap:wrap; }

/* ---------- 미션 가챠 ---------- */
.sj-mission{ border-radius:22px; padding:18px; background:
  linear-gradient(135deg, rgba(255,201,58,.16), rgba(255,107,107,.08) 60%, rgba(19,26,30,.95));
  border:1px solid rgba(255,201,58,.3); margin-bottom:12px; }
.sj-mission .big{ font-size:40px; }
.sj-gacha{ background: repeating-linear-gradient(45deg, rgba(255,201,58,.07) 0 10px, transparent 10px 20px);
  border:1px dashed rgba(255,201,58,.4); border-radius:18px; padding:14px; text-align:center; }

/* ---------- 라이벌 ---------- */
.sj-vs{ display:grid; grid-template-columns: 1fr auto 1fr; gap:8px; align-items:center; text-align:center; }
.sj-vs .vs{ font-weight:900; color:var(--coral); font-size:14px; letter-spacing:.1em; }
.sj-vs .p{ font-weight:900; font-size:15px; }
.sj-vs .k{ font-size:11px; color:var(--muted); }
.sj-duelbar{ display:flex; height:12px; border-radius:999px; overflow:hidden; background:#1B2429; margin:9px 0 4px; }
.sj-duelbar .a{ background:linear-gradient(90deg,#B6FF3B,#8FE81C); }
.sj-duelbar .b{ background:linear-gradient(90deg,#38E1FF,#1E9FB8); }

/* ---------- 갤러리 ---------- */
.sj-gal{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; }
.sj-photo{ border-radius:16px; overflow:hidden; border:1px solid var(--line); background:#11181C; }
.sj-photo img{ width:100%; height:150px; object-fit:cover; display:block; }
.sj-photo .cap{ padding:9px 11px; font-size:12px; }
.sj-photo .meta{ font-size:10.5px; color:var(--muted); margin-top:3px; }

/* ---------- 광장 ---------- */
.sj-post{ border-radius:18px; border:1px solid var(--line); background:#121A1E; padding:14px; margin-bottom:10px; }
.sj-post .an{ font-size:11px; color:var(--cyan); font-weight:800; }
.sj-post .body{ font-size:14px; margin:7px 0; line-height:1.55; white-space:pre-wrap; }
.sj-post .foot{ font-size:11px; color:var(--muted); display:flex; gap:10px; }
.sj-comment{ font-size:12px; background:#0F1619; border-radius:10px; padding:7px 9px; margin-top:6px; }

/* ---------- 개인 레이스 트랙 (이번 달 누적거리) ---------- */
.sj-race{ display:flex; flex-direction:column; gap:7px; }
.sj-lane{ display:flex; align-items:center; gap:9px; padding:7px 10px; border-radius:14px;
  border:1px solid var(--line); background:#11181C; }
.sj-lane.me{ border-color:rgba(182,255,59,.45); background:rgba(182,255,59,.06); }
.sj-lane .who{ flex:0 0 116px; display:flex; align-items:center; gap:5px; font-size:11.5px; font-weight:800;
  white-space:nowrap; overflow:hidden; }
.sj-lane .who .rk{ font-size:11px; font-weight:900; color:var(--muted); min-width:17px; }
.sj-lane .who .nm{ overflow:hidden; text-overflow:ellipsis; }
.sj-lane .road{ position:relative; flex:1 1 auto; height:24px; border-radius:999px; min-width:54px;
  background: repeating-linear-gradient(90deg, rgba(255,255,255,.10) 0 2px, transparent 2px 30px), #0E1518;
  box-shadow: inset 0 1px 3px rgba(0,0,0,.55); }
.sj-lane .road .fin{ position:absolute; right:-1px; top:-4px; bottom:-4px; width:5px; border-radius:2px;
  background: repeating-linear-gradient(180deg, #F2F5EF 0 4px, #0A0D10 4px 8px); }
.sj-lane .road i{ position:absolute; top:50%; transform:translate(-50%,-50%); font-size:17px; font-style:normal;
  filter: drop-shadow(0 2px 4px rgba(0,0,0,.65)); }
.sj-lane .km{ flex:0 0 54px; text-align:right; font-weight:900; font-size:12px; line-height:1.15; }
.sj-lane .km small{ font-size:9.5px; font-weight:700; color:var(--muted); margin-left:1px; }
.sj-lane .km em{ display:block; font-style:normal; font-size:9.5px; color:var(--muted); font-weight:700; }
@media (max-width:480px){
  .sj-lane{ gap:6px; padding:6px 8px; }
  .sj-lane .who{ flex-basis:88px; font-size:10.5px; }
  .sj-lane .km{ flex-basis:40px; font-size:11px; }
}

/* ---------- 상단 대회 D-day 롤링 공지 ---------- */
.sj-dd{ display:flex; align-items:center; gap:10px; margin:0 0 12px; padding:9px 12px;
  border-radius:15px; border:1px solid rgba(56,225,255,.30); overflow:hidden;
  background:linear-gradient(90deg, rgba(56,225,255,.14), rgba(182,255,59,.08)); }
.sj-dd-flag{ font-size:16px; flex:0 0 auto; }
.sj-dd-track{ position:relative; flex:1 1 auto; min-width:0; height:22px; overflow:hidden; }
.sj-dd-it{ position:absolute; inset:0; display:flex; align-items:center; gap:6px; opacity:0;
  font-size:13.5px; white-space:nowrap; overflow:hidden; }
.sj-dd-it .tt{ font-weight:900; min-width:0; overflow:hidden; text-overflow:ellipsis; }
.sj-dd-it .dd{ font-weight:900; color:#0B1206; background:var(--volt); border-radius:999px;
  padding:1px 8px; font-size:11px; flex:0 0 auto; }
.sj-dd-it .dd.today{ background:var(--coral); color:#2A0707; }
.sj-dd-it .mm{ color:#B7C6CC; font-size:11.5px; flex:0 0 auto; }
.sj-dd-dots{ display:flex; gap:4px; flex:0 0 auto; }
.sj-dd-dots i{ width:5px; height:5px; border-radius:50%; background:rgba(255,255,255,.22); display:block; }
.sj-dd:hover .sj-dd-it, .sj-dd:hover .sj-dd-dots i{ animation-play-state:paused !important; }
.sj-dd.one .sj-dd-track{ height:auto; }
.sj-dd.one .sj-dd-it{ position:static; opacity:1; }
@media (max-width:768px){
  .sj-dd{ padding:7px 10px; gap:7px; margin-bottom:10px; border-radius:13px; }
  .sj-dd-it{ font-size:11.5px; gap:5px; }
  .sj-dd-it .dd{ font-size:10px; padding:1px 6px; }
  .sj-dd-it .mm{ font-size:9.5px; }
  .sj-dd-dots{ display:none; }
}

/* ---------- 도움말 패널 / 웰컴 배너 ---------- */
.sj-help{ border-radius:20px; padding:16px; margin:0 0 12px; border:1px solid rgba(182,255,59,.30);
  background:linear-gradient(180deg, rgba(24,33,38,.98), rgba(17,24,28,.98)); }
.sj-help-step{ display:flex; gap:11px; padding:11px 0; border-top:1px dashed var(--line); }
.sj-help-step .n{ flex:0 0 30px; height:30px; border-radius:10px; display:flex; align-items:center;
  justify-content:center; background:rgba(182,255,59,.14); color:var(--volt); font-weight:900; font-size:13px; }
.sj-help-step .b{ flex:1; min-width:0; }
.sj-help-step .h{ font-weight:900; font-size:14px; }
.sj-help-step .d{ color:#C9D3CD; font-size:12.5px; line-height:1.5; margin-top:3px; }
.sj-help-tip{ font-size:11.5px; color:var(--muted); margin-top:10px; }
.sj-welcome{ display:flex; gap:11px; align-items:center; border-radius:18px; padding:13px 14px; margin:0 0 10px;
  border:1px solid rgba(182,255,59,.35);
  background:linear-gradient(135deg, rgba(182,255,59,.16), rgba(56,225,255,.07) 60%, rgba(19,26,30,.95)); }
.sj-welcome .e{ font-size:24px; flex:0 0 auto; }
.sj-welcome .h{ font-weight:900; font-size:14.5px; }
.sj-welcome .d{ font-size:12px; color:#C9D3CD; margin-top:2px; }
/* ---------- v3.3.1 홈 화면 앱(PWA) 설치 · 공유 카드 ---------- */
.sj-install{ display:flex; gap:13px; align-items:flex-start; }
.sj-install .sj-install-icon{ width:56px; height:56px; border-radius:15px; flex:0 0 auto;
  box-shadow:0 8px 22px rgba(0,0,0,.45), 0 0 0 1px rgba(182,255,59,.22); }
.sj-install .sj-install-body{ flex:1; min-width:0; }
.sj-install .sj-install-steps{ margin-top:9px; display:grid; gap:5px; font-size:12px; color:#C9D3CD; line-height:1.45; }
.sj-install .sj-install-link{ display:block; text-align:center; margin-top:11px; padding:11px 12px; border-radius:13px;
  background:linear-gradient(135deg, #C8FF55, #9BE81F); color:#0B1206 !important; font-weight:900; font-size:13.5px;
  text-decoration:none !important; box-shadow:0 8px 22px rgba(182,255,59,.18); }
.sj-install .sj-install-link:hover{ filter:brightness(1.05); }
@media (max-width: 420px){ .sj-install{ gap:10px; } .sj-install .sj-install-icon{ width:46px; height:46px; border-radius:12px; } }

/* ---------- 대회 카드 ---------- */
.sj-mara{ border-radius:20px; border:1px solid var(--line); padding:15px; margin-bottom:10px;
  background:linear-gradient(160deg, rgba(56,225,255,.10), rgba(19,26,30,.96) 55%); }
.sj-mara .d{ font-size:11px; color:var(--cyan); font-weight:900; letter-spacing:.06em; }
.sj-mara .t{ font-size:17px; font-weight:900; margin:5px 0 5px; }
.sj-mara .m{ font-size:12px; color:#C9D3CD; margin-top:4px; }
.sj-mara .joined{ font-size:11.5px; color:var(--muted); margin-top:7px; }
@media (max-width:768px){ .sj-mara{ padding:13px; border-radius:17px; } .sj-mara .t{ font-size:15.5px; } }

/* ---------- 폼/입력 폭 ---------- */
div[data-testid="stHorizontalBlock"]{ align-items:flex-start !important; width:100% !important; gap:.5rem !important; }
div[data-testid="stHorizontalBlock"] > div[data-testid="column"]{ min-width:0 !important; }
div[data-testid="stTextInput"], div[data-testid="stNumberInput"], div[data-testid="stSelectbox"],
div[data-testid="stDateInput"], div[data-testid="stTimeInput"], .stButton, .stDownloadButton{ width:100% !important; min-width:0 !important; }
@media (max-width: 480px){
  .block-container{ padding-left:.85rem !important; padding-right:.85rem !important; }
  div[data-testid="stHorizontalBlock"]{ gap:.4rem !important; }
  .stButton > button{ font-size:13px !important; padding:6px !important; }
  .sj-h1{ font-size:23px; }
}
/* 가로 스크롤 안전장치 */
html, body, .stApp, section.main, [data-testid="stMain"]{ overflow-x:hidden !important; max-width:100vw; }
</style>
"""


def clean_html(markup) -> str:
    """HTML 조각을 마크다운 파서가 코드블록으로 오해하지 않는 형태로 정리한다.

    st.markdown(..., unsafe_allow_html=True)에 들어간 여러 줄 HTML은 CommonMark 규칙으로
    다시 파싱된다. f-string 보간값이 비어 "    " 같은 공백만 남은 줄(빈 줄)이 생기면
    HTML 블록이 거기서 끊기고, 이어지는 4칸 이상 들여쓰기 줄이 들여쓰기 코드블록이 되어
    `<div class="sj-bubble">TEST</div>` 같은 태그가 그대로 노출된다.

    그래서 ①모든 줄의 앞뒤 공백을 지우고 ②빈 줄을 없애 HTML 블록이 끊기지 않게 한다.
    """
    if markup is None:
        return ""
    lines = [line.strip() for line in str(markup).splitlines()]
    return "\n".join(line for line in lines if line)


def md(markup) -> None:
    """HTML 조각을 안전하게 렌더링한다. unsafe_allow_html 마크다운은 반드시 이 함수를 쓴다."""
    st.markdown(clean_html(markup), unsafe_allow_html=True)


def apply_theme():
    md(BASE_CSS)
    # 어떤 버튼·폼 제출이든 실행되는 동안 화면에 "불러오는 중이에요..." 오버레이를 띄운다
    loading.mount()


def esc(text) -> str:
    return html.escape(str(text or ""))


def esc_br(text) -> str:
    """사용자가 입력한 여러 줄 텍스트: HTML 이스케이프 후 줄바꿈을 <br>로 바꾼다.

    실제 개행 문자를 남기면 clean_html이 줄 앞 공백을 지워 사용자가 쓴 들여쓰기가 사라지므로,
    여러 줄 텍스트는 <br>로 미리 바꿔 한 줄로 만든다.
    """
    return esc(text).replace("\r\n", "\n").replace("\n", "<br>")


def presence_badge(total_users: int = 0, active_users: int = 0, cls: str = "sj-live-badge") -> str:
    """'👥 가입 12명 · 지금 3명 접속' 배지(헤더 가운데·로그인 화면 공용).

    두 값이 모두 0이면(아직 못 읽었거나 진짜 0명) 빈 문자열을 돌려 배지를 감춘다.
    """
    try:
        total = max(0, int(total_users or 0))
        active = max(0, int(active_users or 0))
    except Exception:
        return ""
    if not total and not active:
        return ""
    return (f'<span class="{cls}" title="지금 접속: 최근 5분 안에 앱을 연 회원">'
            f'<span class="sj-live-dot"></span>'
            f'👥 가입 {total}명 · 지금 {active}명 접속</span>')


def appbar(user: dict, level: dict, unread: int = 0, rival_pending: int = 0,
           total_users: int = 0, active_users: int = 0) -> str:
    grade = level.get("grade", {})
    badge = f'<span class="sj-chip coral">💌 {unread}</span>' if unread else ""
    rival_badge = (f'<span class="sj-chip coral sj-alert" title="홈·클럽 → 라이벌 탭에서 수락할 수 있어요">'
                   f'🔔 라이벌 신청 {int(rival_pending)}건</span>') if rival_pending else ""
    live_badge = presence_badge(total_users, active_users)
    return f"""
<div class="sj-appbar">
  <div class="sj-brand">
    <span class="sj-dot"></span>
    <div>
      <div class="sj-logo">RUNEVERYDAY</div>
      <div class="sj-sub">누구나 함께 뛰는 오픈 러닝</div>
    </div>
  </div>
  <div class="sj-live">{live_badge}</div>
  <div class="sj-userchip">
    {rival_badge}
    {badge}
    <span class="sj-lv">Lv.{level.get('level',1)}</span>
    <span style="font-weight:800">{esc(user.get('nickname',''))}</span>
    <span class="sj-muted" style="font-size:10.5px">{esc(user.get('department',''))}</span>
  </div>
</div>
"""


def hero(eyebrow: str, title: str, sub: str = "", right: str = "") -> str:
    return f"""
<div class="sj-hero">
  <div class="sj-row" style="align-items:flex-start">
    <div>
      <div class="sj-eyebrow">{esc(eyebrow)}</div>
      <div class="sj-h1">{title}</div>
      <div class="sj-muted">{sub}</div>
    </div>
    <div style="text-align:right;position:relative;z-index:1">{right}</div>
  </div>
</div>
"""


def stats(items: list[tuple], cols: int = 3) -> str:
    """[(라벨, 값, 보조문구), ...]"""
    cells = []
    for it in items:
        label = it[0]
        value = it[1]
        sub = it[2] if len(it) > 2 else ""
        cells.append(
            f'<div class="sj-stat"><div class="k">{esc(label)}</div>'
            f'<div class="v">{value}</div>'
            f'<div class="s">{esc(sub)}</div></div>'
        )
    return f'<div class="sj-grid sj-g{cols}">{"".join(cells)}</div>'


def progress(ratio: float, label: str = "", right: str = "", cls: str = "") -> str:
    pct = max(0.0, min(1.0, float(ratio or 0))) * 100
    head = ""
    if label or right:
        head = (f'<div class="sj-row" style="margin-bottom:6px">'
                f'<span class="sj-muted" style="font-weight:700">{esc(label)}</span>'
                f'<span style="font-size:12px;font-weight:800">{right}</span></div>')
    return f'{head}<div class="sj-bar {cls}"><i style="width:{pct:.1f}%"></i></div>'


def level_bar(info: dict, show_exp: bool = True) -> str:
    grade = info.get("grade", {})
    if info.get("is_max"):
        right = "MAX 👑"
    else:
        right = f"{info['exp_in_level']} / {info['exp_needed']} EXP"
    return f"""
<div class="sj-row" style="margin-bottom:6px">
  <div><span class="sj-chip volt">{grade.get('icon','')} Lv.{info.get('level',1)}</span>
  <span style="font-weight:900;margin-left:6px">{esc(grade.get('name',''))}</span></div>
  <div class="sj-muted" style="font-size:11px;font-weight:700">{right}</div>
</div>
<div class="sj-bar"><i style="width:{info.get('progress',0)*100:.1f}%"></i></div>
<div class="sj-row" style="margin-top:6px">
  <span class="sj-muted" style="font-size:11px">{'최고 레벨 달성! RunEveryDay의 전설 👑' if info.get('is_max') else '다음 레벨까지 ' + str(max(0, info.get('exp_needed',0)-info.get('exp_in_level',0))) + ' EXP'}</span>
  <span class="sj-muted" style="font-size:11px">총 {info.get('total_exp',0):,} EXP · {info.get('points',0):,} P</span>
</div>
"""


def avatar(nickname: str, cls: str = "") -> str:
    ch = esc((nickname or "?")[:1])
    return f'<div class="sj-avatar {cls}">{ch}</div>'


def empty(icon: str, text: str) -> str:
    return f'<div class="sj-empty"><span class="e">{icon}</span>{esc(text)}</div>'


def empty_action(icon: str, text: str, hint: str = "") -> str:
    """빈 화면 안내: 큰 아이콘 + 한 줄 + 다음에 할 일 힌트."""
    hint_html = f'<div class="sj-muted" style="font-size:11.5px;margin-top:7px">{esc(hint)}</div>' if hint else ""
    return f'<div class="sj-empty"><span class="e">{icon}</span>{esc(text)}{hint_html}</div>'


# ---------------------------------------------------------------- 상단 대회 D-day 공지
def _ticker_item_html(item: dict) -> str:
    today_cls = " today" if item.get("days") == 0 else ""
    return (f'<div class="sj-dd-it"><span class="tt">{esc(item.get("title"))}</span>'
            f'<span class="dd{today_cls}">{esc(item.get("dday"))}</span>'
            f'<span class="mm">({esc(item.get("detail"))})</span></div>')


def dday_ticker(items: list, seconds_per_item: float = 3.4) -> str:
    """상단 대회 D-day 롤링 공지.

    items: [logic.marathon_line(...), ...] — 예정 대회(가까운 순).
    1건이면 고정 표시, 2건 이상이면 순수 CSS 애니메이션으로 번갈아 보여준다
    (Streamlit 재실행 없이 브라우저에서 계속 돌고, 마우스를 올리면 잠깐 멈춘다).
    """
    items = [it for it in (items or []) if it and it.get("title")]
    if not items:
        return ""
    head = '<div class="sj-dd-flag">🏁</div>'
    if len(items) == 1:
        return (f'<div class="sj-dd one">{head}<div class="sj-dd-track">'
                f'{_ticker_item_html(items[0])}</div></div>')

    n = len(items)
    slice_pct = 100.0 / n
    fade = min(4.0, slice_pct * 0.2)
    css = ("<style>"
           f"@keyframes sjddIt{{0%{{opacity:0;transform:translateY(7px)}}"
           f"{fade:.2f}%{{opacity:1;transform:translateY(0)}}"
           f"{slice_pct - fade:.2f}%{{opacity:1;transform:translateY(0)}}"
           f"{slice_pct:.2f}%{{opacity:0;transform:translateY(-7px)}}"
           f"100%{{opacity:0;transform:translateY(-7px)}}}}"
           f"@keyframes sjddDot{{0%{{background:rgba(255,255,255,.22);transform:scale(1)}}"
           f"{fade:.2f}%{{background:#B6FF3B;transform:scale(1.35)}}"
           f"{slice_pct - fade:.2f}%{{background:#B6FF3B;transform:scale(1.35)}}"
           f"{slice_pct:.2f}%{{background:rgba(255,255,255,.22);transform:scale(1)}}"
           f"100%{{background:rgba(255,255,255,.22);transform:scale(1)}}}}</style>")
    cycle = max(6.0, seconds_per_item * n)
    step = cycle / n
    rows, dots = [], []
    for i, it in enumerate(items):
        delay = i * step
        today_cls = " today" if it.get("days") == 0 else ""
        rows.append(
            f'<div class="sj-dd-it" style="animation:sjddIt {cycle:.1f}s linear {delay:.1f}s infinite">'
            f'<span class="tt">{esc(it.get("title"))}</span>'
            f'<span class="dd{today_cls}">{esc(it.get("dday"))}</span>'
            f'<span class="mm">({esc(it.get("detail"))})</span></div>')
        dots.append(f'<i style="animation:sjddDot {cycle:.1f}s linear {delay:.1f}s infinite"></i>')
    return (f'{css}<div class="sj-dd">{head}<div class="sj-dd-track">{"".join(rows)}</div>'
            f'<div class="sj-dd-dots">{"".join(dots)}</div></div>')


def help_guide() -> str:
    """처음 온 러너용 도움말(모달 대신 상단에 펼쳐지는 패널)."""
    steps = [
        ("①", "🤖 기록하면 AI 코치가 바로 피드백",
         "기록을 저장하면 [🤖 AI 코치]가 훈련 유형·과훈련 위험(급성:만성 부하)·다음 러닝 처방을 3줄로 알려줘요. "
         "D-day 대회를 정하면 남은 주차에 맞춘 주차별 로드맵까지 자동으로 만들어 드려요."),
        ("②", "🗺️ GPX 올리면 지도에 내 코스가",
         "가민·삼성헬스·스트라바에서 받은 .gpx를 [🏃 러닝] → [➕ 기록]에 올리면 거리·시간·고도가 자동으로 채워지고, "
         "[공개 공유]를 켜면 다른 러너들이 코스 지도에서 내 경로를 보고 '이 코스 도전하기'로 따라 뛸 수 있어요."),
        ("③", "🏁 오픈 레이스 · ⚡ 러닝 피드",
         "<b>[🏃 러닝]을 열면 맨 먼저 ⚡ 피드</b>가 뜨고, 화면 위 [⚡ 피드] 버튼·홈의 [⚡ 전체 피드 보기 →]로도 바로 갈 수 있어요. "
         "다른 러너 기록에 🔥응원과 댓글을 남기고, 내 기록은 [➕ 기록] 탭에서 올려요. "
         "[⚔️ 클럽] → [🏁 오픈 레이스]에서는 누구나 방을 만들고 주간 거리·5K/10K 기록·코스 타임어택으로 겨뤄요."),
        ("④", "🏃 오늘 러닝 기록 올리기",
         "맨 아래 [🏃 러닝] → [➕ 기록]에서 거리와 시간만 넣으면 페이스는 자동 계산! "
         "기록할 때마다 EXP·포인트가 쌓이고 하루 한 번 [📅 출석 체크]도 챙기면 좋아요. 레벨은 Lv.1~100, 뱃지는 52종이에요."),
        ("⑤", "🎰 미션 가챠 & ⚔️ 1:1 라이벌",
         "홈에서 [🎰 오늘의 미션 뽑기]를 누르면 하루 한 번 랜덤 미션(+60 EXP). "
         "[⚔️ 클럽] → 라이벌에서 러너를 지목하면 이번 주(월~일) 누적 거리와 최고 페이스로 1:1 승부를 해요."),
        ("⑥", "📅 정기런·번개 & 🏁 대회 일정",
         "[📅 일정]에서 날짜·코스·뒤풀이를 한 번에 투표하고, [🏁 대회]에서 마라톤을 등록한 뒤 '나도 참가'를 눌러 보세요. "
         "등록된 대회는 화면 맨 위에 D-3 처럼 자동으로 떠요."),
        ("⑦", "💬 톡방 & 🎋 광장 & 📸 갤러리",
         "[💬 톡방]은 실시간 대화, [🎋 광장]의 대나무숲은 익명 게시판, 칭찬 쪽지는 비밀 쪽지예요. "
         "[📸 갤러리]에는 정모·번개 사진을 올려 함께한 순간을 남겨요."),
        ("⑧", "🃏 나의 러닝 카드",
         "[🏃 러닝] → [🃏 러닝 카드]에서 기록 한 건을 골라 <b>나의 러닝 카드</b>를 만들 수 있어요. "
         "거리·시간·페이스·칼로리·레벨이 한 장에 담기고, 페이스에 따라 테마가 자동으로 바뀌어요 "
         "— 3분대 이하 엘리트 · 4분대 패스트 · 5분대 템포 · 6분대 리커버리 · 7분대 이상 힐링. "
         "1080×1920이라 스토리·단톡방에 바로 올릴 수 있어요."),
    ]
    body = "".join(
        f'<div class="sj-help-step"><div class="n">{n}</div><div class="b">'
        f'<div class="h">{title}</div><div class="d">{desc}</div></div></div>'
        for n, title, desc in steps)
    return f"""
<div class="sj-help">
  <div class="sj-row"><span class="sj-chip volt">❓ 도움말</span><span class="sj-muted" style="font-size:11.5px">1분이면 충분해요</span></div>
  <div class="sj-h2" style="margin:10px 0 2px">RunEveryDay, 이렇게 쓰면 돼요</div>
  <div class="sj-muted" style="font-size:12px">처음 온 러너도 오늘 바로 기록을 남기고 AI 코치에게 피드백을 받을 수 있어요.</div>
  {body}
  <div class="sj-help-tip">💡 팁 · 기록은 하루 여러 번 올려도 되고, 사진·톡방·댓글에도 EXP가 붙어요. 화면이 잠깐 멈춘 것처럼 보일 땐 "불러오는 중이에요..." 표시가 뜨니 기다리면 돼요. 막히면 운영진(관리자)에게 물어보세요. 폰 홈 화면에 앱처럼 설치하고 싶다면 화면 맨 아래 <b>📲 앱 설치 · 친구에게 공유</b>를 펼쳐 보세요.</div>
</div>"""


def welcome_banner() -> str:
    return """
<div class="sj-welcome">
  <div class="e">👋</div>
  <div style="flex:1;min-width:0">
    <div class="h">처음이신가요? 1분이면 다 익혀요</div>
    <div class="d">러닝 기록 · 미션 · 대회 · 톡방까지, 도움말에서 한 번에 볼 수 있어요.</div>
  </div>
</div>"""


def install_card() -> str:
    """v3.3.1 — 폰 바탕화면에 앱처럼 설치(PWA)하고 친구에게 공유하는 안내 카드.

    로그인 전 화면과 모든 화면 하단의 접이식 안내(📲) 안에 넣으며, 카드 전체가 아니라
    링크 버튼만 설치·공유 페이지로 이동한다. 설치 페이지: GitHub Pages(무료 HTTPS)의 PWA 런처.
    """
    return f"""
<div class="sj-card sj-install">
  <img class="sj-install-icon" src="app/static/icon-192.png" alt="RunEveryDay 앱 아이콘" width="56" height="56" />
  <div class="sj-install-body">
    <div class="sj-row"><span class="sj-chip volt">📲 홈 화면 앱 설치</span><span class="sj-chip cyan">🔗 친구 공유</span></div>
    <div style="font-weight:900;font-size:14.5px;margin-top:8px">RunEveryDay를 폰 바탕화면에 앱처럼 설치하세요</div>
    <div class="sj-muted" style="margin-top:3px">주소창 없이 전체 화면으로 열리고, 웹·앱이 같은 기록을 써요.</div>
    <div class="sj-install-steps">
      <div>🤖 <b>갤럭시·안드로이드</b> · {esc(APP_INSTALL_STEPS_ANDROID)}</div>
      <div>🍎 <b>아이폰</b> · {esc(APP_INSTALL_STEPS_IOS)}</div>
    </div>
    <a class="sj-install-link" href="{esc(APP_INSTALL_URL)}" target="_blank" rel="noopener">📲 설치·공유 페이지 열기 →</a>
  </div>
</div>"""


def marathon_card(m: dict, joined: bool = False) -> str:
    """대회 일정 카드: D-day, 날짜, 종목, 접수 마감, 메모, 참가자."""
    days = logic.dday_days(m.get("date"))
    dd = logic.dday_label(days)
    chip_cls = "coral" if days == 0 else ("volt" if (days or 0) > 0 else "")
    dist = " · ".join([str(d) for d in (m.get("distances") or [])]) or "종목 미정"
    deadline_html = ""
    deadline = m.get("deadline") or ""
    if deadline:
        d_days = logic.dday_days(deadline)
        label = "접수 마감 지남" if (d_days is not None and d_days < 0) else f"접수 마감 {logic.short_date(deadline)} · {logic.dday_label(d_days)}"
        deadline_html = f'<div class="m">📮 {esc(label)}</div>'
    memo_html = f'<div class="m">📝 {esc(m.get("memo"))}</div>' if m.get("memo") else ""
    link_html = ""
    url = m.get("url") or ""
    if url.startswith("http://") or url.startswith("https://"):
        link_html = f'<div class="m"><a href="{esc(url)}" target="_blank">🔗 접수 · 안내 링크 열기</a></div>'
    people = [str(p.get("nickname", "")) for p in (m.get("participants") or []) if p.get("nickname")]
    if people:
        shown = ", ".join(people[:6]) + (f" 외 {len(people) - 6}명" if len(people) > 6 else "")
        me_chip = ' <span class="sj-chip volt">나 포함</span>' if joined else ""
        joined_html = (f'<div class="joined">🙋 참가 {len(people)}명 · {esc(shown)}'
                       f'{me_chip}</div>')
    else:
        joined_html = '<div class="joined">🙋 아직 참가 표시한 사람이 없어요 — 첫 주자가 되어보세요!</div>'
    return f"""
<div class="sj-mara">
  <div class="sj-row"><span class="d">🏁 {esc(logic.short_date(m.get('date')))}</span><span class="sj-chip {chip_cls}">{esc(dd)}</span></div>
  <div class="t">{esc(m.get('title'))}</div>
  <div class="m">🏃 {esc(dist)} · 등록 {esc(m.get('created_by_name', ''))}</div>
  {deadline_html}
  {memo_html}
  {link_html}
  {joined_html}
</div>"""


def section(title: str, sub: str = "", right: str = "") -> str:
    return f"""
<div class="sj-row" style="margin:6px 0 8px">
  <div><div class="sj-h2">{title}</div>{f'<div class="sj-muted" style="margin-top:-4px">{esc(sub)}</div>' if sub else ''}</div>
  <div>{right}</div>
</div>
"""


def badge_grid(badges: list[dict], show_locked: bool = True) -> str:
    cells = []
    for b in badges:
        owned = b.get("owned", False)
        if not owned and not show_locked:
            continue
        cells.append(
            f'<div class="sj-badge {"owned" if owned else ""}" title="{esc(b.get("desc",""))}">'
            f'<div class="e">{b.get("emoji","")}</div>'
            f'<div class="n">{esc(b.get("name",""))}</div>'
            f'{"" if owned else "<span class=\"lock\">🔒</span>"}</div>'
        )
    return f'<div class="sj-badges">{"".join(cells)}</div>'


def leader_row(rank: int, nickname: str, dept: str, value: str, sub: str = "", is_me: bool = False,
               avatar_html: str = "", level: int = 0) -> str:
    rank_cls = "g1" if rank == 1 else ("g2" if rank == 2 else ("g3" if rank == 3 else ""))
    medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, str(rank))
    bg = "border-color:rgba(182,255,59,.45);background:rgba(182,255,59,.06)" if is_me else ""
    return f"""
<div class="sj-li" style="{bg}">
  <div class="sj-rank {rank_cls}">{medal}</div>
  {avatar_html or avatar(nickname)}
  <div style="flex:1;min-width:0">
    <div class="t">{esc(nickname)} {f'<span class="sj-lv">Lv.{level}</span>' if level else ''} {'<span class="sj-chip volt">나</span>' if is_me else ''}</div>
    <div class="m">{esc(dept)}{(' · ' + esc(sub)) if sub else ''}</div>
  </div>
  <div style="font-weight:900;font-size:15px;white-space:nowrap">{value}</div>
</div>
"""


def hof_row(rank: int, nickname: str, dept: str, time_label: str, race_name: str = "",
            race_date: str = "", pace_sec=None, is_me: bool = False) -> str:
    """명예의 전당 1·2·3위 한 줄: 메달 · 이름/부서 · 대회명/날짜 · 공식 기록(시:분:초)."""
    medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, str(rank))
    cls = f" r{rank}" if rank in (1, 2, 3) else ""
    me = ' <span class="sj-chip volt">나</span>' if is_me else ""
    when = ""
    if race_date:
        try:
            when = logic.parse_date(race_date).strftime("%m/%d")
        except Exception:
            when = str(race_date)[:10]
    race = esc(race_name or "")
    if when:
        race = f"{race} · {when}" if race else when
    pace = f"<small>{logic.fmt_pace(pace_sec)}/km</small>" if pace_sec else ""
    return (
        f'<div class="sj-hof-row{cls}">'
        f'<div class="sj-hof-medal">{medal}</div>'
        f'<div style="flex:1;min-width:0">'
        f'<div class="t">{esc(nickname)}{me}</div>'
        f'<div class="m">{esc(dept)}</div>'
        f'<div class="r">🏁 {race}</div>'
        f'</div>'
        f'<div class="sj-hof-time">{esc(time_label)}{pace}</div>'
        f'</div>'
    )


def chat_bubble(msg: dict, is_me: bool, level_label: str = "") -> str:
    when = msg.get("created_at")
    try:
        t = when.strftime("%H:%M")
    except Exception:
        t = ""
    kind = msg.get("kind", "text")
    icon = {"run": "🏃 ", "event": "📅 ", "rival": "⚔️ "}.get(kind, "")
    text = esc_br(msg.get("text", ""))
    if kind != "text":
        return f'<div class="sj-sys">{icon}{text}</div>'
    who = "" if is_me else f'<div class="who">{esc(msg.get("nickname",""))} {level_label}</div>'
    return f"""
<div class="sj-msg {'me' if is_me else ''}">
  {'' if is_me else avatar(msg.get('nickname',''), 'cy')}
  <div>
    {who}
    <div class="sj-bubble">{text}</div>
  </div>
  <div class="sj-time">{t}</div>
</div>
"""


def event_card(ev: dict, mine: dict, tally: dict, total_members: int) -> str:
    d = ev.get("date", "")
    date_label = f"{int(d[5:7])}/{int(d[8:10])}" if len(d) >= 10 else d
    rsvp = (tally or {}).get("rsvp", {})
    going = len(rsvp.get("참석", []))
    maybe = len(rsvp.get("미정", []))
    my_badge = ""
    if mine:
        cls = {"참석": "volt", "미정": "gold", "불참": "coral"}.get(mine.get("rsvp"), "")
        my_badge = f'<span class="sj-chip {cls}">{esc(mine.get("rsvp"))}</span>'
    return f"""
<div class="sj-event">
  <div class="sj-row">
    <span class="d">{esc(ev.get('type',''))} · {date_label} {esc(ev.get('time',''))}</span>
    {my_badge}
  </div>
  <div class="t">{esc(ev.get('title',''))}</div>
  <div class="sj-muted">📍 {esc(ev.get('place') or '장소 미정')} · 참석 {going}명 · 미정 {maybe}명</div>
</div>
"""


def mission_card(mission: dict, record: dict, status_html: str = "") -> str:
    done = bool(record and record.get("done_at"))
    return f"""
<div class="sj-mission">
  <div class="sj-row">
    <span class="sj-chip gold">🎰 오늘의 미션</span>
    <span class="sj-chip {'volt' if done else ''}">{'완료 ✅' if done else '도전 중'}</span>
  </div>
  <div class="sj-row" style="align-items:center;margin-top:10px">
    <div class="big">{mission.get('emoji','🎯')}</div>
    <div style="flex:1">
      <div style="font-weight:900;font-size:17px">{esc(mission.get('title',''))}</div>
      <div class="sj-muted">{esc(mission.get('desc',''))}</div>
    </div>
  </div>
  <div class="sj-row" style="margin-top:10px">
    <span class="sj-chip">+{mission.get('exp',60)} EXP</span>
    <span class="sj-chip">+{mission.get('point',30)} P</span>
    {status_html}
  </div>
</div>
"""


def duel_card(rival: dict, my_nick: str) -> str:
    """1:1 라이벌 카드. 수락 대기(pending)면 승부·집계 대신 대기 상태로 보여준다."""
    mine, other = rival["mine"], rival["other"]
    doc = rival.get("doc") or {}
    if doc.get("status") == "수락대기":
        waiting = ("상대 수락 후 집계 시작" if rival.get("is_challenger", True)
                   else "내가 수락하면 집계 시작")
        return f"""
<div class="sj-card" style="border-color:rgba(255,201,58,.45);background:linear-gradient(180deg,rgba(255,201,58,.10),rgba(17,24,28,.95))">
  <div class="sj-row"><span class="sj-chip gold">⏳ 수락 대기 중</span><span class="sj-chip">{logic.week_label()}</span></div>
  <div class="sj-vs" style="margin-top:12px">
    <div><div class="p">{esc(my_nick)}</div><div class="k">나</div></div>
    <div class="vs">VS</div>
    <div><div class="p">{esc(rival['other_nickname'])}</div><div class="k">상대</div></div>
  </div>
  <div class="sj-row" style="margin-top:8px">
    <span class="sj-muted" style="font-size:11.5px">아직 승부가 시작되지 않았어요</span>
    <span class="sj-chip gold">{waiting}</span>
  </div>
</div>
"""
    a, b = mine["km"], other["km"]
    total = a + b
    aw = 50 if total <= 0 else a / total * 100
    res = rival.get("result")
    label = {"win": "우세 🔥", "lose": "열세 🥶", "draw": "동점 ⚖️"}.get(res, "진행 중")
    return f"""
<div class="sj-card">
  <div class="sj-row"><span class="sj-chip coral">⚔️ 이번 주 라이벌</span><span class="sj-chip">{logic.week_label()}</span></div>
  <div class="sj-vs" style="margin-top:12px">
    <div><div class="p">{esc(my_nick)}</div><div class="k">나 · {logic.fmt_km(a)}km</div></div>
    <div class="vs">VS</div>
    <div><div class="p">{esc(rival['other_nickname'])}</div><div class="k">{logic.fmt_km(b)}km</div></div>
  </div>
  <div class="sj-duelbar"><div class="a" style="width:{aw:.1f}%"></div><div class="b" style="width:{100-aw:.1f}%"></div></div>
  <div class="sj-row">
    <span class="sj-muted" style="font-size:11px">최고 {logic.fmt_pace(mine['best_pace'])}/km</span>
    <span class="sj-chip {'volt' if res=='win' else ('coral' if res=='lose' else '')}">{label}</span>
    <span class="sj-muted" style="font-size:11px">최고 {logic.fmt_pace(other['best_pace'])}/km</span>
  </div>
</div>
"""


# ---------------------------------------------------------------- 개인 레이스 트랙
RUNNER_CHARACTERS = ["🏇", "🐎", "🦄", "🐴", "🐆", "🐇", "🦌", "🐕", "🐈", "🐢"]


def runner_character(user_id) -> str:
    """회원마다 늘 같은 캐릭터(이모지)를 쓰도록 user_id로 고정 배정한다.

    ObjectId는 앞자리가 비슷해 단순 합으로는 겹치기 쉬워 md5 해시로 고르게 나눈다.
    """
    uid = str(user_id or "")
    digest = hashlib.md5(uid.encode("utf-8")).digest()
    return RUNNER_CHARACTERS[digest[0] % len(RUNNER_CHARACTERS)]


def race_track(rows: list[dict], me_id: str = "", limit: int = 10) -> str:
    """이번 달 누적거리를 경주 트랙으로 그린다.

    rows: [{"user_id","nickname","km","rank"}, ...] (km 내림차순)
    1위를 결승선으로 삼아 각자 캐릭터가 실제로 달리고 있는 위치에 놓인다.
    """
    if not rows:
        return empty("🏇", "이번 달 기록이 아직 없어요. 첫 주자가 되어보세요!")
    leader = max((logic.to_float(r.get("km"), 0) or 0) for r in rows) or 1.0
    lanes = []
    used: set[str] = set()

    def _character(uid) -> str:
        """한 화면에서 서로 다른 캐릭터가 보이도록, 겹치면 다음 캐릭터로 밀어준다."""
        ch = runner_character(uid)
        if ch in used:
            ch = next((c for c in RUNNER_CHARACTERS if c not in used), ch)
        used.add(ch)
        return ch
    for idx, r in enumerate(rows[:limit], start=1):
        km = logic.to_float(r.get("km"), 0) or 0
        pct = max(5.0, min(95.0, km / leader * 100))
        rank = r.get("rank") or idx
        medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, str(rank))
        gap = leader - km
        me = " me" if me_id and str(r.get("user_id")) == str(me_id) else ""
        lane = (
            f'<div class="sj-lane{me}">'
            f'<div class="who"><span class="rk">{medal}</span>'
            f'<span class="nm">{esc(r.get("nickname", ""))}</span></div>'
            f'<div class="road"><span class="fin"></span>'
            f'<i style="left:{pct:.1f}%">{_character(r.get("user_id", ""))}</i></div>'
            f'<div class="km">{logic.fmt_km(km)}<small>km</small>'
            f'<em>{"선두" if gap <= 0.05 else "+" + logic.fmt_km(gap)}</em></div>'
            f"</div>"
        )
        lanes.append(lane)
    return f'<div class="sj-race">{"".join(lanes)}</div>'


# ============================================================
# RunEveryDay v3.0.0 — 피드 · 코스 · AI 코치 · 오픈 레이스 카드
# ============================================================
def _chip(text: str, cls: str = "") -> str:
    return f'<span class="sj-chip {cls}">{text}</span>'


# ============================================================
# 러닝머신 구간·인터벌 상세 기록 (v3.3.0)
# ============================================================
def _speed_txt(value) -> str:
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return "0"
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s or "0"


def treadmill_summary_chips(stats: dict, compact: bool = False) -> str:
    """구간 통계 배지 — 총 시간 · 계산 거리 · 평균 속도 · 평균 페이스 · 최고 속도."""
    if not stats or not stats.get("has_segments"):
        return ""
    chips = [
        _chip(f"🕒 총 시간 {treadmill.fmt_clock(stats.get('total_sec'))}", "volt"),
        _chip(f"📏 계산 거리 {stats.get('total_km', 0):.2f}km", "cyan"),
    ]
    if not compact:
        chips.append(_chip(f"🏃 평균 속도 {stats.get('avg_speed_kmh', 0):.2f}km/h"))
    chips.append(_chip(f"⏱ 평균 페이스 {treadmill.fmt_pace(stats.get('avg_pace_sec'))}/km"))
    chips.append(_chip(f"🔥 최고 {_speed_txt(stats.get('max_speed_kmh'))}km/h", "gold"))
    if stats.get("has_interval"):
        chips.append(_chip(f"⚡ 인터벌 {int(stats.get('high_segments') or 0)}구간", "coral"))
    return "".join(chips)


def treadmill_block(rows, compact: bool = False, width: int = 420, height: int = 210,
                    show_chips: bool = True) -> str:
    """구간 목록 → 배지 + 압축 요약 + 속도 프로파일 SVG. 구간이 없으면 빈 문자열."""
    segs = treadmill.expand_segments(rows)
    stats = treadmill.segment_stats(segs, expanded=False)
    if not segs or not stats.get("has_segments"):
        return ""
    summary = treadmill.compress_summary(segs, expanded=False)
    svg = treadmill.profile_svg(segs, width=width, height=height, compact=compact, expanded=False)
    chips = treadmill_summary_chips(stats, compact=compact) if show_chips else ""
    chips_html = (f'<div style="display:flex;gap:5px;flex-wrap:wrap;margin-bottom:6px">{chips}</div>'
                  if chips else "")
    sum_html = (f'<div style="font-size:11.5px;color:#C9D3CD;margin:4px 0 7px;line-height:1.5">'
                f'🧩 {esc(summary)}</div>') if summary else ""
    return f"{chips_html}{sum_html}{svg}"


def treadmill_summary_card(rows, compact: bool = False, width: int = 420,
                           height: int = 210, title: str = "🧩 러닝머신 구간 · 인터벌") -> str:
    """구간·인터벌 상세 기록 카드 — 기록·수정 화면과 저장 직후 결과에 쓴다."""
    body = treadmill_block(rows, compact=compact, width=width, height=height)
    if not body:
        return ""
    return f"""
<div class="sj-card" style="border-color:rgba(56,225,255,.3);background:linear-gradient(135deg,rgba(56,225,255,.07),rgba(19,26,30,.96))">
  <div class="sj-row" style="margin-bottom:6px;gap:6px">
    <div style="font-weight:900;font-size:13.5px;flex:1;min-width:0">{esc(title)}</div>
    <span class="sj-chip cyan" style="flex:0 0 auto;white-space:nowrap">속도 프로파일</span>
  </div>
  {body}
</div>
"""


def indoor_guidance_card() -> str:
    """실내 · 러닝머신 기록 선택 시 보여 주는 안내 카드(GPS·GPX 없이 기록)."""
    return f"""
<div class="sj-card" style="border-color:rgba(255,201,58,.4);background:linear-gradient(135deg,rgba(255,201,58,.10),rgba(19,26,30,.96))">
  <div class="sj-row" style="align-items:flex-start">
    <div style="flex:1;min-width:0">
      <div style="font-weight:900;font-size:14px">🏠 실내 · 러닝머신 기록</div>
      <div class="sj-muted" style="font-size:11px;margin-top:2px">러닝머신 계기판의 거리와 시간만 있으면 돼요</div>
    </div>
    <span class="sj-chip gold">GPS·GPX 불필요</span>
  </div>
  <ul style="margin:10px 0 0;padding-left:17px;font-size:12.4px;line-height:1.62">
    <li>계기판에 나온 <b>거리(km)</b>와 <b>걸린 시간</b>을 그대로 적어 주세요. 날짜·메모도 함께 남길 수 있어요.</li>
    <li>GPS·GPX 경로 없이 저장되고 지도에는 표시되지 않아요. <b>피드·랭킹·통계·EXP에는 같은 러닝 기록으로 반영</b>돼요.</li>
    <li>계기판 사진이 있으면 아래에서 함께 올려 인증할 수 있어요. <b>(선택)</b></li>
  </ul>
</div>
"""


def indoor_run_banner(run: dict) -> str:
    """저장 직후·카드 주변에 보여 주는 실내 · 러닝머신 기록 배너(지도 대신)."""
    run = run or {}
    photo = " · 📷 계기판 인증 사진" if run.get("has_proof_photo") else ""
    segs = treadmill.segments_of(run)
    seg_html = ""
    if segs:
        # v3.3.0 — 구간·인터벌 상세 기록이 있으면 요약 배지와 속도 프로파일 그래프를 함께 보여 준다
        seg_html = ('<div style="margin-top:10px;padding-top:10px;border-top:1px dashed rgba(255,255,255,.12)">'
                    + treadmill_block(segs, compact=True, width=420, height=160) + '</div>')
    return f"""
<div class="sj-card" style="border-color:rgba(255,201,58,.4);background:linear-gradient(135deg,rgba(255,201,58,.10),rgba(19,26,30,.96))">
  <div class="sj-row">
    <div style="font-weight:900;font-size:14px">{TREADMILL_BADGE}</div>
    <span class="sj-chip gold">GPS·GPX 없음{photo}</span>
  </div>
  <div class="sj-muted" style="font-size:12px;margin-top:4px">러닝머신 계기판의 거리·시간으로 기록했어요. 지도 경로는 없고, 피드·랭킹·통계에는 같은 러닝 기록으로 반영돼요.</div>
  {seg_html}
</div>
"""


def run_feed_card(run: dict, cheer_count: int = 0, comment_count: int = 0, cheered: bool = False,
                  is_me: bool = False, type_info: dict = None, has_route: bool = False) -> str:
    """러닝 피드 카드 한 장."""
    run = run or {}
    km = logic.fmt_km(run.get("distance_km"))
    pace = logic.fmt_pace(run.get("pace_sec"))
    dur = logic.fmt_duration(run.get("duration_sec") or 0)
    type_chip = ""
    if type_info:
        type_chip = f'<span class="sj-chip" style="margin-left:4px">{type_info.get("emoji","")} {esc(type_info.get("label",""))}</span>'
    area = esc(run.get("area") or run.get("department") or "")
    course = esc(run.get("course") or "자유 코스")
    memo = esc(run.get("memo") or "")
    elev = run.get("elevation_gain") or 0
    indoor = is_treadmill(run)
    badges = []
    if indoor:
        badges.append(_chip(TREADMILL_BADGE, "gold"))
        if run.get("has_proof_photo"):
            badges.append(_chip("📷 계기판 인증", "cyan"))
    if has_route and not indoor:
        # v3.2.5 — ‘지도 공개’ 배지는 실제 공개 여부(public)를 따라간다.
        # 예전에는 경로만 있으면 무조건 ‘지도 공개’로 보여, 비공개로 저장된 실시간 측정 기록이
        # 코스 지도에 안 뜨는데도 공개인 척 오표시됐다.
        if run.get("public"):
            badges.append(_chip("🗺️ 지도 공개", "cyan"))
        else:
            hint = " · ✏️ 수정에서 공개 전환" if is_me else ""
            badges.append(_chip(f"🔒 경로 비공개{hint}"))
    if run.get("public") and not indoor:
        badges.append(_chip("🌍 전체 공개"))
    if elev and not indoor:
        badges.append(_chip(f"⛰ +{int(elev)}m"))
    memo_html = f'<div style="font-size:12.5px;color:#C9D3CD;margin-top:7px">{memo}</div>' if memo else ""
    seg_html = ""
    if indoor:
        segs = treadmill.segments_of(run)
        if segs:
            # v3.3.0 — 러닝머신 구간·인터벌 요약 + 속도 프로파일 그래프 (구간 없는 기존 기록은 그대로)
            seg_html = ('<div style="margin-top:9px;padding-top:9px;border-top:1px dashed rgba(255,255,255,.1)">'
                        + treadmill_block(segs, compact=True, width=420, height=150) + '</div>')
    me_chip = _chip("내 기록", "volt") if is_me else ""
    heart = "🔥" if cheered else "🤍"
    return f"""
<div class="sj-card">
  <div class="sj-row" style="align-items:flex-start">
    <div style="display:flex;gap:9px;align-items:center;min-width:0">
      {avatar(run.get('nickname', '러너'))}
      <div style="min-width:0">
        <div style="font-weight:900;font-size:13.5px">{esc(run.get('nickname','러너'))} {me_chip}{type_chip}</div>
        <div class="sj-muted" style="font-size:11px">{esc(str(run.get('date',''))[5:])} · {area} · {course}</div>
      </div>
    </div>
    <div style="text-align:right;flex:0 0 auto">
      <div style="font-weight:900;font-size:19px;letter-spacing:-.4px">{km}<span style="font-size:11px">km</span></div>
      <div class="sj-muted" style="font-size:11px">{pace}/km · {dur}</div>
    </div>
  </div>
  {memo_html}
  {seg_html}
  <div class="sj-row" style="margin-top:9px">
    <div style="display:flex;gap:5px;flex-wrap:wrap">{''.join(badges)}</div>
    <div style="display:flex;gap:6px;font-size:11.5px;color:#9FB0A5">
      <span>{heart} {int(cheer_count)}</span><span>💬 {int(comment_count)}</span>
    </div>
  </div>
</div>
"""


def course_card(course: dict, liked: bool = False, is_me: bool = False) -> str:
    """코스 지도 피드 카드 — 지역 배지 · 거리 · 고도/난이도 · 작성자."""
    course = course or {}
    likes = len(course.get("likes") or [])
    elev = course.get("elevation_gain") or 0
    area = area_label(course.get("area"))
    difficulty = logic.difficulty_of(course.get("distance_km"), elev)
    chips = [_chip(f"📍 {esc(area)}")]
    if course.get("has_route"):
        chips.append(_chip("🗺️ GPX 경로", "cyan"))
    if elev:
        chips.append(_chip(f"⛰ +{int(elev)}m"))
        chips.append(_chip(f"{difficulty['emoji']} {esc(difficulty['label'])}", difficulty["cls"]))
    if is_me:
        chips.append(_chip("내 코스", "volt"))
    desc = esc(course.get("description") or "")
    start = esc(course.get("start_note") or "")
    return f"""
<div class="sj-card">
  <div class="sj-row">
    <div style="font-weight:900;font-size:15px">{esc(course.get('name','코스'))}</div>
    <div style="text-align:right"><span style="font-weight:900;font-size:17px">{logic.fmt_km(course.get('distance_km'))}</span><span style="font-size:11px">km</span></div>
  </div>
  <div class="sj-muted" style="font-size:11.5px;margin-top:2px">{esc(course.get('nickname',''))} · {str(course.get('created_at',''))[:10]}</div>
  {'<div style="font-size:12.5px;color:#C9D3CD;margin-top:7px">' + desc + '</div>' if desc else ''}
  {'<div class="sj-muted" style="font-size:11.5px;margin-top:4px">🚩 ' + start + '</div>' if start else ''}
  <div class="sj-row" style="margin-top:9px">
    <div style="display:flex;gap:5px;flex-wrap:wrap">{''.join(chips)}</div>
    <div style="font-size:11.5px;color:#9FB0A5">{'🔥' if liked else '🤍'} {likes}</div>
  </div>
</div>
"""


def gpx_record_card(run: dict, is_me: bool = False) -> str:
    """러너들의 공개 GPX 기록 카드 — 지역 배지 · 거리 · 고도/난이도 · 작성자."""
    run = run or {}
    elev = run.get("elevation_gain") or 0
    area = area_label(run.get("area") or run.get("department"))
    difficulty = logic.difficulty_of(run.get("distance_km"), elev)
    chips = [_chip(f"📍 {esc(area)}", "cyan")]
    if elev:
        chips.append(_chip(f"⛰ +{int(elev)}m"))
        chips.append(_chip(f"{difficulty['emoji']} {esc(difficulty['label'])}", difficulty["cls"]))
    if is_me:
        chips.append(_chip("내 기록", "volt"))
    memo = esc(run.get("memo") or "")
    return f"""
<div class="sj-card">
  <div class="sj-row" style="align-items:flex-start">
    <div style="display:flex;gap:9px;align-items:center;min-width:0">
      {avatar(run.get('nickname', '러너'))}
      <div style="min-width:0">
        <div style="font-weight:900;font-size:13.5px">{esc(run.get('course') or '자유 코스')}</div>
        <div class="sj-muted" style="font-size:11px">{esc(run.get('nickname','러너'))} · {esc(str(run.get('date',''))[5:])}</div>
      </div>
    </div>
    <div style="text-align:right;flex:0 0 auto">
      <div style="font-weight:900;font-size:17px">{logic.fmt_km(run.get('distance_km'))}<span style="font-size:11px">km</span></div>
      <div class="sj-muted" style="font-size:11px">{logic.fmt_pace(run.get('pace_sec'))}/km</div>
    </div>
  </div>
  {'<div style="font-size:12px;color:#C9D3CD;margin-top:6px">' + memo + '</div>' if memo else ''}
  <div class="sj-row" style="margin-top:9px">
    <div style="display:flex;gap:5px;flex-wrap:wrap">{''.join(chips)}</div>
  </div>
</div>
"""


def coach_feedback_card(feedback: dict) -> str:
    """기록 등록 직후 AI 코치 피드백 카드."""
    fb = feedback or {}
    kind = fb.get("type") or {}
    status = fb.get("status") or {}
    nxt = fb.get("next") or {}
    lines = "".join(f'<div style="font-size:12.5px;color:#DDE6E0;margin-top:5px">· {esc(line)}</div>'
                    for line in fb.get("lines") or [])
    return f"""
<div class="sj-card" style="border-color:rgba(56,225,255,.35);background:linear-gradient(135deg,rgba(56,225,255,.10),rgba(19,26,30,.96))">
  <div class="sj-row">
    <div style="font-weight:900;font-size:14px">🤖 AI 코치 피드백</div>
    <div style="display:flex;gap:5px">
      {_chip(f"{kind.get('emoji','')} {esc(kind.get('label',''))}", "cyan")}
      {_chip(f"{status.get('emoji','')} {esc(status.get('label',''))}") if status else ''}
    </div>
  </div>
  {lines}
  <div class="sj-divider"></div>
  <div class="sj-row">
    <div>
      <div class="sj-muted" style="font-size:10.5px">다음 스텝</div>
      <div style="font-weight:900;font-size:14px;margin-top:2px">{esc(nxt.get('title',''))}</div>
      <div class="sj-muted" style="font-size:11.5px">목표 페이스 {esc(nxt.get('pace','-'))} · 휴식 {esc(nxt.get('rest','-'))}</div>
    </div>
    <span class="sj-chip volt">NEXT</span>
  </div>
  <div class="sj-muted" style="font-size:11.5px;margin-top:6px">{esc(nxt.get('why',''))}</div>
</div>
"""


def condition_card(condition: dict) -> str:
    """주간 컨디션 점수 카드."""
    cond = condition or {}
    score = int(cond.get("score") or 0)
    color = cond.get("color") or "#B6FF3B"
    load = cond.get("load") or {}
    status = cond.get("status") or {}
    return f"""
<div class="sj-card">
  <div class="sj-row">
    <div>
      <div class="sj-muted" style="font-size:11px">이번 주 컨디션</div>
      <div style="font-weight:900;font-size:28px;letter-spacing:-1px;color:{color}">{score}<span style="font-size:12px;color:#8A99A0">/100</span></div>
      <div class="sj-muted" style="font-size:11.5px">{cond.get('emoji','')} {esc(cond.get('label',''))} · 7일 {logic.fmt_km(load.get('km7'))}km / 28일 {logic.fmt_km(load.get('km28'))}km</div>
    </div>
    <div style="text-align:right">
      <span class="sj-chip" style="border-color:{color}66;color:{color}">{status.get('emoji','')} {esc(status.get('label',''))}</span>
      <div class="sj-muted" style="font-size:11px;margin-top:6px">부하 비율 {load.get('acwr') if load.get('acwr') is not None else '-'}</div>
    </div>
  </div>
  <div style="margin-top:10px">{progress(score / 100.0, "", f"{score}%", "")}</div>
</div>
"""


def prediction_grid(predictions: dict) -> str:
    """Riegel 예상 완주 기록 4칸."""
    cells = []
    for key in ("5k", "10k", "half", "full"):
        item = (predictions or {}).get(key) or {}
        value = item.get("time_label") or "-"
        sub = f"{item.get('pace')}" if item.get("pace") else "기록 더 필요"
        cells.append(f'<div class="sj-stat"><div class="k">{esc(item.get("label", key))}</div>'
                     f'<div class="v" style="font-size:17px">{esc(value)}</div>'
                     f'<div class="s">{esc(sub)}</div></div>')
    return f'<div class="sj-grid sj-g4">{"".join(cells)}</div>'


def roadmap_block(roadmap: dict) -> str:
    """주차별 훈련 로드맵."""
    road = roadmap or {}
    if not road.get("ok"):
        return empty("🎯", road.get("reason") or "목표 대회를 정하면 주차별 로드맵을 만들어 드려요.")
    goal = road.get("goal") or {}
    current = road.get("current") or {}
    phases = "".join(_chip(f"{p['emoji']} {p['label']} {p['weeks']}주",
                           "volt" if p["phase"] == current.get("phase") else "")
                     for p in road.get("phases") or [])
    rows = []
    for week in road.get("weeks") or []:
        is_now = week.get("week") == current.get("week")
        bg = "background:rgba(182,255,59,.10);border-color:rgba(182,255,59,.45)" if is_now else ""
        rows.append(
            f'<div style="display:flex;gap:8px;align-items:center;padding:7px 9px;border-radius:12px;'
            f'border:1px solid rgba(255,255,255,.07);margin-bottom:5px;{bg}">'
            f'<span style="width:34px;font-size:10.5px;color:#8A99A0">{week["start"][5:]}</span>'
            f'<span style="width:58px;font-size:11px;font-weight:800;color:{week["color"]}">{week["emoji"]} {week["phase_label"]}</span>'
            f'<span style="flex:1;font-size:11.5px;color:#DDE6E0">{esc(week["key"])}</span>'
            f'<span style="font-size:11px;font-weight:800;width:52px;text-align:right">{logic.fmt_km(week["km"])}km</span>'
            f'</div>')
    return f"""
<div class="sj-card">
  <div class="sj-row">
    <div>
      <div style="font-weight:900;font-size:15px">🎯 {esc(goal.get('name',''))}</div>
      <div class="sj-muted" style="font-size:11.5px">{esc(goal.get('label',''))} · {goal.get('date','')} · {road.get('weeks_total')}주 로드맵</div>
    </div>
    <span class="sj-chip coral">D-{road.get('days_left')}</span>
  </div>
  <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:9px">{phases}</div>
  <div class="sj-divider"></div>
  <div class="sj-muted" style="font-size:11px;margin-bottom:6px">주차별 계획 (이번 주 {current.get('week','-')}주차)</div>
  {''.join(rows)}
</div>
"""


def challenge_card(ch: dict, state: dict, joined: bool = False, rows: list = None,
                   is_owner: bool = False) -> str:
    """오픈 레이스/챌린지 카드 + 순위표."""
    ch = ch or {}
    state = state or {}
    rows = rows or []
    head = []
    for row in rows[:5]:
        medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(row.get("rank"), f"{row.get('rank')}위")
        head.append(
            f'<div style="display:flex;align-items:center;gap:8px;padding:5px 0;border-bottom:1px solid rgba(255,255,255,.05)">'
            f'<span style="width:30px;font-size:12px">{medal}</span>'
            f'<span style="flex:1;font-size:12.5px;font-weight:800">{esc(row.get("nickname",""))}'
            f'<span class="sj-muted" style="font-weight:500;font-size:10.5px"> {esc(row.get("department",""))}</span></span>'
            f'<span style="font-size:12.5px;font-weight:900">{esc(row.get("label",""))}</span>'
            f'<span class="sj-muted" style="font-size:10px;width:34px;text-align:right">{esc(row.get("sub",""))}</span>'
            f'</div>')
    empty_note = ('<div class="sj-muted" style="font-size:11.5px">아직 기록이 없어요. 첫 기록이 순위표에 올라갑니다.</div>'
                  if not head else "")
    chips = [_chip(f"{ch.get('emoji','')} {esc(ch.get('label',''))}", "cyan"),
             _chip(esc(state.get("label", "")), "volt" if state.get("state") == "live" else ""),
             _chip(f"👥 {len(ch.get('participants') or [])}명"),
             _chip("내가 만든 방", "gold") if is_owner else "",
             _chip("참가 중", "volt") if joined else ""]
    period = f"{str(ch.get('starts',''))[5:]} ~ {str(ch.get('ends',''))[5:]}"
    course_line = ""
    if ch.get("course_name"):
        course_line = f'<div class="sj-muted" style="font-size:11.5px;margin-top:4px">🗺️ 코스 · {esc(ch.get("course_name"))}</div>'
    return f"""
<div class="sj-card">
  <div class="sj-row">
    <div style="font-weight:900;font-size:15px">{esc(ch.get('title',''))}</div>
    <span class="sj-chip {'coral' if state.get('state')=='live' else ''}">{esc(period)}</span>
  </div>
  <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:7px">{''.join(c for c in chips if c)}</div>
  {course_line}
  <div class="sj-divider"></div>
  {''.join(head)}{empty_note}
</div>
"""
