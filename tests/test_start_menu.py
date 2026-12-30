import json
import os
import pty
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


class StartMenu(unittest.TestCase):
    def test_bare_command_shows_menu_on_a_terminal_and_json_elsewhere(self):
        with TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home)
            main, other = pty.openpty()
            try:
                subprocess.run([str(ROOT / "agentc")], cwd=home, env=env, stdin=other,
                               stdout=other, stderr=other, check=True, timeout=60)
                os.close(other)
                other = None
                chunks = []
                while True:
                    try:
                        data = os.read(main, 4096)
                    except OSError:
                        break
                    if not data:
                        break
                    chunks.append(data)
                shown = b"".join(chunks).decode()
            finally:
                os.close(main)
                if other is not None:
                    os.close(other)
            self.assertIn("./agentc studio", shown)
            self.assertIn("./agentc doctor", shown)
            piped = subprocess.run([str(ROOT / "agentc")], cwd=home, env=env,
                                   stdin=subprocess.DEVNULL, capture_output=True,
                                   text=True, check=True, timeout=60)
            self.assertIn("questions", json.loads(piped.stdout))


if __name__ == "__main__":
    unittest.main()
