""".polaris/config.json discovery and loading."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


DEFAULT_CONFIG_DIR = ".polaris"
DEFAULT_DB_NAME = "index.db"

DEFAULT_EXTENSIONS: dict[str, list[str]] = {
    "cpp": [".cpp", ".cxx", ".cc", ".c", ".h", ".hpp", ".hxx", ".hh", ".inl"],
    "python": [".py", ".pyi"],
    "typescript": [".ts", ".tsx", ".js", ".jsx"],
    "go": [".go"],
    "rust": [".rs"],
    "java": [".java"],
}

DEFAULT_IGNORE_DIRS = [
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".tox",
    "venv", ".venv", "env", ".env", "build", "dist", "target",
    ".polaris", "out", "bin", "obj",
]


@dataclass
class PolarisConfig:
    root: str = ""
    config_dir: str = DEFAULT_CONFIG_DIR
    db_name: str = DEFAULT_DB_NAME
    languages: list[str] = field(default_factory=lambda: list(DEFAULT_EXTENSIONS.keys()))
    extensions: dict[str, list[str]] = field(default_factory=lambda: dict(DEFAULT_EXTENSIONS))
    ignore_dirs: list[str] = field(default_factory=lambda: list(DEFAULT_IGNORE_DIRS))
    include_patterns: list[str] = field(default_factory=list)
    exclude_patterns: list[str] = field(default_factory=list)
    max_file_size_bytes: int = 5 * 1024 * 1024
    parallel_workers: int = 0
    embedding_model: str = "all-MiniLM-L6-v2"
    daemon_grace_period: float = 60.0

    @property
    def config_path(self) -> str:
        return os.path.join(self.root, self.config_dir)

    @property
    def db_path(self) -> str:
        return os.path.join(self.config_path, self.db_name)

    def active_extensions(self) -> set[str]:
        result: set[str] = set()
        for lang in self.languages:
            result.update(self.extensions.get(lang, []))
        return result


def find_config(start_dir: str | None = None) -> PolarisConfig:
    """Walk up from start_dir to find .polaris/config.json. Falls back to defaults."""
    start = Path(start_dir or os.getcwd()).resolve()
    current = start
    while True:
        config_file = current / DEFAULT_CONFIG_DIR / "config.json"
        if config_file.exists():
            return load_config(str(current), str(config_file))
        parent = current.parent
        if parent == current:
            break
        current = parent
    return PolarisConfig(root=str(start))


def load_config(root: str, config_file: str) -> PolarisConfig:
    with open(config_file, encoding="utf-8") as f:
        data = json.load(f)

    cfg = PolarisConfig(root=root)
    for key in (
        "config_dir", "db_name", "languages", "ignore_dirs",
        "include_patterns", "exclude_patterns", "max_file_size_bytes",
        "parallel_workers", "embedding_model", "daemon_grace_period",
    ):
        if key in data:
            setattr(cfg, key, data[key])

    if "extensions" in data:
        for lang, exts in data["extensions"].items():
            cfg.extensions[lang] = exts

    return cfg


def init_config_dir(root: str, config_dir: str = DEFAULT_CONFIG_DIR) -> str:
    path = os.path.join(root, config_dir)
    os.makedirs(path, exist_ok=True)
    config_file = os.path.join(path, "config.json")
    if not os.path.exists(config_file):
        default = PolarisConfig(root=root)
        with open(config_file, "w", encoding="utf-8") as f:
            json.dump({
                "languages": default.languages,
                "ignore_dirs": default.ignore_dirs,
            }, f, indent=2)
    return path
