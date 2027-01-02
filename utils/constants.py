# -*- coding: utf-8 -*-
# 2027-01-02: RunEveryDay v3.4.1 — 경로 리플레이 영상 길이(00:03) 버그 수정
#   · 원인: Android Chrome MediaRecorder(video/mp4)가 fMP4로 떨어져 헤더 duration이 비거나 조각 길이만 적힘
#   · 녹화: rec.start()(timeslice 없음) + videoBitsPerSecond 4000000
#   · 녹화 완료 Blob을 브라우저 JS로 재작성 — fMP4 → 표준 flat MP4(stbl 샘플 표 재구성),
#     flat MP4는 mvhd/tkhd/mdhd/mehd duration을 경과 시간으로 보정, WebM은 Info/Duration 유지·삽입
# 2027-01-01: RunEveryDay v3.4.0 — 경로 리플레이 애니메이션 · 동영상 저장
#   · 실시간 측정 종료(finish) 완료 화면에서 뛴 경로를 Canvas로 자동 재생 (다크 매트 #0A0D0E + 네온 볼트 #B6FF3B)
#   · 출발(S)→도착(F) 약 7초 완주 · 누적 거리/경과 시간/평균·구간 페이스 HUD · RUNEVERYDAY 워터마크 · 진행 바(스크러버)
#   · ▶재생/⏸일시정지 · 🔁처음부터 · 1x/2x 배속 · 🎬 영상으로 저장(canvas.captureStream(30)+MediaRecorder, mp4 우선 → webm)
#     파일명 runeveryday_YYYYMMDD_X.XXkm.(mp4|webm) · 녹화 중에도 '💾 달리기 종료 & 저장'은 즉시 정상 저장
#   · utils/replay.py 공용 캔버스 엔진 — 저장된 기록(피드 경로·저장 직후 상세·내 기록)의 접이식 '🎬 경로 리플레이'에서도 다시 보기
# 2026-12-28: RunEveryDay v3.3.1 — 홈 화면 앱(PWA) 설치 · 친구 공유
#   · 📲 설치·공유 페이지: https://dopahyomin.site/runeveryday/ (GitHub Pages, 무료 HTTPS)
#   · 로그인 화면·모든 화면 하단에 '📲 홈 화면에 앱으로 설치 · 친구에게 공유' 접이식 안내 + 복사용 링크
#   · 앱 아이콘(assets/icon-192.png)을 파비콘으로, static/ 정적 제공(enableStaticServing) 켜기
# 2026-12-28: RunEveryDay v3.3.0 — 러닝머신 구간·인터벌 상세 기록
#   · utils/treadmill.py: 구간 모델·반복 전개·통계(거리/시간/페이스)·한 줄 파서·압축 요약·인라인 SVG 계단 그래프
#   · 기록 화면: 🧩 구간·인터벌 상세 기록(한 줄 빠른 입력 / 구간표 편집 / 실시간 요약 배지 / 거리·시간 칸에 적용)
#   · 저장: runs.treadmill_segments(펼친 구간)·treadmill_summary(압축 요약) 선택 필드 — 구간 없는 기존 기록 그대로
#   · 피드 카드·저장 직후 배너·수정 화면: 구간 요약 + 속도 프로파일 SVG, AI 코치 한 줄 언급
# 2026-12-24: RunEveryDay v3.2.5 — 실시간 측정 지도 공개 선택 · 피드 배지/거리 표시 수정 · 피드 우선 개편 · 관리자 공개 토글
#   · 실시간 측정 완료 화면에 '🌍 지도에 경로 공개' 체크(기본 켜짐) → lrp 쿼리로 저장(share_public)
#   · 피드 카드 배지: 실제 public이 True일 때만 '🗺️ 지도 공개', 아니면 '🔒 경로 비공개'
#   · fmt_km을 최대 소수 둘째 자리까지(12.25 → '12.25', 12.2 → '12.2', 5.0 → '5.0')
#   · 🏃 러닝 화면은 ⚡ 피드 탭이 첫 탭(기본 열림), 홈에 ⚡ 피드 미리보기 + '전체 피드 보기' 버튼, 상단에 '⚡ 피드' 바로가기
#   · 관리자 기록 수정에서 🌍 지도에 경로 공개(public) 토글
# 2026-12-18: RunEveryDay v3.2.4 — 실내 · 러닝머신(트레드밀) 기록 옵션
#   · 기록 등록 화면에 러닝 유형 선택(🏃 야외 러닝 / 🏠 실내 · 러닝머신)
#   · 실내는 GPS·GPX 없이 거리·시간·날짜·메모(+선택 계기판 사진)로 저장, run_type 필드 추가
#   · 기존 기록(run_type 없음)은 모두 야외(outdoor)로 하위 호환
# 2026-12-17: RunEveryDay v3.2.2 — 정밀 위치(정확한 위치) 켜는 방법 안내
#   · 러닝 탭 주의사항 카드에 접었다 펴는 '📍 정밀 위치 켜는 방법 (안드로이드 · 아이폰)' 토글
#   · 측정 중 '신호 약함(±100m 초과)' 배너에 '❓ 켜는 법' 버튼 → 갤럭시/아이폰 설정 경로 3줄 펼침
# 2026-12-17: RunEveryDay v3.2.1 — 실시간 측정 실시간 미니 지도 + GPS 정확도 기준 개선
#   · 측정 화면(페이스 카드 아래·잠금/종료 버튼 위)에 Leaflet 미니 지도 — 현재 위치·정확도 반경·이동 경로
#   · 정확도 허용 50m → 100m(정밀 ≤30m / 보통 ≤100m / 신호 약함 >100m)
#   · ±2000m 대략적 위치는 거리 누적에서 빼고 지도에만 표시 + '정밀 위치' 안내 배너
# 2026-12-17: RunEveryDay v3.2.0 — 실시간 러닝 측정(휴대폰 GPS + 화면 꺼짐 방지 + 오터치 방지 잠금)
#   · 러닝 탭에 '📡 실시간 측정' — 시작 전 주의사항 카드(화면 꺼짐·다른 앱 전환 시 GPS 중단 안내)
#   · watchPosition(enableHighAccuracy) + 정확도 50m·시속 35km 튐 필터 + Haversine 거리/페이스
#   · navigator.wakeLock('screen') 화면 꺼짐 방지, 🔒 화면 잠금(2초 길게 눌러 해제)
#   · 달리는 중 새로고침 대비 localStorage 임시 저장, 종료 시 거리·시간·경로 자동 저장(EXP·AI 코치)
# 2026-12-17: RunEveryDay v3.1.2 — 브랜드 RunDay → RunEveryDay(런에브리데이) 전면 변경,
#   헤더 가운데 접속자 표시('가입 N명 · 지금 M명 접속'), 로그인 화면 적용
# 2026-12-16: RunEveryDay v3.1.0 — 전국 시·도 지역 지원 · 내 기록 수정 · COURSE MAP 개선
#   · 지역 목록을 전국 17개 시·도 + 해외/기타로 확장(기존 '수원'·'동탄'·크루 이름은 그대로 호환)
#   · 내가 올린 러닝 기록 직접 수정(페이스 재계산·EXP 재정산)
#   · 코스 지도를 시·도 필터·검색·공유 코스/GPX 기록 분리·지도에서 보기로 개편
# 2026-12-15: RunEveryDay v3.0.0 — 누구나 쓰는 오픈 러닝 플랫폼으로 전환
#   · 삼지전자 전용 부서 목록(DEPARTMENTS)은 기존 회원 표시 호환용으로만 남기고,
#     가입·프로필은 지역/크루(REGIONS) 선택 + 자유 입력으로 바뀌었다.
# 2026-12-06: 부서 목록을 삼지전자 그룹웨어 조직도(gw.samji.com) 실제 부서·팀으로 교체
# 2026-12-04: 코스/뒤풀이 후보(동탄호수공원 7km·10km, 오산천 억새밭, 기숙사 1.3km 루프 / 고기·뼈해장국·소바) 추가
"""RunEveryDay 전체에서 공유하는 상수 모음.

DB/Streamlit에 의존하지 않는 순수 데이터만 둔다(테스트에서 그대로 import 가능).
"""

APP_NAME = "RunEveryDay"
APP_TAGLINE = "누구나 함께 뛰는 오픈 러닝 플랫폼"
APP_VERSION = "3.4.1"
# v3.3.1 — 홈 화면에 앱처럼 설치(PWA)하고 친구에게 공유하는 페이지·본체 주소
APP_INSTALL_URL = "https://dopahyomin.site/runeveryday/"
APP_WEB_URL = "https://sj-active.streamlit.app/"
APP_INSTALL_STEPS_ANDROID = "크롬 오른쪽 위 ⋮ → 앱 설치(또는 홈 화면에 추가) → 설치"
APP_INSTALL_STEPS_IOS = "사파리 아래 공유 ↑ → 홈 화면에 추가 → 추가"
# 앱 이름만 바뀌었다: 주소(sj-active.streamlit.app)·저장소(sj-active-app)·DB(sj_active)·쿠키(sj_session)는 그대로.
APP_NAME_KO = "런에브리데이"
DEFAULT_INVITE_CODE = "RUNEVERYDAY"
# 브랜드 변경 전(RunDay) 초대코드. 그 코드를 쓰던 사람이 그대로 가입할 수 있게 함께 받아준다.
LEGACY_INVITE_CODES = ("RUNDAY",)
# 초대코드는 기본으로 꺼 둔다(오픈 가입). 관리자가 설정에서 켜면 그때만 필요하다.
INVITE_REQUIRED_DEFAULT = False
DEFAULT_CHALLENGE_TARGET_KM = 300.0

# ================= 지역 / 크루 (v3.1.0 — 대한민국 전국 시·도) =================
# 2026-12-16: 수도권 일부만 있던 지역 목록을 전국 시·도 17개 + '해외/기타'로 확장.
#   · 가입·프로필·코스·레이스의 지역 선택 UI는 모두 이 PROVINCES 목록을 쓴다.
#   · v3.0.0까지 쓰던 크루 이름(수원 러너·직장인 크루 등)은 기존 회원 데이터 호환용으로
#     REGIONS 뒤쪽에 남겨 두고, 목록에 없으면 '직접 입력'으로 자유롭게 쓸 수 있다.
PROVINCES = [
    "서울", "경기", "인천", "강원", "충북", "충남", "대전", "세종",
    "전북", "전남", "광주", "경북", "경남", "대구", "울산", "부산",
    "제주", "해외/기타",
]
PROVINCE_ICONS = {
    "서울": "🌆", "경기": "🌳", "인천": "⚓", "강원": "🏔️",
    "충북": "🌰", "충남": "🌾", "대전": "🚉", "세종": "🏛️",
    "전북": "🌽", "전남": "🌿", "광주": "🎨", "경북": "🏯",
    "경남": "🌊", "대구": "☀️", "울산": "🚢", "부산": "🌉",
    "제주": "🍊", "해외/기타": "✈️",
}
PROVINCE_COLORS = {
    "서울": "#38E1FF", "경기": "#2EE6A8", "인천": "#4D9BFF", "강원": "#8FE3D0",
    "충북": "#C9A7FF", "충남": "#FFD166", "대전": "#7FA8FF", "세종": "#A0E86B",
    "전북": "#FFC65C", "전남": "#A8D96B", "광주": "#FF8FB1", "경북": "#FFB03A",
    "경남": "#7DE0FF", "대구": "#FF6B6B", "울산": "#9AD0FF", "부산": "#5EC8FF",
    "제주": "#FF9F68", "해외/기타": "#B8C4C8",
}

# 기존 값(v3.0.0 크루 이름 / 시·도 정식 명칭 / 시·군 이름)을 전국 시·도로 묶는 표.
#   · '수원'·'동탄'·'오산'처럼 시 단위로 저장된 기존 기록·코스도 '경기' 필터에 잡힌다.
#   · 저장된 값 자체는 바꾸지 않고(기존 회원·기록 그대로), 필터·배지만 시·도로 묶는다.
PROVINCE_ALIASES = {province: province for province in PROVINCES}
PROVINCE_ALIASES.update({
    # 시·도 정식 명칭
    "서울특별시": "서울", "서울시": "서울", "경기도": "경기", "인천광역시": "인천",
    "강원특별자치도": "강원", "강원도": "강원", "충청북도": "충북", "충청남도": "충남",
    "대전광역시": "대전", "세종특별자치시": "세종", "전북특별자치도": "전북",
    "전라북도": "전북", "전라남도": "전남", "광주광역시": "광주", "경상북도": "경북",
    "경상남도": "경남", "대구광역시": "대구", "울산광역시": "울산", "부산광역시": "부산",
    "제주특별자치도": "제주", "제주도": "제주",
    # 경기도 시·군 → 경기
    "수원": "경기", "수원시": "경기", "동탄": "경기", "오산": "경기", "화성": "경기",
    "안양": "경기", "성남": "경기", "분당": "경기", "용인": "경기", "고양": "경기",
    "부천": "경기", "평택": "경기", "시흥": "경기", "김포": "경기", "광명": "경기",
    "군포": "경기", "의왕": "경기", "과천": "경기", "구리": "경기", "남양주": "경기",
    "하남": "경기", "파주": "경기", "이천": "경기", "안성": "경기", "포천": "경기",
    "여주": "경기", "양평": "경기", "가평": "경기", "연천": "경기",
    # v3.0.0 크루 이름 → 시·도(표시는 그대로, 필터·배지만 시·도로)
    "서울 러너": "서울", "경기 러너": "경기", "수원 러너": "경기", "안양 러너": "경기",
    "인천 러너": "인천", "부산 러너": "부산", "대구 러너": "대구",
    "대전 러너": "대전", "광주 러너": "광주",
    "직장인 크루": "해외/기타", "대학 크루": "해외/기타", "동호회 크루": "해외/기타",
    "가족 크루": "해외/기타", "개인 러너": "해외/기타",
    "기타": "해외/기타", "해외": "해외/기타", "해외 러너": "해외/기타",
})


def province_of(value) -> str:
    """지역 문자열을 전국 시·도(예: '경기')로 바꾼다. 모르는 값은 '해외/기타', 빈 값은 ''.

    '수원', '수원 러너', '경기도 수원시'처럼 시·군·크루 이름으로 저장된 기존 값도
    같은 시·도로 묶어 필터·배지에서 함께 보이게 한다.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    if text in PROVINCE_ALIASES:
        return PROVINCE_ALIASES[text]
    for alias in sorted(PROVINCE_ALIASES, key=len, reverse=True):
        if alias and alias in text:
            return PROVINCE_ALIASES[alias]
    return "해외/기타"


def province_matches(value, province) -> bool:
    """지역 값이 선택한 시·도 필터에 들어가는지. '전체'/빈 값은 모두 통과."""
    if not province or province in ("전체", "전국", "대한민국"):
        return True
    return province_of(value) == province


def area_label(value) -> str:
    """카드 배지용 지역 표기 — '경기 · 수원'처럼 시·도와 원래 이름을 함께 보여준다."""
    text = str(value or "").strip()
    if not text:
        return "지역 미정"
    province = province_of(text)
    if not province or province == text or text in LEGACY_REGIONS:
        return province or text
    return f"{province} · {text}"


# v3.0.0 크루 이름(기존 회원·기록 호환용). 전국 시·도가 기본 목록이고, 이 이름들은 뒤에 붙는다.
LEGACY_REGIONS = [
    "수원 러너", "서울 러너", "경기 러너", "인천 러너",
    "부산 러너", "대구 러너", "대전 러너", "광주 러너",
    "직장인 크루", "대학 크루", "동호회 크루", "가족 크루",
    "개인 러너", "안양 러너",
]
REGIONS = PROVINCES + LEGACY_REGIONS
REGION_ICONS = {**PROVINCE_ICONS, **{
    "수원 러너": "🏯", "서울 러너": "🏙️", "경기 러너": "🚜", "인천 러너": "🛳️",
    "부산 러너": "🏖️", "대구 러너": "🌞", "대전 러너": "🚄", "광주 러너": "🖼️",
    "직장인 크루": "💼", "대학 크루": "🎓", "동호회 크루": "🤝", "가족 크루": "👨‍👩‍👧",
    "개인 러너": "🎧", "안양 러너": "🚇",
}}
REGION_COLORS = {**PROVINCE_COLORS, **{
    "수원 러너": "#B6FF3B", "서울 러너": "#5AD2FF", "경기 러너": "#69E2B8", "인천 러너": "#77B7FF",
    "부산 러너": "#9BE7FF", "대구 러너": "#FFD98A", "대전 러너": "#D3BCFF", "광주 러너": "#FFA8C4",
    "직장인 크루": "#FFC46B", "대학 크루": "#B4DCFF", "동호회 크루": "#B6F09A", "가족 크루": "#F7BDEB",
    "개인 러너": "#FFE08A", "안양 러너": "#B39DFF",
}}
DEFAULT_REGION = "개인 러너"

# ================= 부서 (v2.x 삼지전자 동호회 시절 목록 — 기존 회원 호환용) =================
# 2026-12-06 그룹웨어(gw.samji.com) 조직도 기준(전체 156명). 회원이 자기 팀을 고르기 쉽도록
# 팀 단위로 나열하고 맨 끝에 '기타'를 둔다. 조직도는 이렇다:
#   · 임원실 → 고문실·감사실 (인원이 1명씩이라 '임원실'로 묶어 선택)
#   · 경영지원실 → 인사총무팀·재경팀
#   · 사업총괄 → 통신사업부(국내영업팀·해외영업팀·통신개발팀·품질팀·영업1~3팀)
#                제조부문(생산기술팀·제조팀·구매/자재팀)
#   · 사업전략부문
#   · 연구소(R&D) → S/W개발팀·시스템개발팀·신호처리팀
#   · 기타(소속 미지정)
# 조직도의 '테스트부서'는 시험용 조직이라 목록에서 뺐다.
DEPARTMENTS = [
    # 연구소(R&D)
    "신호처리팀", "S/W개발팀", "시스템개발팀",
    # 통신사업부
    "통신개발팀", "품질팀", "영업1팀", "영업2팀", "영업3팀", "국내영업팀", "해외영업팀",
    # 제조부문
    "생산기술팀", "제조팀", "구매/자재팀",
    # 경영지원실
    "인사총무팀", "재경팀",
    # 임원실·사업전략부문
    "임원실", "사업전략부문",
    # 그 밖
    "기타",
]

# 조직도 개편 전에 쓰던 이름들. 새 드롭다운에는 보이지 않지만, 이미 이 이름으로 저장된
# 회원(기존 DB)이 깨지지 않도록 변경·표시는 계속 허용한다.
LEGACY_DEPARTMENTS = ["SW팀", "HW팀", "기구팀"]
ALL_DEPARTMENTS = DEPARTMENTS + LEGACY_DEPARTMENTS
# 옛 이름 → 지금 조직도 이름(마이페이지 안내 문구에 쓴다).
LEGACY_DEPT_RENAMES = {
    "SW팀": "S/W개발팀",
    "HW팀": "시스템개발팀",
    "기구팀": "시스템개발팀",
}

DEPT_ICONS = {
    "신호처리팀": "📡",
    "S/W개발팀": "💻",
    "시스템개발팀": "🖥️",
    "통신개발팀": "📶",
    "품질팀": "🔍",
    "영업1팀": "🤝",
    "영업2팀": "🚀",
    "영업3팀": "🌟",
    "국내영업팀": "🇰🇷",
    "해외영업팀": "🌏",
    "생산기술팀": "🛠️",
    "제조팀": "🏭",
    "구매/자재팀": "📦",
    "인사총무팀": "🧑‍💼",
    "재경팀": "🧾",
    "임원실": "👔",
    "사업전략부문": "🧭",
    "기타": "🏃",
    # 옛 이름(기존 회원 표시용)
    "SW팀": "💻",
    "HW팀": "🔧",
    "기구팀": "⚙️",
}
DEPT_COLORS = {
    "신호처리팀": "#B6FF3B",
    "S/W개발팀": "#38E1FF",
    "시스템개발팀": "#FFB03A",
    "통신개발팀": "#4D9BFF",
    "품질팀": "#2EE6A8",
    "영업1팀": "#FF8FB1",
    "영업2팀": "#FFA07A",
    "영업3팀": "#FFD166",
    "국내영업팀": "#7DE0FF",
    "해외영업팀": "#9AD0FF",
    "생산기술팀": "#FFC65C",
    "제조팀": "#A0E86B",
    "구매/자재팀": "#C9A7FF",
    "인사총무팀": "#F2A7E1",
    "재경팀": "#8FE3D0",
    "임원실": "#D9D9D9",
    "사업전략부문": "#7FA8FF",
    "기타": "#FF7A8A",
    # 옛 이름(기존 회원 표시용)
    "SW팀": "#38E1FF",
    "HW팀": "#FFB03A",
    "기구팀": "#C39BFF",
}


def dept_icon(dept: str) -> str:
    """소속(지역·크루 또는 옛 부서) 이모지. 모르는 값은 기본 러닝 이모지."""
    return REGION_ICONS.get(dept) or DEPT_ICONS.get(dept, "🏃")


def dept_color(dept: str) -> str:
    """소속 색(다크 배경 기준). 모르는 값은 기본 색."""
    return REGION_COLORS.get(dept) or DEPT_COLORS.get(dept, "#FF7A8A")


def region_choices() -> list:
    """가입·프로필에서 고를 수 있는 소속 목록(전국 시·도 + 기존 크루) + 직접 입력."""
    return REGIONS + ["직접 입력"]


def default_region_for(value) -> str:
    """프로필 값에 해당하는 시·도 — 코스 공유 등 지역 선택 기본값으로 씨다.

    시·도를 알 수 없는 값(옛 동호회 부서·크루 이름 등)이면 첫 시·도('서울')를 둔다.
    '해외/기타'를 직접 골라 둔 회원은 그대로 존중한다.
    """
    text = str(value or "").strip()
    if text in PROVINCES:
        return text
    province = province_of(text)
    if province and province != "해외/기타":
        return province
    return PROVINCES[0]


SECURITY_QUESTIONS = [
    "어릴 적 별명은?",
    "가장 좋아하는 음식은?",
    "첫 반려동물(또는 키우고 싶은 동물) 이름은?",
    "태어난 도시는?",
    "좋아하는 러닝 코스는?",
]

CHAT_ROOMS = ["전체톡", "번개모집톡"]
CHAT_ROOM_ICONS = {"전체톡": "💬", "번개모집톡": "⚡"}

EVENT_TYPES = ["정기모임", "번개"]
RSVP_OPTIONS = ["참석", "미정", "불참"]
# 마라톤 대회 코스/종목 후보(직접 입력도 가능)
MARATHON_DISTANCES = ["5km", "10km", "하프", "풀"]

# ================= 명예의 전당 (Hall of Fame) =================
# 공식 마라톤 대회 기록만 종목별 1·2·3위로 보여준다. 개인 러닝(연습·자유 러닝)은 집계하지 않는다.
# aliases는 기존 데이터·직접 입력을 종목 키로 맞추기 위한 별칭이다(대소문자·공백 무시).
HOF_EVENTS = [
    {"key": "5k", "label": "5KM", "km": 5.0,
     "aliases": ["5km", "5k", "5", "5키로", "오킬로", "5km대회"]},
    {"key": "10k", "label": "10KM", "km": 10.0,
     "aliases": ["10km", "10k", "10", "10키로", "십킬로", "10km대회"]},
    {"key": "half", "label": "Half", "km": 21.0975,
     "aliases": ["half", "하프", "하프마라톤", "21km", "21.0975km", "21.1km", "21.0975", "21.1"]},
    {"key": "full", "label": "Full", "km": 42.195,
     "aliases": ["full", "풀", "풀마라톤", "42km", "42.195km", "42.2km", "42.195", "42.2"]},
]
HOF_EVENT_KEYS = [e["key"] for e in HOF_EVENTS]
HOF_EVENT_BY_KEY = {e["key"]: e for e in HOF_EVENTS}
HOF_LABELS = {e["key"]: e["label"] for e in HOF_EVENTS}
HOF_KM = {e["key"]: e["km"] for e in HOF_EVENTS}
# 입력 실수 방지용 상·하한: 2:30/km보다 빠르거나, 종목별 상한을 넘는 시간은 받지 않는다.
HOF_MIN_PACE_SEC = 150
HOF_MAX_SEC = {"5k": 3 * 3600, "10k": 4 * 3600, "half": 6 * 3600, "full": 9 * 3600}
HOF_STATUS_LABELS = {"approved": "공식 인정", "pending": "운영진 확인 중", "rejected": "반려됨"}
AFTERPARTY_OPTIONS = ["삼겹살", "고기", "치킨", "국밥", "뼈해장국", "소바", "회", "피자", "마라탕", "술 한잔", "없음(바로 해산)"]

# ================= 레벨 / 등급 =================
# Lv.1 ~ Lv.100. 다음 레벨까지 필요한 EXP = 40 + (현재레벨-1) * 10.
# Lv.100은 최고 레벨(더 이상 오르지 않음). 총 필요 EXP = 52,470.
MAX_LEVEL = 100


def exp_to_next(level: int) -> int:
    """해당 레벨에서 다음 레벨로 가는 데 필요한 EXP. (Lv.100은 0)"""
    if level >= MAX_LEVEL:
        return 0
    if level < 1:
        level = 1
    return 40 + (level - 1) * 10


GRADES = [
    (1, 9, "워킹 새싹", "🌱", "이제 막 운동화 끈을 묶었어요"),
    (10, 24, "5K 루키", "🐣", "5km가 슬슬 즐거워지는 단계"),
    (25, 44, "페이스 메이커", "⏱️", "페이스가 잡히기 시작했어요"),
    (45, 69, "하프 정복자", "🏅", "21.0975km도 두렵지 않아요"),
    (70, 89, "4분대 마스터", "⚡", "크루의 진짜 고수"),
    (90, 99, "삼지 레전드", "🔥", "랩에서도 소문난 러너"),
    (100, 100, "런에브리데이 그랜드마스터", "👑", "RunEveryDay의 정점"),
]


def grade_for_level(level: int) -> dict:
    """레벨에 해당하는 등급 정보(dict)를 돌려준다."""
    level = max(1, min(MAX_LEVEL, int(level)))
    for lo, hi, name, icon, desc in GRADES:
        if lo <= level <= hi:
            return {"name": name, "icon": icon, "desc": desc, "lo": lo, "hi": hi}
    return {"name": GRADES[0][2], "icon": GRADES[0][3], "desc": GRADES[0][4], "lo": 1, "hi": 9}


# ================= EXP 적립 규칙 =================
# (표시용 문구, EXP, 포인트)
EXP_RULES = [
    ("러닝 기록", "1km당 10 EXP + 완주 보너스 25 EXP (+2P/km, 최소 5P)", "km×10+25", "km×2+5"),
    ("일일 출석 체크", "하루 한 번, 연속 출석 보너스는 스트릭 뱃지로", "+15", "+5"),
    ("오늘의 랜덤 미션", "가챠로 뽑은 미션 완료 시", "+60", "+30"),
    ("일정 투표 / 참석", "일정에 투표하면 지급, 참석 체크 시 추가", "+20 / +30", "+10 / +15"),
    ("활동 사진 업로드", "정모·번개 사진을 갤러리에 올리면", "+25", "+10"),
    ("익명 칭찬 쪽지", "보낼 때 / 받을 때", "+15 / +10", "+10 / +5"),
    ("톡방 대화", "메시지 1개당(하루 10개까지)", "+2", "+1"),
    ("라이벌 대결", "주간 승리 / 무승부", "+50 / +20", "+20 / +5"),
]


# ================= 뱃지 도감 =================
# condition: (stats_key, threshold) 형태로 테스트에서 그대로 검사할 수 있게 단순하게 둔다.
# kind: "gte"(이상) / "lte"(이하) / "bool" / "all"
BADGES = [
    # --- 누적 거리 ---
    {"id": "dist_10", "name": "첫 10K", "emoji": "🔟", "cat": "거리", "desc": "누적 10km 달성",
     "stat": "total_km", "op": "gte", "value": 10},
    {"id": "dist_50", "name": "50K 클럽", "emoji": "🏃", "cat": "거리", "desc": "누적 50km 달성",
     "stat": "total_km", "op": "gte", "value": 50},
    {"id": "dist_100", "name": "100K 돌파", "emoji": "💯", "cat": "거리", "desc": "누적 100km 달성",
     "stat": "total_km", "op": "gte", "value": 100},
    {"id": "dist_300", "name": "300K 마일스톤", "emoji": "🎖️", "cat": "거리", "desc": "누적 300km 달성",
     "stat": "total_km", "op": "gte", "value": 300},
    {"id": "dist_500", "name": "500K 베테랑", "emoji": "🏆", "cat": "거리", "desc": "누적 500km 달성",
     "stat": "total_km", "op": "gte", "value": 500},
    {"id": "dist_1000", "name": "1000K 전설", "emoji": "🌌", "cat": "거리", "desc": "누적 1,000km 달성",
     "stat": "total_km", "op": "gte", "value": 1000},
    # --- 단일 최장 거리 ---
    {"id": "long_5", "name": "5K 완주", "emoji": "🖐️", "cat": "최장거리", "desc": "한 번에 5km 이상",
     "stat": "longest_km", "op": "gte", "value": 5},
    {"id": "long_10", "name": "10K 완주", "emoji": "🔟", "cat": "최장거리", "desc": "한 번에 10km 이상",
     "stat": "longest_km", "op": "gte", "value": 10},
    {"id": "long_half", "name": "하프 정복", "emoji": "🥇", "cat": "최장거리", "desc": "한 번에 21.0975km 이상",
     "stat": "longest_km", "op": "gte", "value": 21.0975},
    {"id": "long_full", "name": "풀코스 전설", "emoji": "🐎", "cat": "최장거리", "desc": "한 번에 42.195km 이상",
     "stat": "longest_km", "op": "gte", "value": 42.195},
    # --- 페이스 ---
    {"id": "pace_6", "name": "6분대 입문", "emoji": "⏱️", "cat": "페이스", "desc": "최고 페이스 6:59/km 이하",
     "stat": "best_pace_sec", "op": "lte", "value": 419},
    {"id": "pace_5", "name": "5분대 러너", "emoji": "💨", "cat": "페이스", "desc": "최고 페이스 5:59/km 이하",
     "stat": "best_pace_sec", "op": "lte", "value": 359},
    {"id": "pace_4", "name": "4분대 스프린터", "emoji": "⚡", "cat": "페이스", "desc": "최고 페이스 4:59/km 이하",
     "stat": "best_pace_sec", "op": "lte", "value": 299},
    # --- 스트릭 ---
    {"id": "streak_3", "name": "3일 연속", "emoji": "🔥", "cat": "스트릭", "desc": "3일 연속 기록",
     "stat": "max_streak", "op": "gte", "value": 3},
    {"id": "streak_7", "name": "7일 연속", "emoji": "🚒", "cat": "스트릭", "desc": "7일 연속 기록",
     "stat": "max_streak", "op": "gte", "value": 7},
    {"id": "streak_14", "name": "2주 개근", "emoji": "📆", "cat": "스트릭", "desc": "14일 연속 기록",
     "stat": "max_streak", "op": "gte", "value": 14},
    {"id": "streak_30", "name": "30일 무결점", "emoji": "💎", "cat": "스트릭", "desc": "30일 연속 기록",
     "stat": "max_streak", "op": "gte", "value": 30},
    # --- 시간대 ---
    {"id": "dawn", "name": "새벽 러너", "emoji": "🌅", "cat": "시간대", "desc": "새벽 4~7시 러닝 3회",
     "stat": "dawn_runs", "op": "gte", "value": 3},
    {"id": "night", "name": "야간 러너", "emoji": "🌙", "cat": "시간대", "desc": "밤 8시 이후 러닝 3회",
     "stat": "night_runs", "op": "gte", "value": 3},
    # --- 미션 가챠 ---
    {"id": "mission_1", "name": "가챠 입문", "emoji": "🎰", "cat": "미션", "desc": "오늘의 미션 1회 완료",
     "stat": "mission_done", "op": "gte", "value": 1},
    {"id": "mission_10", "name": "미션 헌터", "emoji": "🎯", "cat": "미션", "desc": "오늘의 미션 10회 완료",
     "stat": "mission_done", "op": "gte", "value": 10},
    {"id": "mission_30", "name": "가챠 마스터", "emoji": "🏵️", "cat": "미션", "desc": "오늘의 미션 30회 완료",
     "stat": "mission_done", "op": "gte", "value": 30},
    # --- 라이벌 ---
    {"id": "rival_first", "name": "첫 승리", "emoji": "⚔️", "cat": "라이벌", "desc": "라이벌 대결 첫 승",
     "stat": "rival_wins", "op": "gte", "value": 1},
    {"id": "rival_5", "name": "도장깨기", "emoji": "🥊", "cat": "라이벌", "desc": "라이벌 5승",
     "stat": "rival_wins", "op": "gte", "value": 5},
    {"id": "rival_10", "name": "무패의 강자", "emoji": "👑", "cat": "라이벌", "desc": "라이벌 10승",
     "stat": "rival_wins", "op": "gte", "value": 10},
    # --- 소통 ---
    {"id": "photo_1", "name": "사진 한 장", "emoji": "📸", "cat": "소통", "desc": "갤러리에 사진 1장",
     "stat": "photo_count", "op": "gte", "value": 1},
    {"id": "photo_10", "name": "러너 기자", "emoji": "📷", "cat": "소통", "desc": "갤러리에 사진 10장",
     "stat": "photo_count", "op": "gte", "value": 10},
    {"id": "praise_sent_5", "name": "칭찬 요정", "emoji": "🧚", "cat": "소통", "desc": "익명 칭찬 쪽지 5통 보내기",
     "stat": "praise_sent", "op": "gte", "value": 5},
    {"id": "praise_received_5", "name": "인싸 러너", "emoji": "💌", "cat": "소통", "desc": "칭찬 쪽지 5통 받기",
     "stat": "praise_received", "op": "gte", "value": 5},
    {"id": "chat_50", "name": "수다쟁이", "emoji": "💬", "cat": "소통", "desc": "톡방 메시지 50개",
     "stat": "chat_count", "op": "gte", "value": 50},
    {"id": "chat_200", "name": "톡방 지배자", "emoji": "🗯️", "cat": "소통", "desc": "톡방 메시지 200개",
     "stat": "chat_count", "op": "gte", "value": 200},
    {"id": "vote_5", "name": "투표 요정", "emoji": "🗳️", "cat": "소통", "desc": "일정 투표 5회",
     "stat": "vote_count", "op": "gte", "value": 5},
    {"id": "comment_10", "name": "리액션 부자", "emoji": "❤️", "cat": "소통", "desc": "댓글 10개",
     "stat": "comment_count", "op": "gte", "value": 10},
    {"id": "allrounder", "name": "올라운더", "emoji": "🎪", "cat": "소통", "desc": "사진·톡·칭찬·투표를 모두 1회 이상",
     "stat": "allrounder", "op": "bool", "value": 1},
    # --- 출석 ---
    {"id": "attend_7", "name": "7일 출석", "emoji": "📅", "cat": "출석", "desc": "출석 체크 7회",
     "stat": "attendance_count", "op": "gte", "value": 7},
    {"id": "attend_30", "name": "한 달 개근", "emoji": "🗓️", "cat": "출석", "desc": "출석 체크 30회",
     "stat": "attendance_count", "op": "gte", "value": 30},
    {"id": "attend_100", "name": "출석의 신", "emoji": "🛕", "cat": "출석", "desc": "출석 체크 100회",
     "stat": "attendance_count", "op": "gte", "value": 100},
    # --- 정모 ---
    {"id": "meet_3", "name": "정모 3회", "emoji": "🍻", "cat": "정모", "desc": "정기모임 3회 참석",
     "stat": "meet_attended", "op": "gte", "value": 3},
    {"id": "meet_10", "name": "정모 단골", "emoji": "🎉", "cat": "정모", "desc": "정기모임 10회 참석",
     "stat": "meet_attended", "op": "gte", "value": 10},
    {"id": "perfect_month", "name": "개근상", "emoji": "🏅", "cat": "정모", "desc": "한 달 정모 전부 참석",
     "stat": "perfect_month", "op": "bool", "value": 1},
    # --- 레벨 ---
    {"id": "lv_10", "name": "Lv.10", "emoji": "🔟", "cat": "레벨", "desc": "Lv.10 달성",
     "stat": "level", "op": "gte", "value": 10},
    {"id": "lv_25", "name": "Lv.25", "emoji": "🎖️", "cat": "레벨", "desc": "Lv.25 달성",
     "stat": "level", "op": "gte", "value": 25},
    {"id": "lv_45", "name": "Lv.45", "emoji": "🏆", "cat": "레벨", "desc": "Lv.45 달성",
     "stat": "level", "op": "gte", "value": 45},
    {"id": "lv_70", "name": "Lv.70", "emoji": "⚡", "cat": "레벨", "desc": "Lv.70 달성",
     "stat": "level", "op": "gte", "value": 70},
    {"id": "lv_90", "name": "Lv.90", "emoji": "🔥", "cat": "레벨", "desc": "Lv.90 달성",
     "stat": "level", "op": "gte", "value": 90},
    {"id": "lv_100", "name": "Lv.100", "emoji": "👑", "cat": "레벨", "desc": "Lv.100 만렙 달성",
     "stat": "level", "op": "gte", "value": 100},
    # --- 특별 ---
    {"id": "first_run", "name": "첫 발걸음", "emoji": "👟", "cat": "특별", "desc": "첫 러닝 기록 작성",
     "stat": "run_count", "op": "gte", "value": 1},
    {"id": "run_25", "name": "러닝 중독", "emoji": "🧲", "cat": "특별", "desc": "러닝 기록 25회",
     "stat": "run_count", "op": "gte", "value": 25},
    {"id": "early_bird", "name": "얼리어답터", "emoji": "🐤", "cat": "특별", "desc": "RunEveryDay 첫 10명 가입",
     "stat": "join_order", "op": "lte", "value": 10},
    {"id": "weekend_10", "name": "주말 전사", "emoji": "🗡️", "cat": "특별", "desc": "주말 러닝 10회",
     "stat": "weekend_runs", "op": "gte", "value": 10},
    {"id": "days_50", "name": "꾸준함의 힘", "emoji": "🧱", "cat": "특별", "desc": "기록한 날 50일",
     "stat": "record_days", "op": "gte", "value": 50},
    {"id": "all_round", "name": "만능 러너", "emoji": "🌟", "cat": "특별", "desc": "5K·10K·하프를 모두 완주",
     "stat": "longest_km", "op": "gte", "value": 21.0975},
]

BADGE_BY_ID = {b["id"]: b for b in BADGES}
BADGE_CATEGORIES = ["거리", "최장거리", "페이스", "스트릭", "시간대", "미션", "라이벌",
                    "소통", "출석", "정모", "레벨", "특별"]


# ================= 오늘의 랜덤 미션 =================
# verify: 자동 인증 방식. manual 이면 본인이 체크.
#   run_km:N      오늘 N km 이상 기록
#   pace_max:S    오늘 S초/km 이하 페이스 기록
#   run_min:N     오늘 N분 이상 러닝
#   chat          오늘 톡방 메시지 1개 이상
#   praise        오늘 칭찬 쪽지 1통 이상
#   photo         오늘 갤러리 사진 1장
#   comment       오늘 댓글 1개 이상
#   vote          오늘(또는 최근) 일정 투표 1회
#   bamboo        오늘 대나무숲 글 1개
#   attendance    오늘 출석 체크
MISSIONS = [
    {"id": "run3", "title": "가볍게 3km 달리기", "desc": "오늘 3km 이상 기록을 남겨보세요.",
     "emoji": "🏃", "verify": "run_km:3", "exp": 60, "point": 30},
    {"id": "run5", "title": "5km 완주", "desc": "오늘 5km 이상 달리면 클리어!",
     "emoji": "🖐️", "verify": "run_km:5", "exp": 60, "point": 30},
    {"id": "run10", "title": "10km 롱런", "desc": "오늘 10km 이상, 진짜 러너의 하루.",
     "emoji": "🔟", "verify": "run_km:10", "exp": 60, "point": 30},
    {"id": "pace6", "title": "6분대 페이스 도전", "desc": "오늘 6:59/km 이하 기록 1개.",
     "emoji": "⏱️", "verify": "pace_max:419", "exp": 60, "point": 30},
    {"id": "pace5", "title": "5분대 페이스 도전", "desc": "오늘 5:59/km 이하 기록 1개.",
     "emoji": "💨", "verify": "pace_max:359", "exp": 60, "point": 30},
    {"id": "run30min", "title": "30분 이상 달리기", "desc": "거리보다 시간! 30분 이상.",
     "emoji": "⌛", "verify": "run_min:30", "exp": 60, "point": 30},
    {"id": "hello", "title": "번개모집톡에 인사", "desc": "번개모집톡에 오늘 첫 메시지를 남기세요.",
     "emoji": "👋", "verify": "chat", "exp": 60, "point": 30},
    {"id": "praise", "title": "익명 칭찬 한 통", "desc": "러너에게 칭찬 쪽지를 보내보세요.",
     "emoji": "💌", "verify": "praise", "exp": 60, "point": 30},
    {"id": "photo", "title": "오늘의 한 장", "desc": "갤러리에 활동 사진을 1장 올리세요.",
     "emoji": "📸", "verify": "photo", "exp": 60, "point": 30},
    {"id": "comment", "title": "리액션 남기기", "desc": "갤러리나 대나무숲에 댓글 1개.",
     "emoji": "💬", "verify": "comment", "exp": 60, "point": 30},
    {"id": "vote", "title": "일정 투표 참여", "desc": "다가오는 모임에 참석/미정/불참 투표!",
     "emoji": "🗳️", "verify": "vote", "exp": 60, "point": 30},
    {"id": "bamboo", "title": "대나무숲 한 줄", "desc": "익명으로 오늘의 생각을 남겨보세요.",
     "emoji": "🎋", "verify": "bamboo", "exp": 60, "point": 30},
    {"id": "attend", "title": "출석 도장", "desc": "오늘 출석 체크를 하고 EXP를 받으세요.",
     "emoji": "📅", "verify": "attendance", "exp": 60, "point": 30},
    {"id": "stretch", "title": "10분 스트레칭", "desc": "러닝 전후 스트레칭 10분. 직접 체크!",
     "emoji": "🧘", "verify": "manual", "exp": 60, "point": 30},
    {"id": "water", "title": "물 2L 마시기", "desc": "수분 보충은 러너의 기본. 직접 체크!",
     "emoji": "💧", "verify": "manual", "exp": 60, "point": 30},
    {"id": "sleep", "title": "7시간 수면", "desc": "잘 자야 잘 달립니다. 직접 체크!",
     "emoji": "😴", "verify": "manual", "exp": 60, "point": 30},
    {"id": "stairs", "title": "계단 오르기 10층", "desc": "엘리베이터 대신 계단! 직접 체크.",
     "emoji": "🪜", "verify": "manual", "exp": 60, "point": 30},
    {"id": "core", "title": "코어 운동 5분", "desc": "플랭크·스쿼트 등 5분. 직접 체크.",
     "emoji": "🧱", "verify": "manual", "exp": 60, "point": 30},
    {"id": "notice", "title": "공지 확인하기", "desc": "홈의 공지를 읽고 확인 체크.",
     "emoji": "📢", "verify": "manual", "exp": 60, "point": 30},
    {"id": "recruit", "title": "번개 모집 글 올리기", "desc": "이번 주 번개 러닝을 제안해보세요.",
     "emoji": "⚡", "verify": "manual", "exp": 60, "point": 30},
    {"id": "like3", "title": "사진 3장에 좋아요", "desc": "다른 러너 사진에 하트를 눌러주세요.",
     "emoji": "❤️", "verify": "manual", "exp": 60, "point": 30},
    {"id": "route", "title": "새 코스 도전", "desc": "추천 코스 중 한 곳을 골라 달려보세요.",
     "emoji": "🗺️", "verify": "manual", "exp": 60, "point": 30},
    {"id": "invite", "title": "러너 친구에게 RunEveryDay 알려주기", "desc": "함께 뛸 친구에게 링크를 공유해보세요.",
     "emoji": "🤝", "verify": "manual", "exp": 60, "point": 30},
    {"id": "stamp", "title": "정산 문구 복사해보기", "desc": "N빵 정산기를 한 번 써보세요.",
     "emoji": "🧾", "verify": "manual", "exp": 60, "point": 30},
]
MISSION_BY_ID = {m["id"]: m for m in MISSIONS}


# ================= 추천 러닝 코스 =================
# 수원(집: 매교동)·오산(회사) 근처. 지도 링크는 카카오맵 검색 URL.
COURSES = [
    {"id": "suwoncheon", "name": "수원천 러닝코스", "area": "수원", "km": 5.2, "level": "쉬움",
     "start": "매교동 수원천 시작점", "tags": ["평지", "야간조명", "출퇴근"],
     "desc": "집에서 바로 나갈 수 있는 수원천 따라 왕복 코스. 평지라 페이스 훈련에 좋고 밤에도 조명이 밝아요.",
     "map": "수원천 산책로"},
    {"id": "gwanggyo", "name": "광교호수공원 한 바퀴", "area": "수원", "km": 6.4, "level": "쉬움",
     "start": "광교호수공원 카페거리", "tags": ["호수뷰", "주차", "데이트코스"],
     "desc": "호수를 끼고 도는 완만한 순환 코스. 주말 아침 러닝 후 카페 한 잔이 정석입니다.",
     "map": "광교호수공원"},
    {"id": "hwaseong", "name": "수원화성 성곽길", "area": "수원", "km": 5.7, "level": "보통",
     "start": "화서문", "tags": ["야경", "언덕", "관광"],
     "desc": "성곽을 따라 오르내리는 업다운 코스. 힘들지만 야경이 압도적이라 야간 러닝 강추.",
     "map": "수원화성 화서문"},
    {"id": "hyowon", "name": "효원공원~일월저수지", "area": "수원", "km": 7.5, "level": "보통",
     "start": "효원공원", "tags": ["숲길", "장거리", "한적"],
     "desc": "공원에서 저수지까지 이어지는 7.5km. 사람이 적어 LSD(천천히 길게) 훈련에 딱.",
     "map": "일월저수지"},
    {"id": "manseok", "name": "만석공원 코스", "area": "수원", "km": 3.2, "level": "쉬움",
     "start": "만석공원 입구", "tags": ["짧은코스", "초보", "가족"],
     "desc": "3km 남짓 가볍게 돌기 좋은 공원 코스. 처음 시작하는 러너와 함께 뛰기 좋아요.",
     "map": "만석공원"},
    {"id": "seoho", "name": "서호천 산책로", "area": "수원", "km": 4.5, "level": "쉬움",
     "start": "서호공원", "tags": ["평지", "야간조명", "조용함"],
     "desc": "서호천 물길을 따라 달리는 평지 코스. 저녁에 조용히 페이스 맞추기 좋습니다.",
     "map": "서호공원"},
    {"id": "osancheon", "name": "오산천 러닝코스", "area": "오산", "km": 5.0, "level": "쉬움",
     "start": "오산천 산책로 입구", "tags": ["회사근처", "평지", "점심러닝"],
     "desc": "회사에서 출발해 오산천을 따라 왕복 5km. 점심시간 러닝이나 퇴근 후 한 바퀴에 좋아요.",
     "map": "오산천 산책로"},
    {"id": "mulhyanggi", "name": "물향기수목원 둘레길", "area": "오산", "km": 4.0, "level": "보통",
     "start": "물향기수목원 입구", "tags": ["숲길", "경치", "주말"],
     "desc": "숲 그늘에서 달리는 4km 둘레길. 여름철 더위를 피하기 좋은 코스입니다.",
     "map": "물향기수목원"},
    {"id": "doksanseong", "name": "독산성~세마대지", "area": "오산", "km": 6.0, "level": "어려움",
     "start": "독산성 입구", "tags": ["언덕", "근력", "경치"],
     "desc": "오르막이 제법 있는 6km. 인터벌·언덕 훈련으로 심폐를 확 끌어올릴 수 있어요.",
     "map": "독산성"},
    {"id": "samil", "name": "오산천 왕복 3.5km", "area": "오산", "km": 3.5, "level": "쉬움",
     "start": "오산천 둔치 입구", "tags": ["점심러닝", "짧은코스", "직장인"],
     "desc": "점심시간 30분에 딱 맞는 3.5km 왕복 코스. 오후 업무 집중력이 올라갑니다.",
     "map": "오산천 산책로"},
    {"id": "dongtan7", "name": "동탄호수공원 7km", "area": "동탄", "km": 7.0, "level": "보통",
     "start": "동탄호수공원 입구", "tags": ["호수뷰", "주말", "장거리"],
     "desc": "호수를 크게 한 바퀴 도는 7km. 주말 오전에 함께 달리기 좋은 코스입니다.",
     "map": "동탄호수공원"},
    {"id": "dongtan10", "name": "동탄호수공원 10km", "area": "동탄", "km": 10.0, "level": "보통",
     "start": "동탄호수공원 입구", "tags": ["호수뷰", "10km", "주말"],
     "desc": "호수공원을 두 바퀴 도는 10km. 하프 준비하는 주말 LSD 코스로 딱입니다.",
     "map": "동탄호수공원"},
    {"id": "osanreed", "name": "오산천 억새밭", "area": "오산", "km": 4.2, "level": "쉬움",
     "start": "오산천 억새밭 입구", "tags": ["억새", "가을", "평지"],
     "desc": "가을 억새밭을 따라 달리는 평지 코스. 사진 찍기 좋아 번개런 장소로 인기입니다.",
     "map": "오산천 억새밭"},
    {"id": "dorm13", "name": "오산 시내 1.3km 루프", "area": "오산", "km": 1.3, "level": "쉬움",
     "start": "오산역 광장", "tags": ["짧은코스", "도심", "초보"],
     "desc": "도심 블록을 도는 1.3km 루프. 퇴근 후 가볍게 한두 바퀴 돌기 좋습니다.",
     "map": "오산역"},
]


def course_map_url(name: str) -> str:
    """카카오맵 검색 링크(모바일에서 앱으로 열림)."""
    from urllib.parse import quote
    return "https://map.kakao.com/link/search/" + quote(name)


# ================= 오픈 레이스 / 챌린지 (v3.0.0) =================
# 누구나 방을 만들고 참가하는 오픈 챌린지. 순위는 기간 안의 기록으로 실시간 집계한다.
CHALLENGE_TYPES = [
    {"key": "weekly_km", "label": "주간 거리 대결", "emoji": "🏃", "unit": "km", "days": 7,
     "desc": "일주일 동안 누가 가장 많이 달렸나"},
    {"key": "monthly_km", "label": "월간 거리 대결", "emoji": "📅", "unit": "km", "days": 30,
     "desc": "한 달 누적 거리 순위"},
    {"key": "best5k", "label": "5K 기록 대결", "emoji": "⚡", "unit": "time", "days": 14,
     "desc": "5km 최고 기록(페이스)으로 승부"},
    {"key": "best10k", "label": "10K 기록 대결", "emoji": "🔥", "unit": "time", "days": 14,
     "desc": "10km 최고 기록(페이스)으로 승부"},
    {"key": "course_time", "label": "코스 타임어택", "emoji": "🗺️", "unit": "time", "days": 14,
     "desc": "같은 코스를 누가 가장 빠르게"},
]
CHALLENGE_TYPE_BY_KEY = {c["key"]: c for c in CHALLENGE_TYPES}
CHALLENGE_MAX_PARTICIPANTS = 200

# 코스 지도·코스 공유에서 지역 필터/선택에 쓰는 값(전국 시·도).
# 기존 코스에 '수원'·'동탄'처럼 시 이름이 남아 있어도 province_matches()가 '경기'로 묶어 준다.
COURSE_AREAS = list(PROVINCES)

# ================= 러닝 유형 (v3.2.4 — 실내 · 러닝머신) =================
# 기록 문서의 run_type 필드에 저장한다. v3.2.3 이하 기존 기록은 이 필드가 없고,
# normalize_run_type()이 모두 '야외(outdoor)'로 취급하므로 하위 호환이 유지된다.
RUN_TYPE_OUTDOOR = "outdoor"
RUN_TYPE_TREADMILL = "treadmill"
RUN_TYPES = [
    {"key": RUN_TYPE_OUTDOOR, "label": "야외 러닝", "emoji": "🏃"},
    {"key": RUN_TYPE_TREADMILL, "label": "실내 · 러닝머신", "emoji": "🏠"},
]
RUN_TYPE_BY_KEY = {t["key"]: t for t in RUN_TYPES}
RUN_TYPE_KEYS = [t["key"] for t in RUN_TYPES]
RUN_TYPE_OPTIONS = [f'{t["emoji"]} {t["label"]}' for t in RUN_TYPES]
TREADMILL_BADGE = "🏠 실내 · 러닝머신"


def _compact_run_type(value) -> str:
    return str(value or "").strip().lower().replace(" ", "").replace("·", "").replace("_", "")


def normalize_run_type(value) -> str:
    """러닝 유형을 'outdoor' / 'treadmill'로 정규화한다.

    - 값이 없거나 모르는 값(기존 기록의 run_type 미지정 포함)은 모두 '야외(outdoor)'
    - 기록 문서 dict를 그대로 넘겨도 된다({"run_type": ...} 또는 {"key": ...})
    """
    if isinstance(value, dict):
        value = value.get("run_type", value.get("key"))
    key = _compact_run_type(value)
    if key in {
        "treadmill", "indoor", "indoorrun", "러닝머신", "실내", "실내러닝", "실내러닝머신",
        "실내러닝머신기록", "러닝머신기록", "트레드밀",
    } or any(tok in key for tok in ("treadmill", "러닝머신", "트레드밀")):
        return RUN_TYPE_TREADMILL
    return RUN_TYPE_OUTDOOR


def run_type_of(run) -> str:
    """기록 문서의 러닝 유형 — run_type이 없는 기존 기록은 야외(outdoor)."""
    if isinstance(run, dict):
        return normalize_run_type(run.get("run_type"))
    return normalize_run_type(run)


def is_treadmill(run) -> bool:
    """실내 · 러닝머신 기록인지."""
    return run_type_of(run) == RUN_TYPE_TREADMILL


def run_type_label(value) -> str:
    """화면 표시용 러닝 유형 라벨 — '🏃 야외 러닝' / '🏠 실내 · 러닝머신'."""
    key = run_type_of(value) if isinstance(value, dict) else normalize_run_type(value)
    t = RUN_TYPE_BY_KEY[key]
    return f'{t["emoji"]} {t["label"]}'


def run_type_from_option(option) -> str:
    """화면 선택 라벨('🏠 실내 · 러닝머신') 또는 키를 run_type 키로 바꾼다."""
    text = str(option or "").strip()
    for t in RUN_TYPES:
        if text in (t["key"], f'{t["emoji"]} {t["label"]}', t["label"]):
            return t["key"]
    return normalize_run_type(text)


def run_type_badge(run) -> str:
    """카드 배지 문구 — 실내 러닝머신이면 '🏠 실내 · 러닝머신', 야외면 빈 문자열."""
    return TREADMILL_BADGE if is_treadmill(run) else ""


# 러닝 피드 응원 이모지
CHEER_EMOJIS = ["🔥", "👍", "👏", "💪"]
