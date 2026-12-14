"""Narration for the Comprova demo video (edge-tts, en-US Ava). Every number is from docs/RESULTS.md
or the Sentry data in docs/sentry/data.
  python3 video/script.py   -> video/work/voice/*.mp3 + video/work/narration.json
"""
import asyncio
import json
from pathlib import Path

import edge_tts

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
VOICE = "en-US-AvaNeural"

# (id, scene, narration)
LINES = [
    ("hook", "hook",
     "Cida cleans houses in Brazil. She earns about three thousand reais a month, paid by Pix, Brazil's instant "
     "payment, and some in cash. To rent an apartment, she was asked for three payslips. She has none."),
    ("what", "what",
     "Comprova reads what she already has: payment screenshots and voice notes. A small open model, Qwen 2.5 with "
     "three billion parameters, runs on a laptop CPU, calls four tools, and builds a statement where every amount "
     "quotes its proof."),
    ("statement", "statement",
     "This is her month: one thousand seven hundred sixty reais proven by screenshots, and two hundred declared in "
     "cash, kept apart. The first version got it badly wrong."),
    ("convs", "convs",
     "Every model call and every tool call is a span in Sentry, with the gen AI conventions. So each statement is "
     "one agent conversation, with its tokens, its tool calls, and its tool errors."),
    ("before", "before",
     "The naive agent heard one hundred eighty and wrote one hundred eighteen. It counted the same Pix twice, and it "
     "counted a gas bill she paid as income. After the fixes, the app refuses those calls, says why, and the month "
     "comes out right."),
    ("span", "span",
     "Here is one refused call, as Sentry stores it: the arguments the model sent, and the reason that went back to "
     "it. Because a refusal is an error span, a stuck loop shows up as a column of red."),
    ("unseen", "unseen",
     "Then I tested months it had never seen, with the right answers committed before each run. They broke it three "
     "times: dollars labelled as reais, a dropped cash payment, and a date the OCR glued together. Each break became "
     "a fix. Jorge's month, written after the last fix, was right on the first run."),
    ("close", "close",
     "Comprova doesn't guess, and it doesn't pretend to check a bank. It proves what the screenshots say, and when "
     "it isn't sure, it hands the case to a person. The code and the traces are on GitHub."),
]


async def main():
    (WORK / "voice").mkdir(parents=True, exist_ok=True)
    out = []
    for i, (key, scene, text) in enumerate(LINES):
        mp3 = WORK / "voice" / f"{i:02d}_{key}.mp3"
        if not mp3.exists():
            await edge_tts.Communicate(text, VOICE, rate="-2%").save(str(mp3))
        out.append(dict(id=key, scene=scene, text=text, audio=str(mp3.relative_to(HERE))))
    (WORK / "narration.json").write_text(json.dumps(out, indent=1))
    print(len(out), "lines")


asyncio.run(main())
