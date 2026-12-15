# Results: Cida's November (fictional sample)

Correct month: **R$ 1,760.00 proven** (Pix screenshots) **+ R$ 200.00 declared** (cash, from a voice note).
Model: Qwen2.5-3B-Instruct (Q4_K_M) on llama.cpp, CPU only, temperature 0. Numbers come from the run summary and the trace files in `traces/`.

| Version | What changed | Steps | Input tokens | Output tokens | Time | Finished | Proven | Declared | Correct |
|---|---|---|---|---|---|---|---|---|---|
| v0 | no checks | 18 | 32,505 | 808 | 1,177 s | yes | 2,060.00 | 318.00 | no |
| v1 | guards on what gets recorded | 11+ | 16,383+ | 1,316+ | - | no (trace ends inside a 9× refused-call loop) | - | - | no |
| v2 | helpful refusals, loop breaker, short memory | 40 (limit) | 48,474 | 2,340 | 462 s | no | 1,760.00 | 380.00 | no |
| v3 | done means done, voice guard reads the whole sentence | 21 | 24,376 | 927 | 154 s | yes | 1,760.00 | 200.00 | **yes** |

v1 numbers are a lower bound: the run never reached `finish`, so its agent span was never closed.

## What each trace showed

- **v0:** "cento e oitenta" recorded as 118; one Pix screenshotted twice and counted twice; a Pix *sent* for gas counted as income; Pix payments from the voice note added again on top of their screenshots. Input tokens per chat span grew from about 600 to about 3,000 because the full history was resent every step.
- **v1:** the 118 guard worked, and the model sent the same refused call nine times in a row.
- **v2:** proven total right. Two new problems:
  - with short memory the model re-read sources it had already settled, then hit the 40-step limit without calling `finish`;
  - it quoted only "cento e oitenta" from "cento e oitenta cada vez pelo PIX", so the voice guard, which looked only at the quote, let 180 through as declared cash (380 instead of 200).
- **v3:** a settled source comes back as one status line; the app says when every source is done; the voice guard judges the sentence the quote comes from. The same refusal now fires even on a short quote, and the run finishes in 21 steps with the right month.

v3 against v2: half the steps, half the input tokens, a third of the time, and the correct total.

## Months it had never seen (v4 to v4.2)

Answers for each month were committed before its first run ([`samples/holdout/EXPECTED.json`](../samples/holdout/EXPECTED.json)). Statements and logs: `out/v4`, `out/v41`, `out/v42`.

| Version | Cida | Tereza 🇧🇷 | Carlos 🇺🇸 | Rosa 🇺🇸 | Jorge 🇧🇷 |
|---|---|---|---|---|---|
| v4 | ✅ | ✅ | ❌ BRL label; $90 cash dropped | — | — |
| v4.1 | ✅ | ✅ | ❌ $90 cash set aside | ❌ 520 vs 380 (glued December date) | — |
| v4.2 | ✅ | ✅ | ✅ | ✅ | ✅ first run |

Correct answers: Cida R$ 1,760 + 200 · Tereza R$ 145 + 120, two receipts set aside · Carlos US$ 1,227.50 + 90 · Rosa US$ 380 + 120, the December receipt set aside · Jorge R$ 1,950 + 250, the December receipt set aside.

## v4.2 in Sentry

From `sentry agent-conversation list na-s1i/comprova` (tool errors are refusals by the checks):

| Run | Conversation | LLM calls | Tool calls | Tool errors | Tokens | Time |
|---|---|---|---|---|---|---|
| Cida, naive (v0.1.0) | comprova-b0a128f8b766 | 18 | 18 | 0 | 33,211 | 105 s |
| Cida | comprova-8b1fb03193fd | 21 | 21 | 4 | 25,316 | 119 s |
| Tereza | comprova-d8369d4ab5aa | 16 | 16 | 4 | 19,336 | 104 s |
| Carlos | comprova-e928d379b262 | 14 | 14 | 2 | 16,036 | 113 s |
| Rosa | comprova-861c1d16456f | 32 | 31 | 16 | 38,794 | 315 s |
| Jorge | comprova-30512d750648 | 13 | 13 | 2 | 15,000 | 119 s |

The naive re-run reproduces the v0 bugs in Sentry (118, a Pix counted twice, the gas bill as income). It is faster than v0's 1,177 s because it ran on a quieter day of the same shared machine.

## v4.3 in Sentry

v4.3 adds one rule: when every source is settled and the model repeats a stopped call, the app closes the statement. From `sentry agent-conversation list` (saved in `docs/sentry/data/conversations_all.json`); logs in `out/v43`.

| Month | Result | LLM calls | Tool calls | Tool errors | Tokens | Time |
|---|---|---|---|---|---|---|
| Cida | right | 20 | 20 | 4 | 24,004 | 219 s |
| Tereza | right | 16 | 16 | 4 | 19,331 | 135 s |
| Carlos | right | 32 | 44 | 23 | 44,353 | 561 s |
| Rosa | right | 38 | 36 | 11 | 44,291 | 300 s |
| Jorge | right | 21 | 20 | 5 | 26,159 | 271 s |

The closing rule did not fire in these runs. Carlos's run is the outlier: the model asked for sources that don't exist (`shot_5` to `shot_9`). Cida took three attempts: the first was cut by a machine restart (comprova-d0dc9051a825, 8 calls); the second is the row above (`out/v43/cida_run1.txt`, comprova-dcd9f30d25e3, 219 s); a third (`out/v43/cida.txt`, 21 steps, 134 s) was also right and is not in the table.

## v0 to v3, replayed into Sentry

Sent with `tools/replay_to_sentry.py` from `traces/*.jsonl`. LLM calls are doubled in these: the OpenAI integration was still on and recorded every chat call a second time.

| Version | Conversation | LLM calls (doubled) | Tool calls | Tool errors |
|---|---|---|---|---|
| v0 (crashed first attempt, the `metadata_errors` TypeError) | comprova-c96fa5bce151 | 4 | 2 | 2 |
| v0 | comprova-ae9f67046fe7 | 36 | 18 | 0 |
| v1 | comprova-48deb60cc7e6 | 22 | 11 | 9 |
| v2 | comprova-efe60aded94b | 80 | 39 | 14 |
| v3 | comprova-940d1373ee39 | 42 | 21 | 4 |
