"""Builds the Comprova demo video: one 1920x1080 still per narration line, crossfaded, narrated.
  python3 video/script.py       (or the `voice` workflow) -> video/work/voice + narration.json
  python3 video/build.py        -> video/out/comprova-demo.mp4
The Sentry pictures are docs/sentry/*.png (drawn from Sentry's own JSON); the statement is out/v4/cida.html.
"""
import base64
import html
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WORK, OUT = HERE / "work", HERE / "out"
SLIDES = WORK / "slides"
for d in (SLIDES, OUT):
    d.mkdir(parents=True, exist_ok=True)
narr = json.loads((WORK / "narration.json").read_text())


def img(p):
    return "data:image/png;base64," + base64.b64encode(Path(p).read_bytes()).decode()


def jpg(p):
    return "data:image/jpeg;base64," + base64.b64encode(Path(p).read_bytes()).decode()


CSS = """
* { box-sizing: border-box; margin: 0; }
body { width: 1920px; height: 1080px; background: #f6f7f4; color: #17201e; font: 30px/1.4 Inter, sans-serif;
       display: grid; grid-template-rows: auto 1fr auto; padding: 64px 96px 0; overflow: hidden; }
h1 { font: 700 64px/1.08 "Inter Display", Inter, sans-serif; letter-spacing: -0.02em; max-width: 1500px; }
.mark { position: absolute; top: 40px; right: 96px; font: 600 24px "Inter Display", Inter; color: #0e5a55; }
.stage { display: flex; align-items: center; justify-content: center; min-height: 0; padding: 28px 0; }
.stage img.shot { max-width: 100%; max-height: 100%; border-radius: 12px; box-shadow: 0 2px 0 #dfe3df; }
.cap { margin: 0 -96px; padding: 26px 96px 34px; background: #17201e; color: #f6f7f4; font-size: 29px; line-height: 1.38; }
.big { font: 800 150px/0.95 "Inter Display", Inter; letter-spacing: -0.035em; color: #0e5a55; }
.big + p { font-size: 44px; margin-top: 18px; color: #17201e; }
.files { display: flex; gap: 22px; align-items: center; }
.files img { height: 360px; border-radius: 10px; border: 1px solid #d7dcd8; }
.pill { font: 500 26px "JetBrains Mono", monospace; background: #e3ecea; color: #0e5a55; padding: 14px 20px; border-radius: 40px; white-space: nowrap; }
.arrow { font-size: 80px; color: #0e5a55; padding: 0 10px; }
.tools { font: 500 26px/1.7 "JetBrains Mono", monospace; color: #0e5a55; }
.lines p { font: 700 66px/1.2 "Inter Display", Inter; letter-spacing: -0.015em; }
.lines p.soft { color: #5f6b68; font-weight: 500; font-size: 40px; margin-top: 34px; font-family: "JetBrains Mono", monospace; }
"""


def slide(key, title, stage, caption):
    page = (f"<!doctype html><meta charset=utf-8><style>{CSS}</style><div class=mark>Comprova</div>"
            f"<h1>{title}</h1><div class=stage>{stage}</div><div class=cap>{html.escape(caption)}</div>")
    (SLIDES / f"{key}.html").write_text(page)


def statement_png():
    """Screenshot of the statement the app writes (v4 run on Cida: R$ 1.760 proven + R$ 200 declared)."""
    p = WORK / "statement.png"
    subprocess.run(["node", "-e", f"""
const {{ chromium }} = require('playwright');
(async () => {{ const b = await chromium.launch(); const pg = await b.newPage({{ viewport: {{ width: 1100, height: 900 }}, deviceScaleFactor: 1.6 }});
await pg.goto('file://{ROOT / "out/v4/cida.html"}'); await pg.screenshot({{ path: '{p}', fullPage: true }}); await b.close(); }})();"""],
                   check=True)
    return p


def shoot(src, name, css, width):
    """Re-render one of the evidence pages for a 1080p frame: no card header (the slide has one), larger type."""
    p = WORK / f"{name}.png"
    subprocess.run(["node", "-e", f"""
const {{ chromium }} = require('playwright');
(async () => {{ const b = await chromium.launch(); const pg = await b.newPage({{ viewport: {{ width: {width}, height: 800 }}, deviceScaleFactor: 1.5 }});
await pg.goto('file://{src}'); await pg.addStyleTag({{ content: `{css}` }}); await pg.evaluate(() => document.fonts.ready);
await pg.locator('.card').screenshot({{ path: '{p}' }}); await b.close(); }})();"""], check=True)
    return p


HIDE = "body{padding:0;background:#fff} .card>h1:first-child,.card>.sub,.src{display:none} .card{border:0}"
H = ROOT / "docs/sentry/html"
before = shoot(H / "2-before-after.html", "v_before", HIDE + " body{width:1720px;font-size:19px} td.mono{font-size:17px}", 1720)
span3 = shoot(H / "3-span-duplicate.html", "v_span", HIDE + " body{width:1300px} pre{font-size:17px;line-height:1.32}", 1300)
span4 = shoot(H / "4-span-unseen-date.html", "v_unseen", HIDE + " body{width:1300px} pre{font-size:14.5px;line-height:1.3}", 1300)
text = {n["id"]: n["text"] for n in narr}
cida = sorted((ROOT / "samples/cida").glob("*.jpg"))
stmt = statement_png()

slide("hook", "To rent an apartment, she was asked for three payslips.",
      "<div><div class=big>R$ 3,000 a month.</div><p>Paid by Pix and in cash. No payslip.</p></div>", text["hook"])
slide("what", "Her receipts and voice notes in. A statement out.",
      "<div class=files>" + "".join(f"<img src='{jpg(p)}'>" for p in cida[:4]) +
      "<div><div class=pill>🎙 audio_1_marta.wav</div><br><div class=pill>🎙 audio_2_dinheiro.wav</div></div>"
      "<div class=arrow>→</div><div class=tools>Qwen2.5-3B on a CPU<br>list_sources<br>read_source<br>record_payment<br>finish</div></div>",
      text["what"])
slide("statement", "Every amount quotes its proof.",
      f"<img class=shot src='{img(stmt)}' style='max-height:740px'>", text["statement"])
slide("convs", "One statement, one agent conversation in Sentry.",
      f"<img class=shot src='{img(ROOT / 'docs/sentry/1-conversations.png')}' style='width:1600px'>", text["convs"])
slide("before", "Same month, same files. Before and after.",
      f"<img class=shot src='{img(before)}' style='max-height:730px'>", text["before"])
slide("span", "A refused call keeps its reason.",
      f"<img class=shot src='{img(span3)}' style='max-height:730px'>", text["span"])
slide("unseen", "Months it had never seen. Answers committed first.",
      f"<img class=shot src='{img(span4)}' style='max-height:730px'>", text["unseen"])
slide("close", "It proves what the screenshots say.",
      "<div class=lines><p>No guessing. No pretend bank check.</p><p>When it isn't sure, a person decides.</p>"
      "<p class=soft>github.com/jenniferevangelista-de/comprova</p></div>", text["close"])

subprocess.run(["node", "-e", f"""
const {{ chromium }} = require('playwright'); const fs = require('fs');
(async () => {{ const b = await chromium.launch(); const pg = await b.newPage({{ viewport: {{ width: 1920, height: 1080 }} }});
for (const f of fs.readdirSync('{SLIDES}').filter(f => f.endsWith('.html'))) {{
  await pg.goto('file://{SLIDES}/' + f); await pg.evaluate(() => document.fonts.ready);
  await pg.screenshot({{ path: '{SLIDES}/' + f.replace('.html', '.png') }}); }}
await b.close(); }})();"""], check=True)


def dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                                capture_output=True, text=True).stdout)


# one clip per line: the still for the whole line plus a breath, then crossfade them together
PAD, FADE = 0.9, 0.4
clips = []
for i, n in enumerate(narr):
    a = HERE / n["audio"]
    d = dur(a) + PAD
    c = WORK / f"clip_{i:02d}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", f"{d:.3f}", "-i", str(SLIDES / f"{n['scene']}.png"),
                    "-i", str(a), "-filter_complex", f"[1:a]adelay=350|350,apad,atrim=0:{d:.3f}[a]",
                    "-map", "0:v", "-map", "[a]", "-r", "25", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "medium",
                    "-crf", "18", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", str(c)], check=True)
    clips.append((c, d))

inputs, vf, af = [], [], []
for c, _ in clips:
    inputs += ["-i", str(c)]
v, a, t = "[0:v]", "[0:a]", clips[0][1]
for i in range(1, len(clips)):
    off = t - FADE
    vf.append(f"{v}[{i}:v]xfade=transition=fade:duration={FADE}:offset={off:.3f}[v{i}]")
    af.append(f"{a}[{i}:a]acrossfade=d={FADE}[a{i}]")
    v, a, t = f"[v{i}]", f"[a{i}]", t + clips[i][1] - FADE
final = OUT / "comprova-demo.mp4"
subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(vf + af), "-map", v, "-map", a,
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium", "-c:a", "aac", "-b:a", "160k",
                "-movflags", "+faststart", str(final)], check=True)
print(final, f"{dur(final):.1f} s")
