import tempfile
import unittest
from pathlib import Path

import resume_parser


class ResumeArchivingTests(unittest.TestCase):
    def test_web_archives_use_the_selected_directory_and_chinese_names(self):
        with tempfile.TemporaryDirectory() as directory:
            source_directory = Path(directory)

            passed = resume_parser.archive_pdf_bytes("passed.pdf", b"passed", "通过", source_directory)
            pending = resume_parser.archive_pdf_bytes("pending.pdf", b"pending", "待审核", source_directory)
            failed = resume_parser.archive_pdf_bytes("failed.pdf", b"failed", "不通过", source_directory)

            self.assertEqual(passed, source_directory / "通过的简历" / "passed.pdf")
            self.assertEqual(pending, source_directory / "待确认的简历" / "pending.pdf")
            self.assertEqual(failed, source_directory / "没通过的简历" / "failed.pdf")
            self.assertEqual(passed.read_bytes(), b"passed")
            self.assertEqual(pending.read_bytes(), b"pending")
            self.assertEqual(failed.read_bytes(), b"failed")


if __name__ == "__main__":
    unittest.main()
