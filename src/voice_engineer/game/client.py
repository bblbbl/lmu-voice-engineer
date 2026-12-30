"""HTTP client for the local REST API of Le Mans Ultimate."""

import http.client
import json
import urllib.error
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "http://localhost:6397"
DEFAULT_TIMEOUT = 2.0

# Items are kept as raw dicts: the game expects the full list back, including
# any fields we do not know about.
PitMenu = list[dict[str, Any]]


class ClientError(Exception):
    """Base class for all errors raised by the client."""


class GameUnavailableError(ClientError):
    """The game did not answer: it is closed, restarting or not responding."""


class GameResponseError(ClientError):
    """The game answered with an HTTP error or unexpected data."""


class Client:
    """Stateless, so it keeps working after the game is restarted.

    Calls block for up to about `timeout` seconds per network operation. Do not
    call them from the input or audio threads.
    """

    def __init__(
        self, base_url: str = DEFAULT_BASE_URL, timeout: float = DEFAULT_TIMEOUT
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        # Ignore system proxy settings: the API is always local.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get_pit_menu(self) -> PitMenu:
        body = self._request("GET", "/rest/garage/PitMenu/receivePitMenu")
        try:
            menu = json.loads(body)
        except ValueError as error:
            raise GameResponseError("Pit menu is not valid JSON") from error
        if not isinstance(menu, list) or not all(isinstance(i, dict) for i in menu):
            raise GameResponseError("Pit menu is not a list of items")
        return menu

    def set_pit_menu(self, menu: PitMenu) -> None:
        """Send the full pit menu to the game.

        Success only means the game accepted the request, and after an error the
        change may still have been applied. Call `get_pit_menu` to learn the
        actual values.
        """
        self._request("POST", "/rest/garage/PitMenu/loadPitMenu", menu)

    def _request(self, method: str, path: str, payload: Any = None) -> bytes:
        request = urllib.request.Request(self._base_url + path, method=method)
        if payload is not None:
            request.data = json.dumps(payload).encode()
            request.add_header("Content-Type", "application/json")
        try:
            with self._opener.open(request, timeout=self._timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            error.close()
            raise GameResponseError(f"{method} {path}: HTTP {error.code}") from error
        except (OSError, http.client.HTTPException) as error:
            raise GameUnavailableError(f"{method} {path}: {error}") from error
