"""Comprova: an agent that turns payment screenshots and voice notes into an income statement.

The model reads the proof through tools and records each payment it finds. Code, not the model,
decides what counts: every recorded amount must quote the words it came from, and a payment
already recorded from another screenshot is not counted twice.

Every model call and tool run is a Sentry span (gen_ai.invoke_agent / gen_ai.chat /
gen_ai.execute_tool), so a statement can be debugged step by step.
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

import sentry_sdk
from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError

from . import evidence

AGENT_NAME = "Comprova"

SYSTEM = """You are Comprova. You help an informal worker (cleaner, delivery rider, driver, street seller)
prove their income for one month. They sent screenshots of payments they received and voice notes.

Work like this:
1. Call list_sources to see what was sent.
2. Call read_source once for each source.
3. For every payment RECEIVED by the worker, call record_payment once. Copy `quote` word for word
   from the source text: the line or sentence that shows the amount.
   Voice notes are the worker's own word: record what they say they earned, also with a quote.
4. Do not record payments the worker SENT to someone else.
5. When every source is done, call finish.
Amounts are numbers like 150.00 (no currency sign). Dates are YYYY-MM-DD; if a voice note gives no
date, leave date empty."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_sources",
            "description": "List the screenshots and voice notes the worker sent, with their ids.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_source",
            "description": "Read one source: the text on a screenshot, or the words of a voice note.",
            "parameters": {
                "type": "object",
                "properties": {"source_id": {"type": "string"}},
                "required": ["source_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_payment",
            "description": "Record one payment the worker received.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source_id": {"type": "string"},
                    "amount": {"type": "number"},
                    "currency": {"type": "string", "description": "BRL, USD, KES, INR..."},
                    "date": {"type": "string", "description": "YYYY-MM-DD or empty"},
                    "payer": {"type": "string"},
                    "quote": {"type": "string", "description": "Exact words from the source that show this payment"},
                },
                "required": ["source_id", "amount", "quote"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Call when every source has been read and every payment recorded.",
            "parameters": {"type": "object", "properties": {"note": {"type": "string"}}},
        },
    },
]


# ---------------------------------------------------------------- the checks the code makes


@dataclass
class Checks:
    """Rules the code enforces on what the model records. Each one was added after a trace showed why."""

    quote_must_match: bool = True  # the quote must really be in the source, and contain the amount
    no_duplicates: bool = True  # the same transaction seen twice counts once
    read_once: bool = True  # reading a source again returns the cached text, no new OCR/ASR
    sent_is_not_income: bool = True  # money the worker sent is not income
    voice_not_twice: bool = True  # a voice note about app/Pix payments does not add them again on top of the screenshots
    stop_loops: bool = True  # the same refused call 3 times: set the source aside for a person and move on
    short_memory: bool = True  # send the model a progress note + recent turns, not the whole history every step
    done_means_done: bool = True  # a source already settled is not handed back as raw text, and the app says when to finish
    sane_dates: bool = True  # a screenshot with an impossible date, or a date outside the month, goes to a person, not into the total
    close_when_done: bool = True  # every source settled and the model repeats a stopped call: the app closes the statement itself

    @classmethod
    def naive(cls) -> "Checks":
        return cls(**{f: False for f in cls.__dataclass_fields__})


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


_NUM_WORDS_PT = {
    "zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6,
    "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14,
    "catorze": 14, "quinze": 15, "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19,
    "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70,
    "oitenta": 80, "noventa": 90, "cem": 100, "cento": 100, "duzentos": 200, "duzentas": 200,
    "trezentos": 300, "quatrocentos": 400, "quinhentos": 500, "seiscentos": 600, "setecentos": 700,
    "oitocentos": 800, "novecentos": 900, "mil": 1000,
}
_NUM_WORDS_EN = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
    "thousand": 1000,
}


def numbers_in(text: str) -> list[float]:
    """Every amount written in a piece of text: digits (1.234,56 / 1,234.56 / 150) and spoken words."""
    out: list[float] = []
    for m in re.finditer(r"\d[\d.,]*", text):
        tok = m.group().rstrip(".,")
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d{1,2})?", tok):  # 1.234,56 (Brazil)
            v = tok.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d{1,2})?", tok):  # 1,234.56 (US)
            v = tok.replace(",", "")
        elif re.fullmatch(r"\d+,\d{1,2}", tok):  # 150,00
            v = tok.replace(",", ".")
        else:
            v = tok.replace(",", "")
        try:
            out.append(float(v))
        except ValueError:
            pass
    words = _norm(text).replace("-", " ").split()
    total = cur = 0
    seen = False
    for w in words + ["."]:
        n = _NUM_WORDS_PT.get(w, _NUM_WORDS_EN.get(w))
        if n is not None:
            seen = True
            if n in (100,) and w == "hundred":
                cur = max(cur, 1) * 100
            elif n == 1000:
                total += max(cur, 1) * 1000
                cur = 0
            else:
                cur += n
        elif w in ("e", "and") and seen:
            continue
        else:
            if seen:
                out.append(float(total + cur))
            total = cur = 0
            seen = False
    return out


_MONTHS = {
    "jan": 1, "fev": 2, "feb": 2, "mar": 3, "abr": 4, "apr": 4, "mai": 5, "may": 5, "jun": 6, "jul": 7,
    "ago": 8, "aug": 8, "set": 9, "sep": 9, "out": 10, "oct": 10, "nov": 11, "dez": 12, "dec": 12,
}


def dates_in(text: str) -> list[tuple[str, date | None]]:
    """Every calendar date written on a source, as (the words, the date or None when no such day exists).

    31/11/2026 comes back as ("31/11/2026", None): November has 30 days. A small model copies such a
    date without noticing, so the code checks it, not the model."""
    out: list[tuple[str, date | None]] = []

    def add(raw, y, m, d):
        try:
            out.append((raw, date(int(y), int(m), int(d))))
        except ValueError:
            out.append((raw, None))

    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", text):  # 03/11/2026 (day first: Brazil)
        add(m.group(), m.group(3), m.group(2), m.group(1))
    for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):  # 2026-11-03
        add(m.group(), m.group(1), m.group(2), m.group(3))
    # Nov 2, 2026 -- and as OCR often reads it, with the spaces gone: "Dec3,2026at3:45PM" (Rosa's trace)
    for m in re.finditer(r"(?<![A-Za-z])([A-Za-z]{3})[a-z]*\.?\s*(\d{1,2}),\s*(\d{4})(?!\d)", text):
        mon = _MONTHS.get(m.group(1).lower())
        if mon:
            add(m.group(), m.group(3), mon, m.group(2))
    return out


def date_problem(text: str, month: str = "", today: date | None = None) -> str:
    """Why the dates on a source make it unfit to count, or '' when they are fine."""
    today = today or date.today()
    for raw, d in dates_in(text):
        if d is None:
            return f"impossible date on the screenshot: {raw} (that day does not exist)"
        if d > today:
            return f"date in the future: {raw}"
        if month and d.strftime("%Y-%m") != month:
            return f"dated {raw}, outside the statement month {month}"
    return ""


_CURRENCY_SIGNS = (("R$", "BRL"), ("KSh", "KES"), ("₹", "INR"), ("US$", "USD"), ("$", "USD"), ("reais", "BRL"), ("dollars", "USD"))


def currency_in(text: str) -> str:
    """The currency the source itself shows. The model is not trusted with it: Carlos's dollars came back as reais."""
    for sign, code in _CURRENCY_SIGNS:
        if sign in text:
            return code
    return ""


def sentence_with(text: str, amount: float) -> str:
    """The sentence or line of a source that holds an amount, copied exactly, to hand back to the model."""
    for part in re.split(r"(?<=[.!?])\s+|\n", text):
        if any(abs(n - amount) < 0.005 for n in numbers_in(part)):
            return part.strip()
    return ""


APP_WORDS = ("pix", "venmo", "zelle", "cash app", "transferencia", "transfer", "pelo app", "through the app", "m-pesa", "upi")
CASH_WORDS = ("dinheiro", "em maos", "em especie", "cash", "in hand")

SENT_WORDS = ("enviado", "enviada", "voce enviou", "pagamento enviado", "you paid", "you sent", "sent to", "paid to", "transferencia enviada")


@dataclass
class Payment:
    source_id: str
    amount: float
    currency: str
    date: str
    payer: str
    quote: str
    kind: str  # "proven" (screenshot) or "declared" (voice note)
    txn: str = ""


@dataclass
class Run:
    sources: dict
    checks: Checks
    month: str = ""  # YYYY-MM the statement covers; a screenshot dated outside it is set aside
    payments: list = field(default_factory=list)
    rejected: list = field(default_factory=list)
    reads: dict = field(default_factory=dict)
    finished: bool = False
    note: str = ""
    review: dict = field(default_factory=dict)  # source_id -> why a person should look at it
    refusals: dict = field(default_factory=dict)  # (tool, args) -> how many times it was refused


def _txn_id(text: str) -> str:
    m = re.search(r"\b(E\d{8}[A-Za-z0-9]{10,}|[A-Z0-9]{20,32})\b", text)
    return m.group(1) if m else ""


# ---------------------------------------------------------------- tools


def tool_list_sources(run: Run, _: dict) -> str:
    return json.dumps([{"source_id": s.id, "kind": s.kind, "file": s.path.name} for s in run.sources.values()])


FINAL_REFUSALS = ("already recorded", "voice note talks about", "SENT", "not income")


def settled(run: Run, sid: str) -> str:
    """How a source was settled, or '' if it still needs work."""
    got = [p for p in run.payments if p.source_id == sid]
    if got:
        return "recorded " + ", ".join(f"{p.amount:.2f} {p.currency} ({p.kind})" for p in got)
    if sid in run.review:
        return "set aside for a person"
    src, text = run.sources[sid], run.reads.get(sid, "")
    if run.checks.sent_is_not_income and src.kind == "screenshot" and any(w in _norm(text) for w in SENT_WORDS):
        return "nothing to add (money the worker sent)"
    if run.checks.no_duplicates and src.kind == "screenshot":
        txn = _txn_id(text)
        if txn and any(p.txn == txn for p in run.payments):
            return "nothing to add (the same transaction is already recorded)"
    for r in run.rejected:
        if r["tool"] == "record_payment" and str(r["args"].get("source_id")) == sid and any(k in r["why"] for k in FINAL_REFUSALS):
            return "nothing to add (" + r["why"].split(";")[0][:80] + ")"
    return ""


def open_sources(run: Run) -> list[str]:
    return [s for s in run.sources if s not in run.reads or not settled(run, s)]


def should_close(run: Run, result: str) -> bool:
    """The model repeated a call the app had already stopped, and no source is left open."""
    return run.checks.close_when_done and not run.finished and result.startswith("STOP:") and not open_sources(run)


def tool_read_source(run: Run, args: dict) -> str:
    sid = str(args.get("source_id", ""))
    src = run.sources.get(sid)
    if src is None:
        raise KeyError(f"no source called {sid!r}; call list_sources")
    span = sentry_sdk.get_current_span()
    if run.checks.done_means_done and sid in run.reads and settled(run, sid):
        if span:
            span.set_attribute("comprova.already_settled", True)
        left = [s for s in open_sources(run) if s != sid]
        return (f"{sid} is already done: {settled(run, sid)}. Do not record it again. "
                + (f"Still open: {', '.join(left)}." if left else "Every source is done: call finish now."))
    if run.checks.read_once and sid in run.reads:
        if span:
            span.set_attribute("comprova.cache_hit", True)
        return _with_amounts(run, run.reads[sid])
    if span:
        span.set_attribute("comprova.cache_hit", False)
        span.set_attribute("comprova.source_kind", src.kind)
    t0 = time.perf_counter()
    if src.kind == "screenshot":
        text = evidence.read_screenshot(src.path)
    else:
        text, meta = evidence.transcribe(src.path, size=os.environ.get("COMPROVA_WHISPER", "small"))
        src.meta.update(meta)
        if span:
            span.set_attribute("comprova.asr_language", meta["language"])
    if span:
        span.set_attribute("comprova.read_ms", round((time.perf_counter() - t0) * 1000))
        span.set_attribute("comprova.chars", len(text))
    src.text = text
    run.reads[sid] = text
    flag = _check_dates(run, sid, text)
    if flag:
        return (_with_amounts(run, text) or "") + f"\n[app check: {flag}. {sid} is set aside for a person to check; do not record it, go to the next source]"
    return _with_amounts(run, text) or "(nothing readable on this source)"


def _check_dates(run: Run, sid: str, text: str) -> str:
    """Obviously wrong data is shown to a person, never passed on silently (Agentware judges' note on Fetch)."""
    src = run.sources[sid]
    if not run.checks.sane_dates or src.kind != "screenshot":
        return ""
    why = date_problem(text, run.month)
    if why:
        run.review[sid] = why
        span = sentry_sdk.get_current_span()
        if span:
            span.set_attribute("comprova.flagged", why)
    return why


def _with_amounts(run: Run, text: str) -> str:
    """Spoken numbers are where a small model slips ("cento e oitenta" -> 118), so the app spells them out."""
    found = numbers_in(text) if run.checks.quote_must_match else []
    return text + (f"\n[amounts the app found in this text: {', '.join(f'{n:.2f}' for n in found)}]" if found else "")


class Rejected(Exception):
    """The model asked to record something the code refuses. The model sees why and can retry."""


def tool_record_payment(run: Run, args: dict) -> str:
    sid = str(args.get("source_id", ""))
    src = run.sources.get(sid)
    if src is None:
        raise Rejected(f"no source called {sid!r}")
    try:
        amount = round(float(args.get("amount")), 2)
    except (TypeError, ValueError):
        raise Rejected("amount must be a number like 150.00")
    text = run.reads.get(sid, src.text)
    if text and sid not in run.review:
        _check_dates(run, sid, text)
    if sid in run.review:
        raise Rejected(f"{sid} is set aside for a person to check ({run.review[sid]}); go to the next source")
    quote = str(args.get("quote", "")).strip()
    c = run.checks
    span = sentry_sdk.get_current_span()

    # Carlos's v4.1 trace: a made-up amount for a SENT receipt hit the quote check three times and went to a person;
    # it is simply not income, so say that first.
    if c.sent_is_not_income and src.kind == "screenshot" and any(w in _norm(text) for w in SENT_WORDS):
        raise Rejected(f"{sid} shows money the worker SENT, not income. Skip it")
    if c.quote_must_match:
        if not text:
            raise Rejected(f"read {sid} first")
        if not quote or _norm(quote) not in _norm(text):
            # Carlos's trace: Whisper wrote "$90", the model quoted "$90.00", was refused and gave up on the cash.
            # Hand back the exact words that hold that amount, so the next try can succeed.
            exact = sentence_with(text, amount)
            if exact:
                hint = f' The words in {sid} that hold {amount:.2f} are: "{exact}". Quote those.'
            else:
                # Carlos's v4.1 trace: the model offered 150.00, an amount the voice note never says, with an invented quote
                have = [(n, sentence_with(text, n)) for n in dict.fromkeys(numbers_in(text)) if n >= 1]
                hint = (f" {amount:.2f} is not in {sid} at all. The amounts it does hold: "
                        + "; ".join(f'{n:.2f} in "{w}"' for n, w in have if w)) if have else ""
            raise Rejected(f"that quote is not in {sid}. Copy the words exactly as read_source returned them.{hint}")
        if not any(abs(n - amount) < 0.005 for n in numbers_in(quote)):
            found = numbers_in(quote)
            hint = f" Amounts in this quote: {', '.join(f'{n:.2f}' for n in found)}." if found else ""
            raise Rejected(f"the quote does not contain the amount {amount:.2f}.{hint}")

    if c.voice_not_twice and src.kind == "voice_note":
        # Judge the whole sentence the quote comes from, not only the words the model chose to copy:
        # the v2 trace showed "cento e oitenta" slipping through without the "pelo PIX" that follows it.
        nq = _norm(quote)
        q = " ".join(snt for snt in (_norm(x) for x in re.split(r"[.!?\n]+", text)) if nq and (nq in snt or snt in nq)) or nq
        if any(w in q for w in APP_WORDS) and not any(w in q for w in CASH_WORDS):
            raise Rejected(
                f"this voice note talks about payments made through an app ({quote!r}); the screenshots already prove "
                "those, so recording it would count them twice. From voice notes record only cash or payments with no screenshot"
            )

    txn = _txn_id(text) if src.kind == "screenshot" else ""
    if c.no_duplicates and src.kind == "screenshot":
        same_file = src.sha256 and any(run.sources[p.source_id].sha256 == src.sha256 and p.source_id != sid for p in run.payments)
        dupe = [p for p in run.payments if (txn and p.txn == txn) or (p.source_id == sid and abs(p.amount - amount) < 0.005)]
        if dupe or same_file:
            if span:
                span.set_attribute("comprova.duplicate_of", (dupe[0].source_id if dupe else "same file"))
            raise Rejected(f"already recorded from {dupe[0].source_id if dupe else 'an identical screenshot'}; one payment counts once")
    if c.no_duplicates and src.kind == "voice_note":
        # The v2 trace showed the same cash from one voice note offered again with a made-up payer.
        dupe = [p for p in run.payments if p.source_id == sid and abs(p.amount - amount) < 0.005]
        if dupe:
            if span:
                span.set_attribute("comprova.duplicate_of", sid)
            raise Rejected(f"already recorded from {sid}; one payment counts once")

    shown = currency_in(text) if c.quote_must_match else ""
    asked = (str(args.get("currency") or "")).upper()[:3]
    if shown and asked and asked != shown:
        raise Rejected(f"{sid} shows {shown}, not {asked}. Record it in {shown}")
    p = Payment(
        source_id=sid,
        amount=amount,
        currency=shown or asked or "BRL",
        date=str(args.get("date") or ""),
        payer=str(args.get("payer") or ""),
        quote=quote,
        kind="proven" if src.kind == "screenshot" else "declared",
        txn=txn,
    )
    run.payments.append(p)
    if span:
        span.set_attribute("comprova.amount", amount)
        span.set_attribute("comprova.kind", p.kind)
    return f"recorded {p.amount:.2f} {p.currency} from {sid} ({p.kind})"


def tool_finish(run: Run, args: dict) -> str:
    unread = [s for s in run.sources if s not in run.reads]
    if run.checks.read_once and unread:
        raise Rejected(f"not done yet: you have not read {', '.join(unread)}")
    if run.checks.done_means_done:
        # Carlos's trace: the model's record of the cash was refused, and it called finish in the same turn,
        # so $90 vanished without a word. A source with amounts must end recorded, refused for a reason, or with a person.
        loose = [s for s in run.sources if s in run.reads and not settled(run, s) and numbers_in(run.reads[s])]
        run.finish_refused = getattr(run, "finish_refused", 0)
        if loose and run.finish_refused >= 1:
            # asked once already: finish, but hand each loose source to a person with the reason, never drop it
            for s in loose:
                run.review[s] = "had amounts and nothing was recorded from it"
            loose = []
        if loose:
            run.finish_refused += 1
            raise Rejected("not done yet: " + "; ".join(
                f"{s} has amounts ({', '.join(f'{n:.2f}' for n in numbers_in(run.reads[s])[:4])}) and nothing was recorded from it" for s in loose))
    run.finished = True
    run.note = str(args.get("note", ""))
    return "done"


TOOL_FUNCS = {
    "list_sources": tool_list_sources,
    "read_source": tool_read_source,
    "record_payment": tool_record_payment,
    "finish": tool_finish,
}


# ---------------------------------------------------------------- the loop, traced


def _parts(messages: list[dict]) -> str:
    out = []
    for m in messages:
        if m["role"] == "system":
            continue
        if m.get("tool_calls"):
            out.append({"role": "assistant", "parts": [{"type": "tool_call", "name": tc["function"]["name"], "arguments": tc["function"]["arguments"]} for tc in m["tool_calls"]]})
        elif m["role"] == "tool":
            out.append({"role": "tool", "parts": [{"type": "tool_call_response", "id": m.get("tool_call_id"), "result": m["content"][:2000]}]})
        else:
            out.append({"role": m["role"], "parts": [{"type": "text", "content": (m.get("content") or "")[:4000]}]})
    return json.dumps(out, ensure_ascii=False)


CHAT_TRIES = 4
BACKOFF = (1.0, 3.0, 9.0)
SLEEP = time.sleep
RETRYABLE = (APIConnectionError, APITimeoutError, RateLimitError, InternalServerError)


def _chat(client: OpenAI, model: str, messages: list[dict], provider: str):
    with sentry_sdk.start_span(
        name=f"chat {model}",
        attributes={
            "sentry.op": "gen_ai.chat",
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": provider,
            "gen_ai.request.model": model,
            "gen_ai.agent.name": AGENT_NAME,
            "gen_ai.system_instructions": SYSTEM,
            "gen_ai.tool.definitions": json.dumps([t["function"] for t in TOOLS]),
            "gen_ai.input.messages": _parts(messages[-12:]),
            "gen_ai.request.temperature": 0.0,
        },
    ) as span:
        t0 = time.perf_counter()
        r = None
        for attempt in range(CHAT_TRIES):
            try:
                r = client.chat.completions.create(model=model, messages=messages, tools=TOOLS, temperature=0.0, max_tokens=700)
                break
            except RETRYABLE as e:
                # a busy or restarting model server: wait and try again instead of losing the whole statement
                span.set_attribute("comprova.retries", attempt + 1)
                sentry_sdk.add_breadcrumb(category="gen_ai", message=f"model call failed ({type(e).__name__}), retry {attempt + 1}", level="warning")
                if attempt + 1 == CHAT_TRIES:
                    span.set_attribute("error.type", type(e).__name__)
                    raise
                SLEEP(BACKOFF[attempt])
            except Exception as e:
                span.set_attribute("error.type", type(e).__name__)
                raise
        msg = r.choices[0].message
        out = [{"role": "assistant", "parts": []}]
        if msg.content:
            out[0]["parts"].append({"type": "text", "content": msg.content})
        for tc in msg.tool_calls or []:
            out[0]["parts"].append({"type": "tool_call", "name": tc.function.name, "arguments": tc.function.arguments})
        span.set_attribute("gen_ai.response.model", r.model or model)
        span.set_attribute("gen_ai.response.id", r.id or "")
        span.set_attribute("gen_ai.output.messages", json.dumps(out, ensure_ascii=False))
        span.set_attribute("gen_ai.response.finish_reasons", json.dumps([r.choices[0].finish_reason]))
        if r.usage:
            span.set_attribute("gen_ai.usage.input_tokens", r.usage.prompt_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", r.usage.completion_tokens)
            span.set_attribute("gen_ai.usage.total_tokens", r.usage.total_tokens)
        span.set_attribute("comprova.chat_ms", round((time.perf_counter() - t0) * 1000))
        return msg, r.usage


def _progress(run: Run) -> str:
    done = [f"{p.source_id} {p.amount:.2f} {p.currency} ({p.kind})" for p in run.payments]
    unread = [s for s in run.sources if s not in run.reads]
    lines = ["PROGRESS SO FAR (kept by the app, trust it):",
             "recorded: " + ("; ".join(done) if done else "nothing yet"),
             "not read yet: " + (", ".join(unread) if unread else "none")]
    if run.review:
        lines.append("set aside for a person: " + ", ".join(run.review))
    return "\n".join(lines)


def _window(run: Run, messages: list[dict], keep: int = 6) -> list[dict]:
    """What the model is sent: the instructions, a progress note, and only the last few turns."""
    if not run.checks.short_memory or len(messages) <= 2 + keep:
        return messages
    tail = messages[-keep:]
    while tail and tail[0]["role"] != "assistant":
        tail = tail[1:]
    head = [{"role": "system", "content": messages[0]["content"] + "\n\n" + _progress(run)}, messages[1]]
    return head + tail


def _run_tool(run: Run, name: str, raw_args: str, call_id: str) -> str:
    with sentry_sdk.start_span(
        name=f"execute_tool {name}",
        attributes={
            "sentry.op": "gen_ai.execute_tool",
            "gen_ai.operation.name": "execute_tool",
            "gen_ai.tool.name": name,
            "gen_ai.tool.type": "function",
            "gen_ai.tool.call.id": call_id,
            "gen_ai.agent.name": AGENT_NAME,
            "gen_ai.tool.call.arguments": raw_args[:2000],
        },
    ) as span:
        try:
            args = json.loads(raw_args or "{}")
            if not isinstance(args, dict):
                raise ValueError("arguments must be an object")
        except (json.JSONDecodeError, ValueError) as e:
            span.status = "error"
            span.set_attribute("error.type", "BadArguments")
            return f"ERROR: your arguments were not valid JSON ({e}). Send them again."
        fn = TOOL_FUNCS.get(name)
        if fn is None:
            span.status = "error"
            span.set_attribute("error.type", "UnknownTool")
            return f"ERROR: there is no tool called {name}"
        try:
            result = fn(run, args)
        except Rejected as e:
            span.status = "error"
            span.set_attribute("error.type", "Rejected")
            span.set_attribute("comprova.rejected_reason", str(e))
            run.rejected.append({"tool": name, "args": args, "why": str(e)})
            key = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
            run.refusals[key] = run.refusals.get(key, 0) + 1
            span.set_attribute("comprova.same_refusal_count", run.refusals[key])
            sid = str(args.get("source_id", ""))
            if run.checks.stop_loops and run.refusals[key] >= 3 and sid in run.sources:
                done = settled(run, sid)
                if done.startswith("recorded"):
                    # The v2 trace showed a source that was already counted also being sent "to a person":
                    # a source with a recorded payment is finished, not doubtful.
                    span.set_attribute("error.type", "LoopStopped")
                    return (f"STOP: you sent this same call {run.refusals[key]} times and it was refused each time. "
                            f"{sid} is already done: {done}. Go to the next source.")
                run.review.setdefault(sid, str(e))  # keep the first reason; a refusal of a set-aside source would nest it
                span.set_attribute("error.type", "LoopStopped")
                return (f"STOP: you sent this same call {run.refusals[key]} times and it was refused each time. "
                        f"{sid} is set aside for a person to check. Do not record anything else from {sid}; go to the next source.")
            return f"REJECTED: {e}"
        except Exception as e:  # a tool crashed: the model gets the reason and the trace keeps it
            span.status = "error"
            span.set_attribute("error.type", type(e).__name__)
            sentry_sdk.capture_exception(e)
            return f"ERROR: {e}"
        span.set_attribute("gen_ai.tool.call.result", result[:2000])
        return result


def build_sources(paths: list[Path]) -> dict:
    sources = {}
    counts = {"screenshot": 0, "voice_note": 0}
    for p in sorted(paths):
        k = evidence.kind_of(p)
        counts[k] += 1
        sid = f"{'shot' if k == 'screenshot' else 'voice'}_{counts[k]}"
        sources[sid] = evidence.Source(id=sid, path=p, kind=k, sha256=evidence.file_hash(p))
    return sources


def run_agent(
    paths: list[Path],
    *,
    checks: Checks | None = None,
    model: str | None = None,
    base_url: str | None = None,
    provider: str = "llama.cpp",
    worker: str = "worker",
    month: str = "",
    max_steps: int = 40,
    conversation_id: str | None = None,
    on_event=None,
) -> Run:
    checks = checks or Checks()
    model = model or os.environ.get("COMPROVA_MODEL", "qwen2.5-3b-instruct")
    client = OpenAI(base_url=base_url or os.environ.get("COMPROVA_BASE_URL", "http://127.0.0.1:8080/v1"), api_key=os.environ.get("COMPROVA_API_KEY", "local"))
    run = Run(sources=build_sources([Path(p) for p in paths]), checks=checks, month=month)
    sentry_sdk.ai.set_conversation_id(conversation_id or f"comprova-{uuid.uuid4().hex[:12]}")
    sentry_sdk.set_user({"id": worker})
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Here is my proof for this month ({len(run.sources)} files). Please build my income statement."},
    ]
    emit = on_event or (lambda *a, **k: None)
    with sentry_sdk.start_span(
        name=f"invoke_agent {AGENT_NAME}",
        attributes={
            "sentry.op": "gen_ai.invoke_agent",
            "gen_ai.operation.name": "invoke_agent",
            "gen_ai.agent.name": AGENT_NAME,
            "gen_ai.provider.name": provider,
            "gen_ai.request.model": model,
            "comprova.checks": json.dumps(asdict(checks)),
            "comprova.sources": len(run.sources),
        },
    ) as agent_span:
        tokens_in = tokens_out = 0
        steps = 0
        while steps < max_steps and not run.finished:
            steps += 1
            msg, usage = _chat(client, model, _window(run, messages), provider)
            if usage:
                tokens_in += usage.prompt_tokens
                tokens_out += usage.completion_tokens
            calls = msg.tool_calls or []
            messages.append({
                "role": "assistant",
                "content": msg.content or "",
                **({"tool_calls": [{"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments}} for tc in calls]} if calls else {}),
            })
            emit("model", text=msg.content, calls=[(tc.function.name, tc.function.arguments) for tc in calls])
            if not calls:
                messages.append({"role": "user", "content": "Use the tools. When every source is done, call finish."})
                continue
            for tc in calls:
                result = _run_tool(run, tc.function.name, tc.function.arguments, tc.id)
                if should_close(run, result):
                    # Rosa's v4.2 trace: shot_5 was set aside at the 3rd identical refusal, every source was done,
                    # and the model still sent the same call 9 more times (16 of 31 tool calls refused, 315 s).
                    # Nothing is left for the model to decide, so the app finishes the statement.
                    run.finished = True
                    run.note = "closed by the app: every source was settled and the model kept repeating a stopped call"
                    agent_span.set_attribute("comprova.closed_by_app", run.note)
                    result += "\nThe statement is closed."
                if checks.done_means_done and not run.finished and tc.function.name != "finish" and not open_sources(run):
                    result += "\nEvery source is done. Call finish now."
                emit("tool", name=tc.function.name, args=tc.function.arguments, result=result)
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
        agent_span.set_attribute("gen_ai.usage.input_tokens", tokens_in)
        agent_span.set_attribute("gen_ai.usage.output_tokens", tokens_out)
        agent_span.set_attribute("comprova.steps", steps)
        agent_span.set_attribute("comprova.finished", run.finished)
        agent_span.set_attribute("comprova.payments", len(run.payments))
        agent_span.set_attribute("comprova.rejected", len(run.rejected))
        agent_span.set_attribute("comprova.set_aside", len(run.review))
        agent_span.set_attribute("comprova.month", month)
        if not run.finished:
            agent_span.status = "error"
            agent_span.set_attribute("error.type", "StepLimit")
    run.tokens = (tokens_in, tokens_out)
    run.steps = steps
    return run


def totals(run: Run) -> dict:
    out: dict = {}
    for p in run.payments:
        t = out.setdefault(p.currency, {"proven": 0.0, "declared": 0.0})
        t[p.kind] = round(t[p.kind] + p.amount, 2)
    return out
