import http.server
import json
import os
import threading
import unittest
from unittest.mock import patch

import pick
import trk_cards


class BridgeTest(unittest.TestCase):
    def test_base_print_and_legacy_cache(self):
        name = "Lt. Cmdr. Geordi La Forge"
        with patch.object(trk_cards, "NAMES", [name]):
            details = trk_cards.build([{"name": name, "number": "1706", "rarity": "mythic"},
                                       {"name": name, "number": "70", "rarity": "rare"}])
            self.assertEqual(details[name]["rarity"], "rare")
            with self.assertRaisesRegex(ValueError, "trk_cards.py"):
                trk_cards.check_rarities({name: {"type": "Creature"}})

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
                requests.append((self.path, self.headers.get("Authorization"), data))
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
                    details = {pick.NAMES[i]: {"rarity": rarity}
                               for i, rarity in [(7, "common"), (4, "rare"), (5, "uncommon")]}
                    state = pick.observation(2, [7, 4], {5: 2}, "青", details)
                    reply = pick.complete(f"http://127.0.0.1:{server.server_port}/v1/chat/completions",
                                          "test-model", state)
            finally:
                server.shutdown()
                thread.join()
        path, auth, body = requests[0]
        self.assertEqual((path, auth, body["model"]), ("/v1/chat/completions", "Bearer dummy", "test-model"))
        sent = json.loads(body["messages"][1]["content"])
        self.assertEqual([c["rarity"] for c in sent["pack"]], ["common", "rare"])
        self.assertEqual(sent["pool"][0]["rarity"], "uncommon")
        self.assertEqual(sent["pool"][0]["count"], 2)
        self.assertEqual(pick.validate(reply, [7, 4])["card_id"], 4)


if __name__ == "__main__":
    unittest.main()
