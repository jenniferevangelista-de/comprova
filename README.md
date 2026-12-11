# 🧾 Comprova

**Payment screenshots and voice notes in. A proof-of-income statement out, where every amount points to its proof.**

*Comprova* is Portuguese for "it proves".

Cida is a house cleaner in Florianópolis, Brazil. She earns about R$ 3,000 a month, all of it by **Pix** (Brazil's free instant payment, used by over 150 million people, like Venmo or Zelle) and some in cash. When she tried to rent an apartment, the agent asked for three payslips. She has none.

She sends Comprova what she already has: the payment screenshots in her phone and a voice note ("Mondays and Wednesdays I clean for Dona Marta, she pays me one-eighty each time"). A small open-weight model reads them and builds the month's statement:

- **Proven** income: each line quotes the exact words from a screenshot, with the file name.
- **Declared** income (cash, from voice notes): shown separately, never mixed with proven.
- **Not counted**, with the reason: money she *sent*, a screenshot of the same payment taken twice.

The same agent works for a delivery rider in the US with app receipts (`samples/carlos`).

## Why it needs tracing

An income statement that is wrong is worse than none: double counting looks like fraud, and a lost payment costs a rental. So every step is a span in **Sentry**: each model call (tokens, latency, the messages), each tool call (OCR, speech-to-text, record, finish), and every time the code **refused** what the model wanted to record.

| Span | Op | What it carries |
|---|---|---|
| `invoke_agent comprova` | `gen_ai.invoke_agent` | checks on/off, sources, steps, tokens, payments, refusals, sources set aside |
| `chat qwen2.5-3b-instruct` | `gen_ai.chat` | input/output messages, tool definitions, token usage |
| `execute_tool read_source` | `gen_ai.execute_tool` | OCR or Whisper, time taken, cache hit |
| `execute_tool record_payment` | `gen_ai.execute_tool` | amount, quote, proven/declared, **why it was refused** |

## What the traces showed (and what changed)

Each fix below is a rule in [`comprova/agent.py`](comprova/agent.py) (`Checks`) and a test in [`tests/test_checks.py`](tests/test_checks.py). Run with `--naive` to switch them all off and see the bugs again.

| Version | What the trace showed | Fix |
|---|---|---|
| 0.1 (naive) | "cento e oitenta" (180) recorded as **118** | the quote must contain the amount |
| 0.1 | the same Pix, screenshotted twice, **counted twice** | one transaction id counts once |
| 0.1 | a Pix she **sent** (gas, R$ 120) counted as income | "sent" receipts are refused |
| 0.1 | the voice note about Pix payments **added on top of** the screenshots | voice notes count only cash |
| 0.1 | input tokens grew every step: the whole history resent each call | — |
| 0.2 | the guard refused 118 nine times; the model **sent the same call again and again** | the refusal now says which amounts *are* in the quote; three identical refusals set the source aside for a person |
| 0.2 | — | the model gets a progress note and the last few turns, not the whole history |

Result tables (tokens, seconds, totals) for each version: [`docs/RESULTS.md`](docs/RESULTS.md).

## What it does not do

- ❌ It does not verify a bank: it proves what the screenshots *say*, and says so on the statement.
- ❌ It does not guess. An amount without a quote is not recorded.
- ❌ No real people: the samples are fictional, stamped *EXEMPLO / SAMPLE*.
- ❌ No cloud model: Qwen 2.5 3B (open weights) through llama.cpp, Whisper small and RapidOCR, all on one CPU.

## Run it

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
# a llama.cpp server with Qwen2.5-3B-Instruct (GGUF) on :8080, started with --jinja
export SENTRY_DSN=...              # without it, spans go to traces/local.jsonl
.venv/bin/python -m comprova samples/cida --worker "Cida" --period "Nov 2026"
.venv/bin/python -m comprova samples/cida --naive          # every check off
.venv/bin/python tools/trace_report.py traces/local.jsonl  # the same spans, read locally
.venv/bin/python -m uvicorn comprova.web:app --port 8765   # the demo page
.venv/bin/python -m unittest tests.test_checks
```

MIT © Jennifer Evangelista
