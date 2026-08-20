import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app as hr_app
import config_store
import interview_eval
import resume_parser


MANAGED_ENV_KEYS = [
    "DASHSCOPE_API_KEY",
    "QWEN_API_KEY",
    "QWEN_MODEL",
    "DASHSCOPE_BASE_URL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OPENAI_BASE_URL",
    "WECOM_WEBHOOK_URL",
]


class ConfigSplitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.env_file = Path(self.tempdir.name) / ".env"
        self.env_file.write_text("", encoding="utf-8")
        self.patches = [
            patch.object(config_store, "ENV_FILE", self.env_file),
            patch.object(resume_parser, "ENV_FILE", self.env_file),
            patch.object(interview_eval, "ENV_FILE", self.env_file),
        ]
        for item in self.patches:
            item.start()
        self.env_patch = patch.dict(os.environ, {}, clear=False)
        self.env_patch.start()
        for key in MANAGED_ENV_KEYS:
            os.environ.pop(key, None)
        self.client = TestClient(hr_app.app)

    def tearDown(self) -> None:
        self.env_patch.stop()
        for item in reversed(self.patches):
            item.stop()
        self.tempdir.cleanup()

    def test_resume_public_config_ignores_openai_only_setup(self) -> None:
        os.environ["OPENAI_API_KEY"] = "sk-openai-only-1234567890"
        os.environ["OPENAI_MODEL"] = "gpt-5.1"
        os.environ["OPENAI_BASE_URL"] = "https://api.example.com/v1"

        data = resume_parser.public_config()

        self.assertFalse(data["configured"])
        self.assertEqual(data["model"], config_store.RESUME_DEFAULT_MODEL)
        self.assertEqual(data["baseUrl"], config_store.RESUME_DEFAULT_BASE_URL)
        self.assertEqual(data["keyHint"], "")

    def test_interview_public_config_ignores_resume_only_setup(self) -> None:
        os.environ["DASHSCOPE_API_KEY"] = "sk-dashscope-only-1234567890"
        os.environ["QWEN_MODEL"] = "qwen-special"
        os.environ["DASHSCOPE_BASE_URL"] = "https://dashscope.example.com/v1"

        data = interview_eval.public_config()

        self.assertFalse(data["configured"])
        self.assertEqual(data["model"], config_store.INTERVIEW_DEFAULT_MODEL)
        self.assertEqual(data["baseUrl"], config_store.INTERVIEW_DEFAULT_BASE_URL)
        self.assertEqual(data["keyHint"], "")

    def test_resume_save_config_preserves_other_module_and_wecom(self) -> None:
        self.env_file.write_text(
            '\n'.join(
                [
                    'OPENAI_API_KEY="sk-openai-keep-1234567890"',
                    'OPENAI_MODEL="gpt-5"',
                    'OPENAI_BASE_URL="https://api.openai.com/v1"',
                    'WECOM_WEBHOOK_URL="https://qyapi.weixin.qq.com/hook"',
                    "",
                ]
            ),
            encoding="utf-8",
        )

        result = resume_parser.save_config(
            {
                "apiKey": "sk-dashscope-new-1234567890",
                "model": "qwen3.8-max",
                "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            }
        )

        env_text = self.env_file.read_text(encoding="utf-8")
        self.assertTrue(result["configured"])
        self.assertIn('DASHSCOPE_API_KEY="sk-dashscope-new-1234567890"', env_text)
        self.assertIn('QWEN_API_KEY="sk-dashscope-new-1234567890"', env_text)
        self.assertIn('QWEN_MODEL="qwen3.8-max"', env_text)
        self.assertIn('DASHSCOPE_BASE_URL="https://dashscope.aliyuncs.com/compatible-mode/v1"', env_text)
        self.assertIn('OPENAI_API_KEY="sk-openai-keep-1234567890"', env_text)
        self.assertIn('WECOM_WEBHOOK_URL="https://qyapi.weixin.qq.com/hook"', env_text)

    def test_interview_save_config_preserves_resume_module(self) -> None:
        self.env_file.write_text(
            '\n'.join(
                [
                    'DASHSCOPE_API_KEY="sk-dashscope-keep-1234567890"',
                    'QWEN_API_KEY="sk-dashscope-keep-1234567890"',
                    'QWEN_MODEL="qwen3.8-max"',
                    'DASHSCOPE_BASE_URL="https://dashscope.aliyuncs.com/compatible-mode/v1"',
                    "",
                ]
            ),
            encoding="utf-8",
        )

        result = interview_eval.save_config(
            {
                "apiKey": "sk-openai-new-1234567890",
                "model": "gpt-5",
                "baseUrl": "https://api.openai.com/v1",
            }
        )

        env_text = self.env_file.read_text(encoding="utf-8")
        self.assertTrue(result["configured"])
        self.assertIn('OPENAI_API_KEY="sk-openai-new-1234567890"', env_text)
        self.assertIn('OPENAI_MODEL="gpt-5"', env_text)
        self.assertIn('OPENAI_BASE_URL="https://api.openai.com/v1"', env_text)
        self.assertIn('DASHSCOPE_API_KEY="sk-dashscope-keep-1234567890"', env_text)
        self.assertIn('QWEN_MODEL="qwen3.8-max"', env_text)

    def test_resume_config_endpoints_are_isolated(self) -> None:
        os.environ["OPENAI_API_KEY"] = "sk-openai-only-1234567890"

        response = self.client.get("/api/resume/config")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["configured"])

        save_response = self.client.post(
            "/api/resume/config",
            json={
                "apiKey": "sk-dashscope-post-1234567890",
                "model": "qwen3.8-max",
                "baseUrl": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            },
        )
        self.assertEqual(save_response.status_code, 200)

        interview_response = self.client.get("/api/interview/config")
        self.assertFalse(interview_response.json()["configured"])

    def test_interview_config_endpoints_are_isolated(self) -> None:
        os.environ["DASHSCOPE_API_KEY"] = "sk-dashscope-only-1234567890"

        response = self.client.get("/api/interview/config")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["configured"])

        save_response = self.client.post(
            "/api/interview/config",
            json={
                "apiKey": "sk-openai-post-1234567890",
                "model": "gpt-5",
                "baseUrl": "https://api.openai.com/v1",
            },
        )
        self.assertEqual(save_response.status_code, 200)

        resume_response = self.client.get("/api/resume/config")
        self.assertFalse(resume_response.json()["configured"])


if __name__ == "__main__":
    unittest.main()
