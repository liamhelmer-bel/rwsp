import unittest

from rwsp.search_stats import ARMS, BINS, CONTROLS, exact_superiority, group_scores, holm, summarize_final


class SearchStatsTests(unittest.TestCase):
    def setUp(self):
        self.bins = {f"g{i}": BINS[i//16] for i in range(64)}
        self.scores = {arm: {key: False for key in self.bins} for arm in ARMS}

    def report(self, **kwargs):
        options = {"accounting_complete": True, **kwargs}
        return summarize_final(self.scores, self.bins, real_edit=True, held_out_passed=True, **options)

    def test_group_all_correct_requires_complete_unique_examples(self):
        rows = [{"id": "a", "input": "question1", "answer": "A"},
                {"id": "b", "input": "question2", "answer": "B"}]
        membership = {"group": {"ids": ["a", "b"], "bin": "1-2"}}
        self.assertEqual(group_scores(rows, {"a": "A", "b": "B"}, membership), {"group": True})
        self.assertEqual(group_scores(rows, {"a": "A", "b": "A"}, membership), {"group": False})
        for predictions in ({"a": "A"}, {"a": "A", "b": None}, {"a": "A", "b": "B", "c": "C"}):
            with self.assertRaises(ValueError):
                group_scores(rows, predictions, membership)
        with self.assertRaises(ValueError):
            group_scores([rows[0], rows[0]], {"a": "A"}, membership)
        with self.assertRaises(ValueError):
            group_scores(rows, {"a": "A", "b": "B"}, {"g": {"ids": ["a", "a"]}})

    def test_exact_direction_and_known_discordance_examples(self):
        self.assertEqual(exact_superiority(7, 0), 1/128)
        self.assertEqual(exact_superiority(6, 0), 1/64)
        self.assertEqual(exact_superiority(12, 2), 106/16384)
        self.assertEqual(exact_superiority(0, 7), 1)
        self.assertEqual(exact_superiority(0, 0), 1)
        for wins, losses in ((-1, 0), (1.0, 0), (True, 0)):
            with self.assertRaises(ValueError):
                exact_superiority(wins, losses)

    def test_holm_is_complete_monotonic_family(self):
        values = dict(zip(CONTROLS, [.001, .01, .012, .3, 1]))
        corrected = holm(values)
        self.assertEqual([corrected[name] for name in CONTROLS], [.005, .04, .04, .6, 1])
        with self.assertRaises(ValueError):
            holm({"lora": .001})
        with self.assertRaises(ValueError):
            holm({name: float("nan") for name in CONTROLS})

    def test_seven_wins_pass_and_six_do_not_with_five_tests(self):
        for index in range(7):
            self.scores["editor"][f"g{index}"] = True
        report = self.report()
        self.assertTrue(report["scientific_pass"])
        self.assertEqual(report["comparisons"]["lora"]["p_holm"], 5/128)
        self.assertEqual(report["unchanged_per_bin"]["0"]["groups"], 16)
        self.assertEqual(report["accuracy"]["editor"]["correct_groups"], 7)
        self.assertEqual(self.report(), report)
        self.scores["editor"]["g6"] = False
        report = self.report()
        self.assertFalse(report["scientific_pass"])
        self.assertIn("no_corrected_minimum_superiority_vs_unchanged", report["reasons"])

    def test_no_base_fallback_or_rejected_editor_can_win(self):
        for index in range(16):
            self.scores["editor"][f"g{index}"] = True
        report = summarize_final(self.scores, self.bins, real_edit=False, held_out_passed=False)
        self.assertFalse(report["scientific_pass"])
        self.assertIn("no_nonbase_validated_editor_edit", report["reasons"])
        self.assertIn("editor_held_out_rejected", report["reasons"])
        self.assertFalse(self.report(accounting_complete=False)["scientific_pass"])
        self.assertFalse(summarize_final(self.scores, self.bins, real_edit=True,
                                        held_out_passed=True)["scientific_pass"])
        self.scores["unchanged"] = self.scores["editor"].copy()
        self.assertIn("no_corrected_minimum_superiority_vs_unchanged", self.report()["reasons"])

    def test_analytic_descriptive_guard_and_correct_direction(self):
        for index in range(16):
            self.scores["editor"][f"g{index}"] = True
        self.scores["analytic"] = {key: True for key in self.bins}
        report = self.report()
        self.assertIn("analytic_descriptive_regression", report["reasons"])
        self.assertEqual(report["comparisons"]["analytic"]["p_editor_greater"], 1)
        self.scores["analytic"] = self.scores["editor"].copy()
        self.assertTrue(self.report()["scientific_pass"])

    def test_incomplete_final_never_reports_partial_aggregate(self):
        self.scores.pop("lora")
        report = self.report()
        self.assertFalse(report["complete"])
        self.assertIsNone(report["accuracy"])
        self.assertIsNone(report["comparisons"])
        self.scores["lora"] = {"g0": True}
        self.assertIsNone(self.report()["accuracy"])
        with self.assertRaises(ValueError):
            summarize_final(self.scores, {"g0": "0"}, real_edit=True, held_out_passed=True)



class SearchStatsBoundaryTests(unittest.TestCase):
    setUp = SearchStatsTests.setUp

    def test_truthy_strings_and_numbers_cannot_approve_gate(self):
        for name in ("real_edit", "held_out_passed", "accounting_complete"):
            for invalid in ("false", "true", 1, 0, None, []):
                options = {"real_edit": True, "held_out_passed": True, "accounting_complete": True}
                options[name] = invalid
                with self.subTest(name=name, invalid=invalid), self.assertRaisesRegex(ValueError, "explicit booleans"):
                    summarize_final(self.scores, self.bins, **options)

    def test_malformed_arm_results_are_explicitly_incomplete(self):
        for malformed in (None, [], "missing", 7):
            with self.subTest(malformed=malformed):
                self.scores["lora"] = malformed
                report = summarize_final(self.scores, self.bins, real_edit=True, held_out_passed=True)
                self.assertFalse(report["complete"])
                self.assertFalse(report["scientific_pass"])
                self.assertEqual(report["reasons"], ["incomplete_final"])
                self.assertIsNone(report["accuracy"])
                self.assertIsNone(report["comparisons"])
        report = summarize_final(None, self.bins, real_edit=True, held_out_passed=True)
        self.assertFalse(report["complete"])


class MissingScoresTests(unittest.TestCase):
    def test_missing_boolean_scores_return_no_partial_aggregates(self):
        bins = {f'g{i}':BINS[i//16] for i in range(64)}
        for missing in (None,1,'false'):
            scores = {arm:{key:True for key in bins} for arm in ARMS}
            scores['lora']['g0'] = missing
            report = summarize_final(scores,bins,real_edit=True,held_out_passed=True,accounting_complete=True)
            self.assertFalse(report['complete'])
            self.assertIsNone(report['accuracy'])
            self.assertIsNone(report['comparisons'])
