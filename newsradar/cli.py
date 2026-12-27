"""Command line interface: python -m newsradar <command>."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import date
from pathlib import Path

from . import __version__
from .config import archive_dir, data_dir, load_config
from .editor import run_editor
from .history import run_history
from .prepare import prepare
from .publish import publish_digest, publish_file
from .render import normalize_payload, render_html, write_outputs
from .validate import load_digest, validate_file
from .watch import run_watch

PRESETS_DIR = Path(__file__).resolve().parent.parent / "presets"


def _utf8_stdio():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass


def _cfg(args):
    try:
        return load_config(args.config)
    except FileNotFoundError as ex:
        sys.exit(f"✗ {ex}")


def cmd_init(args):
    target_dir = Path(args.dir).expanduser().resolve() if args.dir else Path.cwd()
    target_dir.mkdir(parents=True, exist_ok=True)
    preset = PRESETS_DIR / f"{args.preset}.json"
    if not preset.is_file():
        names = sorted(p.stem for p in PRESETS_DIR.glob("*.json"))
        sys.exit(f"✗ 未知预设 {args.preset!r}，可选：{names}")
    target = target_dir / "config.json"
    if target.exists() and not args.force:
        sys.exit(f"✗ {target} 已存在；加 --force 覆盖")
    shutil.copyfile(preset, target)
    (target_dir / "data").mkdir(exist_ok=True)
    print(f"✓ 已写入 {target}")
    print("下一步：")
    print(f"  python -m newsradar --config {target} prepare")
    print(f"  （Agent 模式：按 prompts/editor.md 写出简报 JSON）")
    print(f"  python -m newsradar --config {target} publish <news.json>")
    return 0


def cmd_prepare(args):
    cfg = _cfg(args)
    prepare(cfg, today=date.fromisoformat(args.today) if args.today else None)
    return 0


def cmd_watch(args):
    cfg = _cfg(args)
    result, path = run_watch(cfg)
    s = result["stats"]
    print(f"watch: raw={s.get('raw', 0)} fresh={s.get('fresh', 0)} hits={s.get('hits', 0)} -> {path}")
    return 0


def cmd_history(args):
    cfg = _cfg(args)
    result, path = run_history(cfg, today=date.fromisoformat(args.today) if args.today else None,
                               queries=args.query or None,
                               out_path=args.out or None)
    for q in result["queries"]:
        print(f"▸ {q['query']}")
        for m in q["matches"]:
            print(f"    [{m['date']}] {m['title']}  ({m['score']:.2f})")
    print(f"corpus_digests={result['corpus_digests']} corpus_items={result['corpus_items']} "
          f"queries={result['queries_total']} queries_with_hits={result['queries_with_hits']} -> {path}")
    return 0


def cmd_editor(args):
    cfg = _cfg(args)
    run_editor(cfg, today=date.fromisoformat(args.today) if args.today else None,
               mechanical=True if args.mechanical else None)
    return 0


def cmd_validate(args):
    cfg = _cfg(args)
    try:
        _payload, errors, warnings = validate_file(args.json, cfg, require_traceable=not args.no_traceable)
    except (FileNotFoundError, ValueError) as ex:
        print(f"✗ {ex}", file=sys.stderr)
        return 2
    for w in warnings:
        print(f"⚠️  {w}", file=sys.stderr)
    for e in errors:
        print(f"✗ {e}", file=sys.stderr)
    if errors:
        print(f"✗ 校验失败：{len(errors)} 个错误，{len(warnings)} 条警告", file=sys.stderr)
        return 3
    print(f"✓ 校验通过（{len(warnings)} 条警告）")
    return 0


def cmd_render(args):
    cfg = _cfg(args)
    try:
        payload = load_digest(args.json)
    except (FileNotFoundError, ValueError) as ex:
        print(f"✗ {ex}", file=sys.stderr)
        return 2
    try:
        normalised, warnings = normalize_payload(payload, cfg)
    except ValueError as ex:
        print(f"✗ {ex}", file=sys.stderr)
        return 3
    for w in warnings:
        print(f"⚠️  {w}", file=sys.stderr)
    if args.check:
        html_text = render_html(normalised, cfg, args.theme)
        n = sum(len(s.get("items") or []) for s in normalised["sections"])
        print(f"✓ 校验通过：{len(normalised['sections'])} 个板块 / {n} 条 / {len(warnings)} 条警告")
        print(f"  目标：{args.outdir or data_dir(cfg)}")
        print(f"  HTML 大小：{len(html_text.encode('utf-8'))} bytes")
        return 0
    html_path, txt_path = write_outputs(normalised, cfg, outdir=args.outdir, theme=args.theme)
    body = html_path.read_text(encoding="utf-8")
    print(f"✓ HTML  {html_path}  ({len(body.encode('utf-8'))} bytes)")
    print(f"✓ TXT   {txt_path}")
    return 0


def cmd_publish(args):
    cfg = _cfg(args)
    result = publish_file(args.json, cfg, outdir=args.outdir, theme=args.theme,
                          archive=False if args.no_archive else None,
                          require_traceable=not args.no_traceable)
    for w in result.get("warnings") or []:
        print(f"⚠️  {w}", file=sys.stderr)
    for e in result.get("errors") or []:
        print(f"✗ {e}", file=sys.stderr)
    if not result.get("ok"):
        print(f"✗ 发布失败（exit {result.get('code')}）", file=sys.stderr)
        return int(result.get("code", 3))
    d = result.get("deliver")
    if d and d.get("returncode") not in (0, None):
        print(f"⚠️  deliver 命令退出码 {d.get('returncode')}: {d.get('stderr', '')[:300]}", file=sys.stderr)
    print(f"✓ 已发布：{result['html_path']}")
    return 0


def cmd_run(args):
    cfg = _cfg(args)
    day = date.fromisoformat(args.today) if args.today else date.today()
    prep = prepare(cfg, today=day)
    run_editor(cfg, today=day, mechanical=True if args.mechanical else None)
    ymd = day.strftime("%Y%m%d")
    pattern = str((cfg.get("render") or {}).get("output_json") or "{ymd}news.json")
    json_path = data_dir(cfg) / pattern.format(ymd=ymd)
    result = publish_file(json_path, cfg)
    for w in result.get("warnings") or []:
        print(f"⚠️  {w}", file=sys.stderr)
    for e in result.get("errors") or []:
        print(f"✗ {e}", file=sys.stderr)
    if not result.get("ok"):
        return int(result.get("code", 3))
    print(f"✓ 已发布：{result['html_path']}")
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="newsradar",
                                 description="自托管每日新闻雷达：RSS → 规则筛选 → AI 选题写稿 → 单文件 HTML")
    ap.add_argument("-c", "--config", default=None, help="config.json 路径（默认 ./config.json 或 $NEWSRADAR_CONFIG）")
    ap.add_argument("--version", action="version", version=f"newsradar {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="用预设生成 config.json")
    p.add_argument("--preset", default="world-news")
    p.add_argument("--dir", default=None)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("prepare", help="抓取 → 打分 → 去重 → 深读 → watch → history，写 data/ 输入")
    p.add_argument("--today", default=None)
    p.set_defaults(func=cmd_prepare)

    p = sub.add_parser("watch", help="只跑关键词观察名单")
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("history", help="只跑历史召回")
    p.add_argument("--today", default=None)
    p.add_argument("--query", action="append", default=[])
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_history)

    p = sub.add_parser("editor", help="编辑阶段：api 模式调模型；--mechanical 直接从候选成稿")
    p.add_argument("--today", default=None)
    p.add_argument("--mechanical", action="store_true")
    p.set_defaults(func=cmd_editor)

    p = sub.add_parser("validate", help="校验简报 JSON（退出码 0/2/3）")
    p.add_argument("json")
    p.add_argument("--no-traceable", action="store_true", help="跳过 URL 溯源检查")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("render", help="渲染单文件 HTML + TXT")
    p.add_argument("json")
    p.add_argument("--check", action="store_true")
    p.add_argument("--theme", default=None, choices=["paper", "dark"])
    p.add_argument("--outdir", default=None)
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("publish", help="发布闸门：校验不过不出图")
    p.add_argument("json")
    p.add_argument("--theme", default=None, choices=["paper", "dark"])
    p.add_argument("--outdir", default=None)
    p.add_argument("--no-archive", action="store_true")
    p.add_argument("--no-traceable", action="store_true")
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser("run", help="一键：prepare → editor → publish")
    p.add_argument("--today", default=None)
    p.add_argument("--mechanical", action="store_true")
    p.set_defaults(func=cmd_run)
    return ap


def main(argv=None):
    _utf8_stdio()
    args = build_parser().parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
