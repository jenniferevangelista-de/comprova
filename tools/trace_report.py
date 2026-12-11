"""Read the spans Comprova recorded (local JSONL from the file transport) and print what Sentry's
AI Agents views would show: each agent run, its model calls and tool runs, time, tokens, failures."""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict


def load(path):
    spans, events = [], []
    for line in open(path, encoding="utf-8"):
        o = json.loads(line)
        if o["type"] == "span":
            for it in o["payload"]["items"]:
                it["attrs"] = {k: v.get("value") for k, v in (it.get("attributes") or {}).items()}
                spans.append(it)
        elif o["type"] == "event":
            events.append(o["payload"])
    return spans, events


def report(path, show_steps=True):
    spans, events = load(path)
    ai = [s for s in spans if str(s["attrs"].get("sentry.op", "")).startswith("gen_ai.")]
    agents = [s for s in ai if s["attrs"]["sentry.op"] == "gen_ai.invoke_agent"]
    out = []
    for ag in agents:
        kids = sorted([s for s in ai if s.get("parent_span_id") == ag["span_id"]], key=lambda s: s["start_timestamp"])
        dur = ag["end_timestamp"] - ag["start_timestamp"]
        a = ag["attrs"]
        out.append(f"== {ag['name']}  {dur:.1f}s  status={ag['status']}  release={a.get('sentry.release')}")
        out.append(f"   checks={a.get('comprova.checks')}")
        out.append(f"   steps={a.get('comprova.steps')} payments={a.get('comprova.payments')} rejected={a.get('comprova.rejected')} tokens in/out={a.get('gen_ai.usage.input_tokens')}/{a.get('gen_ai.usage.output_tokens')}")
        by = defaultdict(lambda: [0, 0.0, 0, 0])
        tool_calls = Counter()
        for k in kids:
            op = k["attrs"]["sentry.op"]
            name = k["attrs"].get("gen_ai.tool.name") or "chat"
            d = k["end_timestamp"] - k["start_timestamp"]
            b = by[(op, name)]
            b[0] += 1
            b[1] += d
            b[2] += int(k["attrs"].get("gen_ai.usage.input_tokens") or 0) + int(k["attrs"].get("gen_ai.usage.output_tokens") or 0)
            b[3] += k["status"] == "error"
            if op == "gen_ai.execute_tool":
                tool_calls[(name, k["attrs"].get("gen_ai.tool.call.arguments"))] += 1
        out.append("   span                         count   seconds   tokens  errors")
        for (op, name), (n, d, t, e) in sorted(by.items(), key=lambda x: -x[1][1]):
            out.append(f"   {op.split('.')[-1] + ' ' + name:<28}{n:>6}{d:>10.1f}{t:>9}{e:>8}")
        rep = [(k, v) for k, v in tool_calls.items() if v > 1]
        if rep:
            out.append("   repeated tool calls (same arguments):")
            for (name, args), v in rep:
                out.append(f"     {v}x {name}({args})")
        if show_steps:
            out.append("   waterfall:")
            t0 = ag["start_timestamp"]
            for k in kids:
                at = k["attrs"]
                extra = ""
                if at["sentry.op"] == "gen_ai.chat":
                    outm = json.loads(at.get("gen_ai.output.messages") or "[]")
                    calls = [p for m in outm for p in m.get("parts", []) if p.get("type") == "tool_call"]
                    texts = [p.get("content", "") for m in outm for p in m.get("parts", []) if p.get("type") == "text"]
                    extra = "; ".join(f"{c['name']}({c['arguments']})" for c in calls) or ("text: " + " ".join(texts))[:160]
                    extra = f"in={at.get('gen_ai.usage.input_tokens')} out={at.get('gen_ai.usage.output_tokens')} -> " + extra
                else:
                    extra = f"{at.get('gen_ai.tool.name')}({at.get('gen_ai.tool.call.arguments')}) "
                    if k["status"] == "error":
                        extra += f"!! {at.get('error.type')} {at.get('comprova.rejected_reason') or ''}"
                    else:
                        extra += "-> " + str(at.get("gen_ai.tool.call.result", ""))[:120].replace("\n", " | ")
                out.append(f"   {k['start_timestamp'] - t0:7.1f}s {k['end_timestamp'] - k['start_timestamp']:6.1f}s {at['sentry.op'].split('.')[-1]:<13}{extra[:300]}")
    for ev in events:
        ex = (ev.get("exception") or {}).get("values") or [{}]
        out.append(f"!! error event: {ex[-1].get('type')}: {str(ex[-1].get('value'))[:200]}")
    return "\n".join(out)


if __name__ == "__main__":
    print(report(sys.argv[1], show_steps="--brief" not in sys.argv))
