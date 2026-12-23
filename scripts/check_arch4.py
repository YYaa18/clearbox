#!/usr/bin/env python3
"""ARCH-4 checker: ensure Agent frameworks are imported ONLY inside plugins/<framework>/.

Scans:
1. Static imports (ast.Import / ast.ImportFrom)
2. Dynamic imports (importlib.import_module / __import__)
3. Dependency declarations in pyproject.toml
4. Also prevents apps/server and packages/* from importing plugins/native directly.

Usage:
    python scripts/check_arch4.py
    python scripts/check_arch4.py --self-test
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_FRAMEWORKS: tuple[str, ...] = (
    "langchain",
    "langchain_core",
    "langchain_community",
    "langchain_openai",
    "langgraph",
    "llama_index",
    "llamaindex",
    "crewai",
    "autogen",
    "semantic_kernel",
    "dspy",
    "haystack",
    "clearbox_plugin_native",
    "clearbox_plugin_langchain",
    "clearbox_plugin_llamaindex",
)

FORBIDDEN_DEPS: tuple[str, ...] = (
    "langchain",
    "langgraph",
    "llama-index",
    "llamaindex",
    "crewai",
    "autogen",
    "pyautogen",
    "semantic-kernel",
    "dspy",
    "haystack",
    "clearbox-plugin-native",
    "clearbox-plugin-langchain",
    "clearbox-plugin-llamaindex",
)

SCAN_ROOTS = ("apps", "packages", "plugins/native")
DEP_FILES = (
    "pyproject.toml",
    "apps/server/pyproject.toml",
    "packages/spec/pyproject.toml",
    "packages/canonical-types/pyproject.toml",
    "packages/plugin-sdk-py/pyproject.toml",
    "plugins/native/pyproject.toml",
)


def _root_module(name: str) -> str:
    return name.split(".", 1)[0].strip().lower().replace("-", "_")


def _matches_forbidden(module_name: str, allow_prefix: str | None = None) -> bool:
    root = _root_module(module_name)
    if allow_prefix and root == allow_prefix:
        return False
    return root in FORBIDDEN_FRAMEWORKS or any(
        root.startswith(f"{fw}_") for fw in ("langchain", "langgraph", "llama_index", "llamaindex")
    )


def scan_python_file(path: Path, allow_prefix: str | None = None) -> list[str]:
    violations: list[str] = []
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _matches_forbidden(alias.name, allow_prefix):
                    violations.append(f"{path}:{node.lineno}: forbidden import '{alias.name}'")
        elif isinstance(node, ast.ImportFrom):
            if node.module and _matches_forbidden(node.module, allow_prefix):
                violations.append(f"{path}:{node.lineno}: forbidden from-import '{node.module}'")
        elif isinstance(node, ast.Call):
            func_name = None
            if isinstance(node.func, ast.Name):
                func_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                func_name = node.func.attr
            if func_name in {"import_module", "__import__"} and node.args:
                arg0 = node.args[0]
                if (
                    isinstance(arg0, ast.Constant)
                    and isinstance(arg0.value, str)
                    and _matches_forbidden(arg0.value, allow_prefix)
                ):
                    violations.append(
                        f"{path}:{node.lineno}: forbidden dynamic import '{arg0.value}'"
                    )
    return violations


def scan_pyproject(path: Path) -> list[str]:
    violations: list[str] = []
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    deps: list[str] = list(data.get("project", {}).get("dependencies", []))
    for opt_deps in data.get("project", {}).get("optional-dependencies", {}).values():
        deps.extend(opt_deps)
    for group_deps in data.get("dependency-groups", {}).values():
        for item in group_deps:
            if isinstance(item, str):
                deps.append(item)
    for dep in deps:
        pkg = re.split(r"[<>=!~;\[\s]", dep, maxsplit=1)[0].strip().lower()
        if any(pkg == f or pkg.startswith(f"{f}-") for f in FORBIDDEN_DEPS):
            violations.append(f"{path}: forbidden dependency '{dep}'")
    return violations


def run_scan(root: Path = ROOT) -> list[str]:
    violations: list[str] = []
    for rel_dir in SCAN_ROOTS:
        base = root / rel_dir
        if not base.exists():
            continue
        allow_prefix = "clearbox_plugin_native" if rel_dir == "plugins/native" else None
        for py_file in sorted(base.rglob("*.py")):
            parts = py_file.parts
            if any(skip in parts for skip in (".venv", "venv", "__pycache__", "build", "dist")):
                continue
            # Allow test files to test the checker or reference names as strings only;
            # AST scan still flags real imports even in tests.
            violations.extend(scan_python_file(py_file, allow_prefix=allow_prefix))

    for rel_file in DEP_FILES:
        dep_path = root / rel_file
        if dep_path.exists():
            violations.extend(scan_pyproject(dep_path))
    return violations


def self_test() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        bad_file = Path(tmp) / "bad_sample.py"
        bad_file.write_text(
            "import langchain\n"
            "from llama_index.core import Document\n"
            "import importlib\n"
            "m = importlib.import_module('langgraph.graph')\n",
            encoding="utf-8",
        )
        found = scan_python_file(bad_file)
        if len(found) != 3:
            print(f"ARCH-4 self-test FAILED: expected 3 violations, got {len(found)}: {found}")
            return 1
        print("ARCH-4 self-test PASSED: detected all 3 synthetic violations:")
        for line in found:
            print(f"  - {line}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="ARCH-4 import isolation scanner")
    parser.add_argument(
        "--self-test", action="store_true", help="Verify scanner catches violations"
    )
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    violations = run_scan(ROOT)
    if violations:
        print("ARCH-4 VIOLATIONS FOUND:", file=sys.stderr)
        for v in violations:
            print(f"  - {v}", file=sys.stderr)
        return 1
    print("ARCH-4 check PASSED: 0 forbidden framework imports or dependencies.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
