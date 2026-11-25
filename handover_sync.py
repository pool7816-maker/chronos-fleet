"""로컬/GitHub/Google Drive 인수인계서 3자 동기화 도구.

정본은 Git으로 추적되는 ``master``의 인수인계서다. Google Drive 파일은
GitHub push가 성공해 실제 원격 SHA가 확인된 뒤에만 정본의 미러로 교체한다.
"""

from __future__ import annotations

import argparse
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile


HANDOVER_FILENAME = "chronos_handover_v2026.08.02.md"
REMOTE_NAME = "origin"
REMOTE_BRANCH = "master"
TARGET_ENV = "CHRONOS_HANDOVER_MIRROR"
DRIVE_LETTERS = ("G", "H", "I")
DRIVE_RELATIVE_DIR = Path("내 드라이브") / "GitHub for Desktop"
CHRONOS_DRIVE_RELATIVE_DIR = Path("내 드라이브") / "Chronos-Cloud" / "인수인계" / "GitHub for Desktop"


class SyncError(RuntimeError):
    """동기화 전제 또는 안전 경계 위반."""


@dataclass(frozen=True)
class GitState:
    branch: str
    head: str
    tracking_head: str
    remote_head: str
    tracked_dirty: bool


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _validated_target(path: Path) -> Path:
    target = path.expanduser().resolve(strict=False)
    if target.name != HANDOVER_FILENAME:
        raise SyncError(
            f"대상 파일명은 {HANDOVER_FILENAME!r}이어야 합니다: {target}"
        )
    if not target.parent.is_dir():
        raise SyncError(f"Google Drive 대상 폴더가 없습니다: {target.parent}")
    return target


def resolve_drive_target(explicit: Path | None = None) -> Path:
    """명시 경로 → 환경변수 → G/H/I 단일 후보 순으로 미러를 찾는다."""
    if explicit is not None:
        return _validated_target(explicit)

    configured = os.environ.get(TARGET_ENV)
    if configured:
        return _validated_target(Path(configured))

    parents = [Path(f"{letter}:\\") / relative for letter in DRIVE_LETTERS
               for relative in (DRIVE_RELATIVE_DIR, CHRONOS_DRIVE_RELATIVE_DIR)]
    candidates = [parent / HANDOVER_FILENAME for parent in parents if parent.is_dir()]

    if not candidates:
        raise SyncError(
            "Google Drive 미러 폴더를 찾지 못했습니다. "
            f"{TARGET_ENV}에 정확한 대상 파일 경로를 지정하세요."
        )
    if len(candidates) > 1:
        rendered = ", ".join(str(path) for path in candidates)
        raise SyncError(
            "Google Drive 후보가 둘 이상이라 자동 선택하지 않습니다: "
            f"{rendered}. {TARGET_ENV}로 하나를 지정하세요."
        )
    return _validated_target(candidates[0])


def _run_git(repo: Path, *args: str, timeout: int = 30) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SyncError(f"Git 실행 실패: {' '.join(args)} ({exc})") from exc

    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "원인 미상"
        raise SyncError(f"Git 확인 실패: {' '.join(args)} ({detail})")
    return result.stdout.strip()


def inspect_git_state(
    repo: Path,
    source: Path,
    *,
    verify_remote: bool = True,
) -> GitState:
    repo = repo.resolve()
    source = source.resolve()
    try:
        relative_source = source.relative_to(repo).as_posix()
    except ValueError as exc:
        raise SyncError(f"인수인계서가 저장소 밖에 있습니다: {source}") from exc

    top = Path(_run_git(repo, "rev-parse", "--show-toplevel")).resolve()
    if top != repo:
        raise SyncError(f"저장소 루트가 예상과 다릅니다: expected={repo}, actual={top}")

    _run_git(repo, "ls-files", "--error-unmatch", "--", relative_source)
    branch = _run_git(repo, "branch", "--show-current")
    head = _run_git(repo, "rev-parse", "HEAD")
    tracking_head = _run_git(
        repo, "rev-parse", f"refs/remotes/{REMOTE_NAME}/{REMOTE_BRANCH}"
    )
    tracked_dirty = bool(
        _run_git(repo, "status", "--porcelain", "--untracked-files=no")
    )

    if verify_remote:
        remote_line = _run_git(
            repo,
            "ls-remote",
            "--exit-code",
            REMOTE_NAME,
            f"refs/heads/{REMOTE_BRANCH}",
        )
        remote_head = remote_line.split()[0] if remote_line else ""
        if len(remote_head) != 40:
            raise SyncError(f"GitHub 원격 SHA를 해석할 수 없습니다: {remote_line!r}")
    else:
        remote_head = tracking_head

    return GitState(
        branch=branch,
        head=head,
        tracking_head=tracking_head,
        remote_head=remote_head,
        tracked_dirty=tracked_dirty,
    )


def git_state_issues(state: GitState) -> list[str]:
    issues = []
    if state.branch != REMOTE_BRANCH:
        issues.append(f"현재 브랜치가 {REMOTE_BRANCH}가 아님: {state.branch or 'detached'}")
    if state.tracked_dirty:
        issues.append("커밋되지 않은 추적 파일 변경이 있음")
    if state.head != state.tracking_head:
        issues.append("로컬 HEAD와 origin/master 추적 ref가 다름")
    if state.head != state.remote_head:
        issues.append("로컬 HEAD와 실제 GitHub origin/master가 다름")
    return issues


def copy_atomic_verified(source: Path, target: Path) -> str:
    """검증된 임시 파일을 같은 폴더에서 원자적으로 대상에 교체한다."""
    source = source.resolve()
    target = _validated_target(target)
    if not source.is_file():
        raise SyncError(f"로컬 인수인계서가 없습니다: {source}")
    if source == target:
        raise SyncError("원본과 대상이 같은 파일입니다.")

    source_hash = sha256_file(source)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=".tmp",
        dir=target.parent,
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        shutil.copy2(source, temporary)
        if sha256_file(temporary) != source_hash:
            raise SyncError("Google Drive 임시 복사본의 SHA-256이 다릅니다.")
        os.replace(temporary, target)
        if sha256_file(target) != source_hash:
            raise SyncError("Google Drive 최종 파일의 SHA-256이 다릅니다.")
    finally:
        temporary.unlink(missing_ok=True)
    return source_hash


def _print_state(
    repo: Path,
    source: Path,
    target: Path,
    state: GitState,
) -> tuple[str, str | None]:
    source_hash = sha256_file(source)
    target_hash = sha256_file(target) if target.is_file() else None
    print(f"repo={repo}")
    print(f"branch={state.branch}")
    print(f"local_head={state.head}")
    print(f"github_head={state.remote_head}")
    print(f"local_handover={source}")
    print(f"drive_handover={target}")
    print(f"local_sha256={source_hash}")
    print(f"drive_sha256={target_hash or 'MISSING'}")
    return source_hash, target_hash


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="3자 일치 여부만 확인(기본)")
    mode.add_argument("--apply", action="store_true", help="GitHub 확인 후 Drive 미러 갱신")
    parser.add_argument(
        "--target",
        type=Path,
        help=f"Drive 대상 파일 경로(기본: {TARGET_ENV} 또는 G/H/I 자동 탐색)",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="실제 GitHub 조회를 생략하고 origin/master 추적 ref만 사용(--check 전용)",
    )
    args = parser.parse_args(argv)

    if args.apply and args.offline:
        parser.error("--apply는 실제 GitHub 확인이 필수라 --offline과 함께 쓸 수 없습니다.")

    repo = Path(__file__).resolve().parent
    source = repo / HANDOVER_FILENAME
    try:
        if not source.is_file():
            raise SyncError(f"로컬 인수인계서가 없습니다: {source}")
        target = resolve_drive_target(args.target)
        state = inspect_git_state(repo, source, verify_remote=not args.offline)
        issues = git_state_issues(state)

        if args.apply:
            if issues:
                raise SyncError("; ".join(issues))
            source_hash = copy_atomic_verified(source, target)
            print(f"[OK] Google Drive 미러 갱신·검증 완료: {source_hash}")

        source_hash, target_hash = _print_state(repo, source, target, state)
        if issues:
            for issue in issues:
                print(f"[DRIFT] {issue}")
        if source_hash != target_hash:
            issues.append("로컬과 Google Drive 인수인계서 SHA-256이 다름")
            print("[DRIFT] 로컬과 Google Drive 인수인계서 SHA-256이 다름")

        if issues:
            return 1
        print("[OK] local master = GitHub origin/master, handover local = Drive")
        return 0
    except SyncError as exc:
        print(f"[FAIL] {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
