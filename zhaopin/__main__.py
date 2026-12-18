# -*- coding: utf-8 -*-
"""命令行入口：python -m zhaopin <collect|apply|run> [选项]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .client import Client, ZhaopinError, load_cookie_header
from .pipeline import apply_jobs, collect, load_config
from .state import Store

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config.json"
DEFAULT_DB = ROOT / "data" / "jobs.db"


def _common_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--cookie-file", default=None)
    ap.add_argument("--pages", type=int, default=None, help="每个关键词/城市最多翻几页")
    ap.add_argument("--limit", type=int, default=None, help="本次最多投几份")
    return ap


def main(argv: list[str] | None = None) -> int:
    common = _common_parser()
    ap = argparse.ArgumentParser(prog="zhaopin", description="智联招聘自动投递")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("collect", parents=[common], help="只采集+打分")
    p = sub.add_parser("apply", parents=[common], help="投递（默认预检，加 --yes 才真投）")
    p.add_argument("--yes", action="store_true")
    p = sub.add_parser("run", parents=[common], help="采集+投递（加 --yes 才真投）")
    p.add_argument("--yes", action="store_true")

    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    store = Store(args.db)
    try:
        cookie = load_cookie_header(args.cookie_file)
    except ZhaopinError as e:
        print("❌", e)
        return 2
    client = Client(cookie)

    if args.cmd == "collect":
        print("【采集】")
        collect(client, cfg, store, max_pages=args.pages)
        print("  库内：", store.stats())
    elif args.cmd == "apply":
        dry = not getattr(args, "yes", False)
        print("【投递】" + ("预检" if dry else "正式"))
        apply_jobs(client, cfg, store, dry_run=dry, limit=args.limit)
        print("  库内：", store.stats())
    else:
        print("【采集】")
        collect(client, cfg, store, max_pages=args.pages)
        print("  库内：", store.stats())
        dry = not getattr(args, "yes", False)
        print("【投递】" + ("预检" if dry else "正式"))
        apply_jobs(client, cfg, store, dry_run=dry, limit=args.limit)
        print("  库内：", store.stats())
    store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
