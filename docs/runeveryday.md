# RunEveryDay v3.3.0 — 기능 지도 · 배포 · 검증

> `hyomin001/sj-active-app` · 배포 `https://sj-active.streamlit.app` · DB `sj_active` (MongoDB Atlas)
> 2026-12-15: 삼지전자 전용 `SJ Active` → 누구나 쓰는 오픈 러닝 플랫폼 **RunEveryDay**로 전면 업그레이드

## 1. 보존 원칙 (기존 데이터·URL)

| 항목 | 상태 |
| --- | --- |
| Streamlit 배포 URL | `https://sj-active.streamlit.app` **그대로** (Streamlit Cloud 앱은 저장소 `main` 브랜치를 계속 바라본다) |
| 저장소 이름 | `sj-active-app` **그대로** (이름을 바꾸면 Streamlit Cloud 연결이 끊긴다) |
| MongoDB DB 이름 | `sj_active` **그대로**, 컬렉션 이름도 변경 없음 (`users`, `runs`, `photos`, `marathons`, `race_records` …) |
| 기존 회원 소속 | 옛 부서 값(신호처리팀·SW팀 등)을 그대로 저장·표시. 가입/프로필 UI만 지역/크루로 개편 |
| 로그인 쿠키 | `sj_session` 이름 유지 → 기존 로그인 세션도 그대로 동작 |

v3.0.0에서 **추가된 컬렉션만** 있다: `courses`(코스 공유), `challenges`(오픈 레이스), `run_cheers`(응원), `run_comments`(피드 댓글).
`runs` 문서에 `route_points`·`elevation_gain`·`public`·`area`·`source`·`gpx_name` 필드가 **선택적으로** 추가된다(기존 기록은 필드가 없어도 그대로 동작).

v3.2.4에서 **추가된 컬렉션**: `run_photos`(실내 · 러닝머신 계기판 인증 사진, `run_id`당 1장).
`runs` 문서에는 `run_type`(`'outdoor'` | `'treadmill'`)·`has_proof_photo`가 **선택적으로** 추가된다.
`run_type`이 없는 v3.2.3 이하 기존 기록은 모두 야외(outdoor)로 취급한다.

v3.2.5는 새 컬렉션·새 필드가 없다. 이미 있던 `runs.public`·`runs.route_points`를 쓰고, 실시간 측정 저장은 쿼리 `lrp`(`1`=공개, `0`=비공개)만 추가된다.

## 2. 새 화면

| 화면 | 파일 | 내용 |
| --- | --- | --- |
| 🗺️ 코스 | `views/courses.py` | 코스 지도(공유 코스·공개 러닝 경로), 코스 카드 좋아요(🔥)·**이 코스 도전하기**, GPX/핀 코스 공유, 내 기록을 코스로 공유, 내 코스 삭제 |
| 🤖 AI 코치 | `views/coach.py` | 주간 컨디션 점수, 오늘의 추천 훈련, 목표 대회 설정 → 주차별 로드맵, 이번 주 세션, Riegel 예상 기록, 최근 4주 주행량, 기록별 피드백 |
| 🏃 러닝 (확장) | `views/runs.py` | GPX 업로드·지도 미리보기·공개 공유, 등록 직후 AI 피드백 카드, ⚡ 전체 러닝 피드(응원/댓글/경로 지도) |
| 🏁 오픈 레이스 | `views/club.py` | 방 만들기(주간/월간 거리·5K/10K 기록·코스 타임어택), 참가/나가기/마감, 실시간 순위표 |
| 홈 (확장) | `views/home.py` | AI 코치 요약 카드, 진행 중 오픈 레이스 카드 |
| 일정/대회 (확장) | `views/events.py` | 대회 '나도 참가' 시 그 대회를 목표로 잡고 **AI 코치 로드맵을 즉시 표시** |
| 관리자 (확장) | `views/admin.py` | 가입 방식(오픈/초대코드) 전환, 코스·AI 코치·피드 표시 ON/OFF |

## 3. 핵심 모듈

- `utils/coursemap.py` (v3.1.0) — 코스 지도의 순수 도우미: `matches_query`(공백 단어 AND 검색),
  `filter_courses`/`filter_runs`(시·도 필터 + 검색), `route_entry`/`routes_of`(지도에 그릴 항목·포커스),
  `progress_limits`(더 보기). Streamlit/DB에 의존하지 않아 테스트에서 그대로 검증한다.
- `utils/constants.py` — `PROVINCES`(전국 17개 시·도 + 해외/기타), `PROVINCE_ALIASES`(시·군·크루 이름 → 시·도),
  `province_of`/`province_matches`/`area_label`. 기존 값은 저장 그대로 두고 필터·배지만 시·도로 묶는다.
- `utils/db.py` — `update_run`(본인 기록 수정, `_is_run_owner` 검증 + `_run_edit_core`로 페이스·EXP 재정산),
  `admin_update_run`도 같은 코어를 쓰고 `public`·`area` 인자를 지원한다.

- `utils/gpx.py` — 표준 라이브러리(`xml.etree.ElementTree`)만 쓰는 GPX 파서.
  거리(하버사인 누적)·소요 시간(time 태그)·획득 고도·출발 시각·트랙 이름을 계산하고, 좌표는 최대 600점으로 균등 샘플링(첫·끝 보존). `.gpx.gz` 자동 해제, 12MB 상한, 깨진 파일·포인트 2개 미만·300km 초과는 거부.
- `utils/mapview.py` — `folium`(Leaflet, OpenStreetMap/Carto 타일 · API 키 불필요)으로 경로·출발/도착 핀을 그리고 `components.html`로 렌더.
  `streamlit-folium` 위젯을 쓰지 않아 Streamlit 1.41과의 버전 충돌이 없고, 지도 여러 개를 한 화면에 놓아도 서로 간섭하지 않는다.
- `utils/coach.py` — 외부 API 없는 룰 기반 코치 엔진.
  - 훈련 유형: 회복주/이지런/템포런/인터벌/LSD (거리·페이스·직전 훈련 강도로 판정)
  - 부하: ACWR = 7일 거리 ÷ (28일 거리 ÷ 4). 0.8~1.3 적정, 1.3~1.5 주의, 1.5 초과 위험. 기록이 6일 미만이면 판정 보류
  - 처방: 위험 시 휴식, 급증 시 회복주, 빠른 훈련 다음은 이지런/회복주, 여유 구간이면 템포런
  - 로드맵: 남은 주차를 기초→빌드업→피크→테이퍼링으로 분배(총 주차에 맞춰 자동 비율, 120일 초과는 받지 않음), 주간 km·롱런 km·핵심 세션 생성
  - 예상 기록: Riegel `T2 = T1 × (D2/D1)^1.06`. 기준 기록은 목표 거리의 50% 이상을 달린 러닝만 사용(짧은 기록의 과대평가 방지), 하프 이상 기록이 없으면 풀 예상은 `-`로 비움
  - 컨디션 점수 0~100 (주행량 35 + 빈도 25 + 부하 25 + 최근성 15)

## 4. requirements 변경과 렌더 검증

`requirements.txt`에 `folium>=0.14,<2` 한 줄 추가 (Streamlit 1.41.1 · Python 3.12 로컬 검증).
`tests/test_mapview.py`가 실제 import·생성·`components.html` 호출을 monkeypatch로 검증하고, `tests/test_runday_ui.py`가 AppTest로 코스/코치/러닝 화면을 실제로 그린다.

## 4-1. GPX 업로드 문제 해결 기록 (2026-12-15 실사용 제보)

| 증상 | 원인 | 수정 |
| --- | --- | --- |
| 코스 탭에서 GPX를 올리면 `AttributeError: 'UploadedFile' object has no attribute 'getsize'` | Streamlit `UploadedFile`에는 `getsize()`가 없다(`size`, `getvalue()`만 존재) | `len(uploaded.getvalue())` 사용. `.getsize(` 류 오용을 코드 전체에서 잡는 회귀 가드 테스트 추가 |
| 지도가 회색/빈 화면 | 기본 타일 `CartoDB dark_matter`가 2026년부터 API 키 요구 | 키 없이 항상 뜨는 `OpenStreetMap` 타일로 교체(다크 필터는 선택) |
| 타임존 표기 없는 GPX를 올리면 러닝 화면이 깨짐 | `time`(예: `2026-12-15T23:30:00`)을 UTC로 해석 → KST 변환 시 날짜가 하루 앞당겨져 `st.date_input(max_value=오늘)` 범위 초과 | 타임존 없는 시각은 KST로 해석 + 날짜를 오늘로 클램프 |
| 획득 고도가 저장되지 않음 | 파서 키 `elev_gain_m`을 화면에서 `elevation_gain`으로 읽음 | `gpx.elevation_gain_of(info)` 헬퍼로 통일 |
| 로그인 화면이 계속 "실행 중"으로 멈춤(탭·입력칸 비활성) | `CookieManager` 컴포넌트를 런마다 새로 장착 → "런→장착→값 전달→리런" 루프 | 쿠키 읽기는 `st.context.cookies`로 먼저, 컴포넌트는 세션당 하나만·최대 2회만 장착 |
| 뒤로가기·새로고침·재접속 후 자동 로그인 풀림 (v3.1.1) | (1) 매니저 **객체**를 캐시해 두고 그 안의 값을 읽어 첫 런 값에 머묾 (2) 로그인 화면이 `stored_token()`을 한 번 더 불러 세션당 읽기 횟수(2회)를 첫 런에 다 씀 (3) 쿠키 만료시각이 KST naive라 브라우저 시간대에 따라 어긋남 | 읽기 순서를 "요청헤더 → 이번 세션 위젯 값(session_state, 항상 최신) → 세션당 2회 컴포넌트"로 정리. 로그인 화면은 `pop_stale_token()` 플래그만 봄. 만료시각은 UTC aware로 넘기고 `document.cookie` 폴백도 max-age(초)로 직접 기록. 로그아웃 토큰은 위젯 값에 남아 있어도 재사용 금지 |

샘플 GPX는 `samples/gpx/`에 있다(가민 trkpt+ele+time+extensions, 삼성헬스 `+09:00`, 시간·고도 없음, `rtept`만, 2포인트, Strava `.gpx.gz`, 타임존 없는 밤 시간, 깨진 파일, `2026-경기마라톤-하프코스.gpx`).

## 5. 테스트

```
python3 -m pytest -q
360 passed
```

- 기존 205개 + 신규 65개. v3.0.0 스펙 변경에 맞춰 함께 고친 테스트:
  `tests/test_departments.py`(지역/크루), `tests/test_db.py`(오픈 가입·관리자 아이디 보호), `tests/test_mobile_nav.py`(11탭),
  `tests/test_marathon.py`(도움말 단계), `tests/test_logic.py`(등급명), `tests/test_hardening.py`(기능 토글 6종),
  `tests/test_events_form.py`(코스명), `tests/test_app_apptest.py`(고정 날짜 → 상대 날짜로 시간 경과 오류 방지)
- 신규: `tests/test_gpx.py`, `tests/test_coach.py`, `tests/test_mapview.py`, `tests/test_runday_open.py`,
  `tests/test_runday_ui.py`, `tests/test_gpx_upload_flow.py`(실제 `UploadedFile` 객체로 업로드→저장/공유 흐름),
  `tests/test_session_cookie.py`(쿠키 세션·리런 루프 방지)

## 5-1. v3.1.0 테스트 (2026-12-16)

```
python3 -m pytest -q
349 passed
```

### 배포 환경 진단 패널

자동 로그인 계열 문제를 실배포에서 바로 볼 수 있게, 주소 뒤에 `?diag=1`을 붙이면
쿠키 **이름·길이**만 보여 주는 진단 패널(`utils/diag.py`)이 뜬다(값은 노출하지 않음).
`run`(스크립트 실행 횟수)과 `session`(세션 ID 앞 8자)으로 리런 루프·재접속 여부를,
`요청헤더_쿠키`/`컴포넌트가_전달한_쿠키`로 어느 읽기 경로가 동작하는지를 판별한다.
`🍪 시험 쿠키 심기` 버튼 → 새로고침 → 목록에 `sj_diag`가 보이면 쓰기 경로도 정상이다.

| 파일 | 검증 내용 |
| --- | --- |
| `tests/test_regions_nationwide.py` | 전국 시·도 18개 목록·순서, `province_of`/`province_matches`/`area_label`, 가입·MY·클럽 화면 드롭다운이 같은 목록인지, 코스 필터가 기존 `수원`/`동탄`을 `경기`로 묶는지 |
| `tests/test_run_edit.py` | `db.update_run` 본인 검증(남의 기록 수정·삭제 거부, 관리자 예외), 페이스 재계산·EXP/포인트 재정산, 날짜·메모·코스·출발 시각·지도 공개 변경, 미래 날짜/2분/km/중복 검증, 피드 ✏️ 수정 → 저장이 DB까지 이어지는지(AppTest) |
| `tests/test_course_map.py` | `utils/coursemap.py` 필터·검색·포커스 라우트, `logic.difficulty_of`, 코스 화면의 시·도 필터/검색창/공유 코스·GPX 기록 전환/지도에서 보기(포커스·해제·필터 밖 무시) |

## 5-1. v3.1.2 변경 (2026-12-17) — 브랜드 RunEveryDay · 헤더 접속자 표시

| 영역 | 내용 | 파일 |
| --- | --- | --- |
| 브랜드 | 앱 이름 `RunDay` → **`RunEveryDay` (런에브리데이)**. 헤더 로고 `RUNEVERYDAY`, 페이지 타이틀, 환영 문구, 푸터, 카드 이미지 브랜드, 등급명(`런에브리데이 그랜드마스터`)까지 일괄 변경. URL·저장소명·DB명·쿠키명은 그대로 | `utils/constants.py`, `utils/ui.py`, `utils/card.py`, `app.py` |
| 초대코드 | 기본값 `RUNEVERYDAY`, 브랜드 변경 전 `RUNDAY`도 계속 통하게 `LEGACY_INVITE_CODES` 유지 | `utils/db.py` `invite_code_ok()` |
| 헤더 접속자 | `db.total_user_count()` 추가, `db.clear_presence()` 추가(로그아웃·비밀번호 변경 시 즉시 제거). `ui.appbar(..., total_users, active_users)`가 로고와 유저칩 **가운데**에 `👥 가입 N명 · 지금 M명 접속` 표시. `main()`은 `touch_presence` 후에 집계해 본인 포함 최소 1명 | `utils/db.py`, `utils/ui.py`, `app.py`, `utils/session.py` |
| 로그인 전 화면 | `_auth_screen()` 상단 칩 아래에도 같은 배지(첫 방문자가 활성도 확인) | `app.py` |
| 반응형 | `.sj-live`/`.sj-live-badge` CSS 추가, ≤768px에서는 배지가 둘째 줄 가운데(`order:3`, `flex:1 1 100%`)로 내려가 겹치지 않음 | `utils/ui.py` |
| 테스트 | `tests/test_presence_header.py` 11개 — 누적 가입자·접속자 집계, `clear_presence` 범위, 앱바 배지 위치(로고<배지<유저칩)·0명일 때 숨김, 로그인 전/후 화면(AppTest), 로그아웃 시 접속자 제거 | `tests/` |

## 5-2. v3.2.0 변경 (2026-12-17) — 실시간 러닝 측정 (GPS · 화면 꺼짐 방지 · 오터치 방지 잠금)

| 영역 | 내용 | 파일 |
| --- | --- | --- |
| 실시간 측정 | 러닝 탭 상단 `📡 실시간 측정` — 시작 전 **주의사항 카드**(화면이 꺼지거나 카톡·유튜브로 나가면 GPS가 멈춘다 / 화면 꺼짐 방지·🔒 잠금 안내 / 주머니·장거리는 워치·삼성헬스·스트라바 GPX 업로드 권장) + `📡 실시간 측정 시작` 버튼 | `views/runs.py`, `utils/liverun.py` |
| 전체 화면 오버레이 | Streamlit 위젯이 아니라 **부모 문서(body)에 직접** `position:fixed; inset:0; z-index:2147483100` 오버레이를 심는다(`utils/loading.py`와 같은 기법). 그래야 위치 권한·화면 잠금 요청이 실제 사용자 클릭 안에서 일어나고, 앱의 모든 버튼·탭(하단 내비 포함)이 덮인다 | `utils/liverun.py` `panel_html()` |
| 측정 로직 | `navigator.geolocation.watchPosition({enableHighAccuracy:true})` → 정확도 50m 초과·시속 35km 초과 점프·2m 이내 흔들림을 버리고 Haversine 거리 누적. 튐이 3번 연속이면 터널·재접속으로 보고 기준점만 새로 잡는다. 평균 페이스 + 현재 페이스(최근 60초) 표시 | `utils/liverun.py` `LiveTracker`, `_CONTROLLER` |
| 화면 꺼짐 방지 | 측정 시작(클릭) 안에서 `navigator.wakeLock.request('screen')`, `visibilitychange` 때 재요청, `release` 시 자동 재획득. 미지원 브라우저는 빨간 칩 + "폰 설정에서 화면 자동 꺼짐을 5분 이상으로" 안내 | `_CONTROLLER` `requestWake()` |
| 오터치 방지 잠금 | `🔒 화면 잠금` → 큰 글씨로 거리·시간·평균 페이스만. 해제는 `🔓 2초 길게 눌러 잠금 해제`(포인터 홀드 진행바, 2초 전에 손을 떼면 취소) | `_CONTROLLER` `holdStart()` |
| 임시 저장 | 달리는 중 localStorage(`sj_live_run_v1_<user_id>`)에 5초마다 저장(12시간 유효) → 새로고침·재접속 후 `🔄 이어서 측정할 기록이 있어요` 카드에서 이어서/여기서 저장/지우기 | `_CONTROLLER` `saveDraft()`, `loadDraft()` |
| 저장 연계 | 종료 → 요약 확인(코스 이름·톡방 공유 선택) → 결과를 URL 쿼리(`lrn`, `lr0..lrN`, `lrc`, `lrs`, 좌표는 1e-5도·초 델타 + base64, 최대 400점·2500자 단위 분할)로 실어 앱을 다시 열면 `liverun.handle_return()`이 `db.save_run`으로 저장 → EXP·포인트·AI 코치 피드백 → 러닝 화면. 처리 후 그 쿼리만 지워 재저장을 막는다 | `utils/liverun.py`, `app.py`, `views/runs.py` |
| 지도·GPX | 좌표를 `route_points`로 함께 저장해 **저장 즉시 `내가 달린 경로` 지도가 바로 뜨고**, 같은 경로를 `📥 GPX 파일 다운로드`(GPX 1.1 XML, 가밈·삼성헬스·스트라바 업로드용)로 받을 수 있다. 점별 시각이 없으면 기록의 출발 시각 + 소요 시간으로 고르게 나눠 넣는다 | `utils/gpx.py` `build_gpx()`·`build_run_gpx()`, `views/runs.py` `_gpx_download()` |
| 테스트 | `tests/test_liverun.py` 26개 — Haversine/페이스, 정확도·튐·흔들림 필터와 3연속 리셋, 거리·현재 페이스 누적, 좌표 솎기, 토큰 왕복 + **헤드리스 브라우저가 실제로 만든 토큰** 디코드(형식 회귀 방지), 쿼리 분할·복원, 시계 오차·이상값 방어, 저장(경로·EXP·짧은 기록 거부), 주의사항 문구, CSS 잠금·오버레이 z-index, JS가 쓰는 API·설정값, AppTest로 러닝 탭 노출·URL 복귀 저장·지도·GPX 버튼 / `tests/test_gpx.py` +5개 — GPX 1.1 스키마·파서 왕복·고도·시각 분배·저장 기록 내려받기 | `tests/` |

```
python3 -m pytest -q
391 passed
```

실브라우저(Playwright, 430×900 모바일)로 로그인 → 러닝 → 측정 시작 → 4m/초 가짜 GPS 61점 → 새로고침 후 임시 저장 복구 → 이어서 측정 → 🔒 잠금 → 2초 홀드 해제 → 종료 → 저장까지 돌려
`0.2km 기록 완료! +27 EXP · 실시간 측정 기록으로 저장했어요` 플래시와 AI 코치 피드백 카드, 누적 거리 6.2→6.4km(1회→2회) 반영을 확인했다(로컬 mongomock, 실서비스 DB 미사용).

## 5-3. v3.2.1 변경 (2026-12-17) — 실시간 측정 미니 지도 · GPS 정확도 기준 개선

| 영역 | 내용 | 파일 |
| --- | --- | --- |
| 실시간 미니 지도 | 측정 화면(페이스 카드 아래·잠금/종료 버튼 위)에 높이 220px Leaflet 지도. 부모 문서에 `leaflet@1.9.4` CSS·JS를 동적으로 불러오고 OSM 타일(다크 반전)을 쓴다. 현재 위치 점(네온 라임 펄스) + **GPS 정확도 반경 원**(m) + 유효 이동 경로 `polyline`. 새 좌표마다 `panTo`로 따라가고, 첫 좌표 전에는 `위치 잡는 중...`, 정밀↔대략 모드가 바뀔 때만 줌을 바꾼다(>1500m: 12 / >500m: 13 / 그 밖: 14 / 정밀: 17). `🔒 화면 잠금` 중에는 run 화면(지도 포함)이 숨겨지고 잠금 화면이 덮는다(해제 시 `invalidateSize`) | `utils/liverun.py` `_CONTROLLER`·`initMap/drawPos/updateMap/updateTrack`, `_CSS`, `_TPL` |
| 정확도 기준 | `accMax` 50m → **100m** (`ACC_GOOD_M=30`, `ACC_MAX_M=100`). 배지 3단계: `±Xm · 정밀`(≤30, 초록) / `±Xm · 보통`(≤100, 노랑) / `±Xm · 신호 약함`(>100, 빨강). **±2000m 같은 대략적 위치는 거리 누적에서 제외하되 지도에는 현재 위치·정확도 원으로 표시** | `utils/liverun.py` `ACC_*`, `check_point`, `onPos` |
| 안내 배너 | `acc > 100m`일 때 지도 아래 배너에 `현재 대략적 위치(±2000m)로 잡혀 거리 측정이 대기 중이에요. 폰 설정에서 '정밀 위치'를 켜고 실외로 나가 주세요.` 표시. 주의사항 카드에도 같은 안내 불릿 추가 | `_CONTROLLER` `showWeakBanner`, `notice_html()` |
| 테스트 | `tests/test_liverun.py` 29개 — 30/100m 경계, ±2000m 거리 제외, 미니 지도 CSS·템플릿 순서(페이스→지도→잠금 버튼), Leaflet 동적 로드·마커/원/경로/따라가기/배지·배너 문구 검사 | `tests/test_liverun.py` |

실브라우저(Playwright 430×900, 로컬 mongomock)로 ① ±9m 정밀 위치 4m/초 30스텝 → 지도 타일·마커·정확도 원·경로선 표시, 0.12km까지 증가(스크롤 없음) ② ±2000m → `±2000m · 신호 약함` + 안내 배너 + 지도 위치·2km 원, 거리 0.12km 그대로 ③ 잠금 중 지도 숨김 → 해제 후 복귀 ④ ±60m → `±60m · 보통`, 배너 숨김을 확인했다.

## 5-4. v3.2.2 변경 (2026-12-17) — 정밀 위치(정확한 위치) 켜는 방법 안내

브라우저 GPS는 폰 설정에서 **'정확한 위치'**를 켜야 위성으로 잡힌다. 실내에서 `±2000m`(기지국·Wi-Fi 추정)로 잡힌 사용자가 설정 화면을 헤매지 않도록, 켜는 경로를 화면 안에 그대로 적었다.

| 영역 | 내용 | 파일 |
| --- | --- | --- |
| 주의사항 카드 | 기존 불릿 아래에 **접었다 펴는 `<details>` 토글** `📍 정밀 위치 켜는 방법 (안드로이드 · 아이폰)` (`— 눌러서 접기/펼치기`). 평소엔 접혀 있어 카드가 길어지지 않는다 | `utils/liverun.py` `notice_html()` |
| 안내 내용 | **안드로이드(갤럭시)** 설정 → 애플리케이션 → Chrome(또는 삼성 인터넷) → 권한 → 위치 → `앱 사용 중에만 허용` + `정확한 위치 사용` ON / **아이폰** 설정 → 개인정보 보호 및 보안 → 위치 서비스 → Safari(또는 Chrome) → `앱을 사용하는 동안` + `정확한 위치` ON / **공통** 건물 안(실내)에서는 위성 신호가 막혀 `±2000m`로 잡힐 수 있으니 실외로 나가 주세요 | `notice_html()` |
| 측정 중 배너 | `acc > 100m`('신호 약함')일 때 지도 아래 배너에 문구 + **`❓ 켜는 법` 버튼**. 누르면 같은 3줄 안내가 배너 안에서 펼쳐지고 버튼이 `접기`로 바뀐다(`aria-expanded`). 약한 신호가 풀리면 배너와 함께 자동으로 접힌다 | `_TPL`(배너 노드 `mapbannertext`·`mapguide`), `_CONTROLLER` `showWeakBanner()`·`toggleGuide()`·`closeGuide()`, `onClick` `act='guide'` |
| 배너 문구 | 배너를 `textContent`로 통째로 덮지 않고 전용 노드(`mapbannertext`)에만 쓴다(버튼·안내가 지워지지 않게). 배너는 `pointer-events:none` 그대로 두고 **버튼·안내만 `pointer-events:auto`** — 지도 조작(비활성)을 막지 않는다. 펼친 안내가 지도 영역을 넘지 않게 `max-height:calc(100% - 16px)` + 스크롤 | `_CSS`, `_CONTROLLER` |
| 캐시 무효화 | 오버레이 DOM 구조가 바뀌어 `LIVE_VERSION` `"2"` → `"3"`(부모 문서에 남은 옛 오버레이는 버리고 새로 그린다) | `utils/liverun.py` |
| 테스트 | `tests/test_liverun.py` +2개 — ① 주의사항 카드의 `<details>` 구조(접힌 채 시작·불릿 뒤에 위치)와 갤럭시/아이폰/공통 문구 ② 배너의 `❓ 켜는 법` 노드·처음 접힘·토글 함수·문구 전용 노드·`pointer-events`/`max-height` CSS | `tests/test_liverun.py` |

```
python3 -m pytest -q
396 passed
```

실브라우저(Playwright 430×900, 로컬 mongomock)로 ① 주의사항 카드 토글이 접힌 상태 → 눌러 펼침 ② 정확도 ±2000m로 측정 → `±2000m · 신호 약함` 배너 + `❓ 켜는 법` → 펼침 ③ 펼친 상태에서도 `🔒 화면 잠금`·`⏹️ 달리기 종료` 버튼이 화면 안(430×900)에 그대로 보이는지 확인했다.

## 5-5. v3.2.3 변경 (2026-12-18) — '저장하고 있어요…'에서 멈추던 버그 · 임시 기록 유실 수정

**증상**: 실시간 GPS 측정을 마치고 `저장하기`를 누르면 `저장하고 있어요…` 화면에서 2분 넘게 넘어가지 않음(모바일). 그 상태로 새로고침하면 방금 뛴 기록이 임시 저장(localStorage)에서도 사라져 완전히 유실.

**원인 1 (저장 멈춤)**: Streamlit Community Cloud는 앱을 sandbox iframe(`https://sj-active.streamlit.app/~/+/`, sandbox 속성에 `allow-top-navigation` 없음)에 넣어 서빙한다. v3.2.2의 `save()`는 최상위 문서(`window.parent`)를 이동시켜 결과를 전달했는데, 브라우저가 이 이동을 sandbox 권한 부족으로 막아 버렸다(`Unsafe attempt to initiate navigation … the flag of 'allow-top-navigation' … is not set` → `Failed to set the 'href' property on 'Location' … does not have permission`). `setScreen('saving')`은 이미 실행된 뒤라 예외가 나도 화면은 그대로 남았다. URL 길이·프록시 문제가 아니었다.

**원인 2 (임시 기록 유실)**: `save()`가 서버 저장 전에 `draft.savedAt = Date.now()`를 찍었고, `loadDraft()`가 `if (d.savedAt) { lsDel(); return null; }`로 그 표시만 보고 임시 기록을 지웠다. 멈춤과 겹치면 "서버 저장 0 + 임시 기록 삭제"가 됐다.

| 영역 | 내용 | 파일 |
| --- | --- | --- |
| 오버레이 호스트 | 오버레이·스타일을 **앱 문서**(`document`)에 그린다(예전엔 최상위 문서). 코드가 도는 realm도 앱 문서라 `process`·`location`·`localStorage`가 모두 앱 기준이 되고, 앱이 다시 열릴 때 화면이 문서와 함께 사라진다 | `utils/liverun.py` `_CONTROLLER` (`var P = window, D = document, N = navigator;`) |
| 저장 전달 | **앱 문서 자신**을 쿼리와 함께 다시 연다(`location.href = location.origin + location.pathname + '?' + query`) — sandbox iframe에서도 항상 허용되는 자기 이동. 최상위 이동은 try/catch 대비책으로만 남긴다 | `_CONTROLLER` `save()`·`goSave()` |
| URL 길이 방어 | 쿼리가 `MAX_URL_LEN=8000`자를 넘으면 좌표를 400→200→120→60점으로 단계적으로 솎아 낸다 | `queryWithinBudget()`·`buildQuery(limit)`·`decimate(limit)`, `MAX_URL_LEN` |
| 안전망 | 이동이 안 되면 **8초 뒤** "연결이 평소보다 느려요" 안내, **15초 뒤** `🔁 저장 다시 시도`·`📥 GPX 파일로 내려받기`(브라우저에서 GPX 1.1 생성 → `➕ 기록`에서 업로드 저장) 버튼과 "기록은 임시 저장돼 있어요" 안내 | `_TPL`(saving 화면), `_CSS` `.sjlv-savewait`, `armSaveWatch()`·`showSaveWait()`·`downloadGpx()` |
| 임시 기록 보존 | `save()`는 localStorage를 **건드리지 않는다**(savedAt 기록·삭제 제거). 삭제는 서버 저장 성공 뒤 Python `clear_draft()`에서만. 예전 버전이 `savedAt`을 찍어 둔 draft도 지우지 않고 `이어서 측정할 기록` 카드에 "※ 예전에 저장을 시도한 기록이에요…" 안내와 함께 복구할 수 있게 남긴다 | `_CONTROLLER` `save()`·`loadDraft()`·`showDraft()` |
| 복구 시각 | `여기서 저장`으로 임시 기록을 저장하면 시작 시각을 draft의 절대 시각(`at`)으로 쓴다(새로고침 뒤 저장해도 뛴 시간대가 남는다) | `draftSaveNow()` |
| 깨진 URL 안내 | `lrn`이 실려 왔는데 읽지 못하면 조용히 넘기지 않고 "실시간 측정 결과를 읽지 못했어요. 러닝 탭의 '이어서 측정할 기록'에서 다시 저장해 주세요." 알림 + 쿼리 정리 | `liverun.handle_return()` |
| 캐시 무효화 | `LIVE_VERSION` `"3"` → `"4"`. 새 코드가 뜰 때 최상위 문서에 남은 옛 오버레이(멈춘 저장 화면)를 걷어 낸다 | `LIVE_VERSION`, `sweepLegacy()` |
| 테스트 | `tests/test_liverun.py` +8개 — 오버레이가 앱 문서에 그려지는지·최상위 문서 코드 제거, 저장이 앱 문서 자신을 여는지(최상위 이동은 대비책), 저장 버튼이 draft를 지우거나 savedAt을 찍지 않는지, `clear_draft`가 서버 성공 뒤에만 불리는지, savedAt draft 복구 유지, 8/15초 안전망·GPX 대피로, URL 예산, 깨진 lrn 알림(AppTest) | `tests/test_liverun.py` |

```
python3 -m pytest -q
404 passed
```

실브라우저(Playwright 430×900, 로컬 mongomock + 실서비스)로 확인:
- 로컬: 실시간 측정 36초·0.21km → `저장하기` → 앱이 `?lrn=…`으로 다시 열리고 `0.2km 기록 완료! +27 EXP · 실시간 측정 기록으로 저장했어요` + AI 코치 피드백 카드, **서버 저장 뒤에만** localStorage 임시 기록 삭제.
- 로컬(사고 재현): `savedAt`이 찍힌 draft를 심고 새로고침 → `🔄 이어서 측정할 기록이 있어요 (0.81km · 05:00)` + 복구 안내 → `여기서 저장` → `0.8km 기록 완료! +33 EXP · 실시간 측정 기록으로 저장했어요`.
- 로컬(안전망): 문서 이동을 취소시킨 상태 → 8초 뒤 "연결이 평소보다 느려요", 15초 뒤 "저장 화면으로 넘어가지 못했어요" + `🔁 다시 시도`·`📥 GPX 파일로 내려받기`(GPX 1.1, trkpt 11개) 정상.
- 실서비스(admin, 2026-12-18 06:34 KST): v3.2.3 배포·Reboot 후 실측 0.20km·00:34 → `저장하기` → **앱 문서가 0.2초 만에 `lrn=` 쿼리로 다시 열리고 9.2초 만에** `0.2km 기록 완료! +27 EXP · 실시간 측정 기록으로 저장했어요` + AI 코치 피드백 + `내가 달린 경로` 지도 표시. 저장 전 localStorage 임시 기록이 있었고 **서버 저장 뒤에만** 지워졌다. 콘솔 오류 0. 테스트 기록은 러닝 카드 탭 `내 기록 목록`에서 삭제하고 로그아웃까지 확인(남은 테스트 데이터 없음).

## 5-6. v3.2.4 변경 (2026-12-18) — 실내 · 러닝머신(트레드밀) 기록 옵션

실내 러닝머신에서 뛴 기록도 앱에 남길 수 있게, 기록 등록 화면에 **러닝 유형**을 추가했다.
기존 기록(`run_type` 필드 없음)은 모두 **야외(outdoor)** 로 그대로 동작한다.

| 영역 | 내용 | 파일 |
| --- | --- | --- |
| 러닝 유형 상수 | `RUN_TYPE_OUTDOOR='outdoor'` / `RUN_TYPE_TREADMILL='treadmill'`, `RUN_TYPES`·`RUN_TYPE_OPTIONS`(`🏃 야외 러닝`, `🏠 실내 · 러닝머신`), `TREADMILL_BADGE`, `normalize_run_type`/`run_type_of`/`is_treadmill`/`run_type_label`/`run_type_from_option`/`run_type_badge`. 값이 없거나 모르는 값은 모두 야외로 정규화(하위 호환) | `utils/constants.py` |
| 기록 등록 화면 | `러닝 기록` 맨 위에 **러닝 유형** 라디오(`record_run_type`). `🏠 실내 · 러닝머신`을 고르면 GPX 업로더와 `🌍 지도에 경로 공개`가 사라지고 안내 카드(`GPS·GPX 불필요`)·선택적 **계기판 인증 사진** 업로더·`장소 · 러닝머신 이름 (선택)` 입력으로 바뀐다. 저장 버튼은 `🏠 러닝머신 기록 저장`. 사진은 JPG/PNG/WEBP 미리보기 후 저장 시 1080px·JPEG로 압축 | `views/runs.py` `_record_form`, `utils/ui.py` `indoor_guidance_card` |
| 저장(DB) | `save_run(..., run_type=)` — 실내는 `route_points`·`elevation_gain`·`gpx_name`을 저장하지 않고 `public=False`, `source='manual'`, `run_type='treadmill'`. 페이스 계산·EXP/포인트·뱃지·AI 코치 피드는 야외와 **동일하게** 적용된다. 중복 저장 검사는 같은 러닝 유형끼리 비교(같은 날 같은 거리·시간이라도 야외와 실내는 따로 허용) | `utils/db.py` `save_run`, `_run_type_match_query` |
| 계기판 인증 사진 | `add_run_photo(run_id, user, raw)` — 소유자만 첨부, `run_photos` 컬렉션에 `run_id`당 1장(교체 가능), `runs.has_proof_photo=True`. `run_photo_bytes(run_id)`로 조회(1시간 캐시). 기록 삭제·회원 탈퇴 시 함께 정리 | `utils/db.py`, `init_indexes` |
| 피드·내 기록 카드 | 피드 카드(`ui.run_feed_card`)에 `🏠 실내 · 러닝머신`(gold 칩)·`📷 계기판 인증`(있을 때) 배지. 실내 기록은 `🗺️ 경로`·`🏃 이 코스 도전` 대신 `📷 인증 사진` 토글로 사진을 펼쳐 본다. 저장 직후엔 지도 대신 실내 배너(`ui.indoor_run_banner`)와 인증 사진을 보여 준다. 내 기록 목록에도 같은 배지와 `📷 계기판 인증 사진 보기` 버튼, 러닝 카드 선택 라벨엔 `· 🏠 실내` | `utils/ui.py`, `views/runs.py` `_feed_tab`, `_last_run_feedback` |
| 내 기록 수정 | 수정 폼에 **러닝 유형** 라디오 추가. 실내로 바꾸면 `public=False`로 하고 `route_points`·`elevation_gain`·`gpx_name`을 지운다(다시 야외로 되돌릴 수 있음) | `utils/db.py` `_run_edit_core`, `views/runs.py` `_run_edit_form` |
| 러닝 카드 이미지 | `generate_story_card` — 실내 기록이면 코스 줄 오른쪽에 `실내 · 러닝머신` 칩(내장 폰트에 이모지는 없어 글자만) | `utils/card.py` |
| 랭킹·통계·지도 | 실내 기록도 `runs` 컬렉션에 저장되므로 누적 거리·횟수·이번 달·히트맵·랭킹·뱃지·미션에 그대로 집계된다. 경로가 없어 `runs_with_route`(코스 지도의 GPX 기록)에는 나오지 않는다 | 기존 집계 그대로 |
| 테스트 | `tests/test_treadmill.py` 12개 — 유형 정규화·기존 기록 하위 호환, 실내 저장 시 경로/고도/공개 무시와 EXP 동일 지급, 통계·랭킹·피드 포함과 지도 목록 제외, 유형별 중복 검사·레거시 문서, 톡방 공유 문구, 계기판 사진 첨부·교체·소유자 검증·삭제 정리, 수정으로 유형 전환, 피드 카드/안내 HTML/러닝 카드, AppTest로 야외↔실내 폼 전환·입력·저장·배지·사진 토글 | `tests/` |

```
python3 -m pytest -q
416 passed
```

실브라우저(Playwright 390×900, 로컬 mongomock)로 야외 기본 폼(GPX·지도 공개) → `🏠 실내 · 러닝머신` 선택 → 안내 카드·GPX/지도 공개 숨김·계기판 사진 업로드 미리보기 → 5.2km·30:00·`헬스장 러닝머신`·메모 저장 → `러닝머신 5.2km 기록 완료` + AI 코치 피드백 + 실내 배너·인증 사진 → 피드 카드 `🏠 실내 · 러닝머신`·`📷 계기판 인증`·`📷 인증 사진` 토글 → 내 기록 목록 배지까지 확인했다.

### ⚠️ 배포 시 반드시 Reboot

2026-12-18에 확인한 사실: `main`에 푸시하면 Cloud 로그에 `Pulling code changes… 🔄 Updated app!`가 찍히지만, **`utils/*.py`처럼 이미 import된 모듈은 그대로 메모리에 남아** 푸터 버전·실시간 측정 코드가 옛 버전으로 계속 돌았다(푸시 두 번 + 20분 대기 후에도 `v3.2.2`). Manage app → **Reboot app** 후에야 `v3.2.3`으로 바뀌었다. 실시간 측정처럼 `utils/` 안에서 동작이 바뀌는 수정은 **푸시 → Reboot → 푸터 버전 확인** 순서로 배포해야 한다.

v3.2.4 배포 때(2026-12-18 11:20~11:37 KST): main에 푸시(빈 커밋 재푸시 포함)만으로는 15분 넘게 계속 v3.2.3이 서빙됐다. 마지막에 `requirements.txt` 끝에 주석 한 줄(`# 2026-12-18 v3.2.4 반영`)을 추가해 푸시해 의존성 변경을 만들자 Cloud가 앱을 다시 빒드·기동했고(푸터가 잠시 빈 화면 → v3.2.4), 1분 안에 새 버전이 반영됐다. 즉 브라우저 자동화로 Reboot 버튼을 누를 수 없는 상황에서는 **`requirements.txt` 변경 푸시로 재빌드를 유도하는 것이 대안**이 된다(단, Cloud가 그 푸시를 pull해야 하므로 지연될 수 있음). 남은 의무: 다음에 Reboot 가능한 세션이 생기면 푸터 `v3.2.4`·Reboot 필요 여부를 확인한다.

## 5-7. v3.2.5 변경 (2026-12-24) — 실시간 측정 지도 공개 선택 · 피드 개편 · 거리 2자리 표시 · 관리자 공개 토글

| 영역 | 내용 | 파일 |
| --- | --- | --- |
| 실시간 측정 공개 선택 | 측정 완료 화면(`done`)에 **`🌍 지도에 경로 공개` 체크박스(기본 켜짐)** 추가. 체크 값을 쿼리 `lrp=1|0`로 실어 보내고 `save_payload`가 `share_public`으로 저장한다. 예전처럼 `lrs`로 톡방 공유 여부는 따로 고른다. `lrp`가 없던 옛 링크는 기본 공개(True)로 읽는다 | `utils/liverun.py` `PARAM_PUBLIC`, `payload_to_params`, `pending_from_query`, `normalize_payload`, `_public_flag`, `save_payload`, `panel_html` |
| 피드 배지 오표시 수정 | `ui.run_feed_card`가 경로(`has_route`)만 있으면 무조건 `🗺️ 지도 공개`를 붙이던 것을 실제 `run['public']` 기준으로 고침 — 공개면 `🗺️ 지도 공개`(cyan)+`🌍 전체 공개`, 비공개면 `🔒 경로 비공개`(본인 기록이면 `· ✏️ 수정에서 공개 전환` 힌트). 실내 기록은 그대로 지도 배지 없음 | `utils/ui.py` `run_feed_card` |
| 거리 표시(2자리) | `logic.fmt_km`이 최대 소수 둘째 자리까지 표시한다 — `12.25 → '12.25'`, `12.2 → '12.2'`, `5.0 → '5.0'`, `12.20 → '12.2'`, `0/None → '0.0'`. 소수 셋째 자리는 Decimal half-up 반올림(`12.245 → '12.25'`). 거리 입력칸(기록·수정·관리자·코스 공유)도 `%.1f` → `%.2f`·`step=0.01`로 바꿔 12.25가 12.2로 보이지 않게 했다. 기존 `%.1f` 고정 포맷을 기대하던 `tests/test_logic.py` 한 줄(12.345)은 새 규격 `'12.35'`로 갱신 | `utils/logic.py` `fmt_km`, `views/runs.py`, `views/admin.py`, `views/courses.py`, `tests/test_logic.py` |
| 🏃 러닝 화면 피드 우선 | 탭 순서를 **`⚡ 피드` → `➕ 기록` → `🏆 랭킹` → `🃏 러닝 카드` → `🔥 히트맵`** 로 바꿔 열자마자 피드가 보이게 했다. 실시간 측정 안내(주의사항 카드)는 탭 위에서 페이지 맨 아래로 옮기고, ➕ 기록 폼 아래에 “실시간 측정은 페이지 맨 아래에 있어요” 캡션을 달았다. `🏃 러닝 기록하기`·`첫 기록 올리기`·`이 코스 도전`·`도움말 → 러닝 기록하러 가기`로 들어오면 `runs_open_tab='record'`로 `➕ 기록`이 맨 앞에 열리고(리런 중에도 `runs_tab_pref`로 유지), 저장을 마치거나 하단 내비 `🏃 러닝`·상단 `⚡ 피드`로 들어오면 피드가 먼저 열린다. 히어로 문구도 `RUN FEED · 러닝 · ⚡ 피드`로 바꿨다 | `views/runs.py` `render`, `_record_form`; `app.py` `_nav`; `views/courses.py` |
| 홈 피드 미리보기 | 맨 아래 작은 `⚡ 최근 활동`을 지우고, 첫 기록 안내 아래에 **`⚡ 러닝 피드` 미리보기(최근 4건의 닉네임·거리·페이스·코스·배지·🔥응원/💬댓글 수)** 를 넣었다. 바로 위에 큰 **`⚡ 전체 피드 보기 →`** 버튼(`home_feed_go`) → 러닝 화면의 `⚡ 피드` 탭으로 이동 | `views/home.py` `_feed_preview`, `render` |
| 상단 바로가기 | 모든 화면 상단 버튼 줄을 3칸으로 바꿔 **`⚡ 피드`**(`top_feed_go`, 러닝 화면일 때 primary) · `🏁 대회 일정` · `❓ 도움말`을 둔다. 하단 내비 11개 버튼 구성(key)은 그대로 | `app.py` |
| 관리자 지도 공개 토글 | `🛠 관리자 → 🏃 기록 → 수정 저장` 폼에 **`🌍 지도에 경로 공개`** 체크박스(`rpub_<run_id>`)를 추가해 `db.admin_update_run(..., public=)`으로 저장한다. 실내 · 러닝머신 기록은 체크박스가 비활성되고 안내 캡션이 뜬다 | `views/admin.py` `_runs` |
| 테스트 | `tests/test_v325.py` 13개 — `lrp` 왕복/기본값, `normalize_payload` 공개 기본, `save_payload` 공개/비공개, `panel_html` 체크박스 기본 켜짐, `handle_return`의 `lrp=0` 반영, 피드 배지 공개/비공개/본인 힌트, `fmt_km`, 러닝 탭 순서(기본 피드·기록으로 진입·리런 유지·내비), 홈 미리보기와 버튼 이동, 관리자 공개 토글(야외/실내) | `tests/test_v325.py` |

```
python3 -m pytest -q
429 passed
```


## 5-8. v3.3.0 변경 (2026-12-28) — 러닝머신 구간·인터벌 상세 기록

실내 러닝머신에서 뛴 속도 변화(웜업 → 인터벌 반복 → 지속 → 쿨다운)를 구간 단위로 남길 수 있다.
`runs` 문서에 **선택 필드** `treadmill_segments`(반복을 펼친 구간 목록)·`treadmill_summary`(압축 요약)가
추가된다. 새 컬렉션은 없고, 구간이 없는 기존 러닝머신·야외 기록은 그대로 동작한다.

| 영역 | 내용 | 파일 |
| --- | --- | --- |
| 구간 도우미(순수 파이썬) | `expand_segments`(연속으로 같은 repeat>1 값을 가진 행이 한 세트로 반복), `storage_segments`(펼치고 정리), `segments_of`/`has_segments`, `validate_segments`(0 이하·35km/h 초과·총 600분 초과·경사도 범위), `segment_stats`(구간 거리=speed×min/60, 총 시간·거리·평균 속도·평균 페이스, 누적 rows, 인터벌 여부), `compress_summary`(`4→6 웜업 · 6×2분 · (11×1분/6×2분)×3 · 12×13분 · 15×1분 · 5×3분`), `parse_treadmill_text`(한국어 문장·축약 수식·x,*/m/분/초 변형), `profile_svg`(인라인 SVG 계단 그래프) | `utils/treadmill.py` |
| 한 줄 파서 규칙 | `처음 N분은 [speed]` 헤더 무시, `그 이후/그다음/이후`·쉼표는 구절 경계, `…고`(접속형: 웜업하고·걷고·뛰고)는 그 절의 라벨을 붙이고 절을 닫음, `…기/…업`(명사형)은 직전 구간에 라벨, `N회 반복`/`xN`/`*N`은 괄호 블록 또는 현재 절을 반복(최대 20회), 속도가 빠진 구간(`3분 걷기`)은 **기본 5.0 km/h**로 채우고 `warnings`와 `defaulted` 표시 | `utils/treadmill.py` |
| 기록 화면 | `🏠 실내 · 러닝머신` 선택 시 `🧩 구간·인터벌 상세 기록 (선택)` expander(기본 펼침): `✍️ 한 줄로 빠른 입력`(텍스트 → `✨ 구간으로 변환`) / `📋 구간표 직접 편집`(`st.data_editor`: 구간·속도(km/h)·시간(분)·경사도(%)·반복, `➕ 구간 추가`·`➕ 인터벌 세트(×3)`·`🧹 초기화`), 실시간 요약 배지(`총 시간 33:00`·`계산 거리 4.87km`·`평균 속도 8.85km/h`·`평균 페이스 6'47"/km`·`최고 15km/h`·`⚡ 인터벌 5구간`) + 속도 프로파일 SVG, `📏 거리·시간 칸에 적용`(폼의 거리/시/분/초를 자동 채움 — 거리·시간 입력칸은 key `run_dist`/`run_h`/`run_m`/`run_s`) | `views/runs.py` `_treadmill_segment_builder`, `_record_form` |
| 저장(DB) | `save_run(..., treadmill_segments=)` — 실내에서만 검증 후 펼쳐 저장 + `treadmill_summary`; 잘못된 구간이면 저장 거부. `update_run`/`admin_update_run`/`_run_edit_core(..., treadmill_segments=)`: None=유지, 목록=교체, `[]`=지움, 야외 전환 시 `$unset` | `utils/db.py` |
| 카드·화면 | 피드 카드(`ui.run_feed_card`)·저장 직후 실내 배너(`ui.indoor_run_banner`)에 배지+압축 요약+SVG(compact). `ui.treadmill_summary_card`(기록·수정 화면), 내 기록 목록에 `🧩 요약` 한 줄. AI 코치(`coach.run_feedback`)가 구간 기록이 있으면 `🏠 러닝머신 구간 N개 · 총 … · 최고 …km/h · ⚡ 인터벌 포함/없음` 한 줄 추가 | `utils/ui.py`, `utils/coach.py`, `views/runs.py` |
| 수정 화면 | 실내 기록이면 저장된 구간 카드 + 구간 편집 UI(한 줄/구간표), 수정 저장 시 바뀐 구간만 전달. `🧩 저장된 구간 기록 지우기` 체크로 구간만 삭제, 러닝 유형을 야외로 바꾸면 구간 기록 정리 | `views/runs.py` `_run_edit_form` |
| 테스트 | `tests/test_v330.py` 22개 — 자연어/축약/기호 예시 파싱, 속도 생략 기본값 경고, 초 단위 변형, 반복 전개·저장, 통계 정확도, 검증 오류, 압축 요약, SVG, db 저장·수정·지우기·야외 정리, 관리자 수정, 피드 카드·배너·코치, AppTest(한 줄 변환→적용→저장, 구간표 프리셋, 수정 화면) | `tests/test_v330.py` |

```
python3 -m pytest -q
451 passed
```

### v3.3.0 추가 확인 (2026-12-28)

1. `🏃 러닝` → `➕ 기록` → `🏠 실내 · 러닝머신`을 고르면 `🧩 구간·인터벌 상세 기록 (선택)`이 펼쳐져 있다
2. `✍️ 한 줄로 빠른 입력`에 예시 문장을 넣고 `✨ 구간으로 변환` → `총 시간 33:00 · 계산 거리 4.87km · 평균 속도 8.85km/h · 평균 페이스 6'47"/km` 배지, `4→6 웜업 · 6×2분 · (11×1분/6×2분)×3 · 12×13분 · 15×1분 · 5×3분` 요약, 속도 프로파일 그래프, `기본 5 km/h` 경고
3. `📏 거리·시간 칸에 적용` → 거리 `4.87`, 분 `33`이 채워진다
4. `📋 구간표 직접 편집` → `➕ 인터벌 세트(×3)` → `(11×1분/6×2분)×3 · 총 시간 9:00`
5. 저장하면 저장 직후 배너와 `⚡ 피드` 카드에 구간 요약·속도 그래프가 보인다. `🃏 러닝 카드 → 내 기록 목록`에 `🧩` 요약 줄, `✏️ 수정`에서 구간 보기·고치기·지우기
6. 하단 푸터 `v3.3.0`

## 6. 배포 확인 체크리스트

### v3.2.5 추가 확인 (2026-12-24)

1. 로그인 후 홈: `⚡ 러닝 피드` 미리보기 카드(최근 기록 + 🔥응원/💬댓글 수)와 `⚡ 전체 피드 보기 →` 버튼이 보인다. 상단에 `⚡ 피드` 버튼
2. `🏃 러닝`을 열면 **`⚡ 피드` 탭이 먼저** 열리고, 피드 카드에 `12.25km` + `🗺️ 지도 공개` · `🌍 전체 공개` 배지가 보인다
3. `홈 → 🏃 러닝 기록하기`·`🏃 첫 기록 올리기`는 `➕ 기록` 탭이 먼저 열린다
4. `🗺️ 코스` → `🏃 러너들의 GPX 기록`에 `수원천 야간런 클스마스 런`(12.25km)이 뜨고, `📌 공유 코스`에도 같은 코스가 보인다
5. 실시간 측정 완료 화면에 `🌍 지도에 경로 공개` 체크박스(기본 켜짐)가 있다
6. 하단 푸터 `v3.2.5`

### v3.2.4 추가 확인 (2026-12-18)

1. 러닝 → `➕ 기록` 맨 위에 `러닝 유형` 라디오(`🏃 야외 러닝` / `🏠 실내 · 러닝머신`)가 보인다
2. `🏠 실내 · 러닝머신`을 고르면 GPX 업로더·`🌍 지도에 경로 공개`가 사라지고 `GPS·GPX 불필요` 안내 카드·`계기판 인증 사진 (선택)` 업로더가 뜬다
3. 거리·시간·장소·메모(±사진)로 저장하면 `🏠 러닝머신 …km 기록 완료` 플래시 + 실내 배너(+사진) + AI 코치 피드백이 뜬다
4. `⚡ 피드` 카드와 `🃏 러닝 카드 → 내 기록 목록`에 `🏠 실내 · 러닝머신` 배지가 보이고, 피드의 `📷 인증 사진` 버튼으로 사진을 펼칠 수 있다
5. 하단 푸터 `v3.2.4`

### v3.2.3 추가 확인 (2026-12-18)

1. 실시간 측정 → 종료 → `저장하기` → `저장하고 있어요…`에서 곧바로 러닝 화면으로 돌아오고 `… 실시간 측정 기록으로 저장했어요` 플래시 + AI 코치 피드백 카드가 뜬다
2. 저장이 끝나면 러닝 탭 `📡 실시간 측정`의 `이어서 측정할 기록` 카드가 다시 뜨지 않는다(임시 기록 삭제)
3. (사고 복구) 저장 전에 새로고침해도 임시 기록이 남아 `🔄 이어서 측정할 기록이 있어요` → `여기서 저장`으로 저장된다
4. 하단 푸터 `v3.2.3`

### v3.2.2 추가 확인 (2026-12-17)

1. 러닝 탭 주의사항 카드 아래 `📍 정밀 위치 켜는 방법 (안드로이드 · 아이폰)`을 누르면 갤럭시·아이폰·공통 3줄이 펼쳐진다(처음엔 접혀 있음)
2. 측정 중 `±2000m · 신호 약함`이 뜨면 지도 아래 배너에 `❓ 켜는 법` 버튼이 있고, 누르면 같은 안내가 배너 안에서 펼쳐진다
3. 펼친 상태에서도 `🔒 화면 잠금`·`⏹️ 달리기 종료 & 저장` 버튼이 잘리지 않는다
4. 하단 푸터 `v3.2.2`

### v3.2.1 추가 확인 (2026-12-17)

1. 측정 시작 후 페이스 카드 아래에 미니 지도(타일·현재 위치 점)가 뜨고, 이동하면 경로선이 그려진다
2. 배지 `±9m · 정밀`(초록) → `±60m · 보통`(노랑) → `±2000m · 신호 약함`(빨강)에 따라 문구와 색이 바뀐다
3. ±2000m일 때 지도에 넓은 정확도 원과 `현재 대략적 위치(±2000m)로 잡혀 … '정밀 위치'를 켜고 실외로 나가 주세요.` 배너가 뜨고 거리는 쌓이지 않는다
4. 하단 푸터 `v3.2.1`

### v3.2.0 추가 확인 (2026-12-17)

1. 러닝 탭 맨 위에 `📡 실시간 측정` + 노란 주의사항 카드(화면 꺼짐·다른 앱 전환 시 GPS 중단 안내)
2. `📡 실시간 측정 시작` → 화면 전체가 측정 시작 화면으로 바뀌고 위치 권한을 묻는다
3. 측정을 저장하면 러닝 화면에 `내가 달린 경로` 지도 + `📥 GPX 파일 다운로드` 버튼
4. 하단 푸터 `v3.2.0`

### v3.1.2 추가 확인 (2026-12-17)

1. 로그인 전 화면 상단에 `👥 가입 N명 · 지금 M명 접속` 배지
2. 로그인 후 헤더 가운데 같은 배지(로고 `RUNEVERYDAY` 왼쪽, 유저칩 오른쪽)
3. 로그아웃하면 `지금 M명`에서 본인이 빠짐
4. 하단 푸터 `RUNEVERYDAY · … · v3.1.2`, 좁은 폭에서 배지가 둘째 줄 가운데

### v3.1.0 추가 확인 (2026-12-16)

1. 로그인 화면 회원가입 탭의 지역 드롭다운에 `서울`~`해외/기타` 전국 시·도가 보임
2. 로그인 후 → 러닝 → 내 기록 목록에 `✏️ 수정` 버튼, 수정 저장 시 "기록을 수정했어요 · 페이스 …" 플래시
3. 🗺️ 코스 탭: 상단 `시·도` 필터·검색창, `📌 공유 코스`/`🏃 러너들의 GPX 기록` 전환, 카드의 `🗺️ 지도에서 보기`로 지도 줌인
4. 하단 푸터 버전이 `v3.1.0`

1. `git push origin main` → Streamlit Cloud가 자동 재배포(Reboot 없이도 새 커밋 반영)
2. `https://sj-active.streamlit.app` 접속 → 로그인 화면에 `RUNEVERYDAY` 표시, `삼지전자` 문구 없음
3. 회원가입 탭에 초대코드 입력칸이 없고 지역/크루 드롭다운이 보임
4. 🤖 AI 코치 탭: 컨디션·예상 기록·로드맵 렌더
5. 🗺️ 코스 탭: 지도(타일 로드)·코스 카드 렌더
6. 기존 계정 로그인 → 기존 기록/사진/대회/명예전당 그대로 보임

## 7. v3.3.1 — 홈 화면 앱(PWA) 설치 · 친구 공유 (2026-12-28)

효민 님 요청("1번으로 해서 바탕화면에 앱처럼 설치해서 쓸 수 있게, 친구들한테도 주고")으로 추가한
**무료 PWA 설치·공유 환경**. 유료 결제·플레이스토어 등록 없이, 웹(`sj-active.streamlit.app`)과 같은 서버·DB를 그대로 쓴다.

| 항목 | 값 |
| --- | --- |
| 설치·공유 페이지(친구에게 보낼 링크) | `https://dopahyomin.site/runeveryday/` |
| 본체(Streamlit) | `https://sj-active.streamlit.app/` (그대로) |
| PWA 파일 위치 | 저장소 `hyomin001/hyomin-landing` → `runeveryday/` 폴더 (GitHub Pages, HTTPS 강제, Let's Encrypt) |
| 매니페스트·서비스워커 | `runeveryday/manifest.webmanifest` · `runeveryday/sw.js` (scope `/runeveryday/`, 외부 요청은 가로채지 않음) |
| 아이콘·OG | `icon-192.png` · `icon-512.png` · `icon-maskable-512.png` · `apple-touch-icon.png`(180) · `favicon.ico` · `og-image.png`(1200×630) |

### 왜 이 구조인가 (검증 결과)

- `sj-active.streamlit.app` 응답 헤더에는 `X-Frame-Options`·`CSP frame-ancestors`가 **없다**(2026-12-28 14:43 확인) → iframe 자체는 가능.
- 그러나 Streamlit Cloud 로그인 세션 쿠키(`streamlit_session`)가 `SameSite=Lax; HttpOnly; Secure`라
  다른 도메인 iframe 안에서 Safari(ITP)·강화된 크롬에서는 쿠키가 막혀 로그인 루프가 생기고,
  iframe 안 GPS(`allow="geolocation"`)도 iOS에서 불안정하다. → **iframe 대신 바로 이동**을 선택.
- Streamlit Cloud HTML `<head>`는 사용자가 고칠 수 없고, `manifest`/`sw.js`를 앱 루트에서 scope로 내보낼 수 없다
  → 설치 페이지는 **GitHub Pages**(`dopahyomin.site/runeveryday/`)에 두고, 매니페스트의 `start_url`은 그 경로로 둔다.
- 홈 화면 앱(standalone)으로 열리면 설치 페이지가 잠깐 스플래시를 띄우고 `https://sj-active.streamlit.app/`로 **자동 이동**한다.
  (다른 도메인으로 넘어가는 순간이라 크롬은 얇은 주소 표시줄이 있는 인앱 브라우저 탭으로, 아이폰은 앱 내 브라우저 뷰로 열 수 있다.)
- 브라우저에서 링크를 열면 설치 카드가 보인다:
  - 안드로이드 크롬: `beforeinstallprompt`를 잡아 **📲 홈 화면에 앱으로 설치** 원탭 버튼(안 뜨면 `⋮ → 앱 설치 / 홈 화면에 추가` 2줄 안내)
  - 아이폰 사파리: `공유 ↑ → 홈 화면에 추가` 2줄 안내(기기 감지로 해당 안내를 위로 강조)
  - **🔗 친구에게 링크 공유**(Web Share API → 없으면 링크 복사), **🏃 RunEveryDay 바로 시작하기**
  - 카카오톡·문자 미리보기용 `og:title`·`og:description`·`og:image`(1200×630) 포함
  - 미리 깨우기(`fetch` no-cors)는 시도해 봤지만 Streamlit Cloud 로그인 리다이렉트 루프(`ERR_TOO_MANY_REDIRECTS`)로 실패해
    넣지 않았다 → 잠들었을 때 첫 화면이 10~40초 걸릴 수 있다고 페이지에 안내만 한다(2026-12-28 검증).

### 본체(v3.3.1) 변경

- `utils/constants.py`: `APP_VERSION = "3.3.1"`, `APP_INSTALL_URL`·`APP_WEB_URL`·설치 2줄 상수 추가
- `utils/ui.py`: `install_card()` — 앱 아이콘 + 갤럭시/아이폰 2줄 안내 + `📲 설치·공유 페이지 열기 →` 링크 버튼(새 탭)
- `app.py`:
  - 로그인 전 화면: `❓ 처음 오셨나요?` 아래 접이식 **`📲 홈 화면에 앱으로 설치 · 친구에게 공유`**
  - 로그인 후 모든 화면 맨 아래: 접이식 **`📲 앱 설치 · 친구에게 공유`**
  - 두 안내 모두 펼치면 설치 카드 + 친구에게 보낼 링크의 복사용 코드 블록(`st.code`의 복사 버튼으로 링크 복사)
  - `page_icon`을 🏃 이모지 → `assets/icon-192.png`(RunEveryDay 앱 아이콘)로
- `.streamlit/config.toml`: `[server] enableStaticServing = true` + `static/`(icon-192/512·apple-touch-icon·favicon.ico)
  → `https://sj-active.streamlit.app/app/static/icon-192.png` 로 제공(설치 카드 아이콘)
- DB·기존 컬렉션·기존 기록/회원/사진은 전혀 건드리지 않는다(새 컬렉션·필드 없음). 테스트는 mongomock만 사용.

### 한계 (정직하게 남겨 둠)

- **Streamlit 무료 서버 슬립**: 한동안 접속이 없으면 잠들어 첫 화면이 10~40초 걸릴 수 있다.
  플레이스토어 앱이 아니므로 백그라운드 상시 실행·푸시 알림은 없다.
- **백그라운드 GPS**: 브라우저 기반이라 화면을 끄거나 다른 앱으로 오래 가면 실시간 측정이 끊길 수 있다
  (앱 내 `화면 꺼짐 방지(wake lock)`로 보완). 이는 네이티브 앱(옵션 2)으로 가야 없어지는 한계.
- 홈 화면 아이콘 실행 → Streamlit으로 넘어갈 때 크롬/사파리가 얇은 주소 표시줄을 띄울 수 있다(다른 도메인 이동).
- iOS는 크롬이 아니라 **사파리**에서 홈 화면에 추가해야 웹앱처럼 열린다(안내에 반영).

### v3.3.1 배포 확인 체크리스트

0. (검증됨 2026-12-28) 설치 페이지 200 · `manifest.webmanifest` 200 `application/manifest+json` · `sw.js` 200 `application/javascript` · 아이콘 200 `image/png` · 서비스워커 등록(scope `/runeveryday/`)

1. `https://dopahyomin.site/runeveryday/` → HTTP 200, 모바일 390px에서 카드형 설치 페이지 + OG 이미지
2. `manifest.webmanifest`(200, `application/manifest+json`), `sw.js`(200, JS), `icon-192/512.png`(200, `image/png`)
3. `https://sj-active.streamlit.app/app/static/icon-192.png` → 200
4. 로그인 화면 접이식 `📲 홈 화면에 앱으로 설치 · 친구에게 공유` → 펼치면 카드 + 링크 코드 블록, 링크 클릭 → 설치 페이지 새 탭
5. 로그인 후 화면 맨 아래 `📲 앱 설치 · 친구에게 공유` → 같은 카드, 하단 푸터 `v3.3.1`
6. `python3 -m pytest -q` 전체 통과(457 passed = 기존 451 + v3.3.1 6)
