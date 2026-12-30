import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from voice_engineer.game.client import (
    Client,
    GameResponseError,
    GameUnavailableError,
)

# Hand-written from the notes in CLAUDE.md, not recorded from a running game.
MENU = [
    {
        "name": "FUEL:",
        "currentSetting": 1,
        "settings": [{"text": "10L"}, {"text": "11L"}],
        "unknownField": "é",
    }
]


class FakeGame(HTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.status = 200
        self.body = json.dumps(MENU).encode()
        self.release = threading.Event()
        self.release.set()
        self.requests = []


class Handler(BaseHTTPRequestHandler):
    def _handle(self):
        length = int(self.headers.get("Content-Length", 0))
        self.server.requests.append(
            (self.command, self.path, self.headers, self.rfile.read(length))
        )
        self.server.release.wait(5)
        try:
            self.send_response(self.server.status)
            self.end_headers()
            self.wfile.write(self.server.body)
        except ConnectionError:
            pass  # The client has timed out and gone away.

    do_GET = do_POST = _handle

    def log_message(self, *args):
        pass


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.game = FakeGame()
        thread = threading.Thread(target=self.game.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(self.game.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.game.shutdown)
        self.addCleanup(self.game.release.set)
        self.url = f"http://127.0.0.1:{self.game.server_port}"
        self.client = Client(self.url)

    def test_get_pit_menu(self):
        self.assertEqual(self.client.get_pit_menu(), MENU)
        method, path, _, _ = self.game.requests[0]
        self.assertEqual(
            (method, path), ("GET", "/rest/garage/PitMenu/receivePitMenu")
        )

    def test_set_pit_menu_sends_full_menu(self):
        self.game.body = b""
        self.client.set_pit_menu(MENU)
        method, path, headers, body = self.game.requests[0]
        self.assertEqual((method, path), ("POST", "/rest/garage/PitMenu/loadPitMenu"))
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(json.loads(body), MENU)

    def test_http_error(self):
        self.game.status = 500
        with self.assertRaises(GameResponseError):
            self.client.get_pit_menu()
        with self.assertRaises(GameResponseError):
            self.client.set_pit_menu(MENU)

    def test_unexpected_body(self):
        for body in (b"", b"<html>", b"\xff", b"null", b"{}", b"[1]"):
            with self.subTest(body=body):
                self.game.body = body
                with self.assertRaises(GameResponseError):
                    self.client.get_pit_menu()

    def test_timeout(self):
        self.game.release.clear()
        with self.assertRaises(GameUnavailableError):
            Client(self.url, timeout=0.05).get_pit_menu()


class GameClosedTest(unittest.TestCase):
    def test_connection_refused(self):
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            port = server.server_port
        with self.assertRaises(GameUnavailableError):
            Client(f"http://127.0.0.1:{port}").get_pit_menu()


if __name__ == "__main__":
    unittest.main()
