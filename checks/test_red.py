import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "checks"), str(ROOT / "scripts")]

from red import why_not_red


def run(output, code=1):
    return {"exit_code": code, "output": output}


class RedTest(unittest.TestCase):
    """Красный засчитан, только если до проверки результата дошло."""

    def test_failed_check_or_crash_of_the_product_counts(self):
        for output in (
            "E   assert 404 == 200", "AssertionError: ожидалось 2, получено 1", "Expected: 200\nReceived: 404", "--- FAIL: TestCancel", "java.lang.AssertionError: expected:<200> but was:<404>",
            "AttributeError: 'NoneType' object has no attribute 'status'", "KeyError: 'total'", "missing",
        ):
            self.assertEqual("", why_not_red(run(output)), output)

    def test_test_that_did_not_reach_the_check_is_refused(self):
        for output in (
            "E   ModuleNotFoundError: No module named 'app.cancel'", "ImportError: cannot import name 'cancel' from 'app'", "SyntaxError: invalid syntax", "E       fixture 'session' not found",
            "ERROR collecting tests/test_a.py", "collected 0 items", "Cannot find module './cancel' from 'cancel.test.js'", "a.ts(1,2): error TS2304: Cannot find name 'cancel'", "[ERROR] COMPILATION ERROR :",
            "Unresolved reference: cancel", "FAIL shop [build failed]", "Order.cs(3,5): error CS0103: The name", "error[E0425]: cannot find function", "Class \"Cancel\" not found", "sh: 1: pytest: command not found",
            "E   AttributeError: module 'app' has no attribute 'cancel'", "TypeError: cancel is not a function",
        ):
            self.assertIn("не на проверке результата", why_not_red(run(output)), output)
        self.assertIn("тест прошёл до правки", why_not_red(run("1 passed", 0)))

    def test_in_a_defect_missing_name_can_be_the_defect(self):
        for output in ("ReferenceError: total is not defined", "TypeError: order.close is not a function", "NameError: name 'x' is not defined"):
            self.assertEqual("", why_not_red(run(output), "defect"), output)
            self.assertNotEqual("", why_not_red(run(output)), output)

    def test_mixed_run_is_refused(self):
        self.assertIn("app.cancel", why_not_red(run("assert 404 == 403\nModuleNotFoundError: No module named 'app.cancel'\n13 failed")))


if __name__ == "__main__":
    unittest.main()
