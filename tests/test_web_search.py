from __future__ import annotations

import unittest
from unittest.mock import patch

import tools


class DuckDuckGoHtmlTests(unittest.TestCase):
    def test_challenge_response_raises(self):
        class Response:
            status_code = 202
            text = "<html><body>anomaly</body></html>"

            def raise_for_status(self):
                return None

        with patch.object(tools.requests, "post", return_value=Response()):
            with self.assertRaisesRegex(RuntimeError, "anti-bot"):
                tools._duckduckgo_html("pi pico ADC", 5)


class DuckDuckGoSearchTests(unittest.TestCase):
    def setUp(self):
        try:
            import ddgs  # noqa: F401
        except ImportError:
            self.skipTest("ddgs is not installed")

    def test_html_results_short_circuit_ddgs(self):
        hit = tools.SearchHit(
            title="Pi Pico ADC",
            url="https://example.com/adc",
            snippet="",
            engine="duckduckgo",
        )

        with patch.object(tools, "_duckduckgo_html", return_value=[hit]) as html:
            with patch("ddgs.DDGS") as ddgs:
                hits, error = tools.duckduckgo_search("pi pico ADC", 5)

        self.assertIsNone(error)
        self.assertEqual(hits, [hit])
        html.assert_called_once_with("pi pico ADC", 5)
        ddgs.assert_not_called()

    def test_reports_every_backend_failure(self):
        class FailingDDGS:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return None

            def text(self, *args, **kwargs):
                raise RuntimeError("No results found.")

        with patch.object(
            tools, "_duckduckgo_html", side_effect=RuntimeError("anti-bot challenge")
        ):
            with patch("ddgs.DDGS", FailingDDGS):
                hits, error = tools.duckduckgo_search("pi pico ADC", 5)

        self.assertEqual(hits, [])
        self.assertIn("html: anti-bot challenge", error)
        self.assertIn("No results found.", error)

    def test_backend_names_exist_in_ddgs(self):
        from ddgs.engines import ENGINES

        backends = tools._ddg_backends()

        self.assertEqual(backends, ["duckduckgo"])
        self.assertIn("duckduckgo", ENGINES["text"])
        self.assertNotIn("auto", backends)
        self.assertNotIn("html", backends)


if __name__ == "__main__":
    unittest.main()
