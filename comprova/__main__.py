"""python -m comprova samples/cida --worker "Cida (fictional)" --period "Nov 2026" [--naive]"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import sentry_sdk

from . import agent, statement, tracing


def main(argv=None):
    ap = argparse.ArgumentParser(prog="comprova")
    ap.add_argument("folder")
    ap.add_argument("--worker", default="worker")
    ap.add_argument("--period", default="")
    ap.add_argument("--month", default="", help="YYYY-MM: screenshots dated outside it go to a person")
    ap.add_argument("--lang", default="pt", choices=["pt", "en"])
    ap.add_argument("--naive", action="store_true", help="turn off every check, to reproduce the first version")
    ap.add_argument("--off", default="", help="comma list of checks to turn off")
    ap.add_argument("--out", default="out")
    ap.add_argument("--release", default="comprova@0.2.0")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    where = tracing.init(release=a.release)
    checks = agent.Checks.naive() if a.naive else agent.Checks()
    for name in filter(None, a.off.split(",")):
        setattr(checks, name, False)
    files = [p for p in Path(a.folder).iterdir() if p.suffix.lower() in agent.evidence.IMAGE_EXT | agent.evidence.AUDIO_EXT]

    def show(kind, **k):
        if a.quiet:
            return
        if kind == "model":
            for n, args in k["calls"]:
                print(f"  model -> {n}({args})")
            if not k["calls"] and k["text"]:
                print(f"  model says: {k['text'][:200]}")
        else:
            print(f"  {k['name']} => {k['result'][:160].replace(chr(10), ' | ')}")

    t0 = time.perf_counter()
    run = agent.run_agent(files, checks=checks, worker=a.worker, month=a.month, on_event=show)
    secs = time.perf_counter() - t0
    sentry_sdk.flush()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(a.folder).name + ("_naive" if a.naive else "")
    (out / f"{stem}.html").write_text(statement.render_html(run, worker=a.worker, period=a.period, lang=a.lang), encoding="utf-8")
    summary = {
        "folder": a.folder,
        "checks": agent.asdict(checks),
        "seconds": round(secs, 1),
        "steps": run.steps,
        "tokens_in": run.tokens[0],
        "tokens_out": run.tokens[1],
        "finished": run.finished,
        "totals": agent.totals(run),
        "payments": [agent.asdict(p) for p in run.payments],
        "rejected": run.rejected,
        "set_aside": run.review,
        "traces": where,
    }
    (out / f"{stem}.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("seconds", "steps", "tokens_in", "tokens_out", "finished", "totals", "set_aside")}, ensure_ascii=False))
    return 0 if run.finished else 1


if __name__ == "__main__":
    sys.exit(main())
