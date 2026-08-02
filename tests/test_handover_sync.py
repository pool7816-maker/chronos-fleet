import pytest

from handover_sync import (
    HANDOVER_FILENAME,
    GitState,
    SyncError,
    copy_atomic_verified,
    git_state_issues,
    resolve_drive_target,
    sha256_file,
)


def test_copy_atomic_verified_replaces_stale_mirror(tmp_path):
    source_dir = tmp_path / "repo"
    target_dir = tmp_path / "drive"
    source_dir.mkdir()
    target_dir.mkdir()
    source = source_dir / HANDOVER_FILENAME
    target = target_dir / HANDOVER_FILENAME
    source.write_text("최신 인수인계\n", encoding="utf-8")
    target.write_text("과거 인수인계\n", encoding="utf-8")

    result = copy_atomic_verified(source, target)

    assert target.read_bytes() == source.read_bytes()
    assert result == sha256_file(source) == sha256_file(target)
    assert not list(target_dir.glob(f".{HANDOVER_FILENAME}.*.tmp"))


def test_copy_atomic_verified_creates_new_dated_mirror(tmp_path):
    source_dir = tmp_path / "repo"
    target_dir = tmp_path / "drive"
    source_dir.mkdir()
    target_dir.mkdir()
    source = source_dir / HANDOVER_FILENAME
    target = target_dir / HANDOVER_FILENAME
    source.write_text("오늘 날짜 전면 재작성\n", encoding="utf-8")

    result = copy_atomic_verified(source, target)

    assert target.read_bytes() == source.read_bytes()
    assert result == sha256_file(source)


def test_copy_refuses_wrong_target_filename(tmp_path):
    source = tmp_path / HANDOVER_FILENAME
    source.write_text("source", encoding="utf-8")
    wrong = tmp_path / "wrong.md"

    with pytest.raises(SyncError, match="대상 파일명"):
        copy_atomic_verified(source, wrong)


def test_explicit_target_requires_existing_parent(tmp_path):
    missing = tmp_path / "missing" / HANDOVER_FILENAME

    with pytest.raises(SyncError, match="대상 폴더"):
        resolve_drive_target(missing)


def test_clean_master_with_three_equal_heads_has_no_issue():
    sha = "a" * 40
    state = GitState(
        branch="master",
        head=sha,
        tracking_head=sha,
        remote_head=sha,
        tracked_dirty=False,
    )

    assert git_state_issues(state) == []


@pytest.mark.parametrize(
    ("replacement", "message"),
    [
        ({"branch": "feature"}, "현재 브랜치"),
        ({"tracked_dirty": True}, "커밋되지 않은"),
        ({"tracking_head": "b" * 40}, "추적 ref"),
        ({"remote_head": "c" * 40}, "실제 GitHub"),
    ],
)
def test_git_preflight_fails_closed(replacement, message):
    values = {
        "branch": "master",
        "head": "a" * 40,
        "tracking_head": "a" * 40,
        "remote_head": "a" * 40,
        "tracked_dirty": False,
    }
    values.update(replacement)

    issues = git_state_issues(GitState(**values))

    assert any(message in issue for issue in issues)
