"""The numbers the docs quote from Sentry must match the Sentry data saved in docs/sentry/data."""
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CONVS = {c["conversationId"]: c for c in
         json.loads((ROOT / "docs/sentry/data/conversations.json").read_text())["data"]}


class DocsMatchSentry(unittest.TestCase):
    def test_results_table_matches_sentry(self):
        rows = re.findall(r"\| (comprova-[0-9a-f]{12}) \| (\d+) \| (\d+) \| (\d+) \| ([\d,]+) \| (\d+) s \|",
                          (ROOT / "docs/RESULTS.md").read_text())
        self.assertEqual(len(rows), len(CONVS))
        for cid, llm, tools, errs, tokens, secs in rows:
            c = CONVS[cid]
            self.assertEqual((int(llm), int(tools), int(errs), int(tokens.replace(",", ""))),
                             (c["llmCalls"], c["toolCalls"], c["toolErrors"], c["totalTokens"]), cid)
            self.assertEqual(int(secs), round((c["endTimestamp"] - c["startTimestamp"]) / 1000), cid)

    def test_trace_ids_in_post_exist_in_sentry(self):
        every = json.loads((ROOT / "docs/sentry/data/conversations_all.json").read_text())["data"]
        traces = {t for c in every for t in c["traceIds"]}
        quoted = set(re.findall(r"`([0-9a-f]{32})`", (ROOT / "docs/DEV_POST.md").read_text()))
        self.assertTrue(quoted)
        self.assertLessEqual(quoted, traces)


if __name__ == "__main__":
    unittest.main()
