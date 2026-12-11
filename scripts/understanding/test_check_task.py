import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


CHECK_TASK = Path(__file__).with_name("check_task.py")


class CheckTaskRewardsTest(unittest.TestCase):
    def run_checker(self, option, reward):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reward.json"
            path.write_text('{"reward": ' + reward + "}", encoding="utf-8")
            return subprocess.run(
                [sys.executable, str(CHECK_TASK), option, str(path)],
                capture_output=True,
                text=True,
                timeout=10,
            )

    def test_accepts_scores_in_unit_interval(self):
        for option, reward in (
            ("--oracle-reward", "1"),
            ("--baseline-reward", "0"),
            ("--agent-reward", "0"),
            ("--ablation-no-media", "0"),
        ):
            with self.subTest(option=option):
                result = self.run_checker(option, reward)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("[PASS]", result.stdout)

    def test_rejects_scores_outside_unit_interval(self):
        for option, reward in (
            ("--oracle-reward", "1.01"),
            ("--oracle-reward", "1e400"),
            ("--baseline-reward", "-0.01"),
            ("--agent-reward", "-0.01"),
            ("--ablation-no-media", "-0.01"),
        ):
            with self.subTest(option=option, reward=reward):
                result = self.run_checker(option, reward)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("reward must be in [0, 1]", result.stdout)


if __name__ == "__main__":
    unittest.main()
