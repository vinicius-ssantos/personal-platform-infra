"""O aviso externo não expõe a URL e não derruba a checagem de backup."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "ansible/files/vps-m6/vps-m6-ping.sh"


class PingTests(unittest.TestCase):
    def run_ping(self, content, *args, curl_exit=0):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake = root / "curl"
            fake.write_text(f'#!/bin/sh\necho "$@" >"{root}/args"\ncat >"{root}/stdin"\nexit {curl_exit}\n')
            fake.chmod(0o755)
            if content is not None:
                (root / "url").write_text(content)
            done = subprocess.run(
                [str(SCRIPT), *args], capture_output=True, text=True,
                env={"PATH": f"{tmp}:{os.environ['PATH']}", "VPS_M6_PING_FILE": str(root / "url")})
            read = lambda n: (root / n).read_text() if (root / n).exists() else ""
            return done, read("args"), read("stdin")

    def test_success_ping_keeps_url_out_of_arguments(self):
        done, args, stdin = self.run_ping("https://hc.example/abc\r\n")
        self.assertEqual(done.returncode, 0)
        self.assertEqual(stdin, 'url = "https://hc.example/abc"\n')
        self.assertNotIn("abc", args)

    def test_fail_suffix(self):
        self.assertIn('/abc/fail"', self.run_ping("https://hc.example/abc", "fail")[2])

    def test_without_configuration_does_nothing(self):
        done, args, _ = self.run_ping(None)
        self.assertEqual((done.returncode, args), (0, ""))

    def test_non_https_rejected(self):
        done, args, _ = self.run_ping("http://hc.example/abc")
        self.assertEqual((done.returncode, args), (1, ""))

    def test_curl_failure_does_not_print_url(self):
        done = self.run_ping("https://hc.example/abc", curl_exit=22)[0]
        self.assertEqual(done.returncode, 1)
        self.assertNotIn("abc", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
