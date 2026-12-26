"""Keep the human scale template aligned with the eight normative questions."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class ScaleTemplateTests(unittest.TestCase):
    def test_questions_match_scale_skill_in_order(self):
        skill = (ROOT / "skills/scale/SKILL.md").read_text(encoding="utf-8")
        template = (ROOT / "skills/scale/assets/scale-record.md").read_text(encoding="utf-8")
        expected = re.findall(r"^   ([1-8])\. (.+\?)$", skill, re.MULTILINE)
        actual = re.findall(r"^\| Q([1-8]) \| (.+\?) \|", template, re.MULTILINE)
        self.assertEqual(len(expected), 8, "scale skill must define eight questions")
        self.assertEqual(actual, expected, "template Q1–Q8 must match the normative questions")
        for number, _ in actual:
            self.assertEqual(template.count("| Q" + number + " |"), 1)

if __name__ == "__main__":
    unittest.main()
