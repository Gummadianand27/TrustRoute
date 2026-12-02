"""Offline regression tests for the published Qwen/Grok routing path."""
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

RUN = Path(__file__).resolve().parents[1] / "runs" / "grok-openrouter-final"


class RoutingParity(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.answers = ["Answer: 42"] * 3
        self.failure = None

        def response(event, query, answer):
            self.assertEqual(query, "question")
            self.events.append(event)
            if event == self.failure:
                raise RuntimeError("fake provider failure")
            return dict(answer=answer, cost_usd=0, latency_s=0, server_s=0)

        package = types.ModuleType("src")
        package.__path__ = []  # Prevent any unstubbed historical imports.
        config = types.ModuleType("src.config")
        config.ANSWER_PREFIX = "Answer:"
        config.HEADLINE_STRICTNESS = 4
        config.SELF_CONSISTENCY_K = 3
        tiers = types.ModuleType("src.tiers")
        tiers.call_slm = lambda query, sample=0: response(
            sample, query, self.answers[sample]
        )
        tiers.call_llm = lambda query: response("grok", query, "Answer: 99")
        modules = {"src": package, "src.config": config, "src.tiers": tiers}
        with patch.dict(sys.modules, modules):
            # Read and compile in memory, bypassing bytecode and config writes.
            for name in ("grader", "verifier", "router"):
                module = types.ModuleType(f"src.{name}")
                sys.modules[module.__name__] = module
                source = RUN / "src" / f"{name}.py"
                exec(compile(source.read_bytes(), str(source), "exec"), module.__dict__)
        self.route = module.route_query

    def test_strictness_and_escalation(self):
        cases = [
            (0, ["", "", ""], "", [0]),
            (1, ["", "", ""], "empty", [0, "grok"]),
            (2, ["Answer: unknown"] * 3, "format", [0, "grok"]),
            (3, ["Answer: 42, but I'm not sure"] * 3, "hedge", [0, "grok"]),
            (4, ["Answer: 42", "Answer: 51", "Answer: 51"],
             "disagree", [0, 1, 2, "grok"]),
            (5, ["Answer: 42"] * 3, "always", [0, 1, 2, "grok"]),
        ]
        for level, answers, reason, events in cases:
            with self.subTest(level=level):
                self.events.clear()
                self.answers = answers
                result = self.route("question", strictness=level, numeric=True)
                self.assertEqual(self.events, events)
                self.assertEqual((result["escalated"], result["reason"]),
                                 (bool(reason), reason))
                self.assertEqual(result["answer"], "99" if reason else "")

    def test_default_acceptance_uses_primary_response(self):
        self.answers = ["Answer: Blue", "Answer: blue", "Answer: BLUE"]
        result = self.route("question")
        self.assertEqual(self.events, [0, 1, 2])
        self.assertEqual(result["samples"], self.answers)
        self.assertEqual((result["escalated"], result["reason"]), (False, ""))
        self.assertEqual(result["answer"], "Blue")

    def test_invalid_inputs_make_no_calls(self):
        for query, level, message in [
            ("", 4, "query cannot be empty"),
            ("  ", 4, "query cannot be empty"),
            ("question", -1, "strictness must be between"),
            ("question", 6, "strictness must be between"),
        ]:
            with self.subTest(query=query, level=level):
                with self.assertRaisesRegex(ValueError, message):
                    self.route(query, strictness=level)
                self.assertEqual(self.events, [])

    def test_provider_failures_stop_routing(self):
        for failure, events in [(0, [0]), (1, [0, 1]), ("grok", [0, 1, 2, "grok"])]:
            with self.subTest(failure=failure):
                self.events.clear()
                self.failure = failure
                with self.assertRaisesRegex(RuntimeError, "fake provider failure"):
                    self.route("question", strictness=5)
                self.assertEqual(self.events, events)
