"""Parses a pasted `curl` command into a Phase 8 API-connector operation
shape (document/Phases/phase-8-integration-studio-and-forms.md §3e) — the
cheap, high-leverage onboarding path: every third-party API's own docs
already show a curl example, so a tenant can paste it instead of hand-
building method/headers/body. Deliberately a small hand-rolled tokenizer,
not a shell-parsing library — curl commands copied from API docs are a
narrow, predictable dialect (one line or backslash-continued, -X/-H/-d
flags), not arbitrary shell syntax; `shlex` handles the quoting, this just
walks the resulting tokens.
"""

from __future__ import annotations

import json
import shlex
from typing import Any


class CurlParseError(ValueError):
    pass


def parse_curl(command: str) -> dict[str, Any]:
    text = command.strip()
    if text.startswith("curl"):
        text = text[len("curl"):]
    # Backslash line-continuations (how every API doc's multi-line curl
    # example is formatted) collapse to spaces before tokenizing.
    text = text.replace("\\\r\n", " ").replace("\\\n", " ")

    try:
        tokens = shlex.split(text)
    except ValueError as exc:
        raise CurlParseError(f"couldn't parse this as a shell command: {exc}") from exc

    method = "GET"
    url = ""
    headers: dict[str, str] = {}
    body_raw: str | None = None

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("-X", "--request"):
            i += 1
            if i < len(tokens):
                method = tokens[i].upper()
        elif tok in ("-H", "--header"):
            i += 1
            if i < len(tokens) and ":" in tokens[i]:
                key, _, value = tokens[i].partition(":")
                headers[key.strip()] = value.strip()
        elif tok in ("-d", "--data", "--data-raw", "--data-binary", "--data-urlencode"):
            i += 1
            if i < len(tokens):
                body_raw = tokens[i]
                if method == "GET":
                    method = "POST"
        elif tok in ("-u", "--user"):
            i += 1  # basic-auth credentials in the curl example — surfaced to the caller, not auto-filled
        elif tok.startswith("-"):
            pass  # ignore flags this doesn't model (--compressed, -s, -L, -i, ...)
        elif not url:
            url = tok
        i += 1

    if not url:
        raise CurlParseError("no URL found in this curl command")

    op: dict[str, Any] = {"method": method, "url": url, "headers": headers, "body_mode": "none"}
    if body_raw is not None:
        try:
            parsed = json.loads(body_raw)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            op["body_mode"] = "json"
            op["body"] = parsed
        else:
            op["body_mode"] = "raw"
            op["body_raw"] = body_raw
    return op
