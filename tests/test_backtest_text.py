"""Shared backtest labels and native comparison formatting."""
from types import SimpleNamespace
from unittest import TestCase

from sma_analyzer.backtest_text import backtest_span, dollars, signed_percent


class BacktestTextTests(TestCase):
    def test_span_uses_real_month_and_year(self):
        report = SimpleNamespace(start=0, end=2)
        dates = ["2023-11-13", "2025-01-02", "2026-11-11"]
        self.assertEqual(backtest_span(None, report, dates), "Nov 2023 – Nov 2026")

    def test_simulated_span_never_claims_calendar_dates(self):
        report = SimpleNamespace(start=0, end=503)
        self.assertEqual(backtest_span(None, report, None), "2.0 simulated years")

    def test_ending_values_round_half_cents_like_browser_currency(self):
        self.assertEqual(dollars(1123.445), "$1,123.45")
        self.assertEqual(dollars(0), "$0.00")

    def test_positive_and_negative_changes(self):
        self.assertEqual(signed_percent(6.72997), "+6.7%")
        self.assertEqual(signed_percent(-4.67538), "−4.7%")
        self.assertEqual(dollars(1123.445, signed=True), "+$1,123.45")
        self.assertEqual(dollars(508.699645 - 533.649852, signed=True), "−$24.95")

    def test_rounded_tie_and_undefined_are_distinct(self):
        self.assertEqual(signed_percent(-0.001), "0.0%")
        self.assertEqual(dollars(0, signed=True), "$0.00")
        self.assertEqual(dollars(-0.004, signed=True), "$0.00")
        self.assertEqual(signed_percent(None), "—")
        self.assertEqual(dollars(None, signed=True), "—")
