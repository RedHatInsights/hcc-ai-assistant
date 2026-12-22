import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import review


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.result = {"summary": "Looks sound.", "code_score": 8, "architecture_score": 9, "findings": []}
        self.finding = {
            "severity": "high",
            "path": "proxy.py",
            "line": 4,
            "issue": "Check <identity> before dispatching to @example.",
            "fix": "Use the authenticated identity.",
        }

    def test_gate_blocks_low_scores_and_high_findings(self):
        self.assertTrue(review.gate_passes(self.result))
        self.assertFalse(review.gate_passes({**self.result, "architecture_score": 7}))
        self.assertFalse(review.gate_passes({**self.result, "findings": [self.finding]}))

    def test_validation_rejects_hallucinated_path_and_boolean_score(self):
        review.validate_review({**self.result, "findings": [self.finding]}, {"proxy.py"})
        with self.assertRaisesRegex(ValueError, "invalid location"):
            review.validate_review({**self.result, "findings": [self.finding]}, {"other.py"})
        with self.assertRaisesRegex(ValueError, "scores"):
            review.validate_review({**self.result, "code_score": True}, {"proxy.py"})

    def test_report_quotes_untrusted_model_output(self):
        report = review.render_report({**self.result, "findings": [self.finding]}, "base", "head")
        self.assertTrue(report.startswith(review.MARKER))
        self.assertIn("Needs review", report)
        self.assertIn("&lt;identity&gt;", report)
        self.assertNotIn("@example", report)

    def test_model_receives_only_instructions_and_diff(self):
        candidate = {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(self.result)}]}}
        with patch("review.urlopen") as open_url:
            response = MagicMock()
            response.read.return_value = json.dumps({"candidates": [candidate]}).encode()
            open_url.return_value.__enter__.return_value = response
            self.assertEqual(review.request_review("diff content", "gemini-test", "test-key"), self.result)
            request = open_url.call_args.args[0]
            body = json.loads(request.data)
            self.assertEqual(body["contents"][0]["parts"][0]["text"], "diff content")
            self.assertNotIn("tools", body)
            self.assertNotIn("test-key", request.full_url)
            candidate["finishReason"] = "MAX_TOKENS"
            response.read.return_value = json.dumps({"candidates": [candidate]}).encode()
            with self.assertRaisesRegex(ValueError, "complete structured review"):
                review.request_review("diff content", "gemini-test", "test-key")

    def test_scope_excludes_base_only_changes_and_keeps_base_checked_out(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                    cwd=repo,
                    text=True,
                    stderr=subprocess.DEVNULL,
                ).strip()

            git("init", "--initial-branch=base")
            (repo / "shared.txt").write_text("shared\n")
            git("add", ".")
            git("commit", "-m", "shared")
            shared = git("rev-parse", "HEAD")
            git("switch", "-c", "candidate")
            (repo / "feature.txt").write_text("PR change\n")
            git("add", ".")
            git("commit", "-m", "candidate")
            head = git("rev-parse", "HEAD")
            git("switch", "base")
            (repo / "base.txt").write_text("base-only change\n")
            git("add", ".")
            git("commit", "-m", "base")
            base = git("rev-parse", "HEAD")
            with patch("review.ROOT", repo):
                merge_base, diff, changed = review.pull_request_diff(base, head)
                self.assertEqual(merge_base, shared)
                self.assertEqual(changed, {"feature.txt"})
                self.assertIn("PR change", diff)
                self.assertNotIn("base-only change", diff)
                self.assertFalse((repo / "feature.txt").exists())
                with patch("review.MAX_DIFF_BYTES", 1), self.assertRaisesRegex(ValueError, "review limit"):
                    review.pull_request_diff(base, head)


if __name__ == "__main__":
    unittest.main()
