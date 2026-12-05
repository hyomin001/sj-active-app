# -*- coding: utf-8 -*-
"""전역 로딩 UI — Streamlit이 스크립트를 실행하는 동안 화면에 부드러운 오버레이를 띄운다.

Streamlit 기본 RUNNING 표시는 화면 오른쪽 위에 아주 작게 떠서, 모바일에서는 특히
"앱이 멈춘 건가?" 싶을 만큼 눈에 띄지 않는다. 이 모듈은 st.components.v1.html로
아주 작은(높이 0) iframe 하나를 심고, 그 안의 JS가 **부모 문서(app iframe)의 DOM**을
감시해 실제 실행 상태일 때만 오버레이를 보여준다.

동작 규칙(요구사항 그대로):
- Streamlit 실행 상태(`stApp[data-test-script-state="running"]`)이거나 `stStatusWidget`이
  보이면 → 130ms 디바운스 후 반투명 블러 + 스피너 + "불러오는 중이에요..." 표시.
- 아주 짧게 끝나는 실행(130ms 이내)은 깜빡이지 않는다.
- 사용자가 버튼·폼 제출·선택지(옵션/라디오/체크박스)를 직접 누른 뒤의 실행만 대상으로 한다
  (`st.tabs` 탭 전환처럼 서버 실행이 없는 즉시 반응에는 뜨지 않는다). 채팅방의 5초 자동
  새로고침(st.fragment) 같은 백그라운드 실행에도 뜨지 않는다.
- 실행이 끝나면 140ms 안에 사라지고, 15초가 지나면 안전하게 스스로 숨는다.
- 입력창 포커스·타이핑에는 절대 뜨지 않는다.
- 오버레이는 클릭을 가로채지 않는다(pointer-events:none) — 혹시 남아도 앱을 막지 않는다.

JS는 부모(앱) 문서의 realm에서 만들어져 이 컴포넌트 iframe이 다시 로드돼도 살아남는다.
(부모 realm에서 eval/Function이 막히는 환경이면 이 iframe 안에서 동작하는 폴백을 쓴다.)
"""
from __future__ import annotations

import streamlit.components.v1 as components

LOADER_VERSION = "3"

_CSS = """
#sj-loading-ui{position:fixed;inset:0;z-index:2147483000;display:flex;align-items:center;
justify-content:center;background:rgba(8,11,13,.52);-webkit-backdrop-filter:blur(3px);
backdrop-filter:blur(3px);opacity:0;visibility:hidden;pointer-events:none;
transition:opacity .16s ease,visibility .16s ease;}
#sj-loading-ui.sjld-on{opacity:1;visibility:visible;}
#sj-loading-ui .sjld-card{display:flex;align-items:center;gap:11px;padding:14px 18px;
border-radius:16px;background:rgba(19,26,30,.95);border:1px solid rgba(182,255,59,.32);
color:#F2F5EF;font-family:Pretendard,-apple-system,BlinkMacSystemFont,"Malgun Gothic",sans-serif;
font-weight:700;font-size:13.5px;line-height:1.3;box-shadow:0 14px 40px rgba(0,0,0,.55);}
#sj-loading-ui .sjld-ring{width:18px;height:18px;border-radius:50%;flex:0 0 auto;
border:2px solid rgba(182,255,59,.25);border-top-color:#B6FF3B;animation:sjldSpin .7s linear infinite;}
@keyframes sjldSpin{to{transform:rotate(360deg);}}
@media (max-width:520px){#sj-loading-ui .sjld-card{padding:12px 15px;font-size:12.5px;gap:9px;}
#sj-loading-ui .sjld-ring{width:16px;height:16px;}}
@media (prefers-reduced-motion:reduce){#sj-loading-ui .sjld-ring{animation-duration:1.6s;}}
"""

_CONTROLLER = r"""
(function(){
  var KEY='__sjLoadingGuard';
  var W=window, D=W.document;
  if(W[KEY] && W[KEY].version===('""" + LOADER_VERSION + r"""')){ return; }
  var SHOW_DELAY=130, HIDE_DELAY=140, ARM_MS=3000, MAX_MS=15000, TICK=80;
  var styleId='sj-loading-ui-style', boxId='sj-loading-ui';
  var HOST=W.__sjLoadingHost||D;

  function ensureStyle(){
    if(HOST.getElementById(styleId)) return;
    var s=HOST.createElement('style');
    s.id=styleId;
    s.textContent=STYLE_TEXT;
    (HOST.head||HOST.documentElement).appendChild(s);
  }
  function ensureBox(){
    var b=HOST.getElementById(boxId);
    if(b) return b;
    b=HOST.createElement('div');
    b.id=boxId;
    b.setAttribute('aria-hidden','true');
    b.innerHTML=CARD_HTML;
    (HOST.body||HOST.documentElement).appendChild(b);
    return b;
  }
  var style=ensureStyle();
  var box=ensureBox();
  if(!box) return;

  var armedUntil=0, visible=false, runStart=0, hideAt=0, shownAt=0, lastHidden=0;

  function now(){ return Date.now(); }
  function isRunning(){
    var app=HOST.querySelector('[data-testid="stApp"]');
    if(app){
      var st=app.getAttribute('data-test-script-state');
      if(st) return st==='running';
    }
    return !!HOST.querySelector('[data-testid="stStatusWidget"]');
  }
  function show(){
    if(visible) return;
    visible=true; shownAt=now(); hideAt=0;
    box.classList.add('sjld-on');
    box.setAttribute('aria-hidden','false');
  }
  function hide(){
    if(!visible) return;
    visible=false; hideAt=0; lastHidden=now();
    box.classList.remove('sjld-on');
    box.setAttribute('aria-hidden','true');
  }
  function arm(ms){ armedUntil=now()+(ms||ARM_MS); }

  function decide(){
    var t=now(), running=isRunning();
    if(running){
      hideAt=0;
      if(!runStart) runStart=t;
      if(!visible && armedUntil>t && (t-runStart)>=SHOW_DELAY){ show(); }
    } else {
      runStart=0;
      if(visible){
        if(!hideAt) hideAt=t+HIDE_DELAY;
        if(t>=hideAt) hide();
      }
    }
    if(visible && (t-shownAt)>MAX_MS){ hide(); armedUntil=0; }
  }

  var SEL='button,[role="tab"],[role="option"],[role="radio"],[role="checkbox"],'+
          '[role="menuitem"],[role="switch"],input[type="checkbox"],input[type="radio"],a[href]';
  function onDown(e){
    var t=e.target;
    if(!t || !t.closest) return;
    var el=t.closest(SEL);
    if(!el) return;
    if(el.disabled || el.getAttribute('aria-disabled')==='true') return;
    // st.tabs 탭 전환은 서버 실행 없이 즉시 바뀐다 → 로딩을 띄우지 않는다
    if(el.matches('button[data-baseweb="tab"],[role="tab"]')) return;
    if(el.tagName==='A' && el.getAttribute('target')==='_blank') return;
    arm();
  }
  function onKey(e){
    if(e.key!=='Enter') return;
    var t=e.target||{};
    var tag=(t.tagName||'').toUpperCase();
    if(tag==='BUTTON' || tag==='INPUT' || tag==='A') arm();
  }
  function onEscape(e){
    if(e.key!=='Escape') return;
    hide(); armedUntil=0;
  }
  function onPageShow(){ hide(); }

  HOST.addEventListener('pointerdown', onDown, true);
  HOST.addEventListener('mousedown', onDown, true);
  HOST.addEventListener('keydown', onKey, true);
  HOST.addEventListener('keydown', onEscape, true);
  W.addEventListener('pageshow', onPageShow);

  try{
    var mo=new MutationObserver(decide);
    if(HOST.documentElement){
      mo.observe(HOST.documentElement,{attributes:true,subtree:true,attributeFilter:['data-test-script-state']});
    }
  }catch(err){}

  var timer=setInterval(decide, TICK);
  W[KEY]={version:('""" + LOADER_VERSION + r"""'),ping:function(){ decide(); },
          hide:hide,arm:arm,isRunning:isRunning,_timer:timer};
})();
"""

CARD_HTML = ('<div class="sjld-card" role="status" aria-live="polite">'
             '<span class="sjld-ring"></span>'
             '<span class="sjld-text">불러오는 중이에요...</span></div>')

# 테스트에서 규칙을 직접 검사할 수 있도록 원문을 노출한다.
CSS_SOURCE = _CSS
CONTROLLER_SOURCE = _CONTROLLER


LOADER_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8">
<style>html,body{margin:0;padding:0;background:transparent;overflow:hidden;}</style></head>
<body>
<script>
(function(){
  var STYLE_TEXT=__STYLE__;
  var CARD_HTML=__CARD__;
  var CODE=__CODE__;
  function runInParent(){
    var P=window.parent;
    if(!P || P===window) return false;
    try{
      if(!P.__sjLoadingGuard || P.__sjLoadingGuard.version!==__VERSION__){
        var fn=new P.Function('STYLE_TEXT','CARD_HTML',CODE);
        fn(STYLE_TEXT, CARD_HTML);
      }
      return true;
    }catch(e){ return false; }
  }
  try{
    var ok=runInParent();
    if(!ok){
      window.__sjLoadingHost=window.parent && window.parent.document;
      new Function('STYLE_TEXT','CARD_HTML',CODE)(STYLE_TEXT, CARD_HTML);
    }
    var P=window.parent;
    if(P && P.__sjLoadingGuard && P.__sjLoadingGuard.ping) P.__sjLoadingGuard.ping();
  }catch(err){}
})();
</script>
</body></html>"""


def loader_html() -> str:
    """컴포넌트에 넣을 완성된 HTML(테스트에서도 이 함수로 검사한다)."""
    import json

    return (LOADER_HTML
            .replace("__STYLE__", json.dumps(_CSS, ensure_ascii=False))
            .replace("__CARD__", json.dumps(CARD_HTML, ensure_ascii=False))
            .replace("__CODE__", json.dumps(_CONTROLLER, ensure_ascii=False))
            .replace("__VERSION__", json.dumps(LOADER_VERSION)))


def mount() -> None:
    """앱 어디서든 한 번 호출 — 화면에는 아무것도 그리지 않고 감시자만 심는다."""
    components.html(loader_html(), height=0, width=0)
