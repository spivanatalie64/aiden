#!/usr/bin/env python3
"""aiden_nvidia — the ssh-us side of Aiden's NVIDIA harness.

Runs ON ssh-us, where the NVIDIA token (NGI_enable) lives in ~/.bashrc.
Local pieces (the Cinnamon applet dropdown and the GTK desktop app) send
this helper a chat payload on stdin and get JSON back on stdout. The
token itself never crosses to the local machine, is never printed, and
is never returned to callers — same rule the vision tool runs under.

Modes:
  status  -> {"token_present": bool, "model": str, "url": str}
  probe   -> tiny fixed chat ("Reply with exactly: AIDEN-OK") so the
             panel dropdown can ping the endpoint and show the result.
  chat    -> reads {"messages": [...], "model": ?, "max_tokens": ?}
             from stdin, answers {"ok", "content", "model", "http",
             "error"}. Errors are the upstream body verbatim (trimmed),
             never masked — a down backend should look down.

Why the token is parsed out of ~/.bashrc instead of read from the
environment: .bashrc on ssh-us returns early in non-interactive shells,
so NGI_enable is simply not set there half the time. The file line is
the ground truth, exactly like vision_server.py on this box.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

NVIDIA_URL = os.environ.get(
    "AIDEN_NVIDIA_URL", "https://integrate.api.nvidia.com/v1/chat/completions")
# Verified working for text on this key (2026-12-27): HTTP 200, real
# answers. Overridable so a different entitled model needs no code change.
DEFAULT_MODEL = os.environ.get(
    "AIDEN_NVIDIA_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")
# 2048, not 256: every model in the current free catalog is a reasoning
# model, and at small budgets they spend the whole allowance thinking
# and hand back empty content. Probed live — 16 tokens returned "".
DEFAULT_MAX_TOKENS = 2048


def _load_key() -> str | None:
    env_key = os.environ.get("NGI_enable")
    if env_key and env_key.strip():
        return env_key.strip()
    try:
        for line in Path.home().joinpath(".bashrc").read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("NGI_enable="):
                val = line.split("=", 1)[1].strip().strip("'\"")
                if val:
                    return val
    except Exception:
        pass
    return None


def _chat(messages, model=None, max_tokens=None) -> dict:
    key = _load_key()
    if not key:
        return {"ok": False, "content": "", "model": model or DEFAULT_MODEL,
                "http": None,
                "error": "no NGI_enable token found (env or ~/.bashrc on ssh-us)"}
    payload = {
        "model": model or DEFAULT_MODEL,
        "messages": messages,
        "max_tokens": int(max_tokens or DEFAULT_MAX_TOKENS),
    }
    req = urllib.request.Request(
        NVIDIA_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read())
            http = r.status
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            body = ""
        return {"ok": False, "content": "", "model": payload["model"],
                "http": e.code, "error": body or f"HTTP {e.code}"}
    except Exception as e:
        return {"ok": False, "content": "", "model": payload["model"],
                "http": None, "error": f"{type(e).__name__}: {e}"}

    msg = ((data.get("choices") or [{}])[0].get("message") or {})
    # Reasoning models sometimes return the answer only in
    # reasoning_content when the budget runs out mid-thought. Content
    # wins when both exist; reasoning is the fallback, never both.
    text = (msg.get("content") or "").strip() or (msg.get("reasoning_content") or "").strip()
    if not text:
        return {"ok": False, "content": "", "model": payload["model"],
                "http": http, "error": "model returned no answer text"}
    return {"ok": True, "content": text, "model": payload["model"],
            "http": http, "error": None}


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "status":
        print(json.dumps({
            "token_present": bool(_load_key()),
            "model": DEFAULT_MODEL,
            "url": NVIDIA_URL,
        }))
        return 0
    if mode == "probe":
        result = _chat(
            [{"role": "user", "content": "Reply with exactly: AIDEN-OK"}],
            max_tokens=1024)
        print(json.dumps(result))
        return 0 if result["ok"] else 1
    if mode == "chat":
        try:
            request = json.loads(sys.stdin.read() or "{}")
        except json.JSONDecodeError as e:
            print(json.dumps({"ok": False, "content": "", "model": DEFAULT_MODEL,
                              "http": None, "error": f"bad JSON on stdin: {e}"}))
            return 1
        messages = request.get("messages") or []
        if not isinstance(messages, list) or not messages:
            print(json.dumps({"ok": False, "content": "", "model": DEFAULT_MODEL,
                              "http": None, "error": "no messages given"}))
            return 1
        result = _chat(messages, model=request.get("model"),
                       max_tokens=request.get("max_tokens"))
        print(json.dumps(result))
        return 0 if result["ok"] else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
