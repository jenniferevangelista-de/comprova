"""The rules the code enforces on the model, tested without a model."""

import unittest
from pathlib import Path

from comprova import agent
from comprova.evidence import Source


def make_run(checks=None, texts=None, kinds=None, hashes=None):
    texts = texts or {}
    sources = {}
    for sid, text in texts.items():
        kind = (kinds or {}).get(sid, "screenshot" if sid.startswith("shot") else "voice_note")
        sources[sid] = Source(id=sid, path=Path(f"{sid}.jpg"), kind=kind, text=text, sha256=(hashes or {}).get(sid, sid))
    run = agent.Run(sources=sources, checks=checks or agent.Checks())
    run.reads = dict(texts)
    return run


PIX_IN = "Pix recebido\nValor\nR$ 180,00\nQuem pagou\nMarta Souza\nID da transação\nE00000000202611101905EXEMPLO03"
PIX_IN_AGAIN = "14:52 87%\nBanco Exemplo\nPix recebido\nValor\nR$ 180,00\nQuem pagou\nMarta Souza\nID da transação\nE00000000202611101905EXEMPLO03"
PIX_OUT = "Pix enviado\nValor\nR$ 120,00\nPara quem\nGás do Bairro\nID da transação\nE00000000202611140815EXEMPLO05"
VOICE = "Toda segunda e quarta eu faço a casa da dona Marta, ela me paga cento e oitenta cada vez."


class Numbers(unittest.TestCase):
    def test_formats(self):
        self.assertIn(1250.0, agent.numbers_in("R$ 1.250,00"))
        self.assertIn(1120.0, agent.numbers_in("$1,120.00"))
        self.assertIn(180.0, agent.numbers_in("R$ 180,00"))
        self.assertIn(62.5, agent.numbers_in("$62.50"))

    def test_spoken(self):
        self.assertIn(180.0, agent.numbers_in("cento e oitenta cada vez"))
        self.assertIn(200.0, agent.numbers_in("recebi duzentos reais"))
        self.assertIn(90.0, agent.numbers_in("ninety dollars in cash"))


class Record(unittest.TestCase):
    def rec(self, run, **kw):
        return agent.tool_record_payment(run, kw)

    def test_quote_must_be_in_source(self):
        run = make_run(texts={"shot_1": PIX_IN})
        with self.assertRaises(agent.Rejected):
            self.rec(run, source_id="shot_1", amount=180, quote="R$ 1.800,00")
        self.assertIn("recorded 180.00", self.rec(run, source_id="shot_1", amount=180, quote="R$ 180,00"))

    def test_amount_must_be_in_quote(self):
        run = make_run(texts={"shot_1": PIX_IN})
        with self.assertRaises(agent.Rejected):
            self.rec(run, source_id="shot_1", amount=108, quote="R$ 180,00")

    def test_same_transaction_twice_counts_once(self):
        run = make_run(texts={"shot_1": PIX_IN, "shot_2": PIX_IN_AGAIN})
        self.rec(run, source_id="shot_1", amount=180, quote="R$ 180,00")
        with self.assertRaises(agent.Rejected) as e:
            self.rec(run, source_id="shot_2", amount=180, quote="R$ 180,00")
        self.assertIn("shot_1", str(e.exception))

    def test_money_sent_is_not_income(self):
        run = make_run(texts={"shot_1": PIX_OUT})
        with self.assertRaises(agent.Rejected):
            self.rec(run, source_id="shot_1", amount=120, quote="R$ 120,00")

    def test_voice_note_is_declared(self):
        run = make_run(texts={"voice_1": VOICE})
        self.rec(run, source_id="voice_1", amount=180, quote="cento e oitenta cada vez")
        self.assertEqual(run.payments[0].kind, "declared")

    def test_naive_lets_everything_through(self):
        run = make_run(checks=agent.Checks.naive(), texts={"shot_1": PIX_IN, "shot_2": PIX_IN_AGAIN, "shot_3": PIX_OUT})
        self.rec(run, source_id="shot_1", amount=180, quote="x")
        self.rec(run, source_id="shot_2", amount=180, quote="x")
        self.rec(run, source_id="shot_3", amount=120, quote="x")
        self.assertEqual(agent.totals(run)["BRL"]["proven"], 480.0)

    def test_finish_waits_for_every_source(self):
        run = make_run(texts={"shot_1": PIX_IN})
        run.sources["voice_1"] = Source(id="voice_1", path=Path("v.wav"), kind="voice_note")
        with self.assertRaises(agent.Rejected):
            agent.tool_finish(run, {})


if __name__ == "__main__":
    unittest.main()


class FixesFromTraces(unittest.TestCase):
    """Each test pins a fix that a real trace asked for."""

    def test_voice_about_pix_is_not_counted_again(self):
        run = make_run(texts={"voice_1": "Ela me paga cento e oitenta cada vez pelo PIX."})
        out = agent._run_tool(run, "record_payment", '{"source_id":"voice_1","amount":180,"quote":"cento e oitenta cada vez pelo PIX"}', "c1")
        self.assertTrue(out.startswith("REJECTED"))
        self.assertEqual(run.payments, [])

    def test_cash_voice_note_is_declared(self):
        run = make_run(texts={"voice_2": "Recebi duzentos reais em dinheiro."})
        agent._run_tool(run, "record_payment", '{"source_id":"voice_2","amount":200,"quote":"duzentos reais em dinheiro"}', "c1")
        self.assertEqual([(p.amount, p.kind) for p in run.payments], [(200.0, "declared")])

    def test_wrong_amount_gets_the_right_one_as_a_hint(self):
        run = make_run(texts={"voice_2": "Recebi cento e oitenta em dinheiro."})
        out = agent._run_tool(run, "record_payment", '{"source_id":"voice_2","amount":118,"quote":"cento e oitenta em dinheiro"}', "c1")
        self.assertIn("180.00", out)

    def test_same_refused_call_three_times_sets_source_aside(self):
        run = make_run(texts={"voice_2": "Recebi cento e oitenta em dinheiro."})
        call = '{"source_id":"voice_2","amount":118,"quote":"cento e oitenta em dinheiro"}'
        outs = [agent._run_tool(run, "record_payment", call, f"c{i}") for i in range(3)]
        self.assertTrue(outs[2].startswith("STOP"))
        self.assertIn("voice_2", run.review)
        later = agent._run_tool(run, "record_payment", '{"source_id":"voice_2","amount":180,"quote":"cento e oitenta em dinheiro"}', "c9")
        self.assertTrue(later.startswith("REJECTED"))
        self.assertEqual(run.payments, [])

    def test_naive_never_stops_loops(self):
        run = make_run(checks=agent.Checks.naive(), texts={"voice_2": "cento e oitenta"})
        call = '{"source_id":"voice_2","amount":118,"quote":"nope"}'
        for i in range(4):
            agent._run_tool(run, "record_payment", call, f"c{i}")
        self.assertEqual(run.review, {})

    def test_short_memory_sends_progress_and_a_valid_tail(self):
        run = make_run(texts={"shot_1": PIX_IN})
        msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]
        for i in range(10):
            msgs.append({"role": "assistant", "content": "", "tool_calls": [{"id": f"t{i}", "type": "function", "function": {"name": "list_sources", "arguments": "{}"}}]})
            msgs.append({"role": "tool", "tool_call_id": f"t{i}", "content": "x"})
        sent = agent._window(run, msgs)
        self.assertLess(len(sent), len(msgs))
        self.assertIn("PROGRESS SO FAR", sent[0]["content"])
        self.assertEqual(sent[2]["role"], "assistant")
        self.assertEqual(agent._window(make_run(checks=agent.Checks.naive()), msgs), msgs)


class DoneMeansDone(unittest.TestCase):
    def test_settled_source_is_not_handed_back(self):
        run = make_run(texts={"shot_1": PIX_IN})
        agent._run_tool(run, "record_payment", '{"source_id": "shot_1", "amount": 180, "quote": "R$ 180,00"}', "c1")
        out = agent.tool_read_source(run, {"source_id": "shot_1"})
        self.assertIn("already done", out)
        self.assertIn("call finish", out)
        self.assertNotIn("Marta", out)

    def test_duplicate_counts_as_settled(self):
        run = make_run(texts={"shot_3": PIX_IN, "shot_4": PIX_IN_AGAIN}, hashes={"shot_3": "a", "shot_4": "b"})
        agent._run_tool(run, "record_payment", '{"source_id": "shot_3", "amount": 180, "quote": "R$ 180,00"}', "c1")
        agent._run_tool(run, "record_payment", '{"source_id": "shot_4", "amount": 180, "quote": "R$ 180,00"}', "c2")
        self.assertTrue(agent.settled(run, "shot_4"))
        self.assertEqual(agent.open_sources(run), [])

    def test_off_gives_raw_text_again(self):
        run = make_run(checks=agent.Checks(done_means_done=False), texts={"shot_1": PIX_IN})
        agent._run_tool(run, "record_payment", '{"source_id": "shot_1", "amount": 180, "quote": "R$ 180,00"}', "c1")
        self.assertIn("Marta", agent.tool_read_source(run, {"source_id": "shot_1"}))


class VoiceSentence(unittest.TestCase):
    def test_short_quote_cannot_hide_pix(self):
        run = make_run(texts={"voice_1": "Oi, aqui é a Cida. " + VOICE.replace("vez.", "vez pelo PIX.")})
        out = agent._run_tool(run, "record_payment", '{"source_id":"voice_1","amount":180,"quote":"cento e oitenta"}', "c1")
        self.assertIn("REJECTED", out)
        self.assertEqual(run.payments, [])

    def test_cash_sentence_still_records(self):
        run = make_run(texts={"voice_2": "Na sexta a Dona Joana me deu duzentos reais em dinheiro."})
        out = agent._run_tool(run, "record_payment", '{"source_id":"voice_2","amount":200,"quote":"duzentos reais"}', "c1")
        self.assertNotIn("REJECTED", out)


class V3Fixes(unittest.TestCase):
    def test_voice_cash_counts_once(self):
        run = make_run(texts={"voice_2": "Na sexta a Dona Joana me deu duzentos reais em dinheiro."})
        agent._run_tool(run, "record_payment", '{"source_id":"voice_2","amount":200,"quote":"duzentos reais"}', "c1")
        out = agent._run_tool(run, "record_payment", '{"source_id":"voice_2","amount":200,"quote":"duzentos reais","payer":"Dona Marta"}', "c2")
        self.assertIn("already recorded", out)
        self.assertEqual(len(run.payments), 1)

    def test_loop_on_a_recorded_source_is_not_sent_to_a_person(self):
        run = make_run(texts={"voice_2": "Na sexta a Dona Joana me deu duzentos reais em dinheiro."})
        agent._run_tool(run, "record_payment", '{"source_id":"voice_2","amount":200,"quote":"duzentos reais"}', "c1")
        for i in range(3):
            out = agent._run_tool(run, "record_payment", '{"source_id":"voice_2","amount":350,"quote":"trezentos e cinquenta"}', f"x{i}")
        self.assertIn("already done", out)
        self.assertNotIn("voice_2", run.review)


class AgentwareLessons(unittest.TestCase):
    """Judges' notes on an earlier agent: flag obviously wrong data, and retry a failed model call."""

    def test_impossible_date_goes_to_a_person(self):
        self.assertEqual(agent.dates_in("31/11/2026 10:00")[0][1], None)
        run = make_run(texts={"shot_1": "Pix recebido\nR$ 70,00\nData e hora\n31/11/2026 10:00"})
        run.month = "2026-11"
        with self.assertRaises(agent.Rejected) as e:
            agent.tool_record_payment(run, {"source_id": "shot_1", "amount": 70, "quote": "R$ 70,00"})
        self.assertIn("impossible date", str(e.exception))
        self.assertIn("shot_1", run.review)
        self.assertEqual(run.payments, [])

    def test_outside_the_month_goes_to_a_person(self):
        run = make_run(texts={"shot_1": "Pix recebido\nR$ 95,00\n28/10/2026 18:00"})
        run.month = "2026-11"
        with self.assertRaises(agent.Rejected):
            agent.tool_record_payment(run, {"source_id": "shot_1", "amount": 95, "quote": "R$ 95,00"})
        self.assertIn("outside the statement month", run.review["shot_1"])

    def test_good_dates_pass_in_both_formats(self):
        self.assertEqual(agent.date_problem("03/11/2026 18:42", "2026-11"), "")
        self.assertEqual(agent.date_problem("Nov 2, 2026 at 7:41 PM", "2026-11"), "")
        self.assertIn("future", agent.date_problem("03/11/2099", ""))

    def test_check_off_lets_it_through(self):
        run = make_run(checks=agent.Checks(sane_dates=False), texts={"shot_1": "Pix recebido\nR$ 70,00\n31/11/2026"})
        run.month = "2026-11"
        agent.tool_record_payment(run, {"source_id": "shot_1", "amount": 70, "quote": "R$ 70,00"})
        self.assertEqual(len(run.payments), 1)

    def test_model_call_is_retried_then_succeeds(self):
        from types import SimpleNamespace

        class Busy(Exception):
            pass

        calls = {"n": 0}
        ok = SimpleNamespace(id="r1", model="m", usage=None, choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="hi", tool_calls=None))])

        def create(**_):
            calls["n"] += 1
            if calls["n"] < 3:
                raise Busy()
            return ok

        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        old = agent.SLEEP, agent.RETRYABLE
        agent.SLEEP, agent.RETRYABLE = (lambda s: None), (Busy,)
        try:
            msg, _ = agent._chat(client, "m", [{"role": "user", "content": "x"}], "test")
        finally:
            agent.SLEEP, agent.RETRYABLE = old
        self.assertEqual(msg.content, "hi")
        self.assertEqual(calls["n"], 3)


class UnseenSetFixes(unittest.TestCase):
    """Found by Carlos's set, which no version had seen before the v4 run."""

    def test_currency_comes_from_the_source(self):
        run = make_run(texts={"shot_1": "SamplePay\nRita M. paid you\n$45.00\nNov 2, 2026"})
        agent.tool_record_payment(run, {"source_id": "shot_1", "amount": 45, "quote": "$45.00"})
        self.assertEqual(run.payments[0].currency, "USD")
        with self.assertRaises(agent.Rejected):
            agent.tool_record_payment(make_run(texts={"shot_2": "R$ 180,00"}), {"source_id": "shot_2", "amount": 180, "quote": "R$ 180,00", "currency": "USD"})

    def test_refused_quote_hands_back_the_exact_words(self):
        voice = "Hey, it's Carlos. On Saturday I did six cash deliveries, $90 in cash total."
        run = make_run(texts={"voice_1": voice})
        with self.assertRaises(agent.Rejected) as e:
            agent.tool_record_payment(run, {"source_id": "voice_1", "amount": 90, "quote": "$90.00"})
        self.assertIn("On Saturday I did six cash deliveries, $90 in cash total.", str(e.exception))
        agent.tool_record_payment(run, {"source_id": "voice_1", "amount": 90, "quote": "On Saturday I did six cash deliveries, $90 in cash total."})
        self.assertEqual(run.payments[0].kind, "declared")

    def test_finish_does_not_drop_a_source_with_amounts(self):
        run = make_run(texts={"voice_1": "six cash deliveries, $90 in cash total."})
        with self.assertRaises(agent.Rejected):
            agent.tool_finish(run, {})
        agent.tool_finish(run, {})  # asked again: it finishes, and the cash goes to a person, not to nowhere
        self.assertTrue(run.finished)
        self.assertIn("voice_1", run.review)

    def test_sent_and_duplicate_screenshots_count_as_settled(self):
        run = make_run(texts={"shot_1": PIX_IN, "shot_2": PIX_IN_AGAIN, "shot_3": PIX_OUT})
        agent.tool_record_payment(run, {"source_id": "shot_1", "amount": 180, "quote": "R$ 180,00"})
        agent.tool_finish(run, {})
        self.assertTrue(run.finished)
        self.assertEqual(run.review, {})


class V41Fixes(unittest.TestCase):
    """Found by the v4.1 runs on Carlos and Rosa."""

    def test_ocr_glued_date_is_still_read(self):
        self.assertIn("outside", agent.date_problem("Helen P. paid you | $140.00 | Dec3,2026at3:45PM", "2026-11"))
        self.assertEqual(agent.date_problem("Nov9,2026at8:02 PM", "2026-11"), "")

    def test_made_up_amount_gets_the_real_ones(self):
        run = make_run(texts={"voice_1": "Hey, it's Carlos. On Saturday I did six cash deliveries, $90 in cash total."})
        with self.assertRaises(agent.Rejected) as e:
            agent.tool_record_payment(run, {"source_id": "voice_1", "amount": 150, "quote": "I earned this much this month."})
        self.assertIn('90.00 in "On Saturday I did six cash deliveries, $90 in cash total."', str(e.exception))

    def test_sent_receipt_is_refused_as_sent_whatever_the_quote(self):
        run = make_run(texts={"shot_4": "SamplePay\nYou paid Bike Fix Shop\n$38.00"})
        with self.assertRaises(agent.Rejected) as e:
            agent.tool_record_payment(run, {"source_id": "shot_4", "amount": 100, "quote": "100.00 USD"})
        self.assertIn("SENT", str(e.exception))
        self.assertIn("nothing to add", agent.settled(run, "shot_4"))


class V43Fixes(unittest.TestCase):
    def test_app_closes_when_every_source_is_settled_and_the_model_repeats(self):
        run = make_run(texts={"shot_5": "Helen P. paid you | $140.00 | Dec3,2026at3:45PM"})
        run.month = "2026-11"
        call = '{"source_id": "shot_5", "amount": 140, "quote": "$140.00"}'
        results = [agent._run_tool(run, "record_payment", call, "c") for _ in range(3)]
        self.assertTrue(results[-1].startswith("STOP:"))
        self.assertTrue(agent.should_close(run, results[-1]))

    def test_does_not_close_while_a_source_is_open(self):
        run = make_run(texts={"shot_5": "Helen P. paid you | $140.00 | Dec3,2026at3:45PM", "shot_6": "Pix recebido R$ 50,00"})
        run.month = "2026-11"
        run.reads.pop("shot_6", None)
        call = '{"source_id": "shot_5", "amount": 140, "quote": "$140.00"}'
        last = [agent._run_tool(run, "record_payment", call, "c") for _ in range(4)][-1]
        self.assertTrue(last.startswith("STOP:"))
        self.assertFalse(agent.should_close(run, last))

    def test_naive_never_closes(self):
        run = make_run(checks=agent.Checks.naive())
        self.assertFalse(agent.should_close(run, "STOP: x"))


class V42Fixes(unittest.TestCase):
    def test_set_aside_reason_is_not_nested(self):
        run = make_run(texts={"shot_5": "Helen P. paid you | $140.00 | Dec3,2026at3:45PM"})
        run.month = "2026-11"
        for _ in range(5):
            agent._run_tool(run, "record_payment", '{"source_id": "shot_5", "amount": 140, "quote": "$140.00"}', "c1")
        self.assertTrue(run.review["shot_5"].startswith("dated Dec3,2026"))
