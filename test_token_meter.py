"""python -m unittest  (run in this folder)"""
import json, tempfile, unittest
from pathlib import Path
import token_meter as tm


def user(uid, text, ts, pid=None, **kw):
    return {"type": "user", "uuid": uid, "promptId": pid or uid, "sessionId": "s", "timestamp": ts,
            "message": {"content": text}, **kw}


def reply(uid, parent, mid, ts, out=10, **usage):
    return {"type": "assistant", "uuid": uid, "parentUuid": parent, "sessionId": "s", "timestamp": ts,
            "message": {"id": mid, "model": "claude-opus-5-6", "content": [],
                        "usage": {"input_tokens": 100, "output_tokens": out, **usage}}}


class Meter(unittest.TestCase):
    def load(self, files):
        with tempfile.TemporaryDirectory() as d:
            for name, recs in files.items():
                p = Path(d, name)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("\n".join(map(json.dumps, recs)) + '\n{"type": "assist', encoding="utf-8")
            return tm.Store(d).snapshot()[1]

    def test_repeated_blocks_count_once_with_final_usage(self):
        d = self.load({"p/s.jsonl": [user("u1", "hi", "1"), reply("a", "u1", "m1", "2", 3), reply("b", "a", "m1", "3", 50)]})
        self.assertEqual([c["t"]["output"] for c in d["prompts"][0]["calls"]], [50])

    def test_provisional_count_is_replaced(self):
        first, last = reply("a", "u1", "m1", "2", 0), reply("b", "a", "m1", "3", 50)
        first["message"]["usage"]["input_tokens"] = 76748
        last["message"]["stop_reason"] = "end_turn"
        d = self.load({"p/s.jsonl": [user("u1", "hi", "1"), first, last]})
        t = d["prompts"][0]["calls"][0]["t"]
        self.assertEqual((t["input"], t["output"]), (100, 50))

    def test_tool_results_stay_with_their_prompt(self):
        d = self.load({"p/s.jsonl": [
            user("u1", "one", "1"), reply("a", "u1", "m1", "2"),
            user("t", [{"type": "tool_result"}], "3", "u1", parentUuid="a", toolUseResult={}), reply("b", "t", "m2", "4"),
            user("u2", "two", "5", parentUuid="b"), reply("c", "u2", "m3", "6")]})
        self.assertEqual({p["text"]: len(p["calls"]) for p in d["prompts"]}, {"one": 2, "two": 1})

    def test_subagent_goes_to_the_prompt_that_started_it(self):
        d = self.load({
            "p/s.jsonl": [user("u1", "one", "1", "P1"), reply("a", "u1", "m1", "2"), user("u2", "two", "3", "P2"), reply("b", "u2", "m2", "4")],
            "p/s/subagents/agent-x.jsonl": [user("x", "task", "5", "P1", isSidechain=True), reply("y", "x", "m3", "6")]})
        self.assertEqual({p["text"]: len(p["calls"]) for p in d["prompts"]}, {"one": 2, "two": 1})

    def test_forked_copy_counts_once(self):
        recs = [user("u1", "one", "1"), reply("a", "u1", "m1", "2")]
        d = self.load({"p/s.jsonl": recs, "p/f.jsonl": [{**r, "sessionId": "f"} for r in recs]})
        self.assertEqual([len(p["calls"]) for p in d["prompts"]], [1])

    def test_message_sent_while_working_is_its_own_prompt(self):
        def queued(uid, parent, text, ts, origin):
            return {"type": "attachment", "uuid": uid, "parentUuid": parent, "sessionId": "s", "timestamp": ts,
                    "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": origin}}}
        d = self.load({"p/s.jsonl": [
            user("u1", "one", "1"), reply("a", "u1", "m1", "2"),
            queued("q", "a", "two", "3", "human"), reply("b", "q", "m2", "4"),
            user("t", [{"type": "tool_result"}], "5", "u1", parentUuid="b", toolUseResult={}), reply("c", "t", "m3", "6"),
            queued("n", "c", "<task-notification>", "7", "task-notification"), reply("e", "n", "m4", "8")]})
        self.assertEqual({p["text"]: len(p["calls"]) for p in d["prompts"]}, {"one": 1, "two": 3})

    def test_cost(self):
        t = dict.fromkeys(tm.FIELDS, 1_000_000) | {"searches": 0}
        for kind, usd in {"input": 4, "write": 13, "read": 0.2, "output": 20}.items():
            self.assertAlmostEqual(tm.cost_parts("claude-opus-5-6", t)[kind], usd)
        self.assertAlmostEqual(tm.cost_parts("claude-opus-5-6", t, "fast")["output"], 40)
        self.assertIsNone(tm.cost_parts("other", t))


if __name__ == "__main__":
    unittest.main()
