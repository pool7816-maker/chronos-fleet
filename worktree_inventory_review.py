"""Bounded Git metadata review. No cleanup or source/configuration content reads.

Only paths explicitly registered by the selected repository are inspected.
Clean and merged describe observed Git state, never ownership or deletion safety.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import threading
import time

CONTRACT = "chronos.worktree_inventory_review.v1"
MAX_WORKTREES = 100
MAX_BRANCHES = 200
MAX_GIT_BYTES = 1_000_000
MAX_ERROR_BYTES = 64_000
MAX_STATUS_ENTRIES = 10_000
COMMAND_SECONDS = 3.0
TOTAL_SECONDS = 120.0
MAX_COMMANDS = 1000
_SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")
STATUS_ARGS = ["status", "--porcelain=v1", "-z", "--untracked-files=normal", "--ignore-submodules=all"]
CONFIG_LOCAL_ARGS = ["config", "--local", "--no-includes", "--name-only", "--get-regexp", "."]
CONFIG_WORKTREE_ARGS = ["config", "--worktree", "--no-includes", "--name-only", "--get-regexp", "."]


class InventoryError(ValueError):
    """Fixed codes only. Never include Git stderr, paths, or source content."""


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def _text(raw):
    try:
        value = raw.decode("utf-8")
    except UnicodeError:
        raise InventoryError("GIT_METADATA_ENCODING") from None
    if not value or len(value) > 4096 or any(ord(char) < 32 for char in value):
        raise InventoryError("GIT_METADATA_TEXT")
    return value


def parse_worktrees(raw):
    """Parse --porcelain -z, retaining no free-form lock/prunable reasons."""
    if not isinstance(raw, bytes) or not raw.endswith(b"\0\0") or len(raw) > MAX_GIT_BYTES:
        raise InventoryError("WORKTREE_LIST_FORMAT_OR_SIZE")
    records = []
    for block in raw[:-2].split(b"\0\0"):
        fields = {}
        for entry in block.split(b"\0"):
            key, _, value = entry.partition(b" ")
            if key in fields or key not in {b"worktree", b"HEAD", b"branch", b"detached", b"bare", b"locked", b"prunable"}:
                raise InventoryError("WORKTREE_LIST_FIELD")
            fields[key] = value
        if b"worktree" not in fields:
            raise InventoryError("WORKTREE_LIST_PATH")
        record = {"path": _text(fields[b"worktree"]), "bare": b"bare" in fields,
                  "registered_locked": b"locked" in fields, "registered_prunable": b"prunable" in fields,
                  "lock_reason_sha256": hashlib.sha256(fields[b"locked"]).hexdigest() if b"locked" in fields else None,
                  "prunable_reason_sha256": hashlib.sha256(fields[b"prunable"]).hexdigest() if b"prunable" in fields else None}
        record["head"] = _text(fields[b"HEAD"]) if b"HEAD" in fields else None
        record["branch"] = _text(fields[b"branch"]) if b"branch" in fields else None
        record["detached"] = b"detached" in fields
        if (record["head"] is not None and not _SHA.fullmatch(record["head"])) or (record["branch"] and not record["branch"].startswith("refs/heads/")):
            raise InventoryError("WORKTREE_LIST_IDENTITY")
        if not record["bare"] and (record["head"] is None or record["detached"] == bool(record["branch"])):
            raise InventoryError("WORKTREE_LIST_IDENTITY")
        records.append(record)
        if len(records) > MAX_WORKTREES:
            raise InventoryError("WORKTREE_COUNT")
    if len({record["path"].casefold() for record in records}) != len(records):
        raise InventoryError("WORKTREE_DUPLICATE_PATH")
    return records


def parse_branches(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_GIT_BYTES:
        raise InventoryError("BRANCH_LIST_SIZE")
    branches = {}
    for line in raw.splitlines():
        pieces = line.split(b"\0")
        if len(pieces) != 2:
            raise InventoryError("BRANCH_LIST_FORMAT")
        name, sha = map(_text, pieces)
        if not name.startswith("refs/heads/") or not _SHA.fullmatch(sha) or name in branches:
            raise InventoryError("BRANCH_LIST_IDENTITY")
        branches[name] = sha
        if len(branches) > MAX_BRANCHES:
            raise InventoryError("BRANCH_COUNT")
    return branches


def parse_status(raw):
    """Parse v1 -z rename pairs. Names are hashed, never opened or emitted."""
    if not isinstance(raw, bytes) or len(raw) > MAX_GIT_BYTES or (raw and not raw.endswith(b"\0")):
        raise InventoryError("STATUS_FORMAT_OR_SIZE")
    tokens = raw[:-1].split(b"\0") if raw else []
    codes, paths, index = [], [], 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if len(token) < 4 or token[2:3] != b" " or not token[3:]:
            raise InventoryError("STATUS_RECORD")
        code = token[:2].decode("ascii", errors="replace")
        if code not in {"??", "!!"} and (any(char not in " MADRCUT" for char in code) or code == "  "):
            raise InventoryError("STATUS_CODE")
        codes.append(code)
        paths.append(hashlib.sha256(token[3:]).hexdigest())
        if "R" in code or "C" in code:
            if index >= len(tokens) or not tokens[index]:
                raise InventoryError("STATUS_RENAME_PAIR")
            paths.append(hashlib.sha256(tokens[index]).hexdigest())
            index += 1
        if len(codes) > MAX_STATUS_ENTRIES:
            raise InventoryError("STATUS_ENTRY_COUNT")
    counts = dict(sorted(Counter(codes).items()))
    return {"entries": len(codes), "status_codes": counts,
            "tracked_changes": sum(code not in {"??", "!!"} for code in codes),
            "untracked_entries": counts.get("??", 0), "status_bytes_sha256": hashlib.sha256(raw).hexdigest(),
            "path_names_sha256": digest(paths), "ignored_contents_reviewed": False,
            "clean_in_observed_scope": not codes}


def plain_path(path):
    """Check every existing component before resolve; never follow redirects."""
    path = Path(path)
    if (not path.is_absolute() or str(path).startswith("\\\\") or ".." in path.parts
            or any(ord(char) < 32 for char in str(path))):
        raise InventoryError("PATH_NOT_PLAIN_LOCAL_ABSOLUTE")
    try:
        for item in (*reversed(path.parents), path):
            try:
                info = item.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(info.st_mode) or (hasattr(item, "is_junction") and item.is_junction()):
                raise InventoryError("PATH_REDIRECTED")
        resolved = path.resolve(strict=False)
    except PermissionError:
        raise InventoryError("PATH_PERMISSION_DENIED") from None
    except OSError:
        raise InventoryError("PATH_INSPECTION_FAILED") from None
    if os.path.normcase(str(path)) != os.path.normcase(str(resolved)):
        raise InventoryError("PATH_REDIRECTED")
    return resolved


def presence(path):
    """Metadata only, including unknown/denied. Never open private settings."""
    try:
        info = Path(path).lstat()
        return "LINKED_PRESENT" if stat.S_ISLNK(info.st_mode) or (hasattr(path, "is_junction") and path.is_junction()) else "PRESENT"
    except FileNotFoundError:
        return "ABSENT"
    except PermissionError:
        return "PERMISSION_DENIED"
    except OSError:
        return "INSPECTION_FAILED"


def allowed_read_arguments(args):
    fixed = [STATUS_ARGS, CONFIG_LOCAL_ARGS, CONFIG_WORKTREE_ARGS, ["worktree", "list", "--porcelain", "-z"],
             ["rev-parse", "--path-format=absolute", "--show-toplevel", "--absolute-git-dir", "--git-common-dir"],
             ["rev-parse", "--verify", "HEAD"], ["symbolic-ref", "-q", "HEAD"]]
    if args in fixed:
        return True
    if (len(args) == 4 and args[:2] == ["merge-base", "--is-ancestor"]
            and all(isinstance(value, str) and _SHA.fullmatch(value) for value in args[2:])):
        return True
    if len(args) in (3, 4) and args[0] == "for-each-ref" and args[-2:] == ["--format=%(refname)%00%(objectname)", "refs/heads/"]:
        return len(args) == 3 or any(args[1].startswith(prefix) and _SHA.fullmatch(args[1][len(prefix):])
                                     for prefix in ("--merged=", "--contains="))
    return False


class GitReader:
    """Fixed read-command caller with bounded capture and no optional locks."""
    def __init__(self, total_seconds=TOTAL_SECONDS, command_seconds=COMMAND_SECONDS):
        if not 0 < total_seconds <= TOTAL_SECONDS or not 0 < command_seconds <= COMMAND_SECONDS:
            raise InventoryError("BUDGET_CONFIGURATION")
        self.started = time.monotonic()
        self.deadline = self.started + total_seconds
        self.command_seconds = command_seconds
        self.commands = []

    def _status_configuration(self, root):
        """Names only, no includes/values: reject callbacks before status.

        Status can run an attributes-selected clean/process filter even with
        optional index locks disabled. Both local and worktree scopes matter.
        This is conservative: an unused callback key also blocks status.
        """
        proofs = []
        for args in (CONFIG_LOCAL_ARGS, CONFIG_WORKTREE_ARGS):
            if args == CONFIG_WORKTREE_ARGS and "extensions.worktreeconfig" not in local_keys:
                # Without this extension Git ignores config.worktree, and
                # --worktree can itself be refused in multi-worktree repos.
                continue
            # --list fails on a valid missing config.worktree file. A names-only
            # query returns 1 for an empty scope; other failures stay blocked.
            code, raw = self.read(root, args, accepted=(0, 1))
            if code == 1 and raw:
                raise InventoryError("CONFIG_EMPTY_SCOPE_OUTPUT")
            keys = [_text(line).casefold() for line in raw.splitlines()]
            if args == CONFIG_LOCAL_ARGS:
                local_keys = keys
            if len(keys) > 2000:
                raise InventoryError("CONFIG_METADATA_COUNT")
            unsafe = any(key.startswith(("filter.", "include.", "includeif.", "pager."))
                         or key in {"core.fsmonitor", "core.attributesfile", "core.hookspath", "core.pager",
                                    "diff.external", "credential.helper", "core.gitproxy", "core.sshcommand"}
                         or (key.startswith("diff.") and key.endswith((".command", ".textconv"))) for key in keys)
            if unsafe:
                raise InventoryError("STATUS_UNSAFE_CONFIG_METADATA")
            proofs.append({"scope": args[1], "key_count": len(keys), "key_names_sha256": hashlib.sha256(raw).hexdigest()})
        return proofs

    def read(self, root, args, *, accepted=(0,)):
        if not isinstance(args, list) or not allowed_read_arguments(args):
            raise InventoryError("NON_READ_COMMAND_OR_ARGUMENTS_REJECTED")
        config_proof = self._status_configuration(root) if args == STATUS_ARGS else None
        remaining = self.deadline - time.monotonic()
        if remaining <= 0 or len(self.commands) >= MAX_COMMANDS:
            raise InventoryError("TOTAL_BUDGET_EXCEEDED")
        root = plain_path(root)
        environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        environment.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
                           GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
                           GIT_ATTR_NOSYSTEM="1", LC_ALL="C", LANG="C", LANGUAGE="C")
        command = ["git", "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
                   "-c", "core.preloadIndex=false", "-c", f"core.attributesFile={os.devnull}",
                   "-c", f"safe.directory={root.as_posix()}", "-C", str(root), *args]
        captured = {}
        process = None
        code = "OK"
        started = time.monotonic()
        try:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, env=environment, shell=False)
            def collect(name, stream, limit):
                raw = stream.read(limit + 1)
                captured[name] = raw
                if len(raw) > limit:
                    try:
                        process.kill()
                    except OSError:
                        pass
            threads = [threading.Thread(target=collect, args=("stdout", process.stdout, MAX_GIT_BYTES), daemon=True),
                       threading.Thread(target=collect, args=("stderr", process.stderr, MAX_ERROR_BYTES), daemon=True)]
            for thread in threads:
                thread.start()
            try:
                process.wait(timeout=min(self.command_seconds, remaining))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=1)
                code = "COMMAND_TIMEOUT"
            for thread in threads:
                thread.join(timeout=0.5)
            if any(thread.is_alive() for thread in threads):
                code = "CAPTURE_TIMEOUT"
            raw = captured.get("stdout", b"")
            error = captured.get("stderr", b"")
            if len(raw) > MAX_GIT_BYTES:
                code = "COMMAND_OUTPUT_LIMIT"
            elif len(error) > MAX_ERROR_BYTES:
                code = "COMMAND_ERROR_OUTPUT_LIMIT"
            elif code == "OK" and process.returncode not in accepted:
                # Classify only fixed phrases. Never retain or echo stderr.
                lowered = error.lower()
                code = ("GIT_PERMISSION_DENIED" if b"permission denied" in lowered or b"access is denied" in lowered
                        else "GIT_COMMAND_FAILED")
        except PermissionError:
            code, raw = "COMMAND_PERMISSION_DENIED", b""
        except (OSError, subprocess.SubprocessError):
            code, raw = "COMMAND_START_OR_WAIT_FAILED", b""
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=1)
            if process is not None and process.stdout is not None:
                process.stdout.close()
            if process is not None and process.stderr is not None:
                process.stderr.close()
        self.commands.append({"operation": args[0], "arguments_sha256": digest(args), "result": code,
                              "exit_code": process.returncode if process else None,
                              "elapsed_seconds": round(time.monotonic() - started, 4),
                              "captured_bytes": len(raw), "output_sha256": hashlib.sha256(raw).hexdigest()})
        command_index = len(self.commands) - 1
        if code != "OK":
            raise InventoryError(code)
        if config_proof is not None:
            if self._status_configuration(root) != config_proof:
                raise InventoryError("STATUS_CONFIG_METADATA_CHANGED")
            self.commands[command_index]["status_configuration_sha256"] = digest(config_proof)
        return process.returncode, raw


_REF_ARGS = ["for-each-ref", "--format=%(refname)%00%(objectname)", "refs/heads/"]


def _refs(reader, root, option=None):
    args = list(_REF_ARGS)
    if option:
        args.insert(1, option)
    return parse_branches(reader.read(root, args)[1])


def _identity(reader, path, common):
    raw = reader.read(path, ["rev-parse", "--path-format=absolute", "--show-toplevel", "--absolute-git-dir", "--git-common-dir"])[1]
    parts = raw.splitlines()
    if len(parts) != 3:
        raise InventoryError("GIT_LOCATION_FORMAT")
    top, gitdir, actual_common = (Path(_text(part)) for part in parts)
    if top != path or actual_common != common or not (gitdir == common or gitdir.is_relative_to(common / "worktrees")):
        raise InventoryError("GIT_LOCATION_REDIRECTED")
    for location in (top, gitdir, actual_common):
        plain_path(location)
    return gitdir


def _locks(common, gitdir, branch):
    paths = {gitdir / "HEAD.lock", gitdir / "index.lock", common / "config.lock",
             common / "packed-refs.lock", common / "shallow.lock"}
    if branch:
        if any(part in {".", "..", ""} for part in branch.split("/")) or "\\" in branch or ":" in branch:
            raise InventoryError("BRANCH_REF_PATH")
        paths.add(common / (branch + ".lock"))
    result = {}
    for path in paths:
        plain_path(path)
        result[path.relative_to(common).as_posix()] = presence(path)
    return dict(sorted(result.items()))


def inventory(root, worktree_base, *, reader=None, additional_worktree_bases=()):
    """Read only this root's registered paths under explicit allowed locations."""
    root, worktree_base = plain_path(root), plain_path(worktree_base)
    bases = (worktree_base, *(Path(value) for value in additional_worktree_bases))
    if (len(bases) > 4 or len(set(bases)) != len(bases)
            or any(not value.is_absolute() or ".." in value.parts or str(value).startswith("\\\\")
                   or any(ord(char) < 32 for char in str(value)) for value in bases)):
        raise InventoryError("ADDITIONAL_ALLOWLIST_INVALID")
    reader = reader or GitReader()
    common = root / ".git"
    plain_path(common)
    records, branches, reviewed, failures = [], {}, [], []
    initial_list = initial_refs = None
    stable = False
    master = None
    try:
        if _identity(reader, root, common) != common:
            raise InventoryError("ROOT_IS_NOT_MAIN_WORKTREE")
        initial_list = reader.read(root, ["worktree", "list", "--porcelain", "-z"])[1]
        records = parse_worktrees(initial_list)
        if not any(Path(record["path"]) == root for record in records):
            raise InventoryError("ROOT_NOT_REGISTERED")
        initial_refs = _refs(reader, root)
        if "refs/heads/master" not in initial_refs:
            raise InventoryError("MASTER_REF_MISSING")
        master = initial_refs["refs/heads/master"]
        merged, contains = _refs(reader, root, "--merged=" + master), _refs(reader, root, "--contains=" + master)
        if any(initial_refs.get(name) != sha for mapping in (merged, contains) for name, sha in mapping.items()):
            raise InventoryError("BRANCH_CHANGED_DURING_REVIEW")
        branches = {name: {"head": sha, "ancestor_of_master": name in merged,
                           "contains_master": name in contains} for name, sha in sorted(initial_refs.items())}
        for record in records:
            item = {**record, "review_state": "NOT_REVIEWED", "safe_to_delete": False}
            reviewed.append(item)
            try:
                path = Path(record["path"])
                if path != root and not any(path != base and path.is_relative_to(base) for base in bases):
                    raise InventoryError("REGISTERED_PATH_OUTSIDE_ALLOWLIST")
                path = plain_path(path)
                state = presence(path)
                if state != "PRESENT":
                    raise InventoryError("WORKTREE_MISSING" if state == "ABSENT" else "WORKTREE_" + state)
                if record["bare"]:
                    raise InventoryError("BARE_REGISTRATION_NOT_REVIEWED")
                gitdir = _identity(reader, path, common)
                locks = _locks(common, gitdir, record["branch"])
                item["locks"] = locks
                if any(value != "ABSENT" for value in locks.values()):
                    raise InventoryError("GIT_LOCK_PRESENT_OR_UNKNOWN")
                item["private_settings_presence"] = {name: presence(path / name) for name in
                                                       ("chronos.local.json", "chronos.server.local.json")}
                head = _text(reader.read(path, ["rev-parse", "--verify", "HEAD"])[1].strip())
                branch_code, branch_raw = reader.read(path, ["symbolic-ref", "-q", "HEAD"], accepted=(0, 1))
                branch = _text(branch_raw.strip()) if branch_code == 0 else None
                if head != record["head"] or branch != record["branch"]:
                    raise InventoryError("WORKTREE_IDENTITY_CHANGED")
                item["status"] = parse_status(reader.read(path, STATUS_ARGS)[1])
                if branch:
                    if branch not in branches or branches[branch]["head"] != head:
                        raise InventoryError("BRANCH_CHANGED_DURING_REVIEW")
                    item["ancestry"] = {key: branches[branch][key] for key in ("ancestor_of_master", "contains_master")}
                else:
                    ancestor = reader.read(root, ["merge-base", "--is-ancestor", head, master], accepted=(0, 1))[0] == 0
                    contains_master = reader.read(root, ["merge-base", "--is-ancestor", master, head], accepted=(0, 1))[0] == 0
                    item["ancestry"] = {"ancestor_of_master": ancestor, "contains_master": contains_master}
                if _identity(reader, path, common) != gitdir or _locks(common, gitdir, branch) != locks:
                    raise InventoryError("WORKTREE_LOCATION_OR_LOCK_CHANGED")
                item["review_state"] = "REVIEWED_METADATA_ONLY"
            except InventoryError as exc:
                item["review_state"] = str(exc)
                if str(exc) in {"WORKTREE_IDENTITY_CHANGED", "BRANCH_CHANGED_DURING_REVIEW", "WORKTREE_LOCATION_OR_LOCK_CHANGED"}:
                    failures.append(str(exc))
        after_list = reader.read(root, ["worktree", "list", "--porcelain", "-z"])[1]
        after_refs = _refs(reader, root)
        if after_list != initial_list or after_refs != initial_refs:
            raise InventoryError("REGISTRATION_OR_BRANCH_STATE_CHANGED")
        stable = not failures
    except InventoryError as exc:
        failures.append(str(exc))
    complete = stable and len(reviewed) == len(records) and all(item["review_state"] == "REVIEWED_METADATA_ONLY" for item in reviewed)
    return {"contract": CONTRACT, "scope": "REGISTERED_WORKTREE_GIT_METADATA_ONLY",
            "captured_at": datetime.now(timezone.utc).isoformat(), "source_root": str(root),
            "allowed_worktree_base": str(worktree_base), "allowed_worktree_bases": [str(value) for value in bases], "master": master,
            "worktree_list_sha256": hashlib.sha256(initial_list).hexdigest() if initial_list is not None else None,
            "branch_state_sha256": digest(initial_refs) if initial_refs is not None else None,
            "stable_registration_heads_and_branch_refs": stable,
            "result": "COMPLETE_METADATA_REVIEW" if complete else "PARTIAL_METADATA_REVIEW" if stable else "BLOCKED_UNSTABLE_OR_INCOMPLETE_BOUNDARY",
            "failures": sorted(set(failures)), "worktrees": reviewed, "local_branches": branches,
            "command_ledger": reader.commands, "elapsed_seconds": round(time.monotonic() - reader.started, 3),
            "immediate_deletion_certifications": 0, "config_or_source_content_opened_by_review": False,
            "remote_queried": False, "git_refs_or_index_written_by_review": False,
            "limitations": ["STATUS_INTERNAL_GIT_READS_ARE_NOT_SOURCE_CONTENT_EXPORT",
                            "IGNORED_DATA_OWNERSHIP_AND_PRIVATE_CAPSULE_DEPENDENCIES_UNVERIFIED",
                            "CLEAN_AND_MERGED_NEVER_AUTHORIZE_REMOVAL",
                            "WORKING_FILES_CAN_CHANGE_AFTER_STATUS_WITHOUT_CHANGING_HEAD",
                            "BOUNDARY_RECHECK_DOES_NOT_DETECT_AN_INTERVENING_CHANGE_THAT_WAS_REVERSED",
                            "LOCK_REASON_TEXT_AND_STATUS_FILENAMES_NOT_EXPORTED",
                            "NO_CAPSULE_MEMBER_READS_OR_RESTORATION_CERTIFICATION"]}


def summary(report):
    states = Counter(item["review_state"] for item in report["worktrees"])
    observed = [item for item in report["worktrees"] if item["review_state"] == "REVIEWED_METADATA_ONLY"]
    return {"contract": CONTRACT, "result": report["result"], "worktrees": len(report["worktrees"]),
            "local_branches": len(report["local_branches"]), "review_states": dict(sorted(states.items())),
            "stable_registration_heads_and_branch_refs": report["stable_registration_heads_and_branch_refs"],
            "observed_clean": sum(item["status"]["clean_in_observed_scope"] for item in observed),
            "observed_tracked_dirty": sum(item["status"]["tracked_changes"] > 0 for item in observed),
            "observed_untracked": sum(item["status"]["untracked_entries"] > 0 for item in observed),
            "observed_ancestor_of_master": sum(item["ancestry"]["ancestor_of_master"] for item in observed),
            "registered_locked": sum(item["registered_locked"] for item in report["worktrees"]),
            "registered_prunable": sum(item["registered_prunable"] for item in report["worktrees"]),
            "commands": len(report["command_ledger"]), "elapsed_seconds": report["elapsed_seconds"],
            "worktree_list_sha256": report["worktree_list_sha256"], "branch_state_sha256": report["branch_state_sha256"],
            "failures": report["failures"], "immediate_deletion_certifications": 0}
