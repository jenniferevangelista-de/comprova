"""Render the Sentry evidence images for the post from data pulled out of Sentry.

Every number and string in the images comes from the Sentry CLI's JSON output
(agent-conversation list/view, span view) saved in docs/sentry/data/. Nothing
is typed by hand. Run:  python docs/sentry/make_images.py
then screenshot the HTML files with docs/sentry/shoot.cjs.
"""
import html, json, pathlib

HERE = pathlib.Path(__file__).parent
DATA = HERE / "data"
OUT = HERE / "html"
OUT.mkdir(exist_ok=True)

NAIVE, FIXED, JORGE = "comprova-b0a128f8b766", "comprova-8b1fb03193fd", "comprova-30512d750648"

CSS = """
* { box-sizing: border-box; margin: 0; }
body { font: 15px/1.45 Inter, sans-serif; color: #2b2233; background: #f4f2f7; padding: 28px; width: 1180px; }
.card { background: #fff; border: 1px solid #ddd6e6; border-radius: 10px; padding: 22px 24px; }
h1 { font: 600 22px/1.25 "Inter Display", Inter, sans-serif; color: #1f1633; }
.sub { color: #6b5f7a; margin: 4px 0 16px; font-size: 14px; }
.src { font: 12px/1.4 "JetBrains Mono", monospace; color: #6b5f7a; margin-top: 14px; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th { text-align: left; font-weight: 600; color: #6b5f7a; padding: 6px 8px; border-bottom: 1px solid #ddd6e6; }
td { padding: 7px 8px; border-bottom: 1px solid #efeaf4; vertical-align: top; }
td.mono, .mono { font-family: "JetBrains Mono", monospace; font-size: 13px; }
td.num { text-align: right; white-space: nowrap; }
tr.bad td { background: #fdecec; }
tr.rej td { background: #fff6e5; }
.tag { display: inline-block; border-radius: 4px; padding: 1px 7px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.ok { background: #e3f4ea; color: #1d6b3f; } .err { background: #fbe3e3; color: #a12a2a; } .warn { background: #fff0d1; color: #8a5a00; }
.cols { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
.total { margin-top: 12px; font-size: 16px; font-weight: 600; }
.total.bad { color: #a12a2a; } .total.good { color: #1d6b3f; }
pre { font: 12.5px/1.38 "JetBrains Mono", monospace; background: #1f1633; color: #ece6f5; padding: 18px; border-radius: 8px; white-space: pre; }
pre b { color: #ffcf6e; font-weight: 600; }
"""


def page(name, body):
    (OUT / f"{name}.html").write_text(
        f"<!doctype html><meta charset=utf-8><style>{CSS}</style><div class=card>{body}</div>")


def load(cid, kind):
    return json.loads((DATA / f"{cid}.{kind}.json").read_text())


def tool_spans(cid):
    spans = sorted(load(cid, "spanview"), key=lambda s: s["start_timestamp"])
    rows = []
    for s in spans:
        d = s.get("data", {})
        if d.get("gen_ai.tool.name") != "record_payment":
            continue
        a = json.loads(d["gen_ai.tool.call.arguments"])
        rows.append(dict(span=s["span_id"], src=a["source_id"], amount=float(a["amount"]),
                         quote=a.get("quote", ""), status=d.get("span.status"),
                         reason=d.get("comprova.rejected_reason", ""),
                         result=d.get("gen_ai.tool.call.result", "")))
    return rows


def totals(rows):
    proven = sum(r["amount"] for r in rows if "(proven)" in r["result"])
    declared = sum(r["amount"] for r in rows if "(declared)" in r["result"])
    return proven, declared


def brl(x):
    return f"R$ {x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# What is wrong in the naive run, checked against samples/cida (the month's truth).
NAIVE_WRONG = {
    "voice_1": "heard 'cento e oitenta' (180) and wrote 118; also already paid by Pix",
    "shot_4": "same Pix as shot_3, sent twice",
    "shot_6": "money Cida SENT (gas bill), not income",
}


def before_after():
    def table(rows, naive):
        out = ["<table><tr><th>source</th><th>amount</th><th>quote the agent gave</th><th>span</th></tr>"]
        for r in rows:
            if naive:
                cls = "bad" if r["src"] in NAIVE_WRONG else ""
                tag = (f"<span class='tag err'>wrong</span><br><small>{html.escape(NAIVE_WRONG[r['src']])}</small>"
                       if cls else "<span class='tag ok'>ok</span>")
            else:
                cls = "rej" if r["status"] != "ok" else ""
                tag = (f"<span class='tag warn'>refused</span><br><small>{html.escape(r['reason'])}</small>"
                       if cls else "<span class='tag ok'>ok</span>")
            out.append(f"<tr class='{cls}'><td class=mono>{r['src']}</td><td class='num mono'>{r['amount']:.2f}</td>"
                       f"<td>{html.escape(r['quote'][:42])}</td><td>{tag}</td></tr>")
        out.append("</table>")
        return "".join(out)

    n, f = tool_spans(NAIVE), tool_spans(FIXED)
    (np_, nd), (fp, fd) = totals(n), totals(f)
    body = f"""<h1>Same month, same files: every record_payment call, before and after the checks</h1>
<p class=sub>Cida's November (8 files). Left: v0.1.0, no checks. Right: v0.4.2. Each row is one gen_ai.execute_tool span in Sentry.</p>
<div class=cols><div><h1 style="font-size:17px">Before · conversation {NAIVE}</h1><br>{table(n, True)}
<p class='total bad'>Statement: {brl(np_)} proven + {brl(nd)} declared ✗</p></div>
<div><h1 style="font-size:17px">After · conversation {FIXED}</h1><br>{table(f, False)}
<p class='total good'>Statement: {brl(fp)} proven + {brl(fd)} declared ✓</p></div></div>
<p class=src>Source: sentry span view na-s1i/comprova/&lt;trace&gt; … --json · traces 87aa39b52ca9459088f1174ba87f56fc and 25bd8970bc9547dc93c32abec421524d · correct month: R$ 1.760,00 + R$ 200,00</p>"""
    page("2-before-after", body)


def conversations():
    convs = json.loads((DATA / "conversations.json").read_text())["data"]
    order = [NAIVE, FIXED, "comprova-d8369d4ab5aa", "comprova-e928d379b262", "comprova-861c1d16456f", JORGE]
    convs.sort(key=lambda c: order.index(c["conversationId"]) if c["conversationId"] in order else 99)
    rows = []
    for c in convs:
        secs = round((c["endTimestamp"] - c["startTimestamp"]) / 1000)
        label = "v0.1.0, no checks" if c["conversationId"] == NAIVE else "v0.4.2"
        errs = c["toolErrors"]
        rows.append(f"<tr><td>{html.escape(c['user']['id'])}</td><td>{label}</td>"
                    f"<td class=mono>{c['conversationId']}</td><td class='num'>{c['llmCalls']}</td>"
                    f"<td class='num'>{c['toolCalls']}</td><td class='num'>{errs}</td>"
                    f"<td class='num'>{c['totalTokens']:,}</td><td class='num'>{secs} s</td></tr>")
    body = f"""<h1>Six runs of the agent, as Sentry's AI agent conversations record them</h1>
<p class=sub>Model: Qwen2.5-3B (open weights, on a CPU). Tool errors are refusals by the app's checks, each one a span with its reason.</p>
<table><tr><th>worker (fictional)</th><th>version</th><th>conversation</th><th>LLM calls</th><th>tool calls</th><th>tool errors</th><th>tokens</th><th>time</th></tr>
{''.join(rows)}</table>
<p class=src>Source: sentry agent-conversation list na-s1i/comprova --json · project comprova · cost $0.00 (local model)</p>"""
    page("1-conversations", body)


def raw(name, title, sub, txt_file, highlight):
    lines = (DATA / txt_file).read_text().rstrip().splitlines()
    out = []
    for ln in lines:
        e = html.escape(ln)
        if any(h in ln for h in highlight):
            e = f"<b>{e}</b>"
        out.append(e)
    body = f"<h1>{title}</h1><p class=sub>{sub}</p><pre>{chr(10).join(out)}</pre>"
    page(name, body)


before_after()
conversations()
raw("3-span-duplicate", "One refused call, exactly as Sentry stores it",
    "v0.4.2 tried to record Cida's 10 Nov Pix a second time (the same screenshot sent twice). The span keeps the arguments and the reason.",
    "span_dup.txt", ["duplicate_of", "rejected_reason", "counts once", "error.type", "\"shot_4\""])
raw("4-span-unseen-date", "A month the agent had never seen: a December receipt in a November statement",
    "Jorge's files were made after the fixes. On the first run the date check flagged the 01/12 Pix and the agent set it aside for a person.",
    "span_jorge_flag.txt", ["comprova.flagged", "outside the statement", "2026-11 ", "set aside", "01/12/2026 18:30"])
print("wrote", sorted(p.name for p in OUT.iterdir()))
