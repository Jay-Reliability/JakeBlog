"""
Jake's Blog — Streamlit 기반 풀스택 개인 블로그 애플리케이션
=============================================================
- 테마: Dark Blue 배경 + White 고대비 텍스트 (상단 타이틀 노란색 강조)
- 인증: 회원가입, 로그인, 관리자 초기 계정(admin / jake2026), 비밀번호 변경
- 게시판: "전체" + 10개 카테고리, 제목/내용 검색, 연도 필터, 조회수, 댓글(비로그인 포함)
- 에디터: JakeBlog.html 양방향 커스텀 WYSIWYG 컴포넌트 + 다중 첨부파일 업로드
- 저장소: GitHub 자동 커밋 / Supabase / 연도별 JSON 분할 저장 (data/JakeBlog_YYYY.json)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html as html_lib
import json
import os
import re
import secrets
import tempfile
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
import streamlit as st
import streamlit.components.v1 as components


# =============================================================================
# 1. 전역 상수 및 경로 설정
# =============================================================================
APP_TITLE = "Jake's Blog"
ALL_CATEGORY = "전체"
CATEGORIES = [
    "과학",
    "철학",
    "Good Life",
    "경제",
    "음악",
    "역사",
    "여행",
    "건강",
    "스포츠",
    "낙서장",
]
MENU_CATEGORIES = [ALL_CATEGORY] + CATEGORIES
LEGACY_CATEGORY_MAP = {
    "인문학": "Good Life",
    "시사이슈": "스포츠",
}

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
USERS_FILE = DATA_DIR / "users.json"
POST_FILE_PREFIX = "JakeBlog_"
EDITOR_HTML_PATH = BASE_DIR / "JakeBlog.html"

DEFAULT_ADMIN_ID = "admin"
DEFAULT_ADMIN_PW = "jake2026"
KST = timezone(timedelta(hours=9))


def now_kst() -> datetime:
    """대한민국 표준시(KST, UTC+9) 기준 현재 시각을 반환합니다."""
    return datetime.now(KST)


# =============================================================================
# 2. 데이터 영속성 및 연도별 JSON 분할 저장소 레이어 (GitHub / Supabase / Local)
# =============================================================================
# [Streamlit Community Cloud 게시물 초기화 원인 및 해결 구조]
# Streamlit Community Cloud는 컨테이너 기반 임시 파일 시스템(Ephemeral FS)이므로
# 앱이 절전(Sleep) 후 재부팅되거나 GitHub에서 재배포되면 로컬 디스크의 `data/*.json`
# 변경분이 모두 사라지고 초기 Git 저장소 상태로 되돌아갑니다.
#
# 이를 근본적으로 해결하기 위해 `create_storage()`는 Secrets 설정에 따라 자동으로
# 영구 저장소 백엔드를 선택합니다:
#   1) GitHubJSONStorage (`st.secrets["github"]` 설정 시 활성 — 권장):
#      글쓰기/수정/삭제/회원가입/댓글/조회수 발생 즉시 GitHub API를 통해
#      연도별 파일(`data/JakeBlog_YYYY.json`)을 전용 데이터 브랜치(`blog-data`)에
#      자동 커밋하여 앱이 꺼지거나 재시작되어도 글이 절대 삭제되지 않습니다.
#   2) SupabaseStorage (`st.secrets["supabase"]` 설정 시 활성):
#      Supabase PostgreSQL 테이블(`jakes_blog_posts`, `jakes_blog_users`)에 영구 저장.
#   3) YearlyJSONStorage (기본 로컬 fallback):
#      로컬 PC 개발 환경에서는 `data/JakeBlog_YYYY.json`에 즉시 저장됩니다.
# =============================================================================


class StorageWriteError(RuntimeError):
    """영구 저장소(GitHub/Supabase/파일) 기록 실패 시 발생하는 예외."""


class BaseBlogStorage(ABC):
    """블로그 데이터 저장소 추상 베이스 클래스 (JSON / GitHub / Supabase)."""

    @property
    @abstractmethod
    def storage_mode_label(self) -> str:
        """UI에 표시할 저장소 모드 이름."""

    @property
    @abstractmethod
    def is_persistent(self) -> bool:
        """클라우드 재시작 이후에도 데이터가 영구 보존되는지 여부."""

    @abstractmethod
    def list_storage_files(self) -> list[str]:
        """저장된 연도별 파일 또는 백엔드 식별자 목록을 반환합니다."""

    @abstractmethod
    def has_any_post_data(self) -> bool:
        """최소 1개 이상의 게시물 저장 파일/레코드가 존재하는지 확인합니다."""

    @abstractmethod
    def load_all_posts(self) -> list[dict[str, Any]]:
        """모든 게시물 전체 본문을 최신 작성순으로 불러옵니다."""

    def load_post_summaries(self) -> list[dict[str, Any]]:
        """목록/검색 표시용 경량 게시물 요약을 최신 작성순으로 불러옵니다."""
        return [_make_post_summary(p) for p in self.load_all_posts()]

    def get_post_by_id(self, post_id: str, year: int | None = None) -> dict[str, Any] | None:
        _ = year
        for post in self.load_all_posts():
            if post.get("id") == post_id:
                return post
        return None

    @abstractmethod
    def save_post(self, post: dict[str, Any]) -> None:
        """게시물을 저장(신규 생성 또는 수정)합니다."""

    @abstractmethod
    def delete_post(self, post_id: str, year: int) -> bool:
        """특정 연도 저장소에서 게시물을 삭제합니다."""

    @abstractmethod
    def increment_views(self, post_id: str, year: int) -> int | None:
        """조회수를 1 증가시킵니다."""

    @abstractmethod
    def add_comment(self, post_id: str, year: int, comment: dict[str, Any]) -> bool:
        """댓글을 추가합니다."""

    @abstractmethod
    def delete_comment(self, post_id: str, year: int, comment_id: str) -> bool:
        """댓글을 삭제합니다."""

    @abstractmethod
    def load_users(self) -> dict[str, dict[str, Any]]:
        """사용자 계정 사전을 불러옵니다."""

    @abstractmethod
    def save_users(self, users: dict[str, dict[str, Any]]) -> None:
        """사용자 계정 사전을 저장합니다."""

    def import_posts(self, posts: list[dict[str, Any]]) -> int:
        """백업 JSON에서 게시물 목록을 일괄 병합 저장합니다."""
        count = 0
        for item in posts:
            if isinstance(item, dict) and item.get("id") and item.get("title"):
                item.setdefault("year", extract_post_year(item))
                item.setdefault("comments", [])
                item.setdefault("attachments", [])
                item.setdefault("views", 0)
                self.save_post(item)
                count += 1
        return count


def _atomic_write_json(path: Path, payload: Any) -> None:
    """임시 파일 작성 후 교체(os.replace)하여 JSON 손상을 방지합니다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".json")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _read_json_safe(path: Path, default: Any) -> Any:
    """JSON 파일을 안전하게 읽으며, 없거나 비어 있으면 기본값을 반환합니다."""
    if not path.exists():
        return default
    try:
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            return default
        return json.loads(text)
    except (json.JSONDecodeError, OSError):
        return default


def extract_post_year(post: dict[str, Any]) -> int:
    """게시물의 작성 연도를 추출하여 연도별 JSON 파일 분할 키로 사용합니다."""
    if isinstance(post.get("year"), int):
        return post["year"]
    created_at = str(post.get("created_at", ""))
    match = re.match(r"^(\d{4})", created_at)
    if match:
        return int(match.group(1))
    return now_kst().year


def _normalize_post_list(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in records:
        if isinstance(item, dict) and item.get("id"):
            copy_item = dict(item)
            raw_cat = copy_item.get("category")
            copy_item["category"] = LEGACY_CATEGORY_MAP.get(raw_cat, raw_cat)
            copy_item.setdefault("year", extract_post_year(copy_item))
            copy_item.setdefault("comments", [])
            copy_item.setdefault("attachments", [])
            copy_item.setdefault("views", 0)
            normalized.append(copy_item)
    normalized.sort(key=lambda p: str(p.get("created_at", "")), reverse=True)
    return normalized


def _make_post_summary(post: dict[str, Any], storage_kind: str = "post_file") -> dict[str, Any]:
    """게시물 본문/첨부파일 Base64를 제외한 목록·검색용 경량 요약 딕셔너리를 생성합니다."""
    raw_cat = post.get("category")
    norm_cat = LEGACY_CATEGORY_MAP.get(raw_cat, raw_cat)
    plain_text = post.get("search_text")
    if plain_text is None:
        plain_text = strip_html(str(post.get("content_html", "")))[:2000]
    return {
        "id": post["id"],
        "category": norm_cat,
        "title": post.get("title", "제목 없음"),
        "author": post.get("author", ""),
        "created_at": str(post.get("created_at", "")),
        "updated_at": str(post.get("updated_at", "")),
        "year": extract_post_year(post),
        "views": int(post.get("views", 0)),
        "comment_count": int(post.get("comment_count", len(post.get("comments", [])))),
        "attachment_count": int(post.get("attachment_count", len(post.get("attachments", [])))),
        "search_text": str(plain_text),
        "storage_kind": storage_kind,
    }


def _normalize_summary_list(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in records:
        if isinstance(item, dict) and item.get("id"):
            normalized.append(_make_post_summary(item, storage_kind=str(item.get("storage_kind", "post_file"))))
    normalized.sort(key=lambda p: str(p.get("created_at", "")), reverse=True)
    return normalized


@st.cache_data(show_spinner=False)
def _cached_load_yearly_posts(data_dir_str: str) -> list[dict[str, Any]]:
    """`data/JakeBlog_*.json` 파일을 스캔해 병합 후 최신순으로 반환합니다."""
    data_dir = Path(data_dir_str)
    if not data_dir.exists():
        return []

    all_posts: list[dict[str, Any]] = []
    for json_file in sorted(data_dir.glob(f"{POST_FILE_PREFIX}*.json")):
        records = _read_json_safe(json_file, default=[])
        if isinstance(records, list):
            all_posts.extend(records)
    return _normalize_post_list(all_posts)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_load_github_summaries(
    _storage: "GitHubJSONStorage", repo: str, branch: str, base_path: str
) -> list[dict[str, Any]]:
    """GitHub 저장소의 경량 `index.json` 요약을 최신순으로 캐싱 반환합니다."""
    _ = (repo, branch, base_path)  # 캐시 키 식별용
    return _storage._fetch_post_summaries_remote()


@st.cache_data(ttl=60, show_spinner=False)
def _cached_load_github_posts(
    _storage: "GitHubJSONStorage", repo: str, branch: str, base_path: str
) -> list[dict[str, Any]]:
    """GitHub 저장소의 전체 게시물(개별 파일 + 레거시 연도 파일)을 최신순으로 캐싱 반환합니다."""
    _ = (repo, branch, base_path)  # 캐시 키 식별용
    return _storage._fetch_all_posts_remote()


@st.cache_data(ttl=60, show_spinner=False)
def _cached_load_supabase_posts(
    _storage: "SupabaseStorage", url: str
) -> list[dict[str, Any]]:
    """Supabase 테이블에서 게시물을 조회해 최신순으로 캐싱 반환합니다."""
    _ = url
    return _storage._fetch_all_posts_remote()


def invalidate_post_cache() -> None:
    """모든 저장소 백엔드의 게시물 및 요약 캐시를 즉시 초기화합니다."""
    _cached_load_yearly_posts.clear()
    _cached_load_github_summaries.clear()
    _cached_load_github_posts.clear()
    _cached_load_supabase_posts.clear()


class YearlyJSONStorage(BaseBlogStorage):
    """연도별 JSON 파일(`data/JakeBlog_YYYY.json`) 기반 로컬 스토리지 구현체."""

    def __init__(self, data_dir: Path = DATA_DIR, users_file: Path = USERS_FILE) -> None:
        self.data_dir = data_dir
        self.users_file = users_file

    @property
    def storage_mode_label(self) -> str:
        return "로컬 JSON 파일 (`data/JakeBlog_YYYY.json`)"

    @property
    def is_persistent(self) -> bool:
        return False

    def get_year_file_path(self, year: int) -> Path:
        return self.data_dir / f"{POST_FILE_PREFIX}{year}.json"

    def list_year_files(self) -> list[Path]:
        if not self.data_dir.exists():
            return []
        return sorted(self.data_dir.glob(f"{POST_FILE_PREFIX}*.json"), reverse=True)

    def list_storage_files(self) -> list[str]:
        return [p.name for p in self.list_year_files()]

    def has_any_post_data(self) -> bool:
        return bool(self.list_year_files())

    def load_year_posts(self, year: int) -> list[dict[str, Any]]:
        path = self.get_year_file_path(year)
        data = _read_json_safe(path, default=[])
        return data if isinstance(data, list) else []

    def load_all_posts(self) -> list[dict[str, Any]]:
        cached = _cached_load_yearly_posts(str(self.data_dir))
        return [dict(item) for item in cached]

    def save_post(self, post: dict[str, Any]) -> None:
        year = extract_post_year(post)
        post["year"] = year
        year_file = self.get_year_file_path(year)
        posts = self.load_year_posts(year)

        updated = False
        for idx, existing in enumerate(posts):
            if existing.get("id") == post.get("id"):
                posts[idx] = post
                updated = True
                break
        if not updated:
            posts.insert(0, post)

        posts.sort(key=lambda p: str(p.get("created_at", "")), reverse=True)
        _atomic_write_json(year_file, posts)
        invalidate_post_cache()

    def delete_post(self, post_id: str, year: int) -> bool:
        year_file = self.get_year_file_path(year)
        posts = self.load_year_posts(year)
        remaining = [p for p in posts if p.get("id") != post_id]
        if len(remaining) == len(posts):
            return False
        _atomic_write_json(year_file, remaining)
        invalidate_post_cache()
        return True

    def increment_views(self, post_id: str, year: int) -> int | None:
        year_file = self.get_year_file_path(year)
        posts = self.load_year_posts(year)
        for idx, item in enumerate(posts):
            if item.get("id") == post_id:
                new_views = int(item.get("views", 0)) + 1
                item["views"] = new_views
                posts[idx] = item
                _atomic_write_json(year_file, posts)
                invalidate_post_cache()
                return new_views
        return None

    def add_comment(self, post_id: str, year: int, comment: dict[str, Any]) -> bool:
        year_file = self.get_year_file_path(year)
        posts = self.load_year_posts(year)
        for idx, item in enumerate(posts):
            if item.get("id") == post_id:
                comments = list(item.get("comments", []))
                comments.append(comment)
                item["comments"] = comments
                posts[idx] = item
                _atomic_write_json(year_file, posts)
                invalidate_post_cache()
                return True
        return False

    def delete_comment(self, post_id: str, year: int, comment_id: str) -> bool:
        year_file = self.get_year_file_path(year)
        posts = self.load_year_posts(year)
        for idx, item in enumerate(posts):
            if item.get("id") == post_id:
                comments = list(item.get("comments", []))
                filtered = [c for c in comments if c.get("id") != comment_id]
                if len(filtered) == len(comments):
                    return False
                item["comments"] = filtered
                posts[idx] = item
                _atomic_write_json(year_file, posts)
                invalidate_post_cache()
                return True
        return False

    def load_users(self) -> dict[str, dict[str, Any]]:
        data = _read_json_safe(self.users_file, default={})
        return data if isinstance(data, dict) else {}

    def save_users(self, users: dict[str, dict[str, Any]]) -> None:
        _atomic_write_json(self.users_file, users)


class GitHubJSONStorage(BaseBlogStorage):
    """
    GitHub REST API 기반 연도별 JSON 영구 저장소 구현체.
    - 기본적으로 `blog-data` 전용 브랜치에 커밋하므로 `main` 브랜치 재배포를 유발하지 않습니다.
    - 로컬 `YearlyJSONStorage`에도 미러링하여 빠른 로컬 폴백을 함께 유지합니다.
    """

    API_ROOT = "https://api.github.com"

    def __init__(
        self,
        token: str,
        repo: str,
        branch: str = "blog-data",
        base_path: str = "data",
        session: requests.Session | None = None,
        local_mirror: YearlyJSONStorage | None = None,
    ) -> None:
        self.token = token.strip()
        self.repo = repo.strip().strip("/")
        self.branch = (branch or "blog-data").strip()
        self.base_path = (base_path or "data").strip("/")
        self._branch_ready = False
        self.local_mirror = local_mirror or YearlyJSONStorage()
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )

    @property
    def storage_mode_label(self) -> str:
        return f"GitHub 영구 저장소 (`{self.repo}` @ `{self.branch}`)"

    @property
    def is_persistent(self) -> bool:
        return True

    def _repo_path(self, rel_path: str) -> str:
        clean_rel = rel_path.lstrip("/")
        return f"{self.base_path}/{clean_rel}" if self.base_path else clean_rel

    def _ensure_branch_exists(self) -> None:
        if self._branch_ready:
            return
        ref_url = f"{self.API_ROOT}/repos/{self.repo}/git/ref/heads/{self.branch}"
        resp = self.session.get(ref_url, timeout=10)
        if resp.status_code == 200:
            self._branch_ready = True
            return
        if resp.status_code != 404:
            raise StorageWriteError(
                f"GitHub 브랜치 확인 실패 ({resp.status_code}): {resp.text[:200]}"
            )

        repo_resp = self.session.get(f"{self.API_ROOT}/repos/{self.repo}", timeout=10)
        if repo_resp.status_code != 200:
            raise StorageWriteError(
                f"GitHub 저장소 조회 실패 ({repo_resp.status_code}): {repo_resp.text[:200]}"
            )
        default_branch = repo_resp.json().get("default_branch", "main")
        base_ref_resp = self.session.get(
            f"{self.API_ROOT}/repos/{self.repo}/git/ref/heads/{default_branch}",
            timeout=10,
        )
        if base_ref_resp.status_code != 200:
            raise StorageWriteError(
                f"기본 브랜치({default_branch}) 커밋을 찾을 수 없습니다. 저장소에 최소 1개의 초기 커밋이 필요합니다."
            )
        base_sha = base_ref_resp.json()["object"]["sha"]
        create_resp = self.session.post(
            f"{self.API_ROOT}/repos/{self.repo}/git/refs",
            json={"ref": f"refs/heads/{self.branch}", "sha": base_sha},
            timeout=10,
        )
        if create_resp.status_code in (201, 422):
            self._branch_ready = True
            return
        raise StorageWriteError(
            f"GitHub 데이터 브랜치({self.branch}) 생성 실패 ({create_resp.status_code}): {create_resp.text[:200]}"
        )

    def _list_remote_dir(self, rel_dir: str = "") -> list[dict[str, Any]]:
        full_dir = self._repo_path(rel_dir) if rel_dir else self.base_path
        url = f"{self.API_ROOT}/repos/{self.repo}/contents/{full_dir}"
        resp = self.session.get(url, params={"ref": self.branch}, timeout=15)
        if resp.status_code == 404:
            return []
        if resp.status_code >= 400:
            raise StorageWriteError(
                f"GitHub 디렉터리 조회 실패 ({resp.status_code}): {resp.text[:200]}"
            )
        payload = resp.json()
        return payload if isinstance(payload, list) else []

    def _list_remote_files(self) -> list[dict[str, Any]]:
        return self._list_remote_dir("")

    def _get_blob_text(self, sha: str) -> str:
        """GitHub Git Blobs API를 통해 1MB 초과 파일도 CDN 캐시 없이 실시간(최대 100MB)으로 읽습니다."""
        blob_url = f"{self.API_ROOT}/repos/{self.repo}/git/blobs/{sha}"
        resp = self.session.get(blob_url, timeout=30)
        if resp.status_code >= 400:
            raise StorageWriteError(
                f"GitHub Blob 읽기 실패 ({resp.status_code}): {resp.text[:200]}"
            )
        blob_data = resp.json()
        encoding = blob_data.get("encoding")
        raw_content = blob_data.get("content", "")
        if encoding == "base64":
            return base64.b64decode(raw_content).decode("utf-8")
        raise StorageWriteError(f"지원되지 않는 GitHub Blob 인코딩입니다: {encoding}")

    def _get_remote_sha(self, rel_path: str) -> str | None:
        """파일 본문을 내려받지 않고도 1MB 이상/미만 파일의 최신 Git SHA를 안전하게 조회합니다."""
        clean_rel = rel_path.strip("/")
        if "/" in clean_rel:
            parent_rel, filename = clean_rel.rsplit("/", 1)
        else:
            parent_rel, filename = "", clean_rel
        for item in self._list_remote_dir(parent_rel):
            if str(item.get("name", "")) == filename:
                return item.get("sha")
        return None

    def _get_remote_file(self, rel_path: str) -> tuple[str | None, str | None]:
        """GitHub Contents API로 파일을 읽고, 1MB 초과 시 Git Blobs API로 실시간 조회합니다."""
        full_path = self._repo_path(rel_path)
        url = f"{self.API_ROOT}/repos/{self.repo}/contents/{full_path}"
        resp = self.session.get(url, params={"ref": self.branch}, timeout=15)
        if resp.status_code == 404:
            return None, None
        if resp.status_code == 403 and "too_large" in resp.text.lower():
            sha = self._get_remote_sha(rel_path)
            if not sha:
                return None, None
            return self._get_blob_text(sha), sha
        if resp.status_code >= 400:
            raise StorageWriteError(
                f"GitHub 파일 읽기 실패 ({resp.status_code}): {resp.text[:200]}"
            )

        data = resp.json()
        sha = data.get("sha")
        raw_content = data.get("content")
        if raw_content and data.get("encoding") == "base64":
            text = base64.b64decode(raw_content).decode("utf-8")
            return text, sha
        if not sha:
            raise StorageWriteError(f"GitHub 파일 SHA를 확인할 수 없습니다: {full_path}")
        return self._get_blob_text(sha), sha

    def _get_remote_json(self, rel_path: str, default: Any, strict: bool = False) -> Any:
        text, _ = self._get_remote_file(rel_path)
        if text is None:
            return default
        if not text.strip():
            if strict:
                raise StorageWriteError(f"비어 있는 원격 JSON 파일입니다: {rel_path}")
            return default
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            if strict:
                raise StorageWriteError(f"원격 JSON 파싱 실패 ({rel_path}): {exc}") from exc
            return default

    def _put_remote_json(self, rel_path: str, payload: Any, message: str) -> None:
        self._ensure_branch_exists()
        full_path = self._repo_path(rel_path)
        url = f"{self.API_ROOT}/repos/{self.repo}/contents/{full_path}"
        encoded = base64.b64encode(
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        ).decode("ascii")

        for attempt in range(3):
            sha = self._get_remote_sha(rel_path)
            body: dict[str, Any] = {
                "message": message,
                "content": encoded,
                "branch": self.branch,
            }
            if sha:
                body["sha"] = sha
            resp = self.session.put(url, json=body, timeout=30)
            if resp.status_code in (200, 201):
                return
            if resp.status_code == 409 and attempt < 2:
                continue
            raise StorageWriteError(
                f"GitHub 커밋 저장 실패 ({resp.status_code}): {resp.text[:200]}"
            )

    def _delete_remote_file(self, rel_path: str, message: str) -> bool:
        self._ensure_branch_exists()
        full_path = self._repo_path(rel_path)
        url = f"{self.API_ROOT}/repos/{self.repo}/contents/{full_path}"
        for attempt in range(3):
            sha = self._get_remote_sha(rel_path)
            if not sha:
                return False
            resp = self.session.delete(
                url,
                json={"message": message, "sha": sha, "branch": self.branch},
                timeout=30,
            )
            if resp.status_code in (200, 204):
                return True
            if resp.status_code == 404:
                return False
            if resp.status_code == 409 and attempt < 2:
                continue
            raise StorageWriteError(
                f"GitHub 파일 삭제 실패 ({resp.status_code}): {resp.text[:200]}"
            )
        return False

    def _year_filename(self, year: int) -> str:
        return f"{POST_FILE_PREFIX}{year}.json"

    def _post_rel_path(self, year: int, post_id: str) -> str:
        return f"posts/{year}/{post_id}.json"

    def _list_remote_post_files(self) -> list[tuple[int, str, str]]:
        """`posts/{YYYY}/{post_id}.json` 개별 게시글 파일 목록을 반환합니다."""
        year_dirs = self._list_remote_dir("posts")
        results: list[tuple[int, str, str]] = []
        for ydir in year_dirs:
            yname = str(ydir.get("name", ""))
            if ydir.get("type") == "dir" and yname.isdigit():
                year_val = int(yname)
                for pitem in self._list_remote_dir(f"posts/{yname}"):
                    pname = str(pitem.get("name", ""))
                    if pname.endswith(".json"):
                        post_id = pname[:-5]
                        results.append((year_val, post_id, f"posts/{yname}/{pname}"))
        return results

    def _load_deleted_ids(self) -> set[str]:
        data = self._get_remote_json("deleted_ids.json", default=[], strict=True)
        return {str(x) for x in data} if isinstance(data, list) else set()

    def _save_deleted_ids(self, deleted_ids: set[str]) -> None:
        self._put_remote_json(
            "deleted_ids.json",
            sorted(deleted_ids),
            "Jake's Blog: Update deleted_ids.json",
        )

    def _load_all_merged_posts_remote(self) -> list[tuple[dict[str, Any], str]]:
        """기존 레거시(`JakeBlog_YYYY.json`)와 개별 파일(`posts/YYYY/*.json`)을 안전하게 병합합니다."""
        deleted_ids = self._load_deleted_ids()
        merged: dict[str, tuple[dict[str, Any], str]] = {}

        # 1) 기존 대용량 레거시 연도별 파일 읽기 (Git Blobs API 지원)
        for it in self._list_remote_files():
            name = str(it.get("name", ""))
            if name.startswith(POST_FILE_PREFIX) and name.endswith(".json"):
                records = self._get_remote_json(name, default=[], strict=True)
                if isinstance(records, list):
                    for item in _normalize_post_list(records):
                        pid = item["id"]
                        if pid not in deleted_ids:
                            merged[pid] = (item, "legacy_year")

        # 2) 개별 게시글 파일 읽기 (개별 파일이 레거시보다 우선)
        for _, _, rel_path in self._list_remote_post_files():
            post = self._get_remote_json(rel_path, default=None, strict=True)
            if isinstance(post, dict) and post.get("id"):
                norm_list = _normalize_post_list([post])
                if norm_list:
                    norm_post = norm_list[0]
                    pid = norm_post["id"]
                    if pid not in deleted_ids:
                        merged[pid] = (norm_post, "post_file")

        combined = list(merged.values())
        combined.sort(key=lambda pair: str(pair[0].get("created_at", "")), reverse=True)
        return combined

    def rebuild_index(self, persist: bool = True) -> list[dict[str, Any]]:
        """모든 개별/레거시 게시글을 스캔해 경량 `index.json`을 재구축합니다."""
        merged = self._load_all_merged_posts_remote()
        summaries = [_make_post_summary(post, storage_kind=kind) for post, kind in merged]
        summaries = _normalize_summary_list(summaries)
        if persist and (summaries or self._get_remote_sha("index.json") is not None):
            self._put_remote_json("index.json", summaries, "Jake's Blog: Rebuild post index")
        return summaries

    def _fetch_post_summaries_remote(self) -> list[dict[str, Any]]:
        index_data = self._get_remote_json("index.json", default=None, strict=True)
        if isinstance(index_data, list):
            return _normalize_summary_list(index_data)
        return self.rebuild_index(persist=True)

    def load_post_summaries(self) -> list[dict[str, Any]]:
        cached = _cached_load_github_summaries(self, self.repo, self.branch, self.base_path)
        return [dict(item) for item in cached]

    def list_storage_files(self) -> list[str]:
        try:
            items = self._list_remote_files()
        except StorageWriteError:
            return self.local_mirror.list_storage_files()
        names = [
            str(it.get("name", ""))
            for it in items
            if str(it.get("name", "")) == "index.json"
            or str(it.get("name", "")) == "posts"
            or (
                str(it.get("name", "")).startswith(POST_FILE_PREFIX)
                and str(it.get("name", "")).endswith(".json")
            )
        ]
        display = []
        if "posts" in names:
            display.append("posts/ (개별 분할)")
        if "index.json" in names:
            display.append("index.json")
        legacy = sorted(
            [n for n in names if n.startswith(POST_FILE_PREFIX)],
            reverse=True,
        )
        display.extend(legacy)
        return display

    def has_any_post_data(self) -> bool:
        items = self._list_remote_files()
        for it in items:
            name = str(it.get("name", ""))
            if name.startswith(POST_FILE_PREFIX) and name.endswith(".json"):
                return True
        if any(str(it.get("name", "")) == "posts" for it in items):
            if self._list_remote_post_files():
                return True
        index_data = self._get_remote_json("index.json", default=None, strict=True)
        return isinstance(index_data, list) and len(index_data) > 0

    def _fetch_all_posts_remote(self) -> list[dict[str, Any]]:
        return [post for post, _ in self._load_all_merged_posts_remote()]

    def load_all_posts(self) -> list[dict[str, Any]]:
        cached = _cached_load_github_posts(self, self.repo, self.branch, self.base_path)
        return [dict(item) for item in cached]

    def _load_year_posts_remote(self, year: int) -> list[dict[str, Any]]:
        data = self._get_remote_json(self._year_filename(year), default=[], strict=True)
        return data if isinstance(data, list) else []

    def get_post_by_id(self, post_id: str, year: int | None = None) -> dict[str, Any] | None:
        if not post_id:
            return None
        deleted_ids = self._load_deleted_ids()
        if post_id in deleted_ids:
            return None

        target_year = year
        if target_year is None:
            for item in self.load_post_summaries():
                if item.get("id") == post_id:
                    target_year = int(item.get("year"))
                    break
        if target_year is None:
            m = re.match(r"^post_(\d{4})", post_id)
            if m:
                target_year = int(m.group(1))

        candidate_years: list[int] = []
        if target_year is not None:
            candidate_years.append(target_year)
        else:
            for ydir in self._list_remote_dir("posts"):
                if str(ydir.get("name", "")).isdigit():
                    candidate_years.append(int(ydir["name"]))
            for it in self._list_remote_files():
                name = str(it.get("name", ""))
                m_file = re.match(rf"^{re.escape(POST_FILE_PREFIX)}(\d{{4}})\.json$", name)
                if m_file:
                    y_val = int(m_file.group(1))
                    if y_val not in candidate_years:
                        candidate_years.append(y_val)
            candidate_years.sort(reverse=True)

        # 1) 개별 게시글 파일에서 실시간(노캐시) 즉시 조회
        for cand_year in candidate_years:
            post_obj = self._get_remote_json(
                self._post_rel_path(cand_year, post_id),
                default=None,
                strict=True,
            )
            if isinstance(post_obj, dict) and post_obj.get("id") == post_id:
                norm = _normalize_post_list([post_obj])
                if norm:
                    return norm[0]

        # 2) 기존 레거시 JakeBlog_YYYY.json에서 폴백 조회 (Git Blobs API 지원)
        for cand_year in candidate_years:
            legacy_posts = self._load_year_posts_remote(cand_year)
            for item in _normalize_post_list(legacy_posts):
                if item.get("id") == post_id:
                    return item

        return None

    def _upsert_index_entry(self, post: dict[str, Any], storage_kind: str = "post_file") -> None:
        index_data = self._get_remote_json("index.json", default=None, strict=True)
        if not isinstance(index_data, list):
            summaries = self.rebuild_index(persist=False)
        else:
            summaries = _normalize_summary_list(index_data)

        new_summary = _make_post_summary(post, storage_kind=storage_kind)
        updated = False
        for idx, existing in enumerate(summaries):
            if existing.get("id") == post.get("id"):
                summaries[idx] = new_summary
                updated = True
                break
        if not updated:
            summaries.insert(0, new_summary)
        summaries = _normalize_summary_list(summaries)
        self._put_remote_json(
            "index.json",
            summaries,
            f"Jake's Blog: Update index for {post.get('id')}",
        )

    def _remove_index_entry(self, post_id: str) -> None:
        index_data = self._get_remote_json("index.json", default=None, strict=True)
        if not isinstance(index_data, list):
            return
        remaining = [item for item in index_data if isinstance(item, dict) and item.get("id") != post_id]
        if len(remaining) != len(index_data):
            self._put_remote_json(
                "index.json",
                _normalize_summary_list(remaining),
                f"Jake's Blog: Remove {post_id} from index",
            )

    def save_post(self, post: dict[str, Any]) -> None:
        year = extract_post_year(post)
        post["year"] = year
        raw_cat = post.get("category")
        post["category"] = LEGACY_CATEGORY_MAP.get(raw_cat, raw_cat)
        post_id = str(post["id"])

        # 1) 개별 게시글 파일(posts/YYYY/<post_id>.json)에 저장 (대용량 레거시 파일 미접촉)
        self._put_remote_json(
            self._post_rel_path(year, post_id),
            post,
            f"Jake's Blog: Save post {post_id} ({year})",
        )

        # 2) 혹시 삭제 목록에 남아 있던 ID면 제거
        deleted_ids = self._load_deleted_ids()
        if post_id in deleted_ids:
            deleted_ids.discard(post_id)
            self._save_deleted_ids(deleted_ids)

        # 3) 경량 인덱스(index.json) 실시간 업데이트
        self._upsert_index_entry(post, storage_kind="post_file")

        try:
            self.local_mirror.save_post(post)
        except OSError:
            pass
        invalidate_post_cache()

    def delete_post(self, post_id: str, year: int) -> bool:
        deleted_individual = self._delete_remote_file(
            self._post_rel_path(year, post_id),
            f"Jake's Blog: Delete post {post_id} ({year})",
        )

        # 레거시 연도 파일이 존재하면 큰 파일을 재작성하지 않고 tombstone(deleted_ids.json) 기록
        has_legacy_year = self._get_remote_sha(self._year_filename(year)) is not None
        deleted_legacy = False
        if has_legacy_year:
            deleted_ids = self._load_deleted_ids()
            if post_id not in deleted_ids:
                deleted_ids.add(post_id)
                self._save_deleted_ids(deleted_ids)
                deleted_legacy = True

        self._remove_index_entry(post_id)

        try:
            self.local_mirror.delete_post(post_id, year)
        except OSError:
            pass
        invalidate_post_cache()
        return deleted_individual or deleted_legacy

    def increment_views(self, post_id: str, year: int) -> int | None:
        post = self.get_post_by_id(post_id, year=year)
        if not post:
            return None
        new_views = int(post.get("views", 0)) + 1
        post["views"] = new_views
        self.save_post(post)
        return new_views

    def add_comment(self, post_id: str, year: int, comment: dict[str, Any]) -> bool:
        post = self.get_post_by_id(post_id, year=year)
        if not post:
            return False
        comments = list(post.get("comments", []))
        comments.append(comment)
        post["comments"] = comments
        self.save_post(post)
        return True

    def delete_comment(self, post_id: str, year: int, comment_id: str) -> bool:
        post = self.get_post_by_id(post_id, year=year)
        if not post:
            return False
        comments = list(post.get("comments", []))
        filtered = [c for c in comments if c.get("id") != comment_id]
        if len(filtered) == len(comments):
            return False
        post["comments"] = filtered
        self.save_post(post)
        return True

    def load_users(self) -> dict[str, dict[str, Any]]:
        data = self._get_remote_json("users.json", default={}, strict=True)
        return data if isinstance(data, dict) else {}

    def save_users(self, users: dict[str, dict[str, Any]]) -> None:
        self._put_remote_json("users.json", users, "Jake's Blog: Update users.json")
        try:
            self.local_mirror.save_users(users)
        except OSError:
            pass


class SupabaseStorage(BaseBlogStorage):
    """Supabase REST API 기반 영구 데이터베이스 저장소 구현체."""

    def __init__(self, url: str, key: str, session: requests.Session | None = None) -> None:
        self.url = url.strip().rstrip("/")
        self.key = key.strip()
        self.session = session or requests.Session()
        self.session.headers.update(
            {
                "apikey": self.key,
                "Authorization": f"Bearer {self.key}",
                "Content-Type": "application/json",
                "Prefer": "resolution=merge-duplicates,return=representation",
            }
        )

    @property
    def storage_mode_label(self) -> str:
        return "Supabase 영구 DB (`jakes_blog_posts`)"

    @property
    def is_persistent(self) -> bool:
        return True

    def _endpoint(self, table: str) -> str:
        return f"{self.url}/rest/v1/{table}"

    def list_storage_files(self) -> list[str]:
        posts = self.load_all_posts()
        years = sorted({extract_post_year(p) for p in posts}, reverse=True)
        return [f"Supabase({y})" for y in years]

    def has_any_post_data(self) -> bool:
        resp = self.session.get(
            self._endpoint("jakes_blog_posts"),
            params={"select": "id", "limit": "1"},
            timeout=10,
        )
        if resp.status_code >= 400:
            raise StorageWriteError(f"Supabase 조회 실패 ({resp.status_code}): {resp.text[:200]}")
        return bool(resp.json())

    def _fetch_all_posts_remote(self) -> list[dict[str, Any]]:
        resp = self.session.get(
            self._endpoint("jakes_blog_posts"),
            params={"select": "payload", "order": "created_at.desc"},
            timeout=12,
        )
        if resp.status_code >= 400:
            raise StorageWriteError(f"Supabase 로드 실패 ({resp.status_code}): {resp.text[:200]}")
        rows = resp.json()
        records = [r["payload"] for r in rows if isinstance(r, dict) and isinstance(r.get("payload"), dict)]
        return _normalize_post_list(records)

    def load_all_posts(self) -> list[dict[str, Any]]:
        cached = _cached_load_supabase_posts(self, self.url)
        return [dict(item) for item in cached]

    def save_post(self, post: dict[str, Any]) -> None:
        year = extract_post_year(post)
        post["year"] = year
        row = {
            "id": post["id"],
            "year": year,
            "created_at": str(post.get("created_at", "")),
            "payload": post,
        }
        resp = self.session.post(self._endpoint("jakes_blog_posts"), json=row, timeout=12)
        if resp.status_code >= 400:
            raise StorageWriteError(f"Supabase 저장 실패 ({resp.status_code}): {resp.text[:200]}")
        invalidate_post_cache()

    def delete_post(self, post_id: str, year: int) -> bool:
        _ = year
        resp = self.session.delete(
            self._endpoint("jakes_blog_posts"),
            params={"id": f"eq.{post_id}"},
            timeout=10,
        )
        if resp.status_code >= 400:
            raise StorageWriteError(f"Supabase 삭제 실패 ({resp.status_code}): {resp.text[:200]}")
        invalidate_post_cache()
        return bool(resp.json())

    def increment_views(self, post_id: str, year: int) -> int | None:
        _ = year
        post = self.get_post_by_id(post_id)
        if not post:
            return None
        new_views = int(post.get("views", 0)) + 1
        post["views"] = new_views
        self.save_post(post)
        return new_views

    def add_comment(self, post_id: str, year: int, comment: dict[str, Any]) -> bool:
        _ = year
        post = self.get_post_by_id(post_id)
        if not post:
            return False
        comments = list(post.get("comments", []))
        comments.append(comment)
        post["comments"] = comments
        self.save_post(post)
        return True

    def delete_comment(self, post_id: str, year: int, comment_id: str) -> bool:
        _ = year
        post = self.get_post_by_id(post_id)
        if not post:
            return False
        comments = list(post.get("comments", []))
        filtered = [c for c in comments if c.get("id") != comment_id]
        if len(filtered) == len(comments):
            return False
        post["comments"] = filtered
        self.save_post(post)
        return True

    def load_users(self) -> dict[str, dict[str, Any]]:
        resp = self.session.get(
            self._endpoint("jakes_blog_users"),
            params={"select": "username,payload"},
            timeout=10,
        )
        if resp.status_code >= 400:
            raise StorageWriteError(f"Supabase 사용자 조회 실패 ({resp.status_code}): {resp.text[:200]}")
        rows = resp.json()
        return {
            str(r["username"]): r["payload"]
            for r in rows
            if isinstance(r, dict) and r.get("username") and isinstance(r.get("payload"), dict)
        }

    def save_users(self, users: dict[str, dict[str, Any]]) -> None:
        rows = [{"username": uname, "payload": rec} for uname, rec in users.items()]
        if not rows:
            return
        resp = self.session.post(self._endpoint("jakes_blog_users"), json=rows, timeout=12)
        if resp.status_code >= 400:
            raise StorageWriteError(f"Supabase 사용자 저장 실패 ({resp.status_code}): {resp.text[:200]}")


def _read_secret_section(section_name: str) -> dict[str, Any]:
    try:
        if section_name in st.secrets:
            return dict(st.secrets[section_name])
    except Exception:
        pass
    return {}


def create_storage() -> BaseBlogStorage:
    """Secrets 또는 환경변수 설정에 따라 최적의 영구 저장소 백엔드를 자동 선택합니다."""
    gh_sec = _read_secret_section("github")
    gh_token = str(gh_sec.get("token") or os.environ.get("GITHUB_TOKEN", "")).strip()
    gh_repo = str(gh_sec.get("repo") or os.environ.get("GITHUB_REPO", "")).strip()
    if gh_token and gh_repo:
        gh_branch = str(gh_sec.get("branch") or os.environ.get("GITHUB_BRANCH", "blog-data")).strip()
        gh_path = str(gh_sec.get("base_path") or os.environ.get("GITHUB_DATA_PATH", "data")).strip()
        return GitHubJSONStorage(token=gh_token, repo=gh_repo, branch=gh_branch, base_path=gh_path)

    sb_sec = _read_secret_section("supabase")
    sb_url = str(sb_sec.get("url") or os.environ.get("SUPABASE_URL", "")).strip()
    sb_key = str(sb_sec.get("key") or os.environ.get("SUPABASE_KEY", "")).strip()
    if sb_url and sb_key:
        return SupabaseStorage(url=sb_url, key=sb_key)

    return YearlyJSONStorage()


# 전역 스토리지 인스턴스
STORAGE: BaseBlogStorage = create_storage()


# =============================================================================
# 3. 인증, 보안 및 HTML 유틸리티
# =============================================================================


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """PBKDF2-HMAC-SHA256으로 비밀번호를 안전하게 해싱합니다."""
    used_salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        used_salt.encode("utf-8"),
        120_000,
    )
    return dk.hex(), used_salt


def verify_password(password: str, stored_hash: str, salt: str) -> bool:
    """상수 시간 비교로 비밀번호 일치 여부를 검증합니다."""
    computed, _ = hash_password(password, salt=salt)
    return hmac.compare_digest(computed, stored_hash)


def ensure_initial_data(storage: BaseBlogStorage | None = None) -> None:
    """
    초기 실행 시 관리자 계정(admin / jake2026)과 연도별 샘플 게시물
    (JakeBlog_2025.json, JakeBlog_2026.json)이 없으면 자동 생성합니다.
    원격 저장소(GitHub/Supabase) 일시적 통신 오류 시에는 기존 데이터를 덮어쓰지 않습니다.
    """
    active_storage = storage or STORAGE
    if isinstance(active_storage, YearlyJSONStorage):
        active_storage.data_dir.mkdir(parents=True, exist_ok=True)

    try:
        users = active_storage.load_users()
        if DEFAULT_ADMIN_ID not in users:
            pw_hash, salt = hash_password(DEFAULT_ADMIN_PW)
            users[DEFAULT_ADMIN_ID] = {
                "password_hash": pw_hash,
                "salt": salt,
                "role": "admin",
                "created_at": now_kst().strftime("%Y-%m-%d %H:%M:%S"),
            }
            active_storage.save_users(users)

        has_posts = active_storage.has_any_post_data()
    except StorageWriteError as exc:
        st.session_state["storage_init_warning"] = str(exc)
        return

    if not has_posts:
        sample_posts = [
            {
                "id": "post_2025_001",
                "category": "철학",
                "title": "사유의 깊이를 기록하는 아카이브를 시작하며",
                "content_html": (
                    "<h2>기록이 사유를 만든다</h2>"
                    "<p>과거의 생각을 기록으로 남기면, 현재의 나와 대화할 수 있는 소중한 다리가 됩니다.</p>"
                    "<blockquote>좋은 질문 하나가 백 개의 성급한 답보다 낫다.</blockquote>"
                    "<p>이 글은 <strong>2025년 연도별 분할 파일(JakeBlog_2025.json)</strong> 동작 예시입니다.</p>"
                ),
                "author": DEFAULT_ADMIN_ID,
                "created_at": "2025-11-18 10:15:00",
                "updated_at": "2025-11-18 10:15:00",
                "year": 2025,
                "views": 42,
                "attachments": [],
                "comments": [
                    {
                        "id": "cmt_init_1",
                        "author": "방문자",
                        "content": "멋진 블로그 개설을 축하합니다!",
                        "created_at": "2025-11-19 09:00:00",
                    }
                ],
            },
            {
                "id": "post_2026_001",
                "category": "과학",
                "title": "Jake's Blog에 오신 것을 환영합니다 (연도별 JSON & WYSIWYG 안내)",
                "content_html": (
                    "<h2>Jake's Blog 주요 기능 소개</h2>"
                    "<p>이 블로그는 <span style='color:#60a5fa;'><b>Dark Blue 테마</b></span>와 "
                    "<b>연도별 분할 JSON 저장소</b>를 기반으로 동작합니다.</p>"
                    "<table><thead><tr><th>기능</th><th>설명</th></tr></thead>"
                    "<tbody><tr><td>WYSIWYG 에디터</td><td>폰트, 크기, 색상, 표, 이미지 삽입 및 HTML 소스 편집 지원</td></tr>"
                    "<tr><td>연도별 저장</td><td><code>JakeBlog_2025.json</code>, <code>JakeBlog_2026.json</code> 자동 분할</td></tr>"
                    "<tr><td>권한 제어</td><td>작성자 본인만 수정/삭제 가능, 비로그인 방문자도 읽기 및 댓글 작성 가능</td></tr></tbody></table>"
                ),
                "author": DEFAULT_ADMIN_ID,
                "created_at": "2026-03-10 14:30:00",
                "updated_at": "2026-03-10 14:30:00",
                "year": 2026,
                "views": 15,
                "attachments": [],
                "comments": [],
            },
            {
                "id": "post_2026_002",
                "category": "낙서장",
                "title": "자유롭게 생각과 메모를 남기는 공간",
                "content_html": (
                    "<p>우측 상단 <b>회원가입</b>으로 새 계정을 만들거나, "
                    "관리자 계정(<code>admin</code>)으로 로그인해 직접 글을 작성해 보세요.</p>"
                    "<p>비로그인 상태에서도 모든 글을 읽고 아래 댓글란에 의견을 남길 수 있습니다.</p>"
                ),
                "author": DEFAULT_ADMIN_ID,
                "created_at": "2026-06-01 18:20:00",
                "updated_at": "2026-06-01 18:20:00",
                "year": 2026,
                "views": 8,
                "attachments": [],
                "comments": [],
            },
        ]
        for post in sample_posts:
            active_storage.save_post(post)


def register_user(
    username: str, password: str, storage: BaseBlogStorage | None = None
) -> tuple[bool, str]:
    """신규 사용자 계정을 등록합니다."""
    active_storage = storage or STORAGE
    clean_id = username.strip()
    if not clean_id:
        return False, "아이디를 입력해 주세요."
    if not re.match(r"^[A-Za-z0-9_.-]{3,24}$", clean_id):
        return False, "아이디는 3~24자의 영문, 숫자, `_`, `.`, `-`만 사용할 수 있습니다."
    if len(password) < 4:
        return False, "비밀번호는 최소 4자 이상이어야 합니다."

    users = active_storage.load_users()
    if clean_id in users:
        return False, f"'{clean_id}'는 이미 사용 중인 아이디입니다."

    pw_hash, salt = hash_password(password)
    users[clean_id] = {
        "password_hash": pw_hash,
        "salt": salt,
        "role": "user",
        "created_at": now_kst().strftime("%Y-%m-%d %H:%M:%S"),
    }
    active_storage.save_users(users)
    return True, "회원가입이 완료되었습니다! 이제 로그인할 수 있습니다."


def authenticate_user(
    username: str, password: str, storage: BaseBlogStorage | None = None
) -> tuple[bool, str]:
    """아이디와 비밀번호를 확인합니다."""
    active_storage = storage or STORAGE
    clean_id = username.strip()
    users = active_storage.load_users()
    user_record = users.get(clean_id)
    if not user_record:
        return False, "존재하지 않는 아이디입니다."
    if not verify_password(password, user_record["password_hash"], user_record["salt"]):
        return False, "비밀번호가 일치하지 않습니다."
    return True, f"'{clean_id}'님, 환영합니다!"


def change_password(
    username: str,
    current_pw: str,
    new_pw: str,
    storage: BaseBlogStorage | None = None,
) -> tuple[bool, str]:
    """로그인한 사용자의 비밀번호를 변경합니다."""
    active_storage = storage or STORAGE
    users = active_storage.load_users()
    user_record = users.get(username)
    if not user_record:
        return False, "사용자 정보를 찾을 수 없습니다."
    if not verify_password(current_pw, user_record["password_hash"], user_record["salt"]):
        return False, "현재 비밀번호가 올바르지 않습니다."
    if len(new_pw) < 4:
        return False, "새 비밀번호는 최소 4자 이상이어야 합니다."

    new_hash, new_salt = hash_password(new_pw)
    user_record["password_hash"] = new_hash
    user_record["salt"] = new_salt
    user_record["updated_at"] = now_kst().strftime("%Y-%m-%d %H:%M:%S")
    users[username] = user_record
    active_storage.save_users(users)
    return True, "비밀번호가 성공적으로 변경되었습니다."


def can_edit_post(current_user: str | None, post: dict[str, Any]) -> bool:
    """현재 로그인 사용자와 게시글 작성자 ID가 일치할 때만 수정/삭제 권한을 부여합니다."""
    return bool(current_user and current_user == post.get("author"))


def sanitize_html(raw_html: str) -> str:
    """
    WYSIWYG 서식(폰트, 크기, 색상, 표, 이미지, 링크)은 유지하되
    XSS 위험 태그/속성 및 MS 워드(<o:p></o:p>, MsoNormal, mso-* 스타일, XML 네임스페이스 태그)를 제거합니다.
    """
    if not raw_html:
        return ""
    cleaned = raw_html
    # MS Office 조건부 주석 및 일반 HTML 주석 제거
    cleaned = re.sub(r"<!--\[if[\s\S]*?endif\]-->", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<!--[\s\S]*?-->", "", cleaned)
    # 위험 태그 및 MS Word 메타/XML 블록 제거
    cleaned = re.sub(
        r"<\s*(script|iframe|object|embed|form|xml|style|head|title)[^>]*>.*?<\s*/\s*\1\s*>",
        "",
        cleaned,
        flags=re.IGNORECASE | re.DOTALL,
    )
    cleaned = re.sub(
        r"<\s*(script|iframe|object|embed|form|xml|style|head|title|meta|link)[^>]*/?\s*>",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # MS Office XML 네임스페이스 태그(<o:p></o:p>, <w:...>, <m:...>, <v:...>, <st1:...>) 제거
    cleaned = re.sub(
        r"<\s*/?\s*[a-zA-Z][a-zA-Z0-9_-]*:[a-zA-Z0-9_-]+[^>]*>",
        "",
        cleaned,
    )
    # 과거 저장 과정에서 이스케이프된 Office 태그(&lt;o:p&gt;&lt;/o:p&gt;)도 함께 제거
    cleaned = re.sub(
        r"&lt;\s*/?\s*(?:o|w|m|v|st1):[a-zA-Z0-9_-]+[^&]*?&gt;",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Mso 클래스 및 mso-* 인라인 스타일 정리
    cleaned = re.sub(
        r"""\s+class\s*=\s*(?:"Mso[^"]*"|'Mso[^']*')""",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"mso-[a-z0-9-]+\s*:[^;\"']*;?",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"""(href|src)\s*=\s*(["'])\s*javascript:[^"']*\2""",
        r'\1=\2#\2',
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned


def strip_html(raw_html: str) -> str:
    """검색 인덱스/요약 추출을 위해 HTML 태그를 제거한 순수 텍스트를 반환합니다."""
    text = re.sub(r"<[^>]+>", " ", raw_html or "")
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def format_file_size(num_bytes: int) -> str:
    """바이트 단위 파일 크기를 읽기 쉬운 문자열로 변환합니다."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


# =============================================================================
# 4. JakeBlog.html 양방향 커스텀 컴포넌트 로더
# =============================================================================


@st.cache_resource(show_spinner=False)
def get_editor_component():
    """
    `JakeBlog.html` 파일을 임시 컴포넌트 디렉터리에 `index.html`로 배치한 뒤
    Streamlit Bidirectional Component로 등록하여 반환합니다.
    (프로젝트 루트에 index.html을 추가하지 않기 위해 임시 디렉터리 사용)
    """
    comp_dir = Path(tempfile.gettempdir()) / "jakes_blog_wysiwyg_component"
    comp_dir.mkdir(parents=True, exist_ok=True)
    target_index = comp_dir / "index.html"

    html_source = (
        EDITOR_HTML_PATH.read_text(encoding="utf-8")
        if EDITOR_HTML_PATH.exists()
        else "<html><body><p>JakeBlog.html 파일을 찾을 수 없습니다.</p></body></html>"
    )
    if not target_index.exists() or target_index.read_text(encoding="utf-8") != html_source:
        target_index.write_text(html_source, encoding="utf-8")

    return components.declare_component("jake_blog_editor", path=str(comp_dir))


def render_rich_editor(initial_html: str, editor_id: str) -> str:
    """JakeBlog.html 에디터를 렌더링하고 실시간 동기화된 HTML 문자열을 반환합니다."""
    editor_fn = get_editor_component()
    result = editor_fn(
        initial_html=initial_html,
        editor_id=editor_id,
        placeholder="여기에 블로그 내용을 작성하세요...",
        key=f"wysiwyg_{editor_id}",
        default=initial_html,
    )
    return result if isinstance(result, str) else initial_html


# =============================================================================
# 5. Dark Blue / White 커스텀 CSS 테마
# =============================================================================


def inject_custom_css() -> None:
    """어두운 다크 블루(Dark Blue) 배경과 고대비 텍스트 스타일을 적용합니다."""
    st.markdown(
        """
        <style>
        /* =====================================================================
           1. 전체 페이지 배경 및 상단 헤더 여백 (에러 1: 헤더 짤림 방지)
           ===================================================================== */
        html, body, [data-testid="stAppViewContainer"], .stApp {
            background: linear-gradient(180deg, #061224 0%, #0a1c38 50%, #0d2345 100%) !important;
            color: #ffffff !important;
        }

        [data-testid="stHeader"] {
            background-color: rgba(6, 18, 36, 0.92) !important;
            border-bottom: 1px solid #1b3b6f;
        }

        [data-testid="stHeader"] button,
        [data-testid="stHeader"] svg {
            color: #dbeafe !important;
            fill: #dbeafe !important;
        }

        /* stHeader(높이 ~60px) 아래로 본문 콘텐츠가 가려지지 않도록 충분한 상단 패딩 확보 */
        [data-testid="stMainBlockContainer"],
        .block-container {
            padding-top: 4.8rem !important;
            padding-bottom: 3rem !important;
            max-width: 1240px !important;
        }

        /* 일반 텍스트 요소 가독성 보장 */
        h1, h2, h3, h4, h5, h6, p, span, label, li, div {
            color: #ffffff;
        }

        .stCaption, [data-testid="stCaptionContainer"] p {
            color: #bfdbfe !important;
        }

        /* =====================================================================
           2. 다이얼로그 모달 (에러 2: 흰색 배경 + Dark Blue 글자)
           Streamlit 버전에 따라 div[role="dialog"] 또는 section[role="dialog"] 사용
           ===================================================================== */
        [data-testid="stDialog"] [role="dialog"],
        [role="dialog"],
        section[role="dialog"],
        div[role="dialog"] {
            background-color: #ffffff !important;
            border: 2px solid #2563eb !important;
            border-radius: 12px !important;
            color: #0a1f44 !important;
        }

        [data-testid="stDialog"] [role="dialog"] h1,
        [data-testid="stDialog"] [role="dialog"] h2,
        [data-testid="stDialog"] [role="dialog"] h3,
        [data-testid="stDialog"] [role="dialog"] h4,
        [data-testid="stDialog"] [role="dialog"] p,
        [data-testid="stDialog"] [role="dialog"] span,
        [data-testid="stDialog"] [role="dialog"] label,
        [data-testid="stDialog"] [role="dialog"] div,
        [data-testid="stDialog"] [role="dialog"] code,
        [role="dialog"] h1,
        [role="dialog"] h2,
        [role="dialog"] h3,
        [role="dialog"] h4,
        [role="dialog"] p,
        [role="dialog"] span,
        [role="dialog"] label,
        [role="dialog"] div,
        [role="dialog"] code,
        [data-testid="stDialog"] [data-testid="stCaptionContainer"] p {
            color: #0a1f44 !important;
        }

        [data-testid="stDialog"] button[aria-label="Close"],
        [data-testid="stDialog"] button[aria-label="Close"] svg,
        [role="dialog"] button[aria-label="Close"],
        [role="dialog"] button[aria-label="Close"] svg {
            color: #0a1f44 !important;
            fill: #0a1f44 !important;
        }

        /* =====================================================================
           3. 모든 텍스트 입력창 / Textarea / Selectbox (에러 3, 4, 6)
              배경색: 흰색(#ffffff) / 글자색: Dark Blue(#0a1f44)
           ===================================================================== */
        [data-testid="stTextInputRootElement"],
        [data-testid="stTextAreaRootElement"],
        [data-testid="stNumberInputContainer"],
        [data-testid="stSelectbox"] div[role="group"],
        [data-testid="stSelectbox"] div[data-baseweb="select"] > div,
        div[data-baseweb="input"] > div,
        div[data-baseweb="textarea"] > div,
        div[data-baseweb="select"] > div {
            background-color: #ffffff !important;
            border: 1.5px solid #3b82f6 !important;
            color: #0a1f44 !important;
            border-radius: 8px !important;
        }

        /* 비밀번호 보기 아이콘 근처 내부 이중 테두리 제거 */
        [data-testid="stTextInputRootElement"] div[data-baseweb="base-input"] {
            background-color: #ffffff !important;
            border: none !important;
        }

        [data-testid="stTextInputField"],
        [data-testid="stTextInputRootElement"] input,
        [data-testid="stTextAreaRootElement"] textarea,
        [data-testid="stNumberInputContainer"] input,
        [data-testid="stDialog"] [data-testid="stTextInputField"],
        [data-testid="stDialog"] [data-testid="stTextAreaRootElement"] textarea,
        [data-testid="stDialog"] [data-testid="stNumberInputContainer"] input,
        input[type="text"],
        input[type="password"],
        input[type="number"],
        textarea {
            background-color: #ffffff !important;
            color: #0a1f44 !important;
            -webkit-text-fill-color: #0a1f44 !important;
            caret-color: #0a1f44 !important;
        }

        /* Selectbox 닫힌 상태 텍스트 및 내부 요소 (BaseWeb + React Aria 모두 대응) */
        [data-testid="stSelectbox"] div[data-baseweb="select"] > div *,
        [data-testid="stSelectbox"] div[role="group"] *,
        div[data-baseweb="select"] * {
            color: #0a1f44 !important;
            -webkit-text-fill-color: #0a1f44 !important;
            background-color: transparent !important;
        }

        [data-testid="stSelectbox"] input,
        input[role="combobox"] {
            background-color: transparent !important;
            color: #0a1f44 !important;
            -webkit-text-fill-color: #0a1f44 !important;
            caret-color: #0a1f44 !important;
        }

        [data-testid="stSelectbox"] svg {
            color: #0a1f44 !important;
            fill: #0a1f44 !important;
        }

        /* 비활성화된 입력창(예: 로그인 상태 댓글 작성자명)도 선명한 Dark Blue 유지 */
        input:disabled,
        textarea:disabled,
        [data-testid="stTextInputRootElement"] input:disabled,
        [data-testid="stTextAreaRootElement"] textarea:disabled {
            background-color: #eef4ff !important;
            color: #0a1f44 !important;
            -webkit-text-fill-color: #0a1f44 !important;
            opacity: 0.92 !important;
        }

        input::placeholder,
        textarea::placeholder {
            color: #4a6fa5 !important;
            -webkit-text-fill-color: #4a6fa5 !important;
            opacity: 0.85 !important;
        }

        /* 입력창 내부 아이콘 버튼(비밀번호 보기, 지우기 X, Selectbox 화살표, 숫자 +/-) */
        [data-testid="stTextInputRootElement"] button,
        [data-testid="stSelectbox"] div[role="group"] button,
        [data-testid="stNumberInputContainer"] button {
            background-color: transparent !important;
            border: none !important;
            color: #0a1f44 !important;
        }

        [data-testid="stTextInputRootElement"] button svg,
        [data-testid="stSelectbox"] div[role="group"] button svg,
        [data-testid="stNumberInputContainer"] button svg {
            color: #0a1f44 !important;
            fill: #0a1f44 !important;
        }

        /* Selectbox 드롭다운 팝업 목록 (에러 4: 흰색 배경 + Dark Blue 글자) */
        [role="listbox"],
        div[role="listbox"],
        ul[role="listbox"],
        div[data-baseweb="popover"],
        div[data-baseweb="popover"] > div,
        ul[data-testid="stSelectboxVirtualDropdown"] {
            background-color: #ffffff !important;
            color: #0a1f44 !important;
        }

        [role="listbox"],
        ul[data-testid="stSelectboxVirtualDropdown"] {
            border: 1.5px solid #3b82f6 !important;
            border-radius: 8px !important;
        }

        [role="option"],
        [role="option"] *,
        div[data-baseweb="popover"] li,
        div[data-baseweb="popover"] li *,
        ul[data-testid="stSelectboxVirtualDropdown"] li,
        ul[data-testid="stSelectboxVirtualDropdown"] li * {
            background-color: #ffffff !important;
            color: #0a1f44 !important;
        }

        [role="option"]:hover,
        [role="option"][aria-selected="true"],
        [role="option"][data-focused="true"],
        ul[data-testid="stSelectboxVirtualDropdown"] li:hover,
        ul[data-testid="stSelectboxVirtualDropdown"] li[aria-selected="true"] {
            background-color: #dbeafe !important;
            color: #0a1f44 !important;
        }

        [role="option"]:hover *,
        [role="option"][aria-selected="true"] *,
        [role="option"][data-focused="true"] *,
        ul[data-testid="stSelectboxVirtualDropdown"] li:hover *,
        ul[data-testid="stSelectboxVirtualDropdown"] li[aria-selected="true"] * {
            background-color: transparent !important;
            color: #0a1f44 !important;
        }

        /* =====================================================================
           4. 파일 업로더 및 Upload 버튼 (에러 5)
           ===================================================================== */
        [data-testid="stFileUploader"] section,
        [data-testid="stFileUploaderDropzone"] {
            background-color: #0d2242 !important;
            border: 1.5px dashed #60a5fa !important;
            border-radius: 10px !important;
            color: #ffffff !important;
        }

        [data-testid="stFileUploaderDropzoneInstructions"],
        [data-testid="stFileUploaderDropzoneInstructions"] * {
            color: #dbeafe !important;
        }

        /* Upload 버튼: 흰색 배경 + Dark Blue 텍스트 및 아이콘 */
        [data-testid="stFileUploader"] button,
        [data-testid="stFileUploaderDropzone"] button {
            background-color: #ffffff !important;
            border: 1.5px solid #3b82f6 !important;
            color: #0a1f44 !important;
            border-radius: 8px !important;
            font-weight: 700 !important;
        }

        [data-testid="stFileUploader"] button *,
        [data-testid="stFileUploaderDropzone"] button * {
            color: #0a1f44 !important;
            fill: #0a1f44 !important;
        }

        [data-testid="stFileUploader"] button:hover,
        [data-testid="stFileUploaderDropzone"] button:hover {
            background-color: #dbeafe !important;
            border-color: #2563eb !important;
        }

        /* 업로드 완료된 파일 목록 가독성 */
        [data-testid="stFileUploaderFile"],
        [data-testid="stFileUploaderFile"] *,
        [data-testid="stFileUploaderFileName"] {
            color: #ffffff !important;
        }

        [data-testid="stFileUploaderDeleteBtn"] button {
            background-color: #13315e !important;
            border: 1px solid #3b82f6 !important;
            color: #ffffff !important;
        }

        [data-testid="stFileUploaderDeleteBtn"] button * {
            color: #ffffff !important;
            fill: #ffffff !important;
        }

        /* =====================================================================
           5. 일반 버튼 / Form Submit 버튼 (다이얼로그 내부 포함)
           ===================================================================== */
        div.stButton > button,
        div.stDownloadButton > button,
        div.stLinkButton > a,
        [data-testid="stFormSubmitButton"] > button,
        [data-testid="stDialog"] [role="dialog"] div.stButton > button,
        [data-testid="stDialog"] [role="dialog"] div.stLinkButton > a,
        [data-testid="stDialog"] [role="dialog"] [data-testid="stFormSubmitButton"] > button,
        [role="dialog"] div.stButton > button,
        [role="dialog"] div.stLinkButton > a,
        [role="dialog"] [data-testid="stFormSubmitButton"] > button {
            background-color: #13315e !important;
            color: #ffffff !important;
            border: 1px solid #2c5aa0 !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
            white-space: nowrap !important;
            transition: all 0.15s ease !important;
        }

        div.stButton > button *,
        div.stDownloadButton > button *,
        div.stLinkButton > a *,
        [data-testid="stFormSubmitButton"] > button *,
        [data-testid="stDialog"] [role="dialog"] div.stButton > button *,
        [data-testid="stDialog"] [role="dialog"] div.stLinkButton > a *,
        [data-testid="stDialog"] [role="dialog"] [data-testid="stFormSubmitButton"] > button *,
        [role="dialog"] div.stButton > button *,
        [role="dialog"] div.stLinkButton > a *,
        [role="dialog"] [data-testid="stFormSubmitButton"] > button * {
            color: #ffffff !important;
            fill: #ffffff !important;
        }

        div.stButton > button:hover,
        div.stDownloadButton > button:hover,
        div.stLinkButton > a:hover,
        [data-testid="stFormSubmitButton"] > button:hover,
        [data-testid="stDialog"] [role="dialog"] div.stButton > button:hover,
        [data-testid="stDialog"] [role="dialog"] div.stLinkButton > a:hover,
        [data-testid="stDialog"] [role="dialog"] [data-testid="stFormSubmitButton"] > button:hover,
        [role="dialog"] div.stButton > button:hover,
        [role="dialog"] div.stLinkButton > a:hover,
        [role="dialog"] [data-testid="stFormSubmitButton"] > button:hover {
            background-color: #1d498a !important;
            border-color: #60a5fa !important;
            color: #ffffff !important;
        }

        div.stButton > button[kind="primary"],
        [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"],
        [data-testid="stDialog"] [role="dialog"] div.stButton > button[kind="primary"],
        [data-testid="stDialog"] [role="dialog"] [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"],
        [role="dialog"] div.stButton > button[kind="primary"],
        [role="dialog"] [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"] {
            background-color: #2563eb !important;
            border-color: #60a5fa !important;
            color: #ffffff !important;
        }

        div.stButton > button[kind="primary"]:hover,
        [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"]:hover,
        [data-testid="stDialog"] [role="dialog"] div.stButton > button[kind="primary"]:hover,
        [data-testid="stDialog"] [role="dialog"] [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"]:hover,
        [role="dialog"] div.stButton > button[kind="primary"]:hover,
        [role="dialog"] [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"]:hover {
            background-color: #1d4ed8 !important;
        }

        div.stButton > button:disabled {
            background-color: #0b1b34 !important;
            color: #64748b !important;
            border-color: #1e3557 !important;
            opacity: 0.65 !important;
            cursor: not-allowed !important;
        }

        div.stButton > button:disabled * {
            color: #64748b !important;
        }

        /* Expander 및 알림 배너 가독성 */
        [data-testid="stExpander"] {
            background-color: #0d2242 !important;
            border: 1px solid #23477c !important;
            border-radius: 8px !important;
        }

        [data-testid="stAlert"] *,
        [data-testid="stNotification"] * {
            color: #0a1f44 !important;
        }

        /* =====================================================================
           6. 최상단 좌측 "Jake's Blog" 타이틀 강조 (2배 이상 큰 폰트 + 노란색)
           ===================================================================== */
        .st-key-brand_home_btn button {
            background: linear-gradient(135deg, #0b1f42 0%, #15366c 100%) !important;
            border: 2px solid #facc15 !important;
            border-radius: 10px !important;
            padding: 0.45rem 0.9rem !important;
            min-height: 58px !important;
        }

        .st-key-brand_home_btn button,
        .st-key-brand_home_btn button *,
        .st-key-brand_home_btn button p {
            font-size: 2.15rem !important;
            font-weight: 900 !important;
            color: #facc15 !important;
            fill: #facc15 !important;
            line-height: 1.15 !important;
            letter-spacing: -0.02em !important;
            text-shadow: 0 2px 10px rgba(250, 204, 21, 0.35) !important;
        }

        .st-key-brand_home_btn button:hover {
            background: linear-gradient(135deg, #102a58 0%, #1d498a 100%) !important;
            border-color: #fef08a !important;
        }

        .st-key-brand_home_btn button:hover *,
        .st-key-brand_home_btn button:hover p {
            color: #fef08a !important;
        }

        /* 카테고리 메뉴 11개 버튼("전체" 포함) 한 줄 컴팩트 정렬 */
        [class*="st-key-cat_btn_"] button {
            padding: 0.35rem 0.25rem !important;
            min-height: 38px !important;
        }

        [class*="st-key-cat_btn_"] button p {
            font-size: 0.86rem !important;
            white-space: nowrap !important;
        }

        /* =====================================================================
           7. 게시판 목록 제목 버튼 (연한 파랑 배경 + 연한 노랑 텍스트, 좌측 정렬)
           ===================================================================== */
        [class*="st-key-open_post_"] div.stButton > button,
        div.stButton[class*="st-key-open_post_"] > button {
            background-color: #2359a8 !important;
            border: 1px solid #60a5fa !important;
            border-radius: 8px !important;
            justify-content: flex-start !important;
            text-align: left !important;
            padding: 0.45rem 0.9rem !important;
        }

        [class*="st-key-open_post_"] div.stButton > button > div,
        [class*="st-key-open_post_"] div.stButton > button > div > span,
        [class*="st-key-open_post_"] div.stButton > button [data-testid="stMarkdownContainer"],
        div.stButton[class*="st-key-open_post_"] > button > div,
        div.stButton[class*="st-key-open_post_"] > button > div > span,
        div.stButton[class*="st-key-open_post_"] > button [data-testid="stMarkdownContainer"] {
            width: 100% !important;
            justify-content: flex-start !important;
            text-align: left !important;
        }

        [class*="st-key-open_post_"] div.stButton > button,
        [class*="st-key-open_post_"] div.stButton > button *,
        [class*="st-key-open_post_"] div.stButton > button p,
        div.stButton[class*="st-key-open_post_"] > button,
        div.stButton[class*="st-key-open_post_"] > button *,
        div.stButton[class*="st-key-open_post_"] > button p {
            color: #fef08a !important;
            fill: #fef08a !important;
            white-space: normal !important;
            text-align: left !important;
            font-weight: 600 !important;
        }

        [class*="st-key-open_post_"] div.stButton > button:hover,
        div.stButton[class*="st-key-open_post_"] > button:hover {
            background-color: #2f6fd0 !important;
            border-color: #93c5fd !important;
        }

        [class*="st-key-open_post_"] div.stButton > button:hover,
        [class*="st-key-open_post_"] div.stButton > button:hover *,
        [class*="st-key-open_post_"] div.stButton > button:hover p,
        div.stButton[class*="st-key-open_post_"] > button:hover,
        div.stButton[class*="st-key-open_post_"] > button:hover *,
        div.stButton[class*="st-key-open_post_"] > button:hover p {
            color: #fef9c3 !important;
        }

        /* 커스텀 블로그 UI 카드 및 헤더 */
        .blog-brand {
            font-size: 1.95rem;
            font-weight: 800;
            letter-spacing: -0.02em;
            color: #ffffff;
            text-shadow: 0 2px 10px rgba(37, 99, 235, 0.45);
            margin: 0;
            line-height: 1.2;
        }

        .blog-subtitle {
            font-size: 0.85rem;
            color: #93c5fd;
            margin-top: 2px;
        }

        .category-divider {
            border: none;
            border-top: 1px solid #1e3f72;
            margin: 0.65rem 0 1.1rem 0;
        }

        .list-header-bar {
            display: grid;
            grid-template-columns: 5fr 1.6fr 2fr 1fr;
            gap: 10px;
            padding: 11px 16px;
            background-color: #122d57;
            border: 1px solid #28508c;
            border-radius: 8px;
            font-weight: 700;
            font-size: 0.92rem;
            color: #dbeafe;
            margin-bottom: 8px;
        }

        .post-card {
            background-color: #0d2142;
            border: 1px solid #23477c;
            border-radius: 12px;
            padding: 24px 28px;
            margin-top: 10px;
            margin-bottom: 18px;
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.28);
        }

        .post-badge {
            display: inline-block;
            background-color: #1d4ed8;
            color: #ffffff;
            font-size: 0.78rem;
            font-weight: 700;
            padding: 4px 10px;
            border-radius: 999px;
            margin-bottom: 10px;
        }

        .post-title {
            font-size: 1.75rem;
            font-weight: 800;
            color: #ffffff;
            margin: 4px 0 10px 0;
            line-height: 1.35;
        }

        .post-meta {
            font-size: 0.88rem;
            color: #bfdbfe;
            padding-bottom: 14px;
            margin-bottom: 18px;
            border-bottom: 1px solid #23477c;
        }

        .post-body {
            font-size: 1.02rem;
            line-height: 1.75;
            color: #ffffff;
            word-break: break-word;
        }

        .post-body table {
            width: 100%;
            border-collapse: collapse;
            margin: 14px 0;
            background-color: #091830;
        }

        .post-body th, .post-body td {
            border: 1px solid #2d5898;
            padding: 8px 12px;
            color: #ffffff;
        }

        .post-body th {
            background-color: #153668;
        }

        .post-body blockquote {
            margin: 14px 0;
            padding: 10px 16px;
            border-left: 4px solid #3b82f6;
            background-color: rgba(59, 130, 246, 0.14);
            border-radius: 0 6px 6px 0;
        }

        .post-body img {
            max-width: 100%;
            height: auto;
            border-radius: 8px;
            margin: 10px 0;
            border: 1px solid #28508c;
        }

        .post-body a {
            color: #60a5fa;
        }

        .comment-card {
            background-color: #0b1c38;
            border: 1px solid #214375;
            border-radius: 8px;
            padding: 12px 16px;
            margin-bottom: 10px;
        }

        .comment-header {
            font-size: 0.85rem;
            color: #93c5fd;
            margin-bottom: 6px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


# =============================================================================
# 6. 세션 상태 및 다이얼로그(로그인 / 회원가입 / 비밀번호 변경)
# =============================================================================


def init_session_state() -> None:
    """애플리케이션 전역 세션 상태를 초기화하고 쿼리 파라미터 딥링크를 처리합니다."""
    defaults: dict[str, Any] = {
        "current_user": None,
        "selected_category": ALL_CATEGORY,
        "view": "list",  # "list" | "detail" | "editor"
        "selected_post_id": None,
        "selected_post_year": None,
        "editor_mode": "create",  # "create" | "edit"
        "editor_post_id": None,
        "editor_session_token": str(uuid.uuid4()),
        "search_query": "",
        "search_all_categories": True,
        "year_filter": "전체",
        "last_viewed_post_id": None,
        "confirm_delete_post_id": None,
        "show_copy_box_for": None,
        "storage_init_warning": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val

    # 공유 링크(?post_id=...)로 직접 접속한 경우 해당 게시물로 이동
    qp_post_id = st.query_params.get("post_id")
    if qp_post_id and st.session_state["view"] == "list" and st.session_state["selected_post_id"] != qp_post_id:
        try:
            found = STORAGE.get_post_by_id(qp_post_id)
        except StorageWriteError as exc:
            st.session_state["storage_init_warning"] = str(exc)
            found = None
        if found:
            st.session_state["selected_category"] = found.get("category", CATEGORIES[0])
            st.session_state["selected_post_id"] = found["id"]
            st.session_state["selected_post_year"] = extract_post_year(found)
            st.session_state["view"] = "detail"


def navigate_to_list(clear_search: bool = False, reset_to_all: bool = False) -> None:
    st.session_state["view"] = "list"
    st.session_state["selected_post_id"] = None
    st.session_state["selected_post_year"] = None
    st.session_state["confirm_delete_post_id"] = None
    st.session_state["show_copy_box_for"] = None
    if reset_to_all:
        st.session_state["selected_category"] = ALL_CATEGORY
    if clear_search:
        st.session_state["search_query"] = ""
    if "post_id" in st.query_params:
        del st.query_params["post_id"]


def navigate_to_detail(post: dict[str, Any], count_view: bool = True) -> None:
    post_id = post["id"]
    post_year = extract_post_year(post)
    if count_view and st.session_state.get("last_viewed_post_id") != post_id:
        try:
            STORAGE.increment_views(post_id, post_year)
        except StorageWriteError:
            pass
    st.session_state["last_viewed_post_id"] = post_id

    st.session_state["selected_post_id"] = post_id
    st.session_state["selected_post_year"] = post_year
    st.session_state["selected_category"] = post.get("category", CATEGORIES[0])
    st.session_state["view"] = "detail"
    st.session_state["confirm_delete_post_id"] = None
    st.session_state["show_copy_box_for"] = None
    st.query_params["post_id"] = post_id


def navigate_to_editor(mode: str, post: dict[str, Any] | None = None) -> None:
    st.session_state["view"] = "editor"
    st.session_state["editor_mode"] = mode
    st.session_state["editor_post_id"] = post["id"] if post else None
    st.session_state["editor_session_token"] = str(uuid.uuid4())
    st.session_state["confirm_delete_post_id"] = None


@st.dialog("🔐 로그인")
def open_login_dialog() -> None:
    st.caption("글 작성, 수정, 삭제를 위해 로그인하세요. (초기 관리자: `admin` / `jake2026`)")
    with st.form("login_form"):
        username = st.text_input("아이디", placeholder="예: admin")
        password = st.text_input("비밀번호", type="password", placeholder="비밀번호 입력")
        submitted = st.form_submit_button("로그인", type="primary", use_container_width=True)

    if submitted:
        ok, msg = authenticate_user(username, password)
        if ok:
            st.session_state["current_user"] = username.strip()
            st.success(msg)
            st.rerun()
        else:
            st.error(msg)


@st.dialog("📝 회원가입")
def open_register_dialog() -> None:
    st.caption("새 방문자 계정을 생성하면 블로그 글쓰기와 내 글 관리를 이용할 수 있습니다.")
    with st.form("register_form"):
        new_id = st.text_input("아이디", placeholder="3~24자 영문/숫자/_, ., -")
        new_pw = st.text_input("비밀번호", type="password", placeholder="4자 이상 입력")
        confirm_pw = st.text_input("비밀번호 확인", type="password", placeholder="비밀번호 재입력")
        submitted = st.form_submit_button("계정 생성", type="primary", use_container_width=True)

    if submitted:
        if new_pw != confirm_pw:
            st.error("비밀번호와 비밀번호 확인이 일치하지 않습니다.")
            return
        ok, msg = register_user(new_id, new_pw)
        if ok:
            st.session_state["current_user"] = new_id.strip()
            st.success(msg)
            st.rerun()
        else:
            st.error(msg)


@st.dialog("🔑 비밀번호 변경")
def open_change_password_dialog() -> None:
    user = st.session_state.get("current_user")
    if not user:
        st.warning("로그인 후 이용할 수 있습니다.")
        return

    st.caption(f"현재 로그인 계정: **{user}**")
    with st.form("change_pw_form"):
        current_pw = st.text_input("현재 비밀번호", type="password")
        new_pw = st.text_input("새 비밀번호", type="password", placeholder="4자 이상")
        confirm_pw = st.text_input("새 비밀번호 확인", type="password")
        submitted = st.form_submit_button("비밀번호 변경", type="primary", use_container_width=True)

    if submitted:
        if new_pw != confirm_pw:
            st.error("새 비밀번호가 일치하지 않습니다.")
            return
        ok, msg = change_password(user, current_pw, new_pw)
        if ok:
            st.success(msg)
        else:
            st.error(msg)


# =============================================================================
# 7. UI 렌더링 (헤더, 카테고리 메뉴, 목록, 상세 보기, 글쓰기 에디터)
# =============================================================================


def render_header() -> None:
    """상단 헤더: 좌측 Title(노란색 2배 이상 강조) / 중앙~우측 검색창 / 우측 끝 인증 버튼."""
    col_title, col_search, col_auth = st.columns([3.4, 3.2, 3.4], vertical_alignment="center")

    with col_title:
        if st.button(f"📘 {APP_TITLE}", key="brand_home_btn", use_container_width=True):
            navigate_to_list(clear_search=True, reset_to_all=True)
            st.rerun()

    with col_search:
        search_val = st.text_input(
            "제목/내용 검색",
            value=st.session_state["search_query"],
            placeholder="🔍 제목/내용 검색...",
            label_visibility="collapsed",
            key="header_search_input",
        )
        if search_val != st.session_state["search_query"]:
            st.session_state["search_query"] = search_val
            if st.session_state["view"] != "list":
                navigate_to_list(clear_search=False)
            st.rerun()

    with col_auth:
        user = st.session_state.get("current_user")
        if user:
            c1, c2, c3 = st.columns([1.1, 1.3, 1.2])
            with c1:
                st.markdown(
                    f"<div style='padding:7px 10px;background:#10294d;border:1px solid #2b5490;"
                    f"border-radius:8px;text-align:center;font-weight:700;font-size:0.88rem;'>"
                    f"👤 {html_lib.escape(user)}</div>",
                    unsafe_allow_html=True,
                )
            with c2:
                if st.button("🔑 비번변경", key="btn_change_pw", use_container_width=True):
                    open_change_password_dialog()
            with c3:
                if st.button("로그아웃", key="btn_logout", use_container_width=True):
                    st.session_state["current_user"] = None
                    if st.session_state["view"] == "editor":
                        navigate_to_list()
                    st.rerun()
        else:
            c1, c2 = st.columns(2)
            with c1:
                if st.button("🔐 로그인", key="btn_open_login", use_container_width=True):
                    open_login_dialog()
            with c2:
                if st.button("📝 회원가입", key="btn_open_register", use_container_width=True):
                    open_register_dialog()


def render_category_bar() -> None:
    """Title 바로 하단에 '전체' + 10개 카테고리 메뉴 바를 렌더링합니다."""
    cols = st.columns([1.35 if cat == "Good Life" else 1.0 for cat in MENU_CATEGORIES])
    active_cat = st.session_state["selected_category"]
    for idx, cat in enumerate(MENU_CATEGORIES):
        with cols[idx]:
            btn_type = "primary" if (cat == active_cat and not st.session_state["search_query"]) else "secondary"
            if st.button(cat, key=f"cat_btn_{cat}", type=btn_type, use_container_width=True):
                st.session_state["selected_category"] = cat
                navigate_to_list(clear_search=True)
                st.rerun()
    st.markdown("<hr class='category-divider'/>", unsafe_allow_html=True)


def render_list_view() -> None:
    """카테고리별/전체/검색 결과 게시물 목록 화면 (`제목 | 작성자 ID | 작성날짜 | 조회수`)."""
    try:
        all_posts = STORAGE.load_post_summaries()
    except StorageWriteError as exc:
        st.error(f"게시물 목록을 불러오는 중 오류가 발생했습니다: {exc}")
        return

    query = st.session_state["search_query"].strip().lower()
    active_cat = st.session_state["selected_category"]

    # 연도 목록 동적 추출
    years_available = sorted({str(extract_post_year(p)) for p in all_posts}, reverse=True)
    year_options = ["전체"] + years_available

    top_l, top_mid, top_r = st.columns([4.5, 2.0, 1.8], vertical_alignment="center")
    with top_l:
        if query:
            st.markdown(f"### 🔎 검색 결과: `{st.session_state['search_query'].strip()}`")
        elif active_cat == ALL_CATEGORY:
            st.markdown("### 📚 전체 게시판 (최신 작성 순)")
        else:
            st.markdown(f"### 📂 {active_cat} 게시판")
    with top_mid:
        selected_year = st.selectbox(
            "연도 필터",
            options=year_options,
            index=year_options.index(st.session_state["year_filter"])
            if st.session_state["year_filter"] in year_options
            else 0,
            label_visibility="collapsed",
            key="year_filter_select",
        )
        st.session_state["year_filter"] = selected_year
    with top_r:
        if st.button("✏️ 글쓰기", type="primary", key="btn_write_post", use_container_width=True):
            if st.session_state.get("current_user"):
                navigate_to_editor(mode="create")
                st.rerun()
            else:
                st.toast("글쓰기는 로그인 후 이용할 수 있습니다.", icon="🔐")
                open_login_dialog()

    # 필터링 적용 (load_post_summaries가 created_at 내림차순이므로 전체/카테고리 모두 최신 작성순 유지)
    filtered: list[dict[str, Any]] = []
    for post in all_posts:
        if selected_year != "전체" and str(extract_post_year(post)) != selected_year:
            continue
        if query:
            haystack_title = str(post.get("title", "")).lower()
            haystack_body = str(post.get("search_text") or strip_html(str(post.get("content_html", "")))).lower()
            if query in haystack_title or query in haystack_body:
                filtered.append(post)
        elif active_cat == ALL_CATEGORY:
            filtered.append(post)
        else:
            if post.get("category") == active_cat:
                filtered.append(post)

    storage_files = ", ".join(STORAGE.list_storage_files()) or "없음"
    persistence_badge = (
        f"🟢 영구 저장: {STORAGE.storage_mode_label}"
        if STORAGE.is_persistent
        else f"🟡 로컬 저장 모드: {STORAGE.storage_mode_label}"
    )
    st.caption(f"총 **{len(filtered)}**개의 게시물 | 저장 파일: {storage_files} | {persistence_badge}")

    if not STORAGE.is_persistent:
        with st.expander("⚠️ Streamlit Cloud 영구 저장 설정 안내 (재시작 시 글 삭제 방지)", expanded=False):
            st.warning(
                "현재는 로컬 파일(`data/JakeBlog_YYYY.json`)에만 저장됩니다. "
                "Streamlit Community Cloud는 앱이 절전(Sleep) 후 재부팅되면 로컬 디스크가 초기화되므로, "
                "아래 Secrets를 추가해야 작성한 글이 영구 보존됩니다."
            )
            st.code(
                '[github]\n'
                'token = "github_pat_발급받은토큰"\n'
                'repo = "본인GitHub아이디/저장소이름"\n'
                'branch = "blog-data"',
                language="toml",
            )

    # 리스트 테이블 헤더: 제목 | 작성자 ID | 작성날짜 | 조회수
    st.markdown(
        """
        <div class="list-header-bar">
            <div>제목</div>
            <div>작성자 ID</div>
            <div>작성날짜</div>
            <div style="text-align:right;">조회수</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if not filtered:
        st.info("표시할 게시물이 없습니다. 우측 상단 '✏️ 글쓰기' 버튼을 눌러 첫 글을 작성해 보세요!")
    else:
        show_cat_prefix = bool(query or active_cat == ALL_CATEGORY)
        for post in filtered:
            c_title, c_author, c_date, c_views = st.columns([5.0, 1.6, 2.0, 1.0], vertical_alignment="center")
            comment_cnt = int(post.get("comment_count", len(post.get("comments", []))))
            attach_cnt = int(post.get("attachment_count", len(post.get("attachments", []))))
            badges = ""
            if comment_cnt:
                badges += f" 💬{comment_cnt}"
            if attach_cnt:
                badges += f" 📎{attach_cnt}"
            cat_prefix = f"[{post.get('category', '')}] " if show_cat_prefix else ""

            with c_title:
                label = f"{cat_prefix}{post.get('title', '제목 없음')}{badges}"
                if st.button(label, key=f"open_post_{post['id']}", use_container_width=True):
                    navigate_to_detail(post)
                    st.rerun()
            with c_author:
                st.markdown(
                    f"<div style='padding:6px 4px;color:#fef08a;font-weight:600;'>{html_lib.escape(str(post.get('author', '')))}</div>",
                    unsafe_allow_html=True,
                )
            with c_date:
                created_str = str(post.get("created_at", ""))[:16]
                st.markdown(
                    f"<div style='padding:6px 4px;color:#fde68a;font-size:0.9rem;'>{html_lib.escape(created_str)}</div>",
                    unsafe_allow_html=True,
                )
            with c_views:
                st.markdown(
                    f"<div style='padding:6px 8px;text-align:right;color:#fef08a;font-weight:700;'>"
                    f"{int(post.get('views', 0))}</div>",
                    unsafe_allow_html=True,
                )

    # 관리자 전용 전체 JSON 백업 / 복원 및 인덱스 재동기화 도구
    if st.session_state.get("current_user") == DEFAULT_ADMIN_ID:
        with st.expander("💾 관리자 전용: 전체 게시물 JSON 백업 / 복원", expanded=False):
            b_col1, b_col2 = st.columns(2)
            with b_col1:
                if st.button("📦 전체 백업 파일 생성", key="btn_build_backup", use_container_width=True):
                    try:
                        full_posts = STORAGE.load_all_posts()
                        st.session_state["admin_backup_bytes"] = json.dumps(
                            full_posts, ensure_ascii=False, indent=2
                        ).encode("utf-8")
                        st.session_state["admin_backup_count"] = len(full_posts)
                    except StorageWriteError as exc:
                        st.error(f"백업 생성 실패: {exc}")

                if st.session_state.get("admin_backup_bytes"):
                    st.download_button(
                        label=f"⬇️ 백업 다운로드 ({st.session_state.get('admin_backup_count', 0)}건)",
                        data=st.session_state["admin_backup_bytes"],
                        file_name=f"JakeBlog_backup_{now_kst().strftime('%Y%m%d_%H%M')}.json",
                        mime="application/json",
                        use_container_width=True,
                    )

                if isinstance(STORAGE, GitHubJSONStorage):
                    if st.button("🔄 인덱스 재동기화 (index.json)", key="btn_rebuild_index", use_container_width=True):
                        try:
                            synced = STORAGE.rebuild_index(persist=True)
                            invalidate_post_cache()
                            st.success(f"{len(synced)}개 게시물 인덱스를 재동기화했습니다.")
                            st.rerun()
                        except StorageWriteError as exc:
                            st.error(f"인덱스 재동기화 실패: {exc}")
            with b_col2:
                restore_file = st.file_uploader(
                    "백업 JSON 파일로 복원",
                    type=["json"],
                    key="admin_backup_restore_uploader",
                )
                if restore_file is not None and st.button("⬆️ 백업 데이터 병합 복원", key="btn_restore_json", use_container_width=True):
                    try:
                        loaded = json.loads(restore_file.getvalue().decode("utf-8"))
                        if isinstance(loaded, list):
                            cnt = STORAGE.import_posts(loaded)
                            st.success(f"{cnt}개의 게시물을 복원했습니다.")
                            st.rerun()
                        else:
                            st.error("올바른 게시물 배열 JSON 형식이 아닙니다.")
                    except Exception as exc:
                        st.error(f"복원 중 오류가 발생했습니다: {exc}")


def render_detail_view() -> None:
    """게시물 상세 보기, 첨부파일 다운로드, 4개 하단 액션 버튼 및 댓글 섹션."""
    post_id = st.session_state.get("selected_post_id")
    post_year_hint = st.session_state.get("selected_post_year")
    try:
        post = STORAGE.get_post_by_id(post_id, year=post_year_hint) if post_id else None
    except StorageWriteError as exc:
        st.error(f"게시물을 불러오는 중 저장소 통신 오류가 발생했습니다: {exc}")
        if st.button("목록으로 돌아가기"):
            navigate_to_list()
            st.rerun()
        return

    if not post:
        st.warning("요청한 게시물을 찾을 수 없습니다. 삭제되었거나 주소가 잘못되었습니다.")
        if st.button("목록으로 돌아가기"):
            navigate_to_list()
            st.rerun()
        return

    post_year = extract_post_year(post)
    current_user = st.session_state.get("current_user")
    is_owner = can_edit_post(current_user, post)

    # 본문 카드 렌더링
    safe_body = sanitize_html(str(post.get("content_html", "")))
    updated_info = (
        f" | 수정: {html_lib.escape(str(post.get('updated_at', ''))[:16])}"
        if post.get("updated_at") and post.get("updated_at") != post.get("created_at")
        else ""
    )
    storage_file_label = (
        f"posts/{post_year}/{post['id']}.json"
        if isinstance(STORAGE, GitHubJSONStorage)
        else f"{POST_FILE_PREFIX}{post_year}.json"
    )

    st.markdown(
        f"""
        <div class="post-card">
            <div class="post-badge">{html_lib.escape(str(post.get('category', '')))}</div>
            <div class="post-title">{html_lib.escape(str(post.get('title', '')))}</div>
            <div class="post-meta">
                작성자: <strong>{html_lib.escape(str(post.get('author', '')))}</strong>
                &nbsp;|&nbsp; 작성일: {html_lib.escape(str(post.get('created_at', ''))[:16])}{updated_info}
                &nbsp;|&nbsp; 조회수: <strong>{int(post.get('views', 0))}</strong>
                &nbsp;|&nbsp; 저장 파일: <code>{html_lib.escape(storage_file_label)}</code>
            </div>
            <div class="post-body">{safe_body}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 첨부파일 목록 및 다운로드
    attachments = post.get("attachments", [])
    if attachments:
        with st.expander(f"📎 첨부파일 ({len(attachments)}개)", expanded=True):
            for idx, att in enumerate(attachments):
                a_col1, a_col2 = st.columns([4, 1.5], vertical_alignment="center")
                fname = str(att.get("name", f"attachment_{idx}"))
                fsize = format_file_size(int(att.get("size", 0)))
                with a_col1:
                    st.markdown(f"📄 **{fname}** ({fsize})")
                with a_col2:
                    raw_bytes = base64.b64decode(att.get("data_b64", "")) if att.get("data_b64") else b""
                    st.download_button(
                        label="다운로드",
                        data=raw_bytes,
                        file_name=fname,
                        mime=str(att.get("mime", "application/octet-stream")),
                        key=f"dl_{post['id']}_{idx}",
                        use_container_width=True,
                    )

    # 상세 보기 하단 4개 버튼: "목록으로", "수정", "삭제", "주소복사"
    b1, b2, b3, b4 = st.columns(4)
    with b1:
        if st.button("📋 목록으로", key="detail_btn_list", use_container_width=True):
            navigate_to_list()
            st.rerun()
    with b2:
        if st.button("✏️ 수정", key="detail_btn_edit", disabled=not is_owner, use_container_width=True):
            navigate_to_editor(mode="edit", post=post)
            st.rerun()
    with b3:
        if st.button("🗑️ 삭제", key="detail_btn_delete", disabled=not is_owner, use_container_width=True):
            st.session_state["confirm_delete_post_id"] = post["id"]
    with b4:
        if st.button("🔗 주소복사", key="detail_btn_copy", use_container_width=True):
            st.session_state["show_copy_box_for"] = post["id"]

    # Read Only 안내
    if not is_owner:
        st.caption("🔒 Read Only 모드: 작성자 본인 계정으로 로그인해야 글을 수정하거나 삭제할 수 있습니다.")

    # 삭제 2단계 확인창
    if is_owner and st.session_state.get("confirm_delete_post_id") == post["id"]:
        st.warning("정말로 이 게시물을 삭제하시겠습니까? JSON 파일에서 즉시 영구 삭제됩니다.")
        dc1, dc2, _ = st.columns([1.2, 1.2, 4])
        with dc1:
            if st.button("확인 (삭제)", type="primary", key="confirm_del_yes", use_container_width=True):
                try:
                    STORAGE.delete_post(post["id"], post_year)
                    st.success("게시물이 삭제되었습니다.")
                    navigate_to_list()
                    st.rerun()
                except StorageWriteError as exc:
                    st.error(f"게시물 삭제 실패: {exc}")
        with dc2:
            if st.button("취소", key="confirm_del_no", use_container_width=True):
                st.session_state["confirm_delete_post_id"] = None
                st.rerun()

    # 주소복사 실행 (브라우저 클립보드 복사 시도 + 복사 가능한 링크 표시)
    if st.session_state.get("show_copy_box_for") == post["id"]:
        safe_pid = json.dumps(post["id"])
        components.html(
            f"""
            <script>
            (function() {{
                try {{
                    var base = window.parent.location.origin + window.parent.location.pathname;
                    var fullUrl = base + "?post_id=" + encodeURIComponent({safe_pid});
                    if (window.parent.navigator && window.parent.navigator.clipboard) {{
                        window.parent.navigator.clipboard.writeText(fullUrl);
                    }}
                }} catch (e) {{}}
            }})();
            </script>
            """,
            height=0,
        )
        st.info(f"게시물 공유 주소가 복사되었습니다! (브라우저 환경에 따라 클립보드 접근이 제한될 경우 아래 주소를 복사하세요): `?post_id={post['id']}`")

    # 댓글 영역 (로그인 여부와 무관하게 누구나 작성 가능)
    st.divider()
    comments = post.get("comments", [])
    st.markdown(f"#### 💬 댓글 ({len(comments)})")

    if not comments:
        st.caption("아직 등록된 댓글이 없습니다. 첫 번째 댓글을 남겨보세요!")
    else:
        for cmt in comments:
            c_left, c_right = st.columns([8.5, 1.5], vertical_alignment="center")
            with c_left:
                st.markdown(
                    f"""
                    <div class="comment-card">
                        <div class="comment-header">
                            <strong>{html_lib.escape(str(cmt.get('author', '익명')))}</strong>
                            &nbsp;·&nbsp; {html_lib.escape(str(cmt.get('created_at', ''))[:16])}
                        </div>
                        <div>{html_lib.escape(str(cmt.get('content', '')))}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with c_right:
                can_del_cmt = bool(current_user and (current_user == cmt.get("author") or is_owner))
                if can_del_cmt:
                    if st.button("삭제", key=f"del_cmt_{cmt['id']}", use_container_width=True):
                        try:
                            STORAGE.delete_comment(post["id"], post_year, cmt["id"])
                            st.rerun()
                        except StorageWriteError as exc:
                            st.error(f"댓글 삭제 실패: {exc}")

    with st.form("comment_submit_form", clear_on_submit=True):
        default_nick = current_user if current_user else ""
        cmt_author = st.text_input(
            "작성자 닉네임",
            value=default_nick,
            placeholder="닉네임 입력 (미입력 시 '익명')",
            disabled=bool(current_user),
        )
        cmt_content = st.text_area("댓글 내용", placeholder="자유롭게 의견을 남겨주세요.", height=90)
        cmt_submit = st.form_submit_button("💬 댓글 등록", type="primary")

    if cmt_submit:
        if not cmt_content.strip():
            st.error("댓글 내용을 입력해 주세요.")
        else:
            final_author = current_user if current_user else (cmt_author.strip() or "익명")
            new_cmt = {
                "id": f"cmt_{uuid.uuid4().hex[:10]}",
                "author": final_author,
                "content": cmt_content.strip(),
                "created_at": now_kst().strftime("%Y-%m-%d %H:%M:%S"),
            }
            try:
                STORAGE.add_comment(post["id"], post_year, new_cmt)
                st.success("댓글이 등록되었습니다.")
                st.rerun()
            except StorageWriteError as exc:
                st.error(f"댓글 등록 실패: {exc}")


def render_editor_view() -> None:
    """WYSIWYG 에디터(JakeBlog.html) 및 첨부파일 업로드를 통한 글 작성/수정 화면."""
    current_user = st.session_state.get("current_user")
    if not current_user:
        st.warning("글쓰기/수정은 로그인 후 이용할 수 있습니다.")
        if st.button("목록으로 돌아가기"):
            navigate_to_list()
            st.rerun()
        return

    mode = st.session_state.get("editor_mode", "create")
    editing_post: dict[str, Any] | None = None

    if mode == "edit":
        editing_post = STORAGE.get_post_by_id(
            st.session_state.get("editor_post_id", ""),
            year=st.session_state.get("selected_post_year"),
        )
        if not editing_post or not can_edit_post(current_user, editing_post):
            st.error("수정 권한이 없거나 게시물을 찾을 수 없습니다.")
            if st.button("목록으로 돌아가기"):
                navigate_to_list()
                st.rerun()
            return

    st.markdown("### ✏️ 새 글 작성" if mode == "create" else "### 🛠️ 게시물 수정")

    selected_cat = st.session_state["selected_category"]
    default_cat = (
        editing_post["category"]
        if editing_post
        else (selected_cat if selected_cat in CATEGORIES else CATEGORIES[0])
    )
    default_title = editing_post["title"] if editing_post else ""
    token = st.session_state["editor_session_token"]
    draft_key = f"editor_draft_{token}"
    if draft_key not in st.session_state:
        st.session_state[draft_key] = editing_post.get("content_html", "") if editing_post else "<p></p>"

    col_cat, col_title = st.columns([2, 6])
    with col_cat:
        cat_index = CATEGORIES.index(default_cat) if default_cat in CATEGORIES else 0
        chosen_category = st.selectbox("카테고리", options=CATEGORIES, index=cat_index, key="editor_cat_select")
    with col_title:
        title_input = st.text_input(
            "제목",
            value=default_title,
            placeholder="게시물 제목을 입력하세요",
            key=f"editor_title_{token}",
        )

    st.markdown("**본문 에디터 (폰트 / 크기 / 색상 / 표 / 그림 삽입 / HTML 소스 편집)**")
    edited_html = render_rich_editor(
        initial_html=st.session_state[draft_key],
        editor_id=token,
    )
    st.session_state[draft_key] = edited_html

    # 수정 모드일 때 기존 첨부파일 유지/삭제 선택
    kept_attachments: list[dict[str, Any]] = []
    if editing_post and editing_post.get("attachments"):
        st.markdown("**기존 첨부파일 관리**")
        for idx, att in enumerate(editing_post["attachments"]):
            keep = st.checkbox(
                f"유지: {att.get('name')} ({format_file_size(int(att.get('size', 0)))})",
                value=True,
                key=f"keep_att_{editing_post['id']}_{idx}",
            )
            if keep:
                kept_attachments.append(att)

    uploaded_files = st.file_uploader(
        "📎 첨부파일 업로드 (다중 선택 가능)",
        accept_multiple_files=True,
        key=f"editor_uploader_{st.session_state['editor_session_token']}",
    )

    btn_save, btn_cancel, _ = st.columns([1.4, 1.2, 5.4])
    with btn_save:
        save_clicked = st.button("💾 저장하기", type="primary", use_container_width=True)
    with btn_cancel:
        cancel_clicked = st.button("취소", use_container_width=True)

    if cancel_clicked:
        if editing_post:
            navigate_to_detail(editing_post)
        else:
            navigate_to_list()
        st.rerun()

    if save_clicked:
        clean_title = title_input.strip()
        if not clean_title:
            st.error("제목을 입력해 주세요.")
            return
        if not strip_html(edited_html) and "<img" not in edited_html.lower() and "<table" not in edited_html.lower():
            st.error("본문 내용을 입력해 주세요.")
            return

        new_attachments = list(kept_attachments)
        if uploaded_files:
            for uf in uploaded_files:
                raw = uf.getvalue()
                new_attachments.append(
                    {
                        "name": uf.name,
                        "mime": uf.type or "application/octet-stream",
                        "size": len(raw),
                        "data_b64": base64.b64encode(raw).decode("ascii"),
                    }
                )

        now_dt = now_kst()
        now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
        safe_content = sanitize_html(edited_html)

        try:
            if mode == "edit" and editing_post:
                updated_post = dict(editing_post)
                updated_post["category"] = chosen_category
                updated_post["title"] = clean_title
                updated_post["content_html"] = safe_content
                updated_post["updated_at"] = now_str
                updated_post["attachments"] = new_attachments
                STORAGE.save_post(updated_post)
                st.success("게시물이 수정되어 저장소에 반영되었습니다.")
                navigate_to_detail(updated_post, count_view=False)
                st.rerun()
            else:
                new_post = {
                    "id": f"post_{now_dt.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}",
                    "category": chosen_category,
                    "title": clean_title,
                    "content_html": safe_content,
                    "author": current_user,
                    "created_at": now_str,
                    "updated_at": now_str,
                    "year": now_dt.year,
                    "views": 0,
                    "attachments": new_attachments,
                    "comments": [],
                }
                STORAGE.save_post(new_post)
                st.success(f"새 글이 저장소에 영구 저장되었습니다! (`posts/{new_post['year']}/{new_post['id']}.json`)")
                navigate_to_detail(new_post, count_view=False)
                st.rerun()
        except StorageWriteError as exc:
            st.error(f"게시물 저장 중 오류가 발생했습니다: {exc}")


# =============================================================================
# 8. 메인 실행 진입점
# =============================================================================


def main() -> None:
    st.set_page_config(
        page_title=APP_TITLE,
        page_icon="📘",
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    inject_custom_css()
    ensure_initial_data()
    init_session_state()

    if st.session_state.get("storage_init_warning"):
        st.warning(f"⚠️ 저장소 초기화 연결 경고: {st.session_state['storage_init_warning']}")

    render_header()
    render_category_bar()

    current_view = st.session_state.get("view", "list")
    if current_view == "detail":
        render_detail_view()
    elif current_view == "editor":
        render_editor_view()
    else:
        render_list_view()


if __name__ == "__main__":
    main()
