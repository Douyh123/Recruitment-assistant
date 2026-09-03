import unittest

import interview_eval


class InterviewValidationTests(unittest.TestCase):
    def test_job_information_is_optional(self):
        data = {"transcript": "面试记录内容。" * 20}

        interview_eval.validate_input(data)
        prompt = interview_eval.build_user_prompt(data)

        self.assertIn("未提供岗位招聘信息", prompt)

    def test_transcript_remains_required(self):
        with self.assertRaisesRegex(ValueError, "面试转写记录"):
            interview_eval.validate_input({"jobInfo": "产品经理"})


if __name__ == "__main__":
    unittest.main()
