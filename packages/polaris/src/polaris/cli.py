"""CLI entry points for Polaris."""

from __future__ import annotations

import asyncio
import json
import os
import sys

from polaris.config import PolarisConfig, find_config, init_config_dir
from polaris.parsing.grammar_loader import detect_language, parse_source
from polaris.parsing.python_indexer import PythonIndexer
from polaris.parsing.cpp_indexer import CppIndexer
from polaris.parsing.go_indexer import GoIndexer
from polaris.parsing.java_indexer import JavaIndexer
from polaris.parsing.typescript_indexer import TypeScriptIndexer, JavaScriptIndexer
from polaris.parsing.rust_indexer import RustIndexer
from polaris.parsing.base import LanguageRegistry
from polaris.storage.db import PolarisDb
from polaris.storage.writer import FileRecord, SymbolWriter, compute_content_hash
from polaris.storage.query import QueryService


def _build_registry() -> LanguageRegistry:
    registry = LanguageRegistry()
    registry.register(PythonIndexer())
    registry.register(CppIndexer())
    registry.register(GoIndexer())
    registry.register(JavaIndexer())
    registry.register(TypeScriptIndexer())
    registry.register(JavaScriptIndexer())
    registry.register(RustIndexer())
    return registry


def cmd_init(args: list[str]) -> None:
    root = args[0] if args else os.getcwd()
    path = init_config_dir(root)
    print(f"Initialized Polaris config at {path}")


def cmd_index(args: list[str]) -> None:
    cfg = find_config(args[0] if args else None)
    registry = _build_registry()
    active_exts = cfg.active_extensions() & registry.supported_extensions

    with PolarisDb(cfg.db_path) as db:
        writer = SymbolWriter(db)
        count = 0
        for dirpath, dirnames, filenames in os.walk(cfg.root):
            dirnames[:] = [d for d in dirnames if d not in cfg.ignore_dirs]
            for fname in filenames:
                ext = os.path.splitext(fname)[1].lower()
                if ext not in active_exts:
                    continue
                filepath = os.path.join(dirpath, fname)
                relpath = os.path.relpath(filepath, cfg.root)
                stat = os.stat(filepath)
                if stat.st_size > cfg.max_file_size_bytes:
                    continue

                lang = detect_language(ext)
                if not lang:
                    continue
                indexer = registry.get_by_name(lang)
                if not indexer:
                    continue

                try:
                    source = open(filepath, "rb").read()
                    tree = parse_source(lang, source)
                    result = indexer.index_file(relpath, source, tree)
                    result.file.mtime = stat.st_mtime
                    result.file.size = stat.st_size
                    result.file.content_hash = compute_content_hash(filepath)
                    writer.write_file_result(result)
                    count += 1
                except Exception as e:
                    print(f"Error indexing {relpath}: {e}", file=sys.stderr)

    print(f"Indexed {count} files. Database: {cfg.db_path}")


def cmd_query(args: list[str]) -> None:
    if len(args) < 1:
        print("Usage: polaris query <method> [param=value ...]", file=sys.stderr)
        sys.exit(1)

    method = args[0]
    params: dict[str, str] = {}
    for arg in args[1:]:
        if "=" in arg:
            k, v = arg.split("=", 1)
            params[k] = v

    cfg = find_config()
    with PolarisDb(cfg.db_path) as db:
        qs = QueryService(db)
        handler = getattr(qs, method, None)
        if not handler:
            print(f"Unknown query method: {method}", file=sys.stderr)
            sys.exit(1)
        result = handler(**params)
        print(json.dumps(result, indent=2))


def cmd_daemon(args: list[str]) -> None:
    action = args[0] if args else "start"
    cfg = find_config()

    if action == "start":
        from pydaemon import DaemonServer, DaemonConfig
        from polaris.services.query_service import PolarisQueryDaemonService

        daemon_cfg = DaemonConfig(grace_period_seconds=cfg.daemon_grace_period)
        server = DaemonServer(root=cfg.root, config_dir=cfg.config_dir, config=daemon_cfg)
        server.register(PolarisQueryDaemonService(cfg.db_path))

        async def _run() -> None:
            port = await server.start()
            print(f"Polaris daemon listening on port {port}")
            await server.serve_forever()

        asyncio.run(_run())

    elif action == "status":
        from pydaemon import DaemonClient, DaemonConfig
        from pydaemon.lockfile import Lockfile

        daemon_cfg = DaemonConfig()
        lockfile_path = os.path.join(cfg.config_path, daemon_cfg.lockfile_name)
        lockfile = Lockfile(lockfile_path)
        info = lockfile.read()
        if info and not lockfile.is_stale():
            print(f"Daemon running: pid={info.pid}, port={info.port}, started={info.started}")
        else:
            print("No daemon running.")

    elif action == "stop":
        print("Send SIGTERM to the daemon process, or it will auto-stop after grace period.")


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print("Usage: polaris <command> [args...]")
        print("Commands: init, index, query, daemon")
        sys.exit(1)

    cmd = args[0]
    rest = args[1:]
    dispatch = {
        "init": cmd_init,
        "index": cmd_index,
        "query": cmd_query,
        "daemon": cmd_daemon,
    }
    handler = dispatch.get(cmd)
    if not handler:
        print(f"Unknown command: {cmd}", file=sys.stderr)
        sys.exit(1)
    handler(rest)


if __name__ == "__main__":
    main()
