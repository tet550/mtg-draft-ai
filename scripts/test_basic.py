"""Minimal checks for the LLM bridge and the offline judge replay."""
import http.server
import json
import os
import subprocess
import threading
import unittest
from unittest.mock import patch

import judge
import pick
from trk_cards import CACHE, ROOT

BINARY = ROOT / 'target/release' / ('draft-cli.exe' if os.name == 'nt' else 'draft-cli')


class PickTest(unittest.TestCase):
    def test_validation(self):
        for bad in (True, 1.0, "1", 2, None):
            with self.assertRaises(ValueError):
                pick.validate(dict(card_id=bad, reason="ok", plan="ok"), [1])
        with self.assertRaises(ValueError):
            pick.validate(dict(card_id=1, reason=" ", plan="ok"), [1])

    def test_http(self):
        requests = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.headers.get("Authorization"), data))
                state = json.loads(data["messages"][1]["content"])
                result = dict(card_id=state["pack"][-1]["id"], reason="test", plan="青")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({"choices": [{"message": {
                    "content": json.dumps(result)}}]}).encode())

        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ, DRAFT_API_KEY="dummy"):
                    state = pick.observation(2, [7, 4], {5: 2}, "青", {})
                    reply = pick.complete(f"http://127.0.0.1:{server.server_port}/v1/chat/completions",
                                          "test-model", state)
            finally:
                server.shutdown()
                thread.join()
        auth, body = requests[0]
        self.assertEqual((auth, body["model"]), ("Bearer dummy", "test-model"))
        self.assertEqual(pick.validate(reply, [7, 4])["card_id"], 4)


@unittest.skipUnless(CACHE.exists() and BINARY.exists(), 'Needs trk_cards.py cache and a release build')
class JudgeTest(unittest.TestCase):
    def test_offline_replay(self):
        decks = subprocess.run([BINARY, 'trk-deck', '42', '0'], capture_output=True, text=True, check=True)
        examples = ROOT / 'examples'
        proc = subprocess.run(['python3', ROOT / 'scripts/judge.py', '--trials', '2000',
                               '--plans', examples / 'trk42-plans.json',
                               '--reports', examples / 'trk42-reports.json'],
                              input=decks.stdout, capture_output=True, text=True, check=True)
        result = json.loads(proc.stdout)
        self.assertIn(result['verdict'], ('A', 'B', 'tie', 'unknown', 'inconsistent'))
        self.assertEqual(result['curve_gate']['status'], 'pass')
        with self.assertRaises(ValueError):
            judge.parse_deck('39 Island')


if __name__ == "__main__":
    unittest.main()
