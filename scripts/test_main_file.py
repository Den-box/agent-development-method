import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 31_000


class MainFileTest(unittest.TestCase):
    """Codex читает первые 32 КиБ инструкций вместе с личными настройками человека и остальное молча отбрасывает."""

    def test_agents_fits_into_every_platform(self):
        self.assertLessEqual(len((ROOT / "AGENTS.md").read_bytes()), LIMIT, "перенеси то, что нужно не в каждом чате, в pipelines/ или скилл")

    def test_restrictions_come_first(self):
        sections = re.findall(r"(?m)^## (.+)$", (ROOT / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual("Обязательные ограничения", sections[0])


if __name__ == "__main__":
    unittest.main()
