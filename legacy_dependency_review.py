"""Bounded static dependency evidence, without importing the inspected source.

The graph is a conservative projection of supplied bytes. References, missing
references, and a selected manifest never certify that a file may be deleted.
No filesystem, application, database, package discovery, or network access.
"""
from __future__ import annotations

import ast
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import PurePosixPath
import re

CONTRACT = "chronos.legacy_dependency_review.v1"
MAX_FILES = 2000
MAX_FILE_BYTES = 2_000_000
MAX_TOTAL_BYTES = 40_000_000
MAX_AST_NODES = 200_000
MAX_FINDINGS = 100_000
MAX_MANIFEST_BYTES = 2_000_000
MAX_TARGETS = 100
SOURCE_SUFFIXES = frozenset({".py", ".md", ".ps1", ".cmd", ".bat", ".toml", ".ini",
                             ".txt", ".yaml", ".yml", ".ts", ".tsx", ".js", ".mjs"})
DEFAULT_TARGETS = (
    "pages/02_manual_input.py", "manual_observations.py", "platform_observation_commands.py",
    "advisor/providers/__init__.py", "advisor/providers/api.py", "advisor/providers/codex_subscription.py",
    "pages/01_dashboard.py", "pages/05_comparison.py", "pages/06_backtest.py",
    "link_legacy_cash.py", "legacy_cash_rules.py", "cleanup_orphan_keywords.py", "reconcile_local_fallback.py",
    "annex_runtime_registry.py", "annex_generation_runtime.py", "annex_runtime_archive.py",
    "annex_generation_archive.py", "source_imports.py", "recovery_kit.py", "recovery_vault.py", "drive_backup.py",
)
FROZEN_PROVIDERS = ("annex_runtime_registry.py", "annex_generation_runtime.py")
_HASH = re.compile(r"[0-9a-f]{64}")
_MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


class DependencyReviewError(ValueError):
    """Safe error codes only: inspected content must not reach diagnostics."""


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def relative_source(name):
    if (not isinstance(name, str) or len(name) > 512 or not name or "\\" in name or ":" in name
            or any(ord(char) < 32 for char in name)):
        raise DependencyReviewError("SOURCE_PATH")
    path = PurePosixPath(name)
    if (path.is_absolute() or path.as_posix() != name or any(part in {".", ".."} for part in path.parts)
            or path.suffix.lower() not in SOURCE_SUFFIXES):
        raise DependencyReviewError("SOURCE_PATH")
    if (any(part.casefold() in {".git", "logs", "venv", ".venv", "node_modules", ".env"}
            for part in path.parts) or path.name.casefold().startswith(".env.")):
        raise DependencyReviewError("EXCLUDED_SOURCE_PATH")
    return name


def source_categories(name):
    """These are lexical source categories, not operational-use certification."""
    low = name.casefold()
    categories = []
    if PurePosixPath(low).name in {"legacy_dependency_review.py", "inspect_legacy_dependencies.py"}:
        categories.append("DEPENDENCY_REVIEW_TOOL_SOURCE")
    if low.startswith("tests/"):
        categories.append("TEST")
    if low.endswith(".md"):
        categories.append("DOCUMENTATION")
    if any(word in low for word in ("setup", "install", "scheduler", "unattended")):
        categories.append("INSTALLATION_OR_SCHEDULING_SOURCE")
    if any(word in low for word in ("recovery", "restore", "backup", "archive", "capsule")):
        categories.append("RECOVERY_OR_ARCHIVE_SOURCE")
    if low.endswith((".ps1", ".cmd", ".bat")):
        categories.append("SHELL_ENTRYPOINT_SOURCE")
    return categories or ["SOURCE"]


def _module_name(name):
    if not name.endswith(".py"):
        return None
    module = name[:-3].replace("/", ".")
    if module.endswith(".__init__"):
        module = module[:-9]
    return module if _MODULE.fullmatch(module) else None


def _indexes(names):
    modules = defaultdict(list)
    for name in names:
        module = _module_name(name)
        if module:
            modules[module].append(name)
    return dict(modules)


def _resolve(module, modules):
    # Importing a submodule also consumes every present package initializer.
    names = set(modules.get(module, ()))
    pieces = module.split(".")
    for index in range(1, len(pieces)):
        names.update(name for name in modules.get(".".join(pieces[:index]), ())
                     if name.endswith("/__init__.py"))
    return names


def _relative_module(raw, level, package):
    pieces = package.split(".") if package else []
    if level > len(pieces):
        raise DependencyReviewError("RELATIVE_IMPORT_UNRESOLVED")
    return ".".join(pieces[:len(pieces) - level + 1] + ([raw] if raw else []))


class _Inspection(ast.NodeVisitor):
    def __init__(self, name, tree, modules, add, string_matches):
        self.name, self.modules, self.add, self.string_matches = name, modules, add, string_matches
        module = _module_name(name) or ""
        self.package = module if name.endswith("/__init__.py") else module.rpartition(".")[0]
        self.scope = []
        self.graph = set()
        self.import_statements = 0
        self.unresolved_static = 0
        # Aliases are deliberately source-wide candidates. Shadowing/data flow
        # are not proved; no alias resolution is treated as runtime certainty.
        self.aliases = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.aliases[alias.asname or alias.name.split(".")[0]] = (
                        alias.name if alias.asname else alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                for alias in node.names:
                    self.aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    def evidence(self, kind, node, **extra):
        self.add({"source": self.name, "line": node.lineno, "kind": kind,
                  "scope": ".".join(self.scope) or "<module>", **extra})

    def edge(self, module, node, kind):
        resolved = _resolve(module, self.modules)
        if not resolved:
            self.unresolved_static += kind == "STATIC_IMPORT"
        if kind == "STATIC_IMPORT":
            self.graph.update(resolved)
        for target in sorted(resolved):
            self.evidence(kind, node, target=target)
        return resolved

    def visit_Import(self, node):
        self.import_statements += 1
        for alias in node.names:
            self.edge(alias.name, node, "STATIC_IMPORT")

    def visit_ImportFrom(self, node):
        self.import_statements += 1
        try:
            base = _relative_module(node.module or "", node.level, self.package) if node.level else (node.module or "")
        except DependencyReviewError:
            self.evidence("RELATIVE_IMPORT_UNRESOLVED", node)
            return
        if base:
            self.edge(base, node, "STATIC_IMPORT")
            for alias in node.names:
                if alias.name != "*":
                    # This might be an attribute, so absence is not a missing
                    # file claim. Present submodules are conservative edges.
                    for target in sorted(_resolve(base + "." + alias.name, self.modules)):
                        self.graph.add(target)
                        self.evidence("STATIC_IMPORT", node, target=target)

    def _function(self, node):
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _function

    def visit_Constant(self, node):
        if isinstance(node.value, str):
            self.string_matches(node.value, self.name, node.lineno, ".".join(self.scope) or "<module>")

    def _call_name(self, node):
        if isinstance(node, ast.Name):
            return self.aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            prefix = self._call_name(node.value)
            return prefix + "." + node.attr if prefix else ""
        return ""

    def visit_Call(self, node):
        call = self._call_name(node.func)
        if call in {"importlib.import_module", "__import__", "builtins.__import__", "runpy.run_module"}:
            first = node.args[0] if node.args else next((item.value for item in node.keywords if item.arg == "name"), None)
            module = first.value if isinstance(first, ast.Constant) and isinstance(first.value, str) else None
            if module and module.startswith(".") and call == "importlib.import_module":
                package_arg = node.args[1] if len(node.args) > 1 else next((item.value for item in node.keywords if item.arg == "package"), None)
                package = (package_arg.value if isinstance(package_arg, ast.Constant) and isinstance(package_arg.value, str)
                           else self.package if isinstance(package_arg, ast.Name) and package_arg.id == "__package__" else None)
                try:
                    module = _relative_module(module.lstrip("."), len(module) - len(module.lstrip(".")), package or "")
                except DependencyReviewError:
                    module = None
            if module and _MODULE.fullmatch(module):
                if not self.edge(module, node, "DYNAMIC_LITERAL_IMPORT_CANDIDATE"):
                    self.evidence("DYNAMIC_LITERAL_NOT_IN_SELECTED_SOURCE", node)
            else:
                self.evidence("DYNAMIC_IMPORT_UNRESOLVED", node)
        elif call in {"runpy.run_path", "importlib.util.spec_from_file_location",
                      "importlib.machinery.SourceFileLoader"}:
            self.evidence("DYNAMIC_FILE_LOADING_UNRESOLVED", node)
        elif call in {"exec", "eval", "compile", "builtins.exec", "builtins.eval", "builtins.compile"}:
            self.evidence("CODE_EVALUATION_UNRESOLVED", node)
        self.generic_visit(node)


def _manifest_review(raw, expected_sha, targets):
    if (not isinstance(raw, bytes) or len(raw) > MAX_MANIFEST_BYTES or not isinstance(expected_sha, str)
            or not _HASH.fullmatch(expected_sha) or hashlib.sha256(raw).hexdigest() != expected_sha):
        raise DependencyReviewError("MANIFEST_SIZE_OR_PIN")

    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise DependencyReviewError("MANIFEST_DUPLICATE_KEY")
            value[key] = item
        return value

    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
        payload = value["payload"]
        contract = payload["contract"]
        files = payload["files"]
        if (set(value) != {"payload", "sha256"} or value["sha256"] != digest(payload)
                or contract not in {"chronos.annex_runtime_manifest.v1", "chronos.annex_generation_runtime.v1"}
                or not isinstance(files, dict) or not files or len(files) > MAX_FILES):
            raise DependencyReviewError("MANIFEST_SCHEMA")
        for name, sha in files.items():
            relative_source(name)
            if not name.endswith(".py") or not isinstance(sha, str) or not _HASH.fullmatch(sha):
                raise DependencyReviewError("MANIFEST_MEMBER")
    except (KeyError, TypeError, UnicodeError, RecursionError, json.JSONDecodeError):
        raise DependencyReviewError("MANIFEST_SCHEMA") from None
    return {"file_sha256": expected_sha, "contract": contract, "file_count": len(files),
            "selected_target_members": sorted(set(files) & set(targets)),
            "member_metadata_sha256": digest(files), "member_contents_opened": False,
            "bundle_verified": False, "ownership_verified": False}


def review_sources(sources, *, targets=DEFAULT_TARGETS, selected_manifests=()):
    """Return deterministic metadata only. sources is an explicitly selected map.

    selected_manifests contains (bytes, independent exact-file SHA) pairs. Only
    frozen manifest metadata is accepted; listed members are never opened.
    """
    if not isinstance(sources, dict) or not sources or len(sources) > MAX_FILES:
        raise DependencyReviewError("SOURCE_COUNT")
    if (not isinstance(targets, (tuple, list)) or not targets or len(targets) > MAX_TARGETS
            or len(set(targets)) != len(targets)):
        raise DependencyReviewError("TARGETS")
    targets = tuple(sorted(relative_source(name) for name in targets))
    inventory, texts, total = {}, {}, 0
    for name, raw in sorted(sources.items()):
        relative_source(name)
        if not isinstance(raw, bytes) or len(raw) > MAX_FILE_BYTES:
            raise DependencyReviewError("SOURCE_FILE_BYTES")
        total += len(raw)
        if total > MAX_TOTAL_BYTES:
            raise DependencyReviewError("SOURCE_TOTAL_BYTES")
        try:
            texts[name] = raw.decode("utf-8-sig")
        except UnicodeError:
            raise DependencyReviewError("SOURCE_ENCODING") from None
        inventory[name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                           "lf_sha256": hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest()}
    modules = _indexes(sources)
    aliases = defaultdict(set)
    for target in targets:
        aliases[target].add((target, "PATH"))
        module = _module_name(target)
        if module:
            aliases[module].add((target, "MODULE"))
        if PurePosixPath(target).name != target:
            aliases[PurePosixPath(target).name].add((target, "BASENAME_CANDIDATE"))
    # Longest-first tokens plus identifier boundaries avoid substring matches.
    token = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(re.escape(value) for value in sorted(aliases, key=lambda item: (-len(item), item)))
                       + r")(?![A-Za-z0-9_])")
    findings, seen, graph, trees = [], set(), {}, {}
    all_import_edges, statement_count, unresolved_static = 0, 0, 0

    def add(item):
        nonlocal all_import_edges
        if item["kind"] == "STATIC_IMPORT":
            all_import_edges += 1
        if "target" in item and item["target"] not in targets:
            return
        key = tuple(sorted(item.items()))
        if key not in seen:
            if len(findings) >= MAX_FINDINGS:
                raise DependencyReviewError("FINDING_COUNT")
            seen.add(key)
            findings.append({**item, "source_categories": source_categories(item["source"])})

    def string_matches(value, name, line, scope="<text>"):
        for match in token.finditer(value.replace("\\", "/")):
            for target, strength in sorted(aliases[match.group()]):
                add({"source": name, "line": line, "kind": "STRING_REFERENCE_CANDIDATE",
                     "scope": scope, "target": target, "match_strength": strength})
        if re.search(r"(?<![A-Za-z0-9_])legacy_v5(?![A-Za-z0-9_])", value):
            add({"source": name, "line": line, "kind": "LEGACY_POLICY_HISTORY_MARKER", "scope": scope})

    for name, text in texts.items():
        if name.endswith(".py"):
            try:
                tree = ast.parse(text)
                if sum(1 for _ in ast.walk(tree)) > MAX_AST_NODES:
                    raise DependencyReviewError("AST_NODE_COUNT")
            except (SyntaxError, RecursionError) as exc:
                add({"source": name, "line": getattr(exc, "lineno", 0) or 0,
                     "kind": "PYTHON_PARSE_UNRESOLVED", "scope": "<module>"})
                graph[name] = set()
                continue
            trees[name] = tree
            inspector = _Inspection(name, tree, modules, add, string_matches)
            try:
                inspector.visit(tree)
            except RecursionError:
                raise DependencyReviewError("AST_DEPTH") from None
            graph[name] = inspector.graph
            statement_count += inspector.import_statements
            unresolved_static += inspector.unresolved_static
        else:
            for line, value in enumerate(text.splitlines(), 1):
                string_matches(value, name, line)

    projections = []
    for provider in FROZEN_PROVIDERS:
        if provider not in trees:
            projections.append({"provider": provider, "status": "PROVIDER_NOT_PARSED"})
            continue
        seeds = []
        seed_assignments = 0
        for node in trees[provider].body:
            if isinstance(node, ast.Assign) and any(isinstance(item, ast.Name) and item.id == "SEEDS" for item in node.targets):
                seed_assignments += 1
                if isinstance(node.value, (ast.Tuple, ast.List)) and all(isinstance(item, ast.Constant) and isinstance(item.value, str) for item in node.value.elts):
                    seeds.append(tuple(item.value for item in node.value.elts))
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign)) and isinstance(node.target, ast.Name) and node.target.id == "SEEDS":
                seed_assignments += 1
        if (seed_assignments != 1 or len(seeds) != 1 or not seeds[0] or len(seeds[0]) > 32
                or any(not _MODULE.fullmatch(item) or item not in modules for item in seeds[0])):
            projections.append({"provider": provider, "status": "SEEDS_UNRESOLVED"})
            continue
        todo = set().union(*(_resolve(item, modules) for item in seeds[0]))
        visited = set()
        while todo:
            current = todo.pop()
            if current in visited:
                continue
            visited.add(current)
            todo.update(graph.get(current, set()) - visited)
        members = {name: inventory[name]["lf_sha256"] for name in sorted(visited)}
        unresolved = [{key: item[key] for key in ("source", "line", "kind")}
                      for item in findings if item["source"] in visited and "target" not in item
                      and item["kind"] != "LEGACY_POLICY_HISTORY_MARKER"]
        unresolved.sort(key=lambda item: (item["source"], item["line"], item["kind"]))
        projections.append({"provider": provider, "status": "CURRENT_STATIC_CLOSURE_PROJECTION",
                            "seeds": list(seeds[0]), "files_lf_sha256": members,
                            "closure_sha256": digest(members), "selected_target_members": sorted(visited & set(targets)),
                            "unresolved_loading_or_parse_evidence": unresolved,
                            "runtime_or_old_capsule_verified": False})

    findings.sort(key=lambda item: (item["source"], item["line"], item["kind"], item.get("target", ""), item.get("scope", ""), item.get("match_strength", "")))
    targets_report = []
    for target in targets:
        incoming = [item for item in findings if item.get("target") == target and item["source"] != target]
        counts = dict(sorted(Counter(item["kind"] for item in incoming).items()))
        targets_report.append({"path": target, "present_in_selected_source": target in sources,
                               "incoming_evidence_count": len(incoming), "incoming_kinds": counts,
                               "review_state": "DEPENDENCIES_OR_CANDIDATES_FOUND" if incoming else "NO_REFERENCE_FOUND_IN_SELECTED_STATIC_SCOPE",
                               "safe_to_delete": False})
    if not isinstance(selected_manifests, (list, tuple)) or len(selected_manifests) > 16:
        raise DependencyReviewError("MANIFEST_COUNT")
    manifests = [_manifest_review(raw, pin, targets) for raw, pin in selected_manifests]
    return {"contract": CONTRACT, "scope": "STATIC_METADATA_REVIEW_ONLY", "source_sha256": digest(inventory),
            "source_inventory": inventory, "source_files": len(inventory), "source_bytes": total,
            "static_import_statements": statement_count, "static_local_edge_evidence_count": all_import_edges,
            "unresolved_static_module_candidates": unresolved_static,
            "ambiguous_module_names": sorted(name for name, files in modules.items() if len(files) > 1),
            "targets": targets_report, "findings": findings, "frozen_closure_projections": projections,
            "selected_manifest_metadata": manifests, "immediate_deletion_certifications": 0,
            "inspected_source_executed": False, "application_or_database_opened": False,
            "limitations": ["STATIC_REFERENCES_ARE_CANDIDATES_NOT_RUNTIME_USE_PROOF",
                            "ZERO_REFERENCES_DO_NOT_AUTHORIZE_DELETION",
                            "DYNAMIC_ALIAS_SHADOWING_AND_DATA_FLOW_NOT_RESOLVED",
                            "UNRESOLVED_STATIC_IMPORTS_MAY_BE_EXTERNAL_OR_ABSENT_LOCAL_SOURCE",
                            "TEXT_AND_BASENAME_MATCHES_CAN_BE_HISTORICAL_OR_AMBIGUOUS",
                            "UNTRACKED_IGNORED_INSTALLATION_AND_RUNTIME_STATE_NOT_INSPECTED",
                            "OLD_WORKTREES_OWNERSHIP_AND_UNSELECTED_PRIVATE_CAPSULES_NOT_INSPECTED",
                            "SELECTED_MANIFESTS_ARE_PINNED_METADATA_ONLY_MEMBERS_NOT_OPENED",
                            "REPLACEMENT_COMPLETENESS_AND_RESTORATION_DEPENDENCIES_NOT_CERTIFIED"]}
