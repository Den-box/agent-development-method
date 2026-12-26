"""Поиск секретов в документах: аналитика проверяется до чтения, а непроверенное не выдаётся за чистое."""
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

METHOD = Path(__file__).resolve().parents[1]
SECRET = "fakevalue123"


class ScanDocumentsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def scan(self, path):
        result = subprocess.run([sys.executable, str(METHOD / "checks" / "scan_secrets.py"), str(path)], cwd=METHOD, capture_output=True)
        return result.returncode, (result.stdout + result.stderr).decode("utf-8", errors="replace")

    def office(self, name, member, text):
        path = self.root / name
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(member, text)
        return path

    def test_word_and_excel_are_read_without_showing_value(self):
        cases = (
            ("требования.docx", "word/document.xml", f"<w:p><w:r><w:t>Доступ</w:t></w:r></w:p><w:p><w:r><w:t>pass</w:t></w:r><w:r><w:t>word: {SECRET}</w:t></w:r></w:p>"),
            ("выгрузка.xlsx", "xl/sharedStrings.xml", f"<si><t>Клиент</t></si><si><t>token={SECRET}</t></si>"),
            ("анализ.odt", "content.xml", f"<text:p>secret: {SECRET}</text:p>"),
        )
        for name, member, text in cases:
            with self.subTest(name=name):
                path = self.office(name, member, text)
                for target in (path, self.root):
                    code, output = self.scan(target)
                    self.assertEqual(1, code, output)
                    self.assertIn(name, output)
                    self.assertNotIn(SECRET, output)
                path.unlink()

    def test_personal_data_in_analytics_is_found(self):
        path = self.office("интервью.docx", "word/document.xml", "<w:p><w:t>Анна, +7 916 123-45-67</w:t></w:p>")
        code, output = self.scan(path)
        self.assertEqual(1, code, output)
        self.assertIn("телефон", output)
        self.assertNotIn("123-45-67", output)

    def test_russian_label_with_value_is_found_but_prose_is_not(self):
        path = self.office("доступы.docx", "word/document.xml", f"<w:p><w:t>Пароль: {SECRET}</w:t></w:p>")
        code, output = self.scan(path)
        self.assertEqual(1, code, output)
        self.assertNotIn(SECRET, output)
        prose = self.office("форма.docx", "word/document.xml", "<w:p><w:t>Пароль: обязательное поле</w:t></w:p>")
        self.assertEqual(0, self.scan(prose)[0])

    def test_unreadable_document_is_not_called_clean(self):
        (self.root / "отчёт.pdf").write_bytes(b"%PDF-1.7\n\0")
        (self.root / "сломан.docx").write_bytes(b"not a zip")
        code, output = self.scan(self.root)
        self.assertEqual(0, code, output)
        self.assertIn("не проверено: отчёт.pdf", output)
        self.assertIn("не проверено: сломан.docx", output)
        self.assertIn("не доказывает", output)

    def test_picture_is_named_unchecked(self):
        (self.root / "схема.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0")
        self.assertIn("не проверено: схема.png", self.scan(self.root)[1])
        self.assertIn("не проверено: схема.png", self.scan(self.root / "схема.png")[1])
        for number in range(30):
            (self.root / f"{number}.jpg").write_bytes(b"\xff\xd8\0")
        output = self.scan(self.root)[1]
        self.assertEqual(20, output.count("не проверено: "))
        self.assertIn("не проверено ещё 11: ", output)

    def test_clean_document_and_missing_path(self):
        path = self.office("цели.docx", "word/document.xml", "<w:p><w:t>Цель: больше заказов</w:t></w:p>")
        code, output = self.scan(path)
        self.assertEqual(0, code, output)
        self.assertNotIn("не проверено", output)
        code, output = self.scan(self.root / "нет-такого.docx")
        self.assertEqual(2, code, output)
        self.assertIn("ничего не проверено", output)


if __name__ == "__main__":
    unittest.main()
