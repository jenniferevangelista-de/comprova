---
title: My income agent counted a cleaner's Pix twice. Sentry traces showed me where, and why it then got stuck.
published: true
cover_image: https://jenniferevangelista-de.github.io/comprova/comprova-cover.png
tags: devchallenge, sentrychallenge, ai, python
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

## What I Built

**Comprova** ("it proves") turns payment screenshots and voice notes into a **proof-of-income statement where every amount points to its proof**.

Cida cleans houses in Florianópolis, Brazil. She earns about R$ 3,000 a month, all by **Pix** (Brazil's free instant payment, used by most adults there, like Venmo) and some in cash. To rent an apartment she was asked for three payslips. She has none, like tens of millions of Brazilians who work informally.

She sends what she already has: the receipts in her phone, plus a voice note (*"Mondays and Wednesdays I clean for Dona Marta, she pays me one-eighty each time"*). Comprova sorts it into:
- **proven** income: each line quotes the screenshot word for word;
- **declared** cash: from the voice note, shown separately;
- **not counted**, with the reason.

- **Model:** Qwen2.5-3B-Instruct (open weights, Q4) on llama.cpp, one CPU, no cloud.
- **Tools:** RapidOCR for screenshots, faster-whisper for voice notes, and four agent tools (`list_sources`, `read_source`, `record_payment`, `finish`).
- **Harness:** my own Python loop over the OpenAI-compatible API.

## Demo

🎥 **Demo video (2 min, narrated):** https://jenniferevangelista-de.github.io/comprova/

## Code

https://github.com/jenniferevangelista-de/comprova

## How I Traced My Agent with Sentry

Sentry Python SDK 3.x, with spans written by hand using the `gen_ai` conventions. The loop is mine, so I turned the automatic OpenAI integration **off** (`disabled_integrations=[OpenAIIntegration()]`): left on, it added a second chat span with the same token usage under each of mine, and every call counted twice. The spans:

- `invoke_agent comprova`: one per run. It carries which checks are on, steps, tokens, payments, refusals, and sources set aside.
- `chat qwen2.5-3b-instruct`: every model call. It carries input/output messages, tool definitions, `gen_ai.usage.input_tokens` and `output_tokens`.
- `execute_tool <name>`: every tool call, with arguments and result. A refused `record_payment` is marked as an error, `error.type=Rejected`, and keeps the reason.
- `set_conversation_id` per run, so each statement is one Conversation.

This is Cida's statement in Sentry's AI agent conversations view (screenshots from the Sentry web app on my phone): 21 LLM calls, 25K tokens, and the 4 refused `record_payment` calls in red.

![Sentry web app: the Cida v4.2 conversation, its tool calls, and the refused record_payment calls in red](https://raw.githubusercontent.com/jenniferevangelista-de/comprova/main/docs/sentry/5-sentry-web-ui.jpg)

Six runs as Sentry's AI agent conversations record them (one conversation per statement):

![Six agent conversations in Sentry: LLM calls, tool calls, tool errors, tokens and time per run](https://raw.githubusercontent.com/jenniferevangelista-de/comprova/main/docs/sentry/1-conversations.png)

## What the Traces Showed

### 1. Performance
| Version | Steps | Input tokens | Time | Result |
|---|---|---|---|---|
| v0, no checks | 18 | 32,505 | 1,177 s | R$ 2,060 + 318 ❌ |
| v1, guards | 11+ | 16,383+ | - | stuck in a loop ❌ |
| v2, loop breaker + short memory | 40 (limit) | 48,474 | 462 s | R$ 1,760 + 380, never finished ❌ |
| v3, done means done | 21 | 24,376 | 154 s | **R$ 1,760 + 200 ✅** |

Same 3B model on a CPU in every row. (The naive agent re-run into Sentry, below, took 105 s against v0's 1,177 s: same code and files, on a quieter day of the shared machine.) Tokens and steps compare across all rows. **Time only compares v2 with v3**: v0 and v1 ran on a slower day of the same shared machine (about 35 ms per input token, against 5.9 ms for v3), so most of v0's 1,177 s is the machine, not the code.

**Cost:** $0 in API fees, since the model runs on my own CPU, so Sentry shows no price for these calls. What a statement costs is CPU time: for v3, 154 s, of which about 143 s is model calls and the rest is OCR and Whisper. The same 25k input and 1k output tokens on a small hosted model would be a fraction of a cent; the point of running locally is that the worker's payslips never leave the machine.

### 2. What went wrong

**v0 (no checks):** Cida's correct month is **R$ 1,760 proven + R$ 200 cash**. The agent reported **R$ 2,060 + R$ 318**. The trace showed four separate bugs:

| Span | What it showed |
|---|---|
| `execute_tool record_payment` | "cento e oitenta" (one hundred eighty) recorded as **118.00** |
| two `record_payment` spans with the same transaction id | the same Pix, screenshotted twice, **counted twice** |
| `record_payment` on a "Pix **enviado**" receipt | money she **sent** for gas counted as income |
| `record_payment` from the voice note | Pix payments counted **again** on top of their screenshots |

Tokens: input per `chat` span grew from ~600 to ~3,000, because the whole history was resent every step (32.5k input tokens for 808 output).

*v0 to v3 ran before I had a Sentry project: the SDK wrote their spans to local files, which I later replayed into Sentry with their original timestamps (`comprova.replayed_from`). In those replays every LLM call and its tokens appear twice, because of my own double-instrumentation bug (see below).*

**v1 (with guards):** the guard refused 118 correctly, and then the trace showed something worse: **nine refusals in a row on the same voice note, the last seven with identical arguments and the same `Rejected` reason**. Each call got slower as the history grew, from 7 s to over 1,000 s, and two of the HTTP calls to the model (`POST …/v1/chat/completions`) end in an error at exactly 600 s, the client timeout. The run never reached `finish`. The guard worked; the agent was stuck.

![Sentry web app, v1 replayed (conversation comprova-48deb60cc7e6): 22 LLM calls (11 real, each recorded twice), 35K tokens (doubled), 9 errors; record_payment in red, and the model's own words: "cento e oitenta translates to 118.00", then "a persistent issue ... I'll manually insert 118.00"](https://raw.githubusercontent.com/jenniferevangelista-de/comprova/main/docs/sentry/6-sentry-v1-loop.jpg)

*The v1 loop in the Sentry web app (replayed; calls and tokens doubled, which is also why the user message appears twice). Between refusals the model explains itself: it is sure "cento e oitenta" means 118, and its fix is to insert 118 again.*

### 3. How I fixed it

- **Refusals that help.** "Quote does not contain 118.00" became "…Amounts in this quote: 180.00." `read_source` now appends the amounts the app parsed from spoken numbers.
- **A loop breaker.** Three identical refusals set that source aside for a person (`error.type=LoopStopped`), and the statement lists it under "for a person to check".
- **Short memory.** The model gets the instructions, a progress note kept by the app, and the last few turns.

**v2:** the proven total was right, and the trace showed two new problems.
- The run hit the 40-step limit. The model did call `finish` once, at about 160 s, and was refused ("you have not read shot_2…shot_6"); after that, the waterfall shows `read_source` spans on screenshots that were already recorded. Short memory had dropped the turns where they were settled, so the model kept going back to check.
- The loop breaker set aside voice_2 "for a person" **after** its R$ 200 had already been recorded, so the same cash was both counted and flagged. The refused calls in between offered the same 200 again with a payer the voice note never mentions.
- Declared cash came out at 380 instead of 200. The `record_payment` span for the voice note shows `quote: "cento e oitenta"`. The audio says *"cento e oitenta cada vez pelo PIX"*. The guard only looked at the words the model chose to copy, and the model left out "pelo PIX".

**v3:**
- **Done means done.** Reading a settled source returns one line (in the v3 trace: "voice_1 is already done: nothing to add…") instead of the raw text. Once every source is settled, every tool result ends with "Every source is done. Call finish now."
- **The guard reads the sentence, not the quote.** It finds the sentence the quote comes from and checks that. Honest note: in the v3 runs the model happened to quote the whole sentence, so the trace doesn't show this fix firing; a unit test does (a short "cento e oitenta" quote is now refused).
- **A counted source is finished, not doubtful**, and the same cash from one voice note counts once.

Result: 21 steps, 24k input tokens, 154 seconds, and **R$ 1,760 proven + R$ 200 cash**, Cida's real month. A second v3 run also got it right (20 steps, 208 s).

Here is the same month in Sentry, before and after. Each row is one `execute_tool record_payment` span: the naive agent (v0.1.0, left) against the final one (v0.4.2, right).

![Every record_payment span for Cida's month, before and after the checks](https://raw.githubusercontent.com/jenniferevangelista-de/comprova/main/docs/sentry/2-before-after.png)

And one refused call exactly as the span stores it, with its arguments and the reason the app gave back to the model:

![A refused record_payment span: duplicate_of shot_3, one payment counts once](https://raw.githubusercontent.com/jenniferevangelista-de/comprova/main/docs/sentry/3-span-duplicate.png)

### 4. Months it had never seen

Getting Cida right after tuning on Cida proves little. So I wrote four new months, **with their correct answers committed to git before the agent ever ran on them**, and kept the ones that broke it:

| Version | Worker (fictional) | Result | What the trace showed | Fix |
|---|---|---|---|---|
| v4 | Tereza 🇧🇷 | ✅ | an October receipt and an impossible date (31/11) were flagged and set aside | date checks: impossible, future, outside the month |
| v4 | Carlos 🇺🇸 | ❌ ×2 | dollars recorded as **BRL** (the default); the model quoted "$90.00", the audio said "$90", and the cash was dropped | currency read from the source; refusals list the real amounts with their sentences |
| v4.1 | Rosa 🇺🇸 | ❌ | OCR glued the date into `Dec3,2026at3:45PM`, the date check missed it, and a December receipt was counted | date parser tolerates glued OCR text |
| v4.2 | all five, incl. **Jorge** 🇧🇷 (new, first try) | ✅ ×5 | Jorge's 01/12 Pix flagged and set aside; a "sent" receipt refused first | — |

The v4.2 runs, and a re-run of the naive agent for the "before", all went to Sentry (conversation list above). The date check firing on Jorge's month, a month written after the last fix:

![read_source span with comprova.flagged: dated 01/12/2026, outside the statement month](https://raw.githubusercontent.com/jenniferevangelista-de/comprova/main/docs/sentry/4-span-unseen-date.png)

Two more lessons from the traces went into v4: model calls that fail with a connection error or timeout are retried with backoff (`comprova.retries` on the chat span), and `finish` is refused while a source with amounts is still unsettled; the second time, those sources go to a person instead of silently vanishing.

### 5. Same code, different paths (v4.3)

Rosa's v4.2 trace has 16 of its 31 tool calls refused: after every source was settled, the model kept sending the same stopped call for a December receipt, 13 times. v4.3 closes the statement itself in that case (`comprova.closed_by_app` on the agent span). I re-ran all five months into Sentry:

| Month | Result | LLM calls | Tool calls | Tool errors | Tokens | Time |
|---|---|---|---|---|---|---|
| Cida | ✅ | 20 | 20 | 4 | 24,004 | 219 s |
| Tereza | ✅ | 16 | 16 | 4 | 19,331 | 135 s |
| Carlos | ✅ | 32 | 44 | 23 | 44,353 | 561 s |
| Rosa | ✅ | 38 | 36 | 11 | 44,291 | 300 s |
| Jorge | ✅ | 21 | 20 | 5 | 26,159 | 271 s |

All five right again, but the new rule never had to fire: same code, same files, temperature 0, different paths. Carlos asked for `shot_5` to `shot_9`, files that don't exist, and spent 2.8× the tokens; the answer stayed right only because the app refused every one. Next fix the traces point to: an unknown source id returns the real list and counts toward the loop breaker. Details in [RESULTS.md](https://github.com/jenniferevangelista-de/comprova/blob/main/docs/RESULTS.md).

## Traces and Screenshots

- v4.3 traces: Cida `c6522d47532d4af7820475e1f78ca483`, Carlos `7006cfab6b714661aa7aa4210d536bae` (the `shot_5`–`shot_9` run), Rosa `56841c8dc4164f41a2758ae691d5fb0f`, Jorge `90d4c05418644163804cea233db6d911`, Tereza `e4536a175709433cb9f6efe496ebb2b7`. Replayed v0–v3 conversations: `comprova-ae9f67046fe7`, `comprova-48deb60cc7e6`, `comprova-efe60aded94b`, `comprova-940d1373ee39`.
- Sentry project `comprova`. v4.2 traces: naive before `87aa39b52ca9459088f1174ba87f56fc`, Cida `25bd8970bc9547dc93c32abec421524d`, Jorge `4e7e992e94804f9a81d9421710a506df`, Rosa `8457b9f84b3d4acb85cf1dd2e40cda94`, Carlos `79fa60c5e610489890ae23d293f70b4a`, Tereza `d56b57b90760491f82721b907d8f65f1`.
- Apart from the phone screenshots of the Sentry web app, the images above are rendered from the Sentry CLI's own JSON (`sentry agent-conversation list/view`, `sentry span view --json`), saved in [`docs/sentry/data`](https://github.com/jenniferevangelista-de/comprova/tree/main/docs/sentry/data) with the script that draws them. No number in them is typed by hand; the only words that are mine are the "wrong" notes in the before column, checked against the month's known answer.
- v0 to v3 ran before I had a Sentry project, so the SDK wrote them to local files ([`traces/`](https://github.com/jenniferevangelista-de/comprova/tree/main/traces)). I sent those same spans to Sentry later, with their original timestamps and one extra attribute, `comprova.replayed_from` ([`tools/replay_to_sentry.py`](https://github.com/jenniferevangelista-de/comprova/blob/main/tools/replay_to_sentry.py)). In Sentry they show my double-instrumentation bug plainly: v0 has 36 LLM calls for 18 steps and v3 has 42 for 21, because each call was recorded twice until I turned the OpenAI integration off.

## Bonus

- **Broken tool calls:** every refusal is an error span with its reason, so the loop shows up as a column of red `record_payment` spans with the same arguments. The v0 run also hit a bug in my own tool code (`TypeError: open() got an unexpected keyword argument 'metadata_errors'`), and the SDK captured it as an error event, with the stack frame in `_run_tool`.
- **Wasted tokens:** history resend (v0), the refused-call loop (v1), re-reading settled sources (v2), and my own double instrumentation (every chat call recorded twice until I turned the OpenAI integration off). v3 uses half the input tokens of v2.
- **Conversations:** one per statement.
