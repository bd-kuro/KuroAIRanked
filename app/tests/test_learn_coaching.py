import runpy
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "kuroladder"


class LearnCoaching(unittest.TestCase):
    def test_terran(self):
        content = runpy.run_path(str(ROOT / "learn_content.py"))["all_content"]()
        self.assertIn("Returning from Diamond", content["races"]["terran"]["style"])
        self.assertIn("t=6921s", content["credit"]["links"][0][1])
