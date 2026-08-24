import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import interview_eval
import resume_parser
from config_store import update_env_file


class EnvFileUpdateTests(unittest.TestCase):
    def test_update_preserves_unrelated_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text(
                'OPENAI_API_KEY="interview-key"\n'
                'WECOM_WEBHOOK_URL="https://example.test/hook"\n',
                encoding="utf-8",
            )

            with patch.dict(os.environ, {}, clear=True):
                update_env_file(
                    {
                        "DASHSCOPE_API_KEY": "resume-key-123",
                        "QWEN_MODEL": "qwen-test",
                    },
                    env_file,
                )

            saved = env_file.read_text(encoding="utf-8")
            self.assertIn('OPENAI_API_KEY="interview-key"', saved)
            self.assertIn('WECOM_WEBHOOK_URL="https://example.test/hook"', saved)
            self.assertIn('DASHSCOPE_API_KEY="resume-key-123"', saved)
            self.assertIn('QWEN_MODEL="qwen-test"', saved)


class ModuleConfigIsolationTests(unittest.TestCase):
    def test_resume_does_not_fall_back_to_openai_key(self):
        with patch.dict(
            os.environ,
            {"OPENAI_API_KEY": "openai-only-key"},
            clear=True,
        ):
            self.assertFalse(resume_parser.public_config()["configured"])

    def test_interview_does_not_fall_back_to_resume_keys(self):
        with patch.dict(
            os.environ,
            {
                "DASHSCOPE_API_KEY": "dashscope-only-key",
                "QWEN_API_KEY": "legacy-qwen-key",
            },
            clear=True,
        ):
            self.assertFalse(interview_eval.public_config()["configured"])

    def test_legacy_qwen_key_is_resume_only(self):
        with patch.dict(
            os.environ,
            {"QWEN_API_KEY": "legacy-qwen-key"},
            clear=True,
        ):
            self.assertTrue(resume_parser.public_config()["configured"])
            self.assertFalse(interview_eval.public_config()["configured"])

    def test_each_module_reads_its_own_model_and_base_url(self):
        with patch.dict(
            os.environ,
            {
                "DASHSCOPE_API_KEY": "resume-key-123",
                "QWEN_MODEL": "resume-model",
                "DASHSCOPE_BASE_URL": "https://resume.example/v1",
                "OPENAI_API_KEY": "interview-key-123",
                "OPENAI_MODEL": "interview-model",
                "OPENAI_BASE_URL": "https://interview.example/v1",
            },
            clear=True,
        ):
            resume = resume_parser.public_config()
            interview = interview_eval.public_config()

            self.assertEqual("resume-model", resume["model"])
            self.assertEqual("https://resume.example/v1", resume["baseUrl"])
            self.assertEqual("interview-model", interview["model"])
            self.assertEqual("https://interview.example/v1", interview["baseUrl"])
            self.assertNotIn("resume-key-123", str(resume))
            self.assertNotIn("interview-key-123", str(interview))

    def test_resume_can_change_model_without_reentering_its_saved_key(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            with patch.dict(os.environ, {"DASHSCOPE_API_KEY": "resume-key-123"}, clear=True), patch.object(resume_parser, "ENV_FILE", env_file):
                config = resume_parser.save_config({"apiKey": "", "model": "resume-model", "baseUrl": "https://resume.example/v1"})

            self.assertTrue(config["configured"])
            saved = env_file.read_text(encoding="utf-8")
            self.assertIn('DASHSCOPE_API_KEY="resume-key-123"', saved)
            self.assertIn('QWEN_MODEL="resume-model"', saved)

    def test_interview_can_change_model_without_reentering_its_saved_key(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            with patch.dict(os.environ, {"OPENAI_API_KEY": "interview-key-123"}, clear=True), patch.object(interview_eval, "ENV_FILE", env_file):
                config = interview_eval.save_config({"apiKey": "", "model": "interview-model", "baseUrl": "https://interview.example/v1"})

            self.assertTrue(config["configured"])
            saved = env_file.read_text(encoding="utf-8")
            self.assertIn('OPENAI_API_KEY="interview-key-123"', saved)
            self.assertIn('OPENAI_MODEL="interview-model"', saved)


if __name__ == "__main__":
    unittest.main()
