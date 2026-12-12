"""Sentry setup. With SENTRY_DSN set, traces go to Sentry. Without it, they are written to a local
JSONL file, so the same spans can be read before an account exists (and checked in tests)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import sentry_sdk
from sentry_sdk.integrations.openai import OpenAIIntegration
from sentry_sdk.transport import Transport


class FileTransport(Transport):
    def __init__(self, path: Path):
        super().__init__()
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def capture_envelope(self, envelope):
        with self.path.open("a", encoding="utf-8") as fh:
            for item in envelope.items:
                payload = item.payload.json if item.payload.json is not None else None
                if payload is None and item.payload.bytes:
                    try:
                        payload = json.loads(item.payload.bytes)
                    except Exception:
                        payload = {"raw": item.payload.bytes[:2000].decode("utf-8", "replace")}
                fh.write(json.dumps({"type": item.type, "payload": payload}, default=str, ensure_ascii=False) + "\n")

    def flush(self, timeout, callback=None):
        return None

    def kill(self):
        return None


def init(release: str = "comprova@0.1.0", local_file: Path | None = None) -> str:
    dsn = os.environ.get("SENTRY_DSN", "")
    kw = dict(
        traces_sample_rate=1.0,
        release=release,
        environment=os.environ.get("COMPROVA_ENV", "demo"),
        data_collection={"gen_ai": {"inputs": True, "outputs": True}},
        # The agent loop creates its own gen_ai.chat spans. Left on, the automatic OpenAI integration adds a
        # second chat span with the same token usage under each one, so dashboards count every call twice.
        disabled_integrations=[OpenAIIntegration()],
    )
    if dsn:
        sentry_sdk.init(dsn=dsn, **kw)
        return "sentry"
    path = local_file or Path(os.environ.get("COMPROVA_TRACE_FILE", "traces/local.jsonl"))
    sentry_sdk.init(dsn="https://public@localhost/1", transport=FileTransport(path), **kw)
    return str(path)
