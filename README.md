# 📘 Jake's Blog (Streamlit Edition)

**Jake's Blog**는 Python **Streamlit**, 커스텀 **HTML/CSS/JS WYSIWYG 에디터(`JakeBlog.html`)**, 그리고 **연도별 분할 JSON + GitHub/Supabase 영구 저장소**를 지원하는 다크 블루 테마 기반의 개인 블로그 웹 애플리케이션입니다.

---

## 📂 파일 구조

```text
06_JakeBlog/
├── app.py               # Streamlit 메인 앱 (라우팅, 인증, 권한 제어, 영구 저장소)
├── JakeBlog.html        # 양방향 커스텀 WYSIWYG 에디터 (폰트/크기/색상/표/그림/HTML소스)
├── requirements.txt     # Streamlit Cloud 배포용 Python 의존성 (`streamlit`, `requests`)
├── README.md            # 실행 가이드, 클라우드 영구 저장소 설정 및 검증 시나리오
└── data/                # 실행 시 자동 생성되는 데이터 디렉터리
    ├── users.json           # 사용자 계정 정보 (PBKDF2-HMAC-SHA256 해시 저장)
    ├── index.json           # (GitHub 모드) 목록·검색용 경량 메타데이터 인덱스
    ├── posts/YYYY/*.json    # (GitHub 모드) 게시글 1건별 개별 JSON 파일 분할 저장
    ├── JakeBlog_2025.json   # 로컬/레거시 2025년 게시물 데이터 (연도별 분할)
    └── JakeBlog_2026.json   # 로컬/레거시 2026년 게시물 데이터 (연도별 분할)
```

---

## ✨ 주요 기능 요약

1. **사용자 인증 및 권한 제어**
   - 비로그인 방문자도 모든 게시물 열람, 검색, 댓글 작성이 가능합니다.
   - **회원가입**을 통해 신규 ID/PW 계정을 생성할 수 있습니다.
   - **초기 관리자 계정:** ID `admin` / PW `jake2026` (로그인 후 헤더의 `🔑 비번변경` 버튼으로 비밀번호 변경 가능).
   - **작성자 권한 제어:** 로그인한 ID와 게시물 작성자 ID가 일치할 때만 `수정` / `삭제` 버튼이 활성화되며, 그 외에는 **Read Only** 모드로 동작합니다.
2. **다크 블루 UI/UX & 헤더/카테고리 레이아웃**
   - 어두운 다크 블루(`#061224` ~ `#0d2345`) 배경과 고대비 흰색 텍스트 테마를 적용했으며, 모든 텍스트 입력창 및 드롭다운은 **흰색 배경 + Dark Blue 글자**로 선명하게 구분됩니다.
   - **상단 헤더:** 좌측 2배 이상 확대된 **노란색 `📘 Jake's Blog`** 타이틀 / 중앙 `제목/내용 검색` / 우측 `로그인`, `회원가입`, `비번변경`, `로그아웃`.
   - **카테고리 메뉴 바 (11개):** **`전체`**(첫 번째, 전체 글 최신 작성 순 조회) + `과학`, `철학`, `Good Life`, `경제`, `음악`, `역사`, `여행`, `건강`, `스포츠`, `낙서장`.
3. **게시판 목록 및 상세 보기**
   - 목록 출력 항목: `제목 | 작성자 ID | 작성날짜 | 조회수` (+ 연도 필터 지원).
   - 상세 보기 하단 4개 버튼: `📋 목록으로`, `✏️ 수정`, `🗑️ 삭제`, `🔗 주소복사`. *(이메일 전송 기능은 제거되었습니다.)*
4. **고급 WYSIWYG 에디터 (`JakeBlog.html`)**
   - 글자 폰트, 글자 크기(`12px`~`36px`), 글자색/배경색, 문단 제목(H1~H3), 정렬, 목록, 인용구, 링크.
   - **표(Table) 삽입 / 그림 삽입(로컬 자동 리사이즈 & URL) / 다중 첨부파일 업로드 및 다운로드**.
5. **클라우드 영구 저장소 지원 & 관리자 백업/복원**
   - `st.secrets["github"]` 또는 `st.secrets["supabase"]` 설정 시 앱이 재시작되어도 글이 절대 삭제되지 않습니다.
   - `admin` 로그인 시 목록 하단의 `💾 관리자 전용: 전체 게시물 JSON 백업 / 복원` 메뉴로 언제든 JSON 백업 다운로드 및 복원이 가능합니다.

---

## ⚠️ Streamlit Cloud 게시물 초기화 원인 & 영구 저장소 설정 방법 (필수)

### 왜 Streamlit Cloud에서 작성한 글이 다음 날 사라질까요?
Streamlit Community Cloud는 서버를 **컨테이너 기반 임시 파일 시스템(Ephemeral Filesystem)** 위에서 실행합니다.
- 일정 시간 접속이 없어 앱이 **절전(Sleep) 상태로 전환된 뒤 재시작**되거나, 새 커밋이 반영되어 재배포되면 컨테이너 내부 디스크가 초기화되어 **GitHub 저장소에 원래 들어 있던 초기 파일만 남고** 컨테이너 안에 저장했던 `data/*.json` 변경분은 모두 사라집니다.

### 해결 방법 1 (권장): GitHub 자동 커밋 영구 저장소 연동
글쓰기·수정·삭제·회원가입·댓글 발생 즉시 GitHub API를 통해 전용 데이터 브랜치(`blog-data`)에 자동 커밋합니다. (`main` 브랜치를 건드리지 않으므로 불필요한 앱 재배포가 일어나지 않습니다.)

- **대용량·실시간 최적화 구조:**
  - 신규/수정 글은 **`data/posts/YYYY/<post_id>.json`** 개별 파일로 저장하고, 목록·검색 화면은 경량 인덱스 **`data/index.json`**만 읽어와 수백 개의 글이 쌓여도 빠르고 안전하게 동작합니다.
  - 기존 단일 연도 파일(`data/JakeBlog_2025.json`, `data/JakeBlog_2026.json`)이 **1MB를 초과하더라도** CDN 캐시(`raw.githubusercontent.com`)를 거치지 않고 **GitHub Git Blobs API**(최대 100MB 실시간 읽기)로 안전하게 병합 로드하여 완벽하게 하위 호환됩니다.
  - 통신 오류 시 기존 파일을 절대 덮어쓰지 않으며, `admin` 로그인 후 `🔄 인덱스 재동기화 (index.json)` 버튼으로 언제든 인덱스를 수동 재구축할 수 있습니다.

1. **GitHub Personal Access Token (Fine-grained) 발급**
   - GitHub 우측 상단 프로필 → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**
   - **Repository access:** `Only select repositories` → 본인 블로그 저장소 선택
   - **Permissions → Repository permissions → Contents:** **`Read and write`** 설정 후 토큰 생성
2. **Streamlit Community Cloud Secrets에 등록**
   - Streamlit Cloud 대시보드 → 본인 앱의 **Settings (⋮) → Secrets**에 아래 4줄을 붙여넣고 **Save** 클릭:
   ```toml
   [github]
   token = "github_pat_발급받은_토큰"
   repo = "본인GitHub아이디/저장소이름"
   branch = "blog-data"
   ```
3. 저장 후 앱이 재시작되면 목록 상단에 `🟢 영구 저장: GitHub 영구 저장소`가 표시되며, 이후 작성한 글은 앱이 Sleep/재부팅되어도 영구 유지됩니다.

### 해결 방법 2 (선택): Supabase PostgreSQL 연동
대용량 트래픽이나 동시 편집이 많은 경우 Supabase를 사용할 수 있습니다.
1. Supabase SQL Editor에서 아래 테이블 생성:
   ```sql
   create table if not exists public.jakes_blog_posts (
     id text primary key,
     year int not null,
     created_at text not null,
     payload jsonb not null
   );
   create table if not exists public.jakes_blog_users (
     username text primary key,
     payload jsonb not null
   );
   ```
2. Streamlit Cloud **Secrets**에 아래 내용 추가:
   ```toml
   [supabase]
   url = "https://your-project-id.supabase.co"
   key = "your-service-role-or-anon-key"
   ```

---

## 🚀 로컬 실행 방법

```bash
# 1. 의존성 설치
pip install -r requirements.txt

# 2. Streamlit 실행
streamlit run app.py
```

---

## ✅ 코드 검증(Verification) 테스트 시나리오

1. **상단 타이틀 및 `"전체"` 카테고리 확인**
   - 좌측 상단 `📘 Jake's Blog` 타이틀이 기존보다 2배 이상 큰 노란색 폰트로 선명히 보이는지 확인합니다.
   - `"과학"` 앞의 첫 번째 버튼인 **`전체`**를 눌렀을 때 모든 카테고리의 게시물이 최신 작성 시간 순으로 표시되는지 확인합니다.
2. **회원가입 / 로그인 및 권한 제어 확인**
   - 초기 관리자(`admin` / `jake2026`) 로그인 후 비밀번호 변경 및 신규 회원가입이 정상 동작하는지 확인합니다.
3. **글쓰기·저장·상세 보기(4개 버튼) 확인**
   - 로그인 후 `✏️ 글쓰기` → 제목과 본문 입력 → `💾 저장하기` 클릭 시 저장소에 즉시 기록되고 상세 화면으로 이동하는지 확인합니다.
   - 상세 화면 하단에 **`📋 목록으로`**, **`✏️ 수정`**, **`🗑️ 삭제`**, **`🔗 주소복사`** 4개 버튼만 표시되고 이메일 전송 버튼이 제거되었는지 확인합니다.
   - 브라우저를 새로고침하거나 서버를 재시작해도 방금 작성한 글이 `"전체"` 목록 최상단에 유지되는지 확인합니다.
4. **연도별 JSON 파일 분할 확인**
   - `data/JakeBlog_2025.json`, `data/JakeBlog_2026.json` 등 연도별 파일 생성 및 연도 필터 동작을 확인합니다.
