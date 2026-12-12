---
title: My income agent counted a cleaner's Pix twice. Sentry traces showed me where, and why it then got stuck.
published: false
tags: devchallenge, sentrychallenge, ai, python
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

## What I Built

**Comprova** ("it proves") turns payment screenshots and voice notes into a **proof-of-income statement where every amount points to its proof**.

Cida cleans houses in Florianópolis, Brazil. She earns about R$ 3,000 a month, all by **Pix** (Brazil's free instant payment, used by 150M+ people, like Venmo) and some in cash. To rent an apartment she was asked for three payslips. She has none: around 40 million Brazilians work without one.

She sends what she already has: the receipts in her phone, plus a voice note (*"Mondays and Wednesdays I clean for Dona Marta, she pays me one-eighty each time"*). Comprova sorts it into:
- **proven** income: each line quotes the screenshot word for word;
- **declared** cash: from the voice note, shown separately;
- **not counted**, with the reason.

The same agent works for a delivery rider in the US with app receipts.

- **Model:** Qwen2.5-3B-Instruct (open weights, Q4) on llama.cpp, one CPU, no cloud.
- **Tools:** RapidOCR for screenshots, faster-whisper for voice notes, and four agent tools (`list_sources`, `read_source`, `record_payment`, `finish`).
- **Harness:** my own Python loop over the OpenAI-compatible API.

## Demo

🎥 VIDEO_LINK

## Code

https://github.com/jenniferevangelista-de/comprova

## How I Traced My Agent with Sentry

Sentry Python SDK 3.x, with spans written by hand using the `gen_ai` conventions (the loop is mine, so no auto-integration applies):

- `invoke_agent comprova`: one per run. It carries which checks are on, steps, tokens, payments, refusals, and sources set aside.
- `chat qwen2.5-3b-instruct`: every model call. It carries input/output messages, tool definitions, `gen_ai.usage.input_tokens` and `output_tokens`.
- `execute_tool <name>`: every tool call, with arguments and result. A refused `record_payment` is marked as an error, `error.type=Rejected`, and keeps the reason.
- `set_conversation_id` per run, so each statement is one Conversation.

SCREENSHOT: AI Agents dashboard (Overview / Tools)

## What the Traces Showed

### 1. Performance
| Version | Steps | Input tokens | Time | Result |
|---|---|---|---|---|
| v0, no checks | 18 | 32,505 | 1,177 s | R$ 2,060 + 318 ❌ |
| v1, guards | 11+ | 16,383+ | - | stuck in a loop ❌ |
| v2, loop breaker + short memory | 40 (limit) | 48,474 | 462 s | R$ 1,760 + 380, never finished ❌ |
| v3, done means done | 21 | 24,376 | 154 s | **R$ 1,760 + 200 ✅** |

Same 3B model on a CPU in every row; only the code around it changed.

### 2. What went wrong

**v0 (no checks):** Cida's correct month is **R$ 1,760 proven + R$ 200 cash**. The agent reported **R$ 2,060 + R$ 318**. The trace showed four separate bugs:

| Span | What it showed |
|---|---|
| `execute_tool record_payment` | "cento e oitenta" (one hundred eighty) recorded as **118.00** |
| two `record_payment` spans with the same transaction id | the same Pix, screenshotted twice, **counted twice** |
| `record_payment` on a "Pix **enviado**" receipt | money she **sent** for gas counted as income |
| `record_payment` from the voice note | Pix payments counted **again** on top of their screenshots |

Tokens: input per `chat` span grew from ~600 to ~3,000, because the whole history was resent every step (32.5k input tokens for 808 output).

**v1 (with guards):** the guard refused 118 correctly, and then the trace showed something worse. The model sent **the exact same refused call nine times in a row**. Same arguments, same `Rejected` reason, about a minute of CPU each. The guard worked; the agent was stuck.

SCREENSHOT: trace waterfall with the repeated red `record_payment` spans

### 3. How I fixed it

- **Refusals that help.** "Quote does not contain 118.00" became "…Amounts in this quote: 180.00." `read_source` now appends the amounts the app parsed from spoken numbers.
- **A loop breaker.** Three identical refusals set that source aside for a person (`error.type=LoopStopped`), and the statement lists it under "for a person to check".
- **Short memory.** The model gets the instructions, a progress note kept by the app, and the last few turns.

**v2:** the proven total was right, and the trace showed two new problems.
- The run hit the 40-step limit without calling `finish`. The waterfall shows `read_source` spans on screenshots that were already recorded. Short memory had dropped the turns where they were settled, so the model went back to check.
- Declared cash came out at 380 instead of 200. The `record_payment` span for the voice note shows `quote: "cento e oitenta"`. The audio says *"cento e oitenta cada vez pelo PIX"*. The guard only looked at the words the model chose to copy, and the model left out "pelo PIX".

**v3:**
- **Done means done.** Reading a settled source returns one line ("shot_3 is already done: recorded 180.00 BRL") instead of the screenshot text. Once every source is settled, every tool result ends with "Every source is done. Call finish now."
- **The guard reads the sentence, not the quote.** It finds the sentence the quote comes from and checks that.

Result: 21 steps, 24k input tokens, 154 seconds, and **R$ 1,760 proven + R$ 200 cash**, Cida's real month.

SCREENSHOT: v2 vs v3 trace side by side

## Traces and Screenshots

SCREENSHOTS (4)

## Bonus

- **Broken tool calls:** every refusal is an error span with its reason. The 9× loop was found by grouping identical `gen_ai.tool.call.arguments`.
- **Wasted tokens:** history resend (v0), the refused-call loop (v1) and re-reading settled sources (v2), all visible in the per-span token usage. v3 uses half the input tokens of v2.
- **Conversations:** one per statement.
