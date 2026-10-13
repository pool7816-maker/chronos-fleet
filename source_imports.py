"""Pure content-keyed import parsing; never caches file or runtime validation.

Callers still resolve every path and read/hash every source at each boundary.
Changing bytes invalidates parsing even when file size and mtime stay unchanged.
"""
from __future__ import annotations

import ast
from functools import lru_cache


@lru_cache(maxsize=256)
def local_imports(source: bytes, package: str) -> tuple[str, ...]:
    modules = []
    for node in ast.walk(ast.parse(source.decode("utf-8-sig"))):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                prefix = package.split(".")
                if node.level > len(prefix):
                    raise ValueError("ANNEX_RUNTIME_RELATIVE_IMPORT")
                base = ".".join(prefix[:len(prefix)-node.level+1] + ([base] if base else []))
            if base:
                modules.append(base)
                modules.extend(base + "." + alias.name for alias in node.names if alias.name != "*")
    return tuple(modules)
