# 🏃 SJ Active

> 삼지전자 러닝 & 운동 동호회 전용 웹앱
> 러닝 기록부터 정모 투표·톡방·익명 대나무숲·팀 대항전·미션 가챠·1:1 라이벌·Lv.100 뱃지까지, 동호회 생활을 한곳에서.

Streamlit Cloud(`share.streamlit.io`)에 바로 배포할 수 있는 단일 앱입니다. 데이터는 MongoDB Atlas의 **`sj_active`** DB에만 저장되며, 기존 `hellini-routine-app`과 같은 클러스터를 써도 DB가 완전히 분리됩니다.

| 러닝 인증 카드 (1080×1920) | 내 레벨 카드 |
| --- | --- |
| ![story](docs/images/story-card.png) | ![level](docs/images/level-card.png) |

---

## ✨ 주요 기능

### 1) 동호회 전용 입장 & 회원
- **초대코드**로만 가입 (기본 `SJACTIVE`, 대소문자 무관, Secrets의 `CLUB_INVITE_CODE`로 변경)
- 아이디 / 비밀번호(**PBKDF2-HMAC-SHA256**, 200,000회) / 닉네임 / 소속팀(신호처리팀·SW팀·HW팀·기구팀·기타 또는 직접 입력)
- 비밀번호 찾기 **보안 질문**, 관리자 비밀번호 초기화(임시 비번 발급)
- 관리자: 회원 관리·삭제, 공지, 챌린지 목표, 신고/게시글 관리, 일정 관리

### 2) 러닝 기록 · 랭킹 · 인증 카드
- 거리(km) · 시간(시/분/초) · **자동 페이스 계산** · 코스 · 날짜 · 출발 시각 · 메모
- 랭킹 6종: **이번 달 거리 / 전체 거리 / 이번 달 횟수 / 전체 횟수 / 최고 페이스(3km+) / 레벨·포인트**
- **14주 히트맵**과 연속 기록(스트릭)
- 기록 1건을 **1080×1920 인스타 스토리 PNG**로 다운로드 (한글 폰트 `assets/fonts/` 포함)
- 기록 저장 시 톡방 자동 공유 옵션

### 3) 활동 사진 갤러리
- 업로드 시 Pillow로 **최대 1600px 리사이즈 + JPEG 압축**(EXIF 회전 보정)
- 모임 태그·월 필터, 좋아요, 댓글, 신고, 본인/관리자 삭제

### 4) 일정 & 다중 투표
- 정기모임 / 번개 생성 (날짜·시간·장소·설명)
- **날짜 후보 · 코스 후보 · 뒤풀이 메뉴** 다중 선택 투표 + **참석/미정/불참** 체크
- 실시간 참석자 명단·항목별 득표, 모임 후 **참석 완료 체크**(+30 EXP)

### 5) 실시간 톡방
- 카톡 스타일 말풍선, **전체톡 / 번개모집톡** 채널, 5초 자동 새로고침 + 수동 새로고침
- 메시지 전송·삭제, 러닝·일정·라이벌 자동 공유 피드

### 6) 광장: 익명 대나무숲 & 비밀 칭찬
- 익명 글/댓글(작성자 식별자 비노출), 좋아요, 신고
- 특정 멤버에게 보내는 **익명 칭찬 쪽지** + 받은 쪽지함(안 읽음 배지)

### 7) 킬러 기능
- **동호회 합산 챌린지**: 이번 달 목표 km 프로그레스 바(관리자가 목표 변경)
- **부서별 대항전**: 부서 누적 거리 비교, 1위 왕관
- **주간 MVP**: 거리·횟수·참여도 점수로 자동 선정
- **번개 코스 추천**: 수원·오산 10개 코스(거리·난이도·태그·카카오맵 링크)
- **N빵 정산기**: 총액·참석자·올림 단위 → 1인당 금액 + **카톡 복붙용 문구**

### 8) 🎰 오늘의 랜덤 미션 가챠
- 하루 1회 미션 뽑기(24종 풀): 3km/5km/10km 달리기, 5분대 페이스, 번개톡 인사, 칭찬 쪽지, 사진·댓글·투표, 스트레칭·수분·수면 등
- 자동 인증 미션은 실제 기록으로 조건 확인, 수동 미션은 직접 체크
- 완료 시 **+60 EXP / +30P**, 미션 전용 뱃지(1·10·30회)

### 9) ⚔️ 1:1 라이벌 대결
- 멤버 지목: **즉시 매칭** 또는 **정식 신청(상대 수락)**
- 이번 주(월–일) **누적 거리 → 최고 페이스** 순으로 승부, 실시간 게이지
- 주가 끝나면 자동 정산 → **승/패/무 전적표**, 승리 +50 EXP

### 10) Lv.1 – Lv.100 & 뱃지 52종
- 러닝(km×10+25 EXP), 출석(+15), 미션(+60), 투표·참석, 사진, 칭찬, 톡, 라이벌 승리로 EXP 적립
- 다음 레벨 필요 EXP = `40 + (레벨-1)×10` (Lv.100 만렙, 총 52,470 EXP)
- 등급: 🌱 워킹 새싹(Lv.1–9) → 🐣 5K 루키(10–24) → ⏱️ 페이스 메이커(25–44) → 🏅 하프 정복자(45–69) → ⚡ 4분대 마스터(70–89) → 🔥 삼지 레전드(90–99) → 👑 SJ 그랜드마스터(100)
- 뱃지 52종: 거리 6 · 최장거리 4 · 페이스 3 · 스트릭 4 · 시간대 2 · 미션 3 · 라이벌 3 · 소통 9 · 출석 3 · 정모 3 · 레벨 6 · 특별 6
- 마이페이지에서 **도감/잠금 해제 UI**, 프로필 카드 PNG 저장

---

## 📁 폴더 구조

```
sj-active-app/
├── app.py                      # 엔트리: 로그인/회원가입 + 하단 내비 + 화면 라우팅
├── views/                      # 화면별 모듈 (홈·러닝·일정·톡방·갤러리·광장·클럽·MY·관리자)
├── utils/
│   ├── constants.py            # 부서·등급·뱃지 52종·미션 24종·코스 10곳
│   ├── logic.py                # 순수 계산(페이스·레벨·스트릭·정산·라이벌·랭킹) — 테스트 대상
│   ├── db.py                   # MongoDB 데이터 계층
│   ├── auth.py                 # PBKDF2-HMAC-SHA256 해시
│   ├── card.py                 # 1080×1920 스토리/프로필 카드 (Pillow)
│   ├── ui.py                   # 다크·스포티 테마 CSS + 공용 HTML 조각
│   └── flash.py                # 화면 전환 후 1회 알림
├── assets/fonts/               # NanumGothic Regular/Bold (카드 렌더링용, 레포 포함)
├── tests/                      # pytest 40개 (로직·뱃지·카드·DB(mongomock))
├── docs/hyomin-landing-snippet.html  # hyomin-landing 4번째 카드 스니펫
├── .streamlit/config.toml      # 다크 테마
├── .streamlit/secrets.toml.example
└── requirements.txt
```

---

## 🔐 보안 · 개인정보 (중요)

- **DB 백업 JSON을 GitHub에 커밋하지 않습니다.** 공개 저장소에 백업이 올라가면 회원 아이디·비밀번호 해시·사진·톡방 내용이 전부 노출되므로, 이 레포에는 `backups/`도 GitHub Actions 자동 백업 워크플로도 **의도적으로 포함하지 않았습니다.**
- 데이터는 MongoDB Atlas의 `sj_active` DB에만 저장됩니다. 백업이 필요하면 **Atlas의 내장 백업(Cloud Backup / Snapshot)** 또는 운영 PC에서 직접 내려받는 방식으로 하세요.
- `.streamlit/secrets.toml`은 `.gitignore` 처리되어 있습니다. 실제 값은 Streamlit Cloud Secrets에만 넣으세요.
- 비밀번호·보안 질문 답변은 모두 PBKDF2 해시로만 저장합니다.
- 대나무숲은 화면에 익명 별칭만 보이고, 작성자 ID는 삭제 권한 판정용으로만 저장합니다. 칭찬 쪽지는 보낸 사람이 수신자에게 절대 표시되지 않습니다.
- 관리자도 **초대코드가 있어야** 가입할 수 있습니다(누구나 `admin` 아이디를 선점하는 것을 방지).

---

## 🚀 배포 방법 (share.streamlit.io)

### 1. MongoDB Atlas
1. https://cloud.mongodb.com 에서 클러스터 준비 (기존 클러스터 재사용 가능)
2. Database Access에 앱용 계정, Network Access에 `0.0.0.0/0` 허용 (Streamlit Cloud는 고정 IP가 아님)
3. Connect → Drivers에서 `mongodb+srv://...` 연결 문자열 복사
4. DB 이름은 **`sj_active`** (다른 앱과 자동 분리)

### 2. GitHub
```bash
git clone https://github.com/hyomin001/sj-active-app.git
cd sj-active-app
# 파일 수정 후
git add . && git commit -m "..." && git push
```

### 3. Streamlit Cloud
1. https://share.streamlit.io → **New app** → Repository `hyomin001/sj-active-app`, Branch `main`, Main file `app.py`
2. **Advanced settings → Secrets** 에 아래를 붙여넣기:

```toml
MONGO_URI = "mongodb+srv://<username>:<password>@<cluster-url>/?retryWrites=true&w=majority"
MONGO_DB_NAME = "sj_active"
CLUB_INVITE_CODE = "SJACTIVE"
ADMIN_USERNAMES = "admin"
```

3. **Deploy** → 첫 실행 때 필요한 MongoDB 인덱스가 자동 생성됩니다.

### 4. 첫 관리자 만들기
1. 앱에서 **회원가입** → 아이디 `admin`, 초대코드 `SJACTIVE`, 닉네임·부서·보안질문 입력
2. 로그인하면 **MY → 🛠 관리자 페이지** 가 보입니다.
3. 이후 동호회원에게는 초대코드 `SJACTIVE`만 알려주면 됩니다. (Secrets에서 변경 가능)

> `ADMIN_USERNAMES`에 여러 명을 두려면 쉼표로 구분: `"admin,leader1"`

### 로컬 실행
```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
# secrets.toml에 실제 MONGO_URI 입력
streamlit run app.py
```

---

## 🧪 테스트

```bash
python -m pytest tests -q
# 40 passed
```

- `tests/test_logic.py` — 페이스/시간 변환, 레벨 곡선(총 52,470 EXP), 스트릭, 챌린지, N빵 정산, 라이벌 판정, 랭킹 동점 처리
- `tests/test_badges.py` — 뱃지 52종 카탈로그·획득 판정(경계값, 페이스 없음, 중복 지급 방지)
- `tests/test_card.py` — 1080×1920 PNG 생성, 극단값(초장문·0.3km) 렌더링
- `tests/test_db.py` — mongomock으로 회원가입/초대코드, 러닝·랭킹, 출석, 미션, 톡 EXP 상한, 사진 리사이즈, 일정·투표(투표 없이 참석 체크만 해도 명단이 깨지지 않는 회귀 포함), 익명성, 칭찬, 라이벌 자동 정산, 뱃지, 관리자 기능 (40개 전체)

---

## 🧭 운영 팁

- **초대코드 변경**: Streamlit Cloud Secrets의 `CLUB_INVITE_CODE` 수정 → 앱 재시작
- **챌린지 목표 변경**: 관리자 페이지 또는 클럽 → 챌린지의 ‘목표 설정’
- **뒤풀이 정산**: 클럽 → 정산기 → 참석자 선택 → 문구 복사 → 카톡 단톡방에 붙여넣기
- **톡방**: 5초마다 자동 새로고침. 대화가 많아지면 최근 60개를 보여줍니다.
- **사진 용량**: 업로드 시 자동 압축되지만, MongoDB 문서 16MB 제한 안에서 안전하도록 4MB 초과 파일은 거부합니다.
- **HTML 조각은 `ui.md()`로만 출력**: `st.markdown(html, unsafe_allow_html=True)`를 직접 부르면 여러 줄 HTML이 코드블록으로 깨져 태그가 그대로 보입니다(`pytest tests/test_render_html.py`가 막아줍니다).

---

## 🛠 기술 스택

- Python 3.12 / Streamlit 1.41+
- MongoDB Atlas (`pymongo`, `dnspython`)
- Pillow (이미지 리사이즈·카드 렌더링)
- 표준 라이브러리만으로 구현한 PBKDF2 인증 (별도 C 확장 불필요)
- 한글 카드 폰트: **나눔고딕**(Naver, SIL Open Font License 1.1) — `assets/fonts/`에 포함

---

## 📌 hyomin-landing 연결

`docs/hyomin-landing-snippet.html` 에 4번째 카드용 HTML이 준비되어 있습니다.
Streamlit Cloud 배포 후 URL을 받아 `{{SJ_ACTIVE_URL}}` 만 바꿔 `hyomin-landing/index.html` 의 `card-group` 마지막에 붙이면 됩니다.

---

문의·버그: 동호회 운영진 또는 앱 관리자에게 알려주세요. 🏃‍♂️
