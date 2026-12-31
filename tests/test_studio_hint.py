import os
import pty
import select
import signal
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


class StudioHint(unittest.TestCase):
    def read_until(self, fd, text, limit=20):
        seen = b""
        while text.encode() not in seen:
            ready, _, _ = select.select([fd], [], [], limit)
            if not ready:
                break
            seen += os.read(fd, 4096)
        return seen.decode()

    def test_people_get_a_hint_while_stdout_keeps_only_the_address(self):
        with TemporaryDirectory() as home:
            main, other = pty.openpty()
            server = subprocess.Popen(
                [str(ROOT / "agentc"), "studio", "--project", home],
                env=dict(os.environ, HOME=home), stdout=subprocess.PIPE,
                stderr=other, stdin=subprocess.DEVNULL, text=True)
            os.close(other)
            try:
                url = server.stdout.readline().strip()
                self.assertTrue(url.startswith("http://127.0.0.1:"), url)
                self.assertIn("Ctrl+C", self.read_until(main, "Ctrl+C"))
                server.send_signal(signal.SIGINT)
                self.assertIn("Studio stopped", self.read_until(main, "stopped"))
                self.assertEqual(server.wait(timeout=20), 0)
                self.assertEqual(server.stdout.read(), "")
            finally:
                if server.poll() is None:
                    server.kill()
                server.stdout.close()
                os.close(main)


if __name__ == "__main__":
    unittest.main()
