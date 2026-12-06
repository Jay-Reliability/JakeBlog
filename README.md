# 📘 Jake's Blog (Streamlit Edition)

**Jake's Blog**는 Python **Streamlit**, 커스텀 **HTML/CSS/JS WYSIWYG 에디터(`JakeBlog.html`)**, 그리고 **연도별 분할 JSON 저장소**로 구축된 다크 블루 테마 기반의 개인 블로그 웹 애플리케이션입니다. Streamlit Community Cloud에 GitHub 연동으로 즉시 배포할 수 있습니다.

---

## 📂 파일 구조

```text
06_JakeBlog/
├── app.py               # Streamlit 메인 앱 (라우팅, 인증, 권한 제어, JSON 저장/로드)
├── JakeBlog.html        # 양방향 커스텀 WYSIWYG 에디터 (폰트/크기/색상/표/그림/HTML소스)
├── requirements.txt     # Streamlit Cloud 배포용 Python 의존성 목록
├── README.md            # 실행 가이드, JSON 운영 가이드 및 검증 시나리오
└── data/                # 실행 시 자동 생성되는 데이터 디렉터리
    ├── users.json           # 사용자 계정 정보 (PBKDF2-HMAC-SHA256 해시 저장)
    ├── JakeBlog_2025.json   # 2025년 게시물 데이터 (연도별 분할)
    └── JakeBlog_2026.json   # 2026년 게시물 데이터 (연도별 분할)
```

---

## ✨ 주요 기능 요약

1. **사용자 인증 및 권한 제어**
   - 비로그인 방문자도 모든 게시물 열람, 검색, 댓글 작성이 가능합니다.
   - **회원가입**을 통해 신규 ID/PW 계정을 생성할 수 있습니다.
   - **초기 관리자 계정:** ID `admin` / PW `jake2026` (로그인 후 헤더의 `🔑 비번변경` 버튼으로 비밀번호 변경 가능).
   - **작성자 권한 제어:** 로그인한 ID와 게시물 작성자 ID가 일치할 때만 `수정` / `삭제` 버튼이 활성화되며, 그 외에는 **Read Only** 모드로 동작합니다.
2. **다크 블루 UI/UX & 레이아웃**
   - 어두운 다크 블루(`#061224` ~ `#0d2345`) 배경과 고대비 흰색(`#ffffff`) 텍스트 테마를 적용했습니다.
   - 상단 헤더: 좌측 `Jake's Blog` 타이틀 / 중앙~우측 `제목/내용 검색` / 우측 끝 `로그인`, `회원가입`, `비번변경`, `로그아웃`.
   - 10개 카테고리 메뉴 바: `과학`, `철학`, `인문학`, `경제`, `음악`, `역사`, `여행`, `건강`, `시사이슈`, `낙서장`.
3. **게시판 목록 및 상세 보기**
   - 목록 출력 항목: `제목 | 작성자 ID | 작성날짜 | 조회수` (+ 연도 필터 지원).
   - 상세 보기 하단 5개 버튼: `목록으로`, `수정`, `삭제`, `주소복사`, `이메일 전송` (기본 메일 `mailto:` 및 직접 SMTP 발송 지원).
4. **고급 WYSIWYG 에디터 (`JakeBlog.html`)**
   - 글자 폰트, 글자 크기(`12px`~`36px`), 글자색/배경색, 굵게/기울임/밑줄/취소선, 문단 제목(H1~H3), 정렬, 목록, 인용구, 링크.
   - **표(Table) 삽입:** 행/열 수 및 헤더 행 포함 여부 지정 삽입.
   - **그림 삽입:** 로컬 이미지 업로드(자동 리사이즈 Base64 임베딩) 및 이미지 URL 삽입.
   - **첨부파일 업로드:** `st.file_uploader`로 다중 첨부파일 업로드 및 상세 화면 다운로드 제공.

---

## 🚀 로컬 실행 및 Streamlit Community Cloud 배포 방법

### 1) 로컬 실행 방법
```bash
# 1. 의존성 설치
pip install -r requirements.txt

# 2. Streamlit 실행
streamlit run app.py
```
실행 후 브라우저에서 `http://localhost:8501`로 접속하면 `data/users.json`, `data/JakeBlog_2025.json`, `data/JakeBlog_2026.json`이 자동 초기화되며 블로그가 열립니다.

### 2) Streamlit Community Cloud 배포 방법
1. 본 프로젝트 파일(`app.py`, `JakeBlog.html`, `requirements.txt`, `README.md`)을 GitHub 저장소에 Push합니다.
2. [Streamlit Community Cloud](https://share.streamlit.io/)에서 **New app**을 클릭하고 해당 GitHub 저장소와 브랜치, Main file path(`app.py`)를 지정하여 배포합니다.
3. (선택) 상세 화면의 직접 SMTP 이메일 발송을 미리 설정하려면 Streamlit Cloud의 **App Settings → Secrets**에 아래 형식을 추가할 수 있습니다.
   ```toml
   [smtp]
   host = "smtp.gmail.com"
   port = 587
   username = "your-email@gmail.com"
   password = "your-app-password"
   ```

---

## 🗄️ JSON 데이터베이스 운영 및 대용량/영속성 가이드

### 1) 연도별 JSON 파일 분할 저장 구조
게시물이 증가함에 따라 단일 JSON 파일의 읽기/쓰기 성능 저하를 방지하기 위해 `app.py`의 `YearlyJSONStorage`는 작성 연도(`created_at[:4]`)를 기준으로 파일을 자동 분할합니다.
- `data/JakeBlog_2025.json` ← 2025년에 작성된 게시물 저장
- `data/JakeBlog_2026.json` ← 2026년에 작성된 게시물 저장
- 새 연도(예: 2027년)가 되어 첫 글을 작성하면 `data/JakeBlog_2027.json`이 자동 생성됩니다.
- 조회 시에는 `@st.cache_data`를 통해 `data/JakeBlog_*.json`을 병합 캐싱하고, 글쓰기/수정/삭제/댓글/조회수 변경 시 즉시 캐시를 무효화하여 실시간 반영합니다.

### 2) Streamlit Cloud 환경에서의 데이터 영속성 주의사항 및 확장 방안
Streamlit Community Cloud는 **임시 파일 시스템(Ephemeral Filesystem)**을 사용하므로, 앱이 절전(Sleep) 후 재부팅되거나 재배포되면 컨테이너 로컬의 `data/*.json` 변경분이 초기화됩니다. 운영 환경에서 영구 데이터를 유지하려면 `app.py`의 `BaseBlogStorage` 추상 클래스를 기반으로 다음 두 가지 중 하나로 확장하세요:

1. **GitHub 저장소 자동 커밋 연동 (`GitHubJSONStorage`)**
   - `requirements.txt`에서 `PyGithub` 주석을 해제하고 `st.secrets["GITHUB_TOKEN"]`을 등록합니다.
   - `save_post()` / `delete_post()` 호출 시 로컬 저장과 동시에 GitHub Repository의 `data/JakeBlog_YYYY.json` 파일을 커밋하도록 확장하면 별도 DB 서버 없이 영구 보존됩니다.
2. **외부 DB 연동 (`SupabaseStorage`) — 대용량/다중 사용자 권장**
   - `requirements.txt`에서 `supabase` 주석을 해제하고 `st.secrets["SUPABASE_URL"]`, `st.secrets["SUPABASE_KEY"]`를 연결합니다.
   - `STORAGE = YearlyJSONStorage()` 선언부만 `SupabaseStorage()`로 교체하면 UI 코드 수정 없이 외부 데이터베이스로 전환할 수 있습니다.

---

## ✅ 코드 검증(Verification) 테스트 시나리오

애플리케이션 배포 및 실행 후 아래 4가지 시나리오를 순서대로 점검하세요.

### 테스트 1: 회원가입 및 관리자 로그인 / 비밀번호 변경 테스트
1. 앱 실행 후 우측 상단 **`🔐 로그인`** 버튼을 클릭합니다.
2. 초기 관리자 계정(`admin` / `jake2026`)으로 로그인하여 우측 상단에 `👤 admin`, `🔑 비번변경`, `로그아웃` 버튼이 표시되는지 확인합니다.
3. **`🔑 비번변경`** 버튼을 클릭해 비밀번호를 변경한 뒤, 로그아웃 후 새 비밀번호로 재로그인되는지 확인합니다. (테스트 후 원상 복구 권장)
4. 로그아웃 상태에서 **`📝 회원가입`**을 클릭해 새 계정(예: `tester01`)을 생성하고 자동 로그인되는지, `data/users.json`에 해시된 계정이 추가되었는지 확인합니다.

### 테스트 2: 권한별 글쓰기 / 수정 / 삭제 및 JSON 실시간 업데이트 테스트
1. `tester01`로 로그인한 상태에서 `과학` 카테고리 → **`✏️ 글쓰기`** 버튼을 클릭합니다.
2. 제목과 본문을 입력하고 **`💾 저장하기`**를 누른 뒤, 현재 연도 JSON 파일(`data/JakeBlog_2026.json`)에 새 글이 실시간으로 추가되었는지 확인합니다.
3. 본인(`tester01`) 글의 상세 화면 하단에서 **`✏️ 수정`**, **`🗑️ 삭제`** 버튼이 활성화되어 있고 정상 동작하는지 확인합니다.
4. `admin`이 작성한 글로 이동했을 때 **`✏️ 수정`**, **`🗑️ 삭제`** 버튼이 비활성화(`Read Only` 안내 표시)되는지 확인합니다.
5. **로그아웃**한 비로그인 상태에서 게시물 열람, 검색, 댓글 등록이 정상 동작하고 **`✏️ 수정`**, **`🗑️ 삭제`** 버튼은 비활성화 상태를 유지하는지 확인합니다.

### 테스트 3: 연도별 JSON 파일 생성 및 로드 확인 테스트
1. 초기 실행 후 `data/` 폴더 내에 `JakeBlog_2025.json`과 `JakeBlog_2026.json` 두 파일이 존재하는지 확인합니다.
2. 목록 상단의 연도 필터 드롭다운(`전체`, `2026`, `2025`)을 변경할 때 해당 연도 파일의 게시물만 정확히 필터링되는지 확인합니다.
3. (선택) `data/JakeBlog_2024.json` 샘플 파일을 추가하거나 테스트 스크립트로 2024년 게시물을 저장했을 때, UI에서 별도 설정 없이 2024년 글이 함께 로드되는지 확인합니다.

### 테스트 4: 다크 블루 테마 및 WYSIWYG 에디터 기능 확인 테스트
1. 메인 화면, 카테고리 버튼, 목록 테이블, 상세 카드, 모달 창 모두 어두운 다크 블루 배경과 선명한 흰색 텍스트로 대비가 유지되는지 육안 확인합니다.
2. 글쓰기 에디터(`JakeBlog.html`)에서 다음 기능이 모두 본문에 정상 반영되고 저장 후 상세 화면에도 그대로 렌더링되는지 확인합니다:
   - 폰트 변경(예: `Georgia`, `맑은 고딕`) 및 글자 크기 변경(`22px`, `28px`)
   - 글자색 / 배경색 변경
   - **`📊 표 삽입`** (3x3 표 생성)
   - **`🖼️ 그림 파일`** 또는 **`🔗 그림 URL`** 삽입
   - **`📎 첨부파일 업로드`** 후 상세 화면에서 다운로드 버튼 정상 동작 확인
