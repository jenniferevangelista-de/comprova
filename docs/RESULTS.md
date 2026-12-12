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
