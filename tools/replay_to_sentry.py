"""Send traces written to a local file (comprova.tracing.FileTransport) to Sentry, unchanged except for one
attribute, comprova.replayed_from, that says which file they came from. v0 to v3 ran before the Sentry project
existed; this puts their spans, with their original timestamps, where the later runs are.
  SENTRY_DSN=... python tools/replay_to_sentry.py traces/v0_cida.jsonl traces/v1_cida.jsonl ...
"""
import json
import os
import sys
import time
import urllib.request
import uuid
from urllib.parse import urlparse

dsn = urlparse(os.environ["SENTRY_DSN"])
URL = f"{dsn.scheme}://{dsn.hostname}/api{dsn.path}/envelope/"
AUTH = f"Sentry sentry_version=7, sentry_key={dsn.username}, sentry_client=comprova-replay/1.0"


def send(item_header, payload, trace=None):
    head = {"sent_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    if trace:  # spans are only accepted with the trace's sampling context in the envelope header
        head["trace"] = trace
    body = "\n".join([json.dumps(head),
                      json.dumps(item_header), json.dumps(payload, ensure_ascii=False)]).encode()
    req = urllib.request.Request(URL, body, {"Content-Type": "application/x-sentry-envelope", "X-Sentry-Auth": AUTH})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status


for path in [a for a in sys.argv[1:] if not a.startswith('--')]:
    name = os.path.basename(path)
    spans = events = 0
    for line in open(path, encoding="utf-8"):
        o = json.loads(line)
        p = o["payload"]
        if o["type"] == "span":
            by_trace = {}
            for it in p["items"]:
                it.setdefault("attributes", {})["comprova.replayed_from"] = {"value": f"traces/{name}", "type": "string"}
                by_trace.setdefault(it["trace_id"], []).append(it)
            for tid, items in by_trace.items():
                attrs = items[0]["attributes"]
                trace = {"trace_id": tid, "public_key": dsn.username, "sample_rate": "1.0", "sampled": "true",
                         "release": attrs.get("sentry.release", {}).get("value", "comprova@0.1.0"),
                         "environment": attrs.get("sentry.environment", {}).get("value", "demo")}
                send({"type": "span", "item_count": len(items),
                      "content_type": "application/vnd.sentry.items.span.v2+json"},
                     {**{k: v for k, v in p.items() if k != "items"}, "items": items}, trace)
                spans += len(items)
        elif o["type"] == "event" and "--events" in sys.argv:
            p["event_id"] = uuid.uuid4().hex
            p.setdefault("tags", {})["comprova.replayed_from"] = f"traces/{name}"
            send({"type": "event"}, p)
            events += 1
    print(f"{name}: {spans} spans, {events} events sent")
