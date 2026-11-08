import unittest
from rwsp.math_grading import extract


class ExtractionTests(unittest.TestCase):
    def test_last_box_braces_and_reasoning(self):
        self.assertEqual(extract(r'\boxed{0}</think>final \boxed{\frac{1}{2}}'),(r'\frac{1}{2}',1))
        self.assertEqual(extract(r'\boxed{1} then \boxed{2}'),('2',2))
        self.assertEqual(extract(r'\boxed{1} then \boxed{2'),(None,2))
        self.assertEqual(extract('answer is 2'),(None,0))
        self.assertEqual(extract(r'\fbox{4}'),('4',1))
        self.assertEqual(extract(r'\boxed 5$'),('5',1))

    def test_source_box_precedence_preserved(self):
        self.assertEqual(extract(r'\boxed{1} then \fbox{2}'),('1',2))

    def test_equivalence_and_missing(self):
        try:
            import math_verify
        except ImportError:
            self.skipTest('install replay extra')
        from rwsp.math_grading import grade
        self.assertTrue(grade(r'\boxed{\frac{1}{2}}','0.5')['correct'])
        self.assertFalse(grade('0.5','0.5')['correct'])
        self.assertFalse(grade(r'\boxed{2}','3')['correct'])
