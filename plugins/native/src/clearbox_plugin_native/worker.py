"""Standalone worker entrypoint: ``python -m clearbox_plugin_native.worker``."""

from __future__ import annotations

from pathlib import Path

from clearbox_plugin_sdk import serve_plugin


def _find_plugin_dir() -> Path:
    # Navigate from src/clearbox_plugin_native/worker.py -> plugins/native/
    return Path(__file__).resolve().parents[2]


if __name__ == "__main__":
    serve_plugin(_find_plugin_dir())
