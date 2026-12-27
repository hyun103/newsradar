"""Publish gate: validate -> render -> write outputs -> archive -> optional deliver hook.

Nothing is rendered unless validation passes, so bad LLM output never becomes a file.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from .config import archive_dir, data_dir
from .render import normalize_payload, render_html, write_outputs
from .validate import load_digest, traceable_urls, validate_digest


def check_render(payload, cfg, theme=None):
    """Normalise + render in memory; returns (normalised_payload, warnings, html)."""
    data = copy.deepcopy(payload)
    normalised, warnings = normalize_payload(data, cfg)
    html_text = render_html(normalised, cfg, theme)
    return normalised, warnings, html_text


def publish_digest(payload, cfg, outdir=None, theme=None, archive=None, deliver=None,
                   allowed_urls=None, require_traceable=True):
    """Validate then render one digest dict. Returns a result dict (never raises on bad content)."""
    if allowed_urls is None and require_traceable:
        allowed_urls = traceable_urls(cfg)
    errors, warnings = validate_digest(payload, cfg, allowed_urls=allowed_urls,
                                       require_traceable=require_traceable)
    if errors:
        return {"ok": False, "code": 3, "errors": errors, "warnings": warnings}

    try:
        normalised, render_warnings, _html = check_render(payload, cfg, theme)
    except ValueError as ex:
        return {"ok": False, "code": 3, "errors": [str(ex)], "warnings": warnings}
    warnings = warnings + render_warnings

    outdir = Path(outdir) if outdir else data_dir(cfg)
    html_path, txt_path = write_outputs(normalised, cfg, outdir=outdir, theme=theme)
    html_text = html_path.read_text(encoding="utf-8")
    if not html_text:
        return {"ok": False, "code": 4, "errors": ["渲染结果为空"], "warnings": warnings}

    archived = None
    do_archive = (cfg.get("publish") or {}).get("archive", True) if archive is None else archive
    if do_archive:
        date = str(normalised.get("date") or datetime.now().strftime("%Y-%m-%d"))
        day_dir = archive_dir(cfg) / date
        day_dir.mkdir(parents=True, exist_ok=True)
        (day_dir / "digest.json").write_text(
            json.dumps(normalised, ensure_ascii=False, indent=1), encoding="utf-8")
        shutil.copyfile(html_path, day_dir / html_path.name)
        shutil.copyfile(txt_path, day_dir / txt_path.name)
        archived = str(day_dir)

    cmd = cfg.get("deliver", {}).get("command", "") if deliver is None else deliver
    deliver_result = None
    if cmd:
        deliver_result = run_deliver(cmd, html_path)

    return {
        "ok": True, "code": 0, "errors": [], "warnings": warnings,
        "html_path": str(html_path), "txt_path": str(txt_path),
        "archived": archived, "deliver": deliver_result,
        "bytes": len(html_text.encode("utf-8")),
    }


def publish_file(json_path, cfg, **kwargs):
    """Publish a digest JSON file. Returns result dict; code 2 on unreadable/invalid JSON."""
    try:
        payload = load_digest(json_path)
    except FileNotFoundError as ex:
        return {"ok": False, "code": 2, "errors": [str(ex)], "warnings": []}
    except ValueError as ex:
        return {"ok": False, "code": 2, "errors": [str(ex)], "warnings": []}
    return publish_digest(payload, cfg, **kwargs)


def run_deliver(command, html_path):
    """Run the user's deliver hook, e.g. a script that sends the HTML via chat."""
    cmd = command.replace("{html}", str(html_path)) if "{html}" in command else f'{command} "{html_path}"'
    env = dict(os.environ, NEWSRADAR_HTML=str(html_path))
    try:
        r = subprocess.run(cmd, shell=True, env=env, capture_output=True, text=True, timeout=300)
        return {"command": cmd, "returncode": r.returncode,
                "stdout": (r.stdout or "")[-2000:], "stderr": (r.stderr or "")[-2000:]}
    except Exception as ex:  # noqa: BLE001
        return {"command": cmd, "returncode": -1, "stdout": "", "stderr": str(ex)}
