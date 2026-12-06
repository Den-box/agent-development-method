import json
import tempfile
import unittest
from pathlib import Path

from check_eval_leakage import find_leaks, normalize


class EvalLeakageTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "evals" / "cases").mkdir(parents=True)
        (self.root / "skills").mkdir()
        self.write_case("TEST-001", "Характерный пример ровно 18 лет")
        self.write_signatures({"TEST-001": ["ровно 18 лет"]})

    def tearDown(self):
        self.temp.cleanup()

    def write_case(self, case_id, text):
        (self.root / "evals" / "cases" / "inputs.md").write_text(
            f"## {case_id}. Случай\n\n{text}\n", encoding="utf-8"
        )

    def write_signatures(self, signatures):
        (self.root / "evals" / "leakage-signatures.json").write_text(
            json.dumps(signatures, ensure_ascii=False), encoding="utf-8"
        )

    def write_skill(self, text):
        (self.root / "skills" / "example.md").write_text(text, encoding="utf-8")

    def test_clean(self):
        self.write_skill("Совершенно другой обучающий пример")
        count, errors = find_leaks(self.root)
        self.assertEqual(1, count)
        self.assertEqual([], errors)

    def test_exact_leak(self):
        self.write_skill("В примере используется ровно 18 лет")
        _, errors = find_leaks(self.root)
        self.assertEqual(1, len(errors))
        self.assertIn("TEST-001", errors[0])

    def test_normalized_leak(self):
        self.write_skill("РОВНО\n 18   ЛЁТ")
        _, errors = find_leaks(self.root)
        self.assertEqual(1, len(errors))

    def test_missing_signature_for_case(self):
        self.write_signatures({})
        with self.assertRaisesRegex(ValueError, "Нет сигнатур"):
            find_leaks(self.root)

    def test_stale_signature_not_in_input(self):
        self.write_signatures({"TEST-001": ["другой текст"]})
        with self.assertRaisesRegex(ValueError, "отсутствует во входе"):
            find_leaks(self.root)

    def test_extra_signature_without_case(self):
        self.write_signatures({"TEST-001": ["ровно 18 лет"], "TEST-002": ["нет случая"]})
        with self.assertRaisesRegex(ValueError, "сигнатуры без случаев"):
            find_leaks(self.root)

    def test_normalize_punctuation(self):
        self.assertEqual("доставка 100 бесплатна при сумме", normalize("Доставка `>= 100` бесплатна при сумме"))


if __name__ == "__main__":
    unittest.main()
