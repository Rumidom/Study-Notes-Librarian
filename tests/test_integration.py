from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import download_and_check_model
import tools
from agent import Agent, _context_block


def server_is_running() -> bool:
    return Agent().server_available()


requires_server = unittest.skipUnless(
    server_is_running(),
    "llama.cpp server is not running (start it with ./run.sh)",
)


def setUpModule():
    os.environ.setdefault("N_CTX", "2048")
    os.environ.setdefault("MAX_TOKENS", "64")


class ModelFileTests(unittest.TestCase):
    def test_model_is_ready(self):
        self.assertTrue(download_and_check_model.model_ready())

    def test_ensure_model_returns_existing_file(self):
        path = download_and_check_model.ensure_model()
        self.assertTrue(path.is_file())

    def test_model_name_is_derived_from_repo(self):
        with patch.dict(os.environ, {"MODEL_REPO": "example/My-Cool-Model-GGUF"}):
            self.assertEqual(download_and_check_model.model_name(), "My-Cool-Model")
        with patch.dict(os.environ, {"MODEL_REPO": "example/Double-GGUF-GGUF"}):
            self.assertEqual(download_and_check_model.model_name(), "Double")

    def test_set_model_path_env_variable_writes_cmd_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "model-path.cmd")
            with patch.dict(os.environ, {"MODEL_PATH": "C:\\Models\\My Model.gguf"}):
                download_and_check_model.set_model_path_env_variable(target)

            with open(target, encoding="utf-8") as handle:
                self.assertEqual(
                    handle.read(), 'set "MODEL_PATH=C:\\Models\\My Model.gguf"\n'
                )


@requires_server
class AgentTests(unittest.TestCase):
    def test_generates_answer_and_transitions_health(self):
        agent = Agent()
        self.addCleanup(agent.close)
        expected = "ready" if agent.server_available() else "inactive"
        self.assertEqual(agent.get_health(), expected)

        result = agent.run("hello there friend")

        self.assertFalse(result["llm_failed"], result["answer"])
        self.assertTrue(result["answer"].strip())
        self.assertEqual(result["model"], agent.model_name)
        self.assertEqual(agent.get_health(), "ready")

        agent.close()
        self.assertEqual(agent.get_health(), "inactive")

    def test_study_card_match_uses_model_keywords(self):
        agent = Agent()
        self.addCleanup(agent.close)

        result = agent.run("pi pico ADC")

        self.assertTrue(result["sources"])
        self.assertEqual(result["sources"][0]["engine"], "study_cards")
        self.assertIn("search_keywords", [tool["name"] for tool in result["tools"]])
        self.assertTrue(agent.server_available())

    def test_extract_keywords_returns_tool_call(self):
        agent = Agent()
        self.addCleanup(agent.close)

        tool_call = agent.extract_keywords("what is the pin-out for the 74HC00 chip")

        self.assertIsNotNone(tool_call)
        self.assertEqual(tool_call["function"]["name"], "search_keywords")
        self.assertTrue(agent._keywords_from_tool_call(tool_call))

    def test_chip_question_finds_card_via_keywords(self):
        agent = Agent()
        self.addCleanup(agent.close)

        result = agent.run("what is the pin-out for the 74HC00 chip")

        titles = [source["title"] for source in result["sources"]]
        self.assertIn("7400 Quad Nand Chip [74LS00-74HC00]", titles)
        self.assertEqual(result["sources"][0]["engine"], "study_cards")

    def test_no_card_match_is_reported_as_done(self):
        agent = Agent()
        self.addCleanup(agent.close)

        result = agent.run("flurble wibble")

        step = next(step for step in result["steps"] if step["label"] == "Study Cards Check")
        self.assertEqual(step["status"], "done")
        self.assertIn("No cards matched", step["detail"])

        tool = next(tool for tool in result["tools"] if tool["name"] == "study_cards")
        self.assertEqual(tool["status"], "done")

        self.assertIn("Composing answer", [step["label"] for step in result["steps"]])

    def test_stop_cancels_generation(self):
        agent = Agent()
        self.addCleanup(agent.close)
        previous = os.environ.get("MAX_TOKENS")
        os.environ["MAX_TOKENS"] = "512"

        def restore_max_tokens():
            if previous is None:
                os.environ.pop("MAX_TOKENS", None)
            else:
                os.environ["MAX_TOKENS"] = previous

        self.addCleanup(restore_max_tokens)

        outcome = {}
        thread = threading.Thread(
            target=lambda: outcome.update(agent.run("flurble wibble"))
        )
        thread.start()

        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and agent.get_health() != "loading response":
            time.sleep(0.1)

        agent.close()
        thread.join(timeout=120)

        self.assertFalse(thread.is_alive())
        self.assertTrue(outcome.get("stopped"))
        self.assertEqual(agent.get_health(), "inactive")
        self.assertTrue(agent.server_available())


class KeywordToolCallTests(unittest.TestCase):
    def test_parses_and_cleans_keywords(self):
        tool_call = {
            "function": {
                "arguments": '{"keywords": ["74HC00 pin-out", "c", "74HC00 pin-out", ""]}'
            }
        }

        self.assertEqual(Agent._keywords_from_tool_call(tool_call), ["74HC00 pin-out"])

    def test_bad_arguments_yield_no_keywords(self):
        self.assertEqual(Agent._keywords_from_tool_call({"function": {"arguments": "nope"}}), [])
        self.assertEqual(Agent._keywords_from_tool_call({"function": {}}), [])
        self.assertEqual(
            Agent._keywords_from_tool_call({"function": {"arguments": '{"keywords": "x"}'}}),
            [],
        )

    def test_strips_tool_markup_and_prose(self):
        tool_call = {
            "function": {
                "arguments": (
                    '{"keywords": ['
                    '"</param></function>> I need more context from the user",'
                    '"electric Ferrari", "Ferrari EV specs"]}'
                    "</param></function>"
                )
            }
        }

        self.assertEqual(
            Agent._keywords_from_tool_call(tool_call),
            ["electric Ferrari", "Ferrari EV specs"],
        )

    def test_recovers_keywords_from_wrapped_arguments(self):
        tool_call = {
            "function": {
                "arguments": '> "keywords": ["electric Ferrari"]</function>'
            }
        }

        self.assertEqual(Agent._keywords_from_tool_call(tool_call), ["electric Ferrari"])


class SourceSummaryTests(unittest.TestCase):
    def test_summary_is_cleaned_and_clamped(self):
        summary = Agent._clean_summary(
            "1. </param>Ferrari Luce makes 1,035 hp</function>", 200
        )
        self.assertEqual(summary, "Ferrari Luce makes 1,035 hp")

        long = Agent._clean_summary("x" * 300, 200)
        self.assertEqual(len(long), 200)
        self.assertTrue(long.endswith("…"))

    def test_context_block_uses_summaries(self):
        hit = tools.SearchHit(
            title="Ferrari Luce",
            url="https://example.com/luce",
            snippet="short",
            engine="duckduckgo",
            content="C" * 3000,
        )

        block = _context_block([hit], ["Luce: 1,035 hp, 122 kWh battery."])

        self.assertIn("Summary: Luce: 1,035 hp, 122 kWh battery.", block)
        self.assertNotIn("Excerpt:", block)

    def test_context_block_falls_back_to_excerpt(self):
        hit = tools.SearchHit(
            title="Ferrari Luce",
            url="https://example.com/luce",
            snippet="short",
            engine="duckduckgo",
            content="C" * 3000,
        )

        block = _context_block([hit])

        self.assertIn("Excerpt: ", block)
        self.assertNotIn("C" * 1401, block)
        self.assertIn("C" * 1400, block)


class CardRelevanceTests(unittest.TestCase):
    def test_tool_call_booleans(self):
        cases = [
            (True, True),
            (False, False),
            ("true", True),
            ("false", False),
            ("yes", True),
            ("no", False),
            ("maybe", None),
        ]
        for value, expected in cases:
            tool_call = {"function": {"arguments": json.dumps({"relevant": value})}}
            self.assertIs(
                Agent._relevance_from_tool_call(tool_call),
                expected,
                f"relevant={value!r}",
            )

    def test_accepts_alternate_argument_names(self):
        tool_call = {"function": {"arguments": '{"answers_question": false}'}}
        self.assertIs(Agent._relevance_from_tool_call(tool_call), False)

    def test_plain_text_fallback(self):
        self.assertIs(Agent._relevance_from_text('{"relevant": false}'), False)
        self.assertIs(Agent._relevance_from_text("relevant: no"), False)
        self.assertIs(Agent._relevance_from_text("This is irrelevant to the question."), None)

    def test_false_removes_card_from_matches(self):
        agent = Agent()
        cards = [
            tools.SearchHit(title="A", url="/a", snippet="", engine="study_cards"),
            tools.SearchHit(title="B", url="/b", snippet="", engine="study_cards"),
        ]
        agent.check_cards_relevance = lambda message, hits: [
            hit.title != "A" for hit in hits
        ]

        kept, rejected = agent._filter_relevant_cards("q", cards)

        self.assertEqual([hit.title for hit in kept], ["B"])
        self.assertEqual([hit.title for hit in rejected], ["A"])

    def test_all_rejected_empties_matches(self):
        agent = Agent()
        cards = [
            tools.SearchHit(title="A", url="/a", snippet="", engine="study_cards"),
            tools.SearchHit(title="B", url="/b", snippet="", engine="study_cards"),
        ]
        agent.check_cards_relevance = lambda message, hits: [False for _ in hits]

        kept, rejected = agent._filter_relevant_cards("q", cards)

        self.assertEqual(kept, [])
        self.assertEqual(len(rejected), 2)

    def test_unknown_relevance_keeps_card(self):
        agent = Agent()
        cards = [
            tools.SearchHit(title="A", url="/a", snippet="", engine="study_cards"),
        ]
        agent.check_cards_relevance = lambda message, hits: [None for _ in hits]

        kept, rejected = agent._filter_relevant_cards("q", cards)

        self.assertEqual([hit.title for hit in kept], ["A"])
        self.assertEqual(rejected, [])

    def test_all_cards_are_judged_in_one_batch(self):
        agent = Agent()
        cards = [
            tools.SearchHit(title=name, url=f"/{name}", snippet="", engine="study_cards")
            for name in "ABCD"
        ]
        calls = []

        def fake(message, hits):
            calls.append([hit.title for hit in hits])
            return [hit.title == "C" for hit in hits]

        agent.check_cards_relevance = fake

        kept, rejected = agent._filter_relevant_cards("q", cards)

        self.assertEqual(calls, [["A", "B", "C", "D"]])
        self.assertEqual([hit.title for hit in kept], ["C"])
        self.assertEqual([hit.title for hit in rejected], ["A", "B", "D"])

    def test_only_cards_marked_relevant_are_kept(self):
        agent = Agent()
        cards = [
            tools.SearchHit(title=name, url=f"/{name}", snippet="", engine="study_cards")
            for name in "ABCD"
        ]

        agent.check_cards_relevance = lambda message, hits: [
            hit.title in {"A", "C"} for hit in hits
        ]

        kept, rejected = agent._filter_relevant_cards("q", cards)

        self.assertEqual([hit.title for hit in kept], ["A", "C"])
        self.assertEqual([hit.title for hit in rejected], ["B", "D"])

    def test_batch_parser_reads_indexed_results(self):
        tool_call = {
            "function": {
                "arguments": json.dumps(
                    {
                        "results": [
                            {"card": 1, "relevant": True},
                            {"card": 2, "relevant": False},
                        ]
                    }
                )
            }
        }
        self.assertEqual(
            Agent._batch_relevance_from_tool_call(tool_call, 2), [True, False]
        )

    def test_batch_parser_accepts_ordered_booleans(self):
        tool_call = {"function": {"arguments": json.dumps({"results": [False, True]})}}
        self.assertEqual(
            Agent._batch_relevance_from_tool_call(tool_call, 2), [False, True]
        )

    def test_batch_text_fallback_reads_numbered_lines(self):
        text = "Card 1: no\nCard 2: yes"
        self.assertEqual(Agent._batch_relevance_from_text(text, 2), [False, True])


@requires_server
class CardRelevanceModelTests(unittest.TestCase):
    """How well the model keeps useful cards and drops the rest.

    Each case is (question, real study card, expected relevance). A case only
    checks the relevance decision, not the final answer.
    """

    CASES = [
        # Cards that do answer the question.
        ("pi pico ADC", "Pi Pico SDK/Pi Pico ADC Example.md", True),
        ("what is the maximum ADC value on the pi pico?", "Pi Pico SDK/Pi Pico ADC Example.md", True),
        ("how do I use a for loop in C?", "C Programing Language/Loops in the C Language.md", True),
        ("what is the pinout for the pi pico?", "Microcontroller Pinouts/Raspberry Pi Pico Pin-out.md", True),
        (
            "what does the 74HC00 chip do?",
            "7400 Series Chips/7400 Quad Nand Chip [74LS00-74HC00].md",
            True,
        ),
        # Cards that share keywords but do not answer the question.
        ("what is the pinout for the pi pico?", "Pi Pico SDK/Pi Pico ADC Example.md", False),
        (
            "what is the pin-out for the 74HC00 chip?",
            "Pi Pico SDK/Pi Pico ADC Example.md",
            False,
        ),
        (
            "what is the pinout for the pi pico?",
            "C Programing Language/Loops in the C Language.md",
            False,
        ),
        ("what is the pinout for the pi pico?", "Sample Card Folder/Sample Card.md", False),
        ("how do I use a for loop in C?", "Pi Pico SDK/Pi Pico ADC Example.md", False),
        (
            "how do I use a for loop in C?",
            "7400 Series Chips/7400 Quad Nand Chip [74LS00-74HC00].md",
            False,
        ),
    ]

    def _card(self, relative) -> tools.SearchHit:
        path = tools.STUDY_CARDS_DIR / relative
        content = path.read_text(encoding="utf-8")
        return tools.SearchHit(
            title=path.stem,
            url="",
            snippet="",
            engine="study_cards",
            content=content,
        )

    def test_relevance_decisions_on_real_cards(self):
        agent = Agent()
        self.addCleanup(agent.close)

        grouped: dict[str, list[tuple[str, bool]]] = {}
        for question, relative, expected in self.CASES:
            grouped.setdefault(question, []).append((relative, expected))

        results = []
        for question, entries in grouped.items():
            cards = [self._card(relative) for relative, _ in entries]
            decisions = list(agent.check_cards_relevance(question, cards))
            decisions.extend([None] * (len(cards) - len(decisions)))
            for card, (_, expected), actual in zip(cards, entries, decisions):
                results.append((question, card.title, expected, actual))

        correct = sum(1 for _, _, expected, actual in results if actual is expected)
        print(f"\ncard relevance: {correct}/{len(results)} correct")
        for question, title, expected, actual in results:
            mark = "ok " if actual is expected else "BAD"
            print(
                f"  {mark} expected={expected!s:5} got={actual!s:5} | "
                f"{question!r} + {title}"
            )

        for question, title, expected, actual in results:
            with self.subTest(question=question, card=title):
                self.assertIs(actual, expected)


class StudyCardSearchTests(unittest.TestCase):
    def test_natural_question_finds_chip_card(self):
        hits = tools.search_study_cards("what is the pin-out for the 74HC00 chip")

        self.assertIn(
            "7400 Quad Nand Chip [74LS00-74HC00]",
            [hit.title for hit in hits],
        )


@requires_server
class SbcDimensionCardTests(unittest.TestCase):
    """Board names in the SBC dimension tables should retrieve their card.

    These are end-to-end questions: the card must survive both the lexical
    search and the model's relevance check to show up as a source.
    """

    CASES = [
        # Boards listed in Raspberry Pi Zero Dimensions.md
        (
            "What are the dimensions of the Radxa Zero 3W?",
            "Raspberry Pi Zero Dimensions",
        ),
        (
            "What are the dimensions of the Orange Pi Zero 2W?",
            "Raspberry Pi Zero Dimensions",
        ),
        (
            "What are the dimensions of the MangoPi MQ Pro?",
            "Raspberry Pi Zero Dimensions",
        ),
        (
            "Does the Radxa Zero 3W use the 65 mm by 30 mm Zero form factor?",
            "Raspberry Pi Zero Dimensions",
        ),
        (
            "Which boards use the Raspberry Pi Zero form factor?",
            "Raspberry Pi Zero Dimensions",
        ),
        # Boards listed in Raspberry Pi B Dimensions.md
        (
            "What are the dimensions of the ASUS Tinker Board 2S?",
            "Raspberry Pi B Dimensions",
        ),
        (
            "What are the dimensions of the Radxa ROCK 5A?",
            "Raspberry Pi B Dimensions",
        ),
        (
            "What are the dimensions of the Orange Pi 3B?",
            "Raspberry Pi B Dimensions",
        ),
        (
            "What are the screw hole dimensions for the ASUS Tinker Board 2S?",
            "Raspberry Pi B Dimensions",
        ),
        (
            "Which boards in the B form factor table use a Rockchip RK3588S SoC?",
            "Raspberry Pi B Dimensions",
        ),
    ]

    def test_board_questions_find_their_dimension_card(self):
        agent = Agent()
        self.addCleanup(agent.close)

        for question, expected_title in self.CASES:
            with self.subTest(question=question):
                result = agent.run(question)
                titles = [source["title"] for source in result["sources"]]
                self.assertIn(expected_title, titles)


@requires_server
class Timer555CardTests(unittest.TestCase):
    """Questions about 555 timer modes should retrieve the matching card."""

    CASES = [
        (
            "How do I build a 555 timer astable oscillator?",
            "555 Timer Astable Mode",
        ),
        (
            "What is the timing equation for 555 timer monostable mode?",
            "555 Timer Monostable Mode",
        ),
        (
            "Which pins does the 555 timer use in bistable mode?",
            "555 Timer Bistable Mode",
        ),
        (
            "How does the 555 timer work?",
            "How the 555 Timer Works",
        ),
        (
            "Why is the 555 timer called 555?",
            "How the 555 Timer Works",
        ),
        (
            "What is the duty cycle of a 555 astable circuit?",
            "555 Timer Astable Mode",
        ),
        (
            "How can I stop a 555 timer from re-triggering in monostable mode?",
            "555 Timer Monostable Mode",
        ),
        (
            "Can the 555 timer sink and source output current?",
            "555 Timer Astable Mode",
        ),
    ]

    def test_555_questions_find_their_card(self):
        agent = Agent()
        self.addCleanup(agent.close)

        for question, expected_title in self.CASES:
            with self.subTest(question=question):
                result = agent.run(question)
                titles = [source["title"] for source in result["sources"]]
                self.assertIn(expected_title, titles)


@requires_server
class CLanguageCardTests(unittest.TestCase):
    """Questions about C language basics should retrieve the matching card."""

    CASES = [
        (
            "How do I write a for loop in C?",
            "Loops in the C Language",
        ),
        (
            "What is the difference between a while loop and a do-while loop in C?",
            "Loops in the C Language",
        ),
        (
            "When is the condition checked in a do-while loop in C?",
            "Loops in the C Language",
        ),
        (
            "How do I declare and dereference a pointer in C?",
            "Pointers and arrays in C",
        ),
        (
            "What is a NULL pointer in C?",
            "Pointers and arrays in C",
        ),
        (
            "What is a dangling pointer in C?",
            "Pointers and arrays in C",
        ),
        (
            "How do arrays work in C?",
            "Pointers and arrays in C",
        ),
        (
            "How do I create a multidimensional array in C?",
            "Pointers and arrays in C",
        ),
    ]

    def test_c_language_questions_find_their_card(self):
        agent = Agent()
        self.addCleanup(agent.close)

        for question, expected_title in self.CASES:
            with self.subTest(question=question):
                result = agent.run(question)
                titles = [source["title"] for source in result["sources"]]
                self.assertIn(expected_title, titles)


class AppTests(unittest.TestCase):
    def setUp(self):
        import app as app_module

        self.app_module = app_module
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.app_module.agent.close()

    def test_index_renders_trace_panel(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="traceTitle"', html)
        self.assertNotIn('id="traceTime"', html)

    def test_index_renders_image_lightbox(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="lightboxOverlay"', html)
        self.assertIn('id="lightboxImage"', html)

    def test_health_reports_inactive_before_use(self):
        self.client.post("/api/stop")
        body = self.client.get("/api/health").get_json()
        self.assertEqual(body["status"], "inactive")
        self.assertFalse(body["loading"])

    @requires_server
    def test_chat_round_trip_then_stop(self):
        response = self.client.post("/api/chat", json={"message": "hello there friend"})
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertFalse(body["llm_failed"], body["answer"])
        self.assertTrue(body["answer"].strip())

        self.assertEqual(self.client.get("/api/health").get_json()["status"], "ready")

        stop = self.client.post("/api/stop")
        self.assertEqual(stop.status_code, 200)
        self.assertEqual(self.client.get("/api/health").get_json()["status"], "inactive")

    def test_chat_rejects_empty_message(self):
        response = self.client.post("/api/chat", json={"message": "   "})
        self.assertEqual(response.status_code, 400)

    def _chat_with_mocked_agent(self, payload):
        with patch.object(
            self.app_module.agent, "run", return_value={"answer": "ok"}
        ) as run:
            response = self.client.post("/api/chat", json=payload)
        return response, run

    def test_chat_passes_valid_history_to_agent(self):
        history = [
            {"role": "user", "content": "first question"},
            {"role": "assistant", "content": "first answer"},
        ]
        response, run = self._chat_with_mocked_agent(
            {"message": "hello", "history": history}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(run.call_args.args[1], history)

    def test_chat_keeps_only_newest_history_messages(self):
        history = [
            {
                "role": "user" if index % 2 == 0 else "assistant",
                "content": f"message {index}",
            }
            for index in range(60)
        ]
        response, run = self._chat_with_mocked_agent(
            {"message": "hello", "history": history}
        )
        self.assertEqual(response.status_code, 200)
        sent = run.call_args.args[1]
        self.assertEqual(len(sent), self.app_module.MAX_CHAT_HISTORY_MESSAGES)
        self.assertEqual(sent, history[-self.app_module.MAX_CHAT_HISTORY_MESSAGES:])

    def test_chat_trims_long_history_content(self):
        history = [{"role": "user", "content": "x" * 12000}]
        response, run = self._chat_with_mocked_agent(
            {"message": "hello", "history": history}
        )
        self.assertEqual(response.status_code, 200)
        sent = run.call_args.args[1]
        self.assertEqual(
            len(sent[0]["content"]), self.app_module.MAX_CHAT_HISTORY_CONTENT_CHARS
        )

    def test_chat_rejects_non_list_history(self):
        response, run = self._chat_with_mocked_agent(
            {"message": "hello", "history": "not a list"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("list", response.get_json()["error"])
        run.assert_not_called()

    def test_chat_rejects_non_dict_history_item(self):
        response, run = self._chat_with_mocked_agent(
            {"message": "hello", "history": ["not an object"]}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("object", response.get_json()["error"])
        run.assert_not_called()

    def test_chat_rejects_invalid_history_role(self):
        response, run = self._chat_with_mocked_agent(
            {
                "message": "hello",
                "history": [{"role": "system", "content": "hi"}],
            }
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("role", response.get_json()["error"])
        run.assert_not_called()

    def test_chat_rejects_non_string_history_content(self):
        response, run = self._chat_with_mocked_agent(
            {"message": "hello", "history": [{"role": "user", "content": 123}]}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("content", response.get_json()["error"])
        run.assert_not_called()

    def test_config_lists_groups(self):
        body = self.client.get("/api/config").get_json()
        self.assertEqual(len(body["groups"]), 3)

    def test_study_cards_are_listed(self):
        body = self.client.get("/api/study-cards").get_json()
        self.assertTrue(body["cards"])
        self.assertIn("Pi Pico SDK", body["folders"])


if __name__ == "__main__":
    unittest.main()
