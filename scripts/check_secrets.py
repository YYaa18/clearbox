#!/usr/bin/env python3
"""DOD-04 / NFR-08 secret scanner for source, fixtures, traces, and exports."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{12,}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("synthetic_secret", re.compile(r"\bcb_test_secret_[A-Za-z0-9_-]{6,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
)

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    "dist",
}
SKIP_EXTENSIONS = {".pyc", ".png", ".jpg", ".jpeg", ".gif", ".woff", ".woff2", ".mp4"}


def scan_paths(paths: list[Path], extra_literals: list[str] | None = None) -> list[str]:
    hits: list[str] = []
    for target in paths:
        if target.is_file():
            files = [target]
        elif target.is_dir():
            files = sorted(target.rglob("*"))
        else:
            continue
        for file_path in files:
            if not file_path.is_file():
                continue
            if any(part in SKIP_DIRS for part in file_path.parts):
                continue
            if file_path.suffix.lower() in SKIP_EXTENSIONS:
                continue
            # Never scan this scanner's own regex definitions.
            if file_path.name == "check_secrets.py":
                continue
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for label, pattern in SECRET_PATTERNS:
                for match in pattern.finditer(content):
                    line_no = content.count("\n", 0, match.start()) + 1
                    hits.append(f"{file_path}:{line_no}: matched pattern '{label}'")
            if extra_literals:
                for literal in extra_literals:
                    if literal and literal in content:
                        idx = content.index(literal)
                        line_no = content.count("\n", 0, idx) + 1
                        hits.append(f"{file_path}:{line_no}: matched forbidden literal secret")
    return hits


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan repository or evidence for secrets")
    parser.add_argument("targets", nargs="*", help="Paths to scan (default: repo roots)")
    parser.add_argument(
        "--forbid", action="append", default=[], help="Extra literal secret to check"
    )
    args = parser.parse_args()

    if args.targets:
        targets = [Path(t) for t in args.targets]
    else:
        targets = [
            ROOT / p
            for p in ("apps", "packages", "plugins", "fixtures", "scripts", "docs", ".github")
            if (ROOT / p).exists()
        ]
    hits = scan_paths(targets, extra_literals=args.forbid)
    if hits:
        print("SECRET SCAN FAILED (do not print raw values):", file=sys.stderr)
        for h in hits:
            print(f"  - {h}", file=sys.stderr)
        return 1
    print(f"Secret scan PASSED: 0 hits across {len(targets)} target(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
