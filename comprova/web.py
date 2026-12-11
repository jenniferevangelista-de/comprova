"""A small page to watch Comprova work: pick a worker's proof, see each model call and tool run
live, then the statement. Run: python -m comprova.web  (needs llama-server on :8080)."""

from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path

import sentry_sdk
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, StreamingResponse

from . import agent, statement, tracing

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = {
    "cida": {"folder": ROOT / "samples" / "cida", "worker": "Cida (fictional), house cleaner, Brazil", "period": "Nov 2026", "lang": "pt"},
    "carlos": {"folder": ROOT / "samples" / "carlos", "worker": "Carlos (fictional), delivery rider, US", "period": "Nov 2026", "lang": "en"},
}
app = FastAPI()
LAST: dict = {}


@app.get("/", response_class=HTMLResponse)
def index():
    return (ROOT / "web" / "index.html").read_text(encoding="utf-8")


@app.get("/files/{who}")
def files(who: str):
    s = SAMPLES[who]
    return [{"name": p.name, "kind": agent.evidence.kind_of(p)} for p in sorted(s["folder"].iterdir()) if p.suffix.lower() in agent.evidence.IMAGE_EXT | agent.evidence.AUDIO_EXT]


@app.get("/sample/{who}/{name}")
def sample(who: str, name: str):
    from fastapi.responses import FileResponse

    p = (SAMPLES[who]["folder"] / name).resolve()
    if p.parent != SAMPLES[who]["folder"].resolve():
        raise FileNotFoundError(name)
    return FileResponse(p)


@app.get("/run/{who}")
def run(who: str, naive: bool = False):
    s = SAMPLES[who]
    q: queue.Queue = queue.Queue()

    def work():
        t0 = time.perf_counter()
        try:
            paths = [p for p in s["folder"].iterdir() if p.suffix.lower() in agent.evidence.IMAGE_EXT | agent.evidence.AUDIO_EXT]
            r = agent.run_agent(
                paths,
                checks=agent.Checks.naive() if naive else agent.Checks(),
                worker=who,
                on_event=lambda kind, **k: q.put({"kind": kind, "t": round(time.perf_counter() - t0, 1), **k}),
            )
            sentry_sdk.flush()
            LAST[who] = statement.render_html(r, worker=s["worker"], period=s["period"], lang=s["lang"])
            q.put({"kind": "done", "t": round(time.perf_counter() - t0, 1), "totals": agent.totals(r), "steps": r.steps, "tokens": r.tokens, "rejected": len(r.rejected), "set_aside": list(r.review)})
        except Exception as e:  # shown on the page, and sent to Sentry
            sentry_sdk.capture_exception(e)
            q.put({"kind": "error", "message": str(e)})
        q.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream():
        while (ev := q.get()) is not None:
            yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/statement/{who}", response_class=HTMLResponse)
def last_statement(who: str):
    return LAST.get(who, "<p>Run Comprova first.</p>")


def main():
    import uvicorn

    tracing.init(release="comprova@0.2.0")
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")


if __name__ == "__main__":
    main()
