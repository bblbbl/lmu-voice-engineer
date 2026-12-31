"""Keyboard and controller input on Windows. Import only on Windows.

Everything here only reads state. Controllers are opened through DirectInput in
non-exclusive mode on purpose: SDL, and so pygame, takes them exclusively and
resets force feedback, which could break it in the game.
"""

import contextlib
import ctypes
import logging
import time
import uuid
from ctypes import wintypes

from .bindings import Binding, ControllerBinding, KeyboardBinding
from .devices import InputUnavailableError
from .keys import KEY_CODES

RECONNECT_SECONDS = 2.0
MAX_BUTTONS = 128

_log = logging.getLogger(__name__)

# Constants from dinput.h and winuser.h.
_DIRECTINPUT_VERSION = 0x0800
_DI8DEVCLASS_GAMECTRL = 4
_DIEDFL_ATTACHEDONLY = 1
_DIENUM_CONTINUE = 1
_DISCL_NONEXCLUSIVE = 2
_DISCL_BACKGROUND = 8
_DIDF_ABSAXIS = 1
_DIDFT_OPTIONAL_ANY_BUTTON = 0x80000000 | 0x00FFFF00 | 0x0000000C
_HWND_MESSAGE = -3


class _GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    @classmethod
    def parse(cls, text: str) -> "_GUID":
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)

    def __str__(self) -> str:
        return str(uuid.UUID(bytes_le=bytes(self.bytes)))


class _DeviceInstance(ctypes.Structure):  # DIDEVICEINSTANCEW
    _fields_ = [
        ("size", wintypes.DWORD),
        ("instance", _GUID),
        ("product", _GUID),
        ("type", wintypes.DWORD),
        ("instance_name", wintypes.WCHAR * wintypes.MAX_PATH),
        ("product_name", wintypes.WCHAR * wintypes.MAX_PATH),
        ("force_feedback_driver", _GUID),
        ("usage_page", wintypes.WORD),
        ("usage", wintypes.WORD),
    ]


class _ObjectFormat(ctypes.Structure):  # DIOBJECTDATAFORMAT
    _fields_ = [
        ("guid", ctypes.c_void_p),
        ("offset", wintypes.DWORD),
        ("type", wintypes.DWORD),
        ("flags", wintypes.DWORD),
    ]


class _DataFormat(ctypes.Structure):  # DIDATAFORMAT
    _fields_ = [
        ("size", wintypes.DWORD),
        ("object_size", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("data_size", wintypes.DWORD),
        ("object_count", wintypes.DWORD),
        ("objects", ctypes.POINTER(_ObjectFormat)),
    ]


# The state of a device is one byte per button; axes and hats are left out.
_ButtonState = ctypes.c_ubyte * MAX_BUTTONS
_BUTTON_OBJECTS = (_ObjectFormat * MAX_BUTTONS)(
    *(
        _ObjectFormat(None, offset, _DIDFT_OPTIONAL_ANY_BUTTON, 0)
        for offset in range(MAX_BUTTONS)
    )
)
_BUTTON_FORMAT = _DataFormat(
    ctypes.sizeof(_DataFormat),
    ctypes.sizeof(_ObjectFormat),
    _DIDF_ABSAXIS,
    ctypes.sizeof(_ButtonState),
    MAX_BUTTONS,
    _BUTTON_OBJECTS,
)

_EnumDevicesCallback = ctypes.WINFUNCTYPE(
    wintypes.BOOL, ctypes.POINTER(_DeviceInstance), ctypes.c_void_p
)


def _method(index: int, name: str, *argtypes):
    """A COM method by its position in the interface. Raises OSError on failure."""
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, *argtypes)(index, name)


_release = ctypes.WINFUNCTYPE(wintypes.ULONG)(2, "Release")
_create_device = _method(
    3,
    "CreateDevice",
    ctypes.POINTER(_GUID),
    ctypes.POINTER(ctypes.c_void_p),
    ctypes.c_void_p,
)
_enum_devices = _method(
    4,
    "EnumDevices",
    wintypes.DWORD,
    _EnumDevicesCallback,
    ctypes.c_void_p,
    wintypes.DWORD,
)
_acquire = _method(7, "Acquire")
_unacquire = _method(8, "Unacquire")
_get_device_state = _method(9, "GetDeviceState", wintypes.DWORD, ctypes.c_void_p)
_set_data_format = _method(11, "SetDataFormat", ctypes.POINTER(_DataFormat))
_set_cooperative_level = _method(
    13, "SetCooperativeLevel", wintypes.HWND, wintypes.DWORD
)
_poll = _method(25, "Poll")


class _Controller:
    def __init__(
        self, direct_input: ctypes.c_void_p, window: int, instance: _GUID
    ) -> None:
        self._device = ctypes.c_void_p()
        _create_device(
            direct_input, ctypes.byref(instance), ctypes.byref(self._device), None
        )
        try:
            _set_data_format(self._device, ctypes.byref(_BUTTON_FORMAT))
            _set_cooperative_level(
                self._device, window, _DISCL_NONEXCLUSIVE | _DISCL_BACKGROUND
            )
            _acquire(self._device)
        except OSError:
            self.close()
            raise

    def pressed_buttons(self) -> set[int]:
        """Raises OSError if the device is gone."""
        state = _ButtonState()
        try:
            self._read(state)
        except OSError:
            # Access can be lost while the device is still there.
            _acquire(self._device)
            self._read(state)
        return {number for number, value in enumerate(state, 1) if value & 0x80}

    def _read(self, state: ctypes.Array) -> None:
        _poll(self._device)
        _get_device_state(self._device, ctypes.sizeof(state), ctypes.byref(state))

    def close(self) -> None:
        with contextlib.suppress(OSError):
            _unacquire(self._device)
        _release(self._device)


class WindowsInputDevices:
    """Implements InputDevices. Use it on the thread that created it."""

    def __init__(self) -> None:
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self._user32.GetAsyncKeyState.restype = ctypes.c_short
        # Open controllers by product. None means that opening has failed.
        self._controllers: dict[str, _Controller | None] = {}
        self._retry_at: dict[str, float] = {}
        self._scanned = False
        self._names: dict[str, str] = {}
        self._window = self._create_window()
        try:
            self._direct_input = self._create_direct_input()
        except OSError as error:
            self._user32.DestroyWindow(self._window)
            raise InputUnavailableError(f"DirectInput failed: {error}") from error

    def is_pressed(self, binding: Binding) -> bool:
        if isinstance(binding, KeyboardBinding):
            return self._is_key_pressed(KEY_CODES[binding.key])
        return binding.button in self._pressed_buttons(binding.product)

    def all_pressed(self) -> set[Binding]:
        if not self._scanned:
            self._scanned = True
            for device in self._attached():
                self._names[str(device.product)] = device.product_name
        pressed: set[Binding] = {
            KeyboardBinding(key)
            for key, code in KEY_CODES.items()
            if self._is_key_pressed(code)
        }
        for product, name in self._names.items():
            for button in self._pressed_buttons(product):
                pressed.add(ControllerBinding(product, button, name))
        return pressed

    def close(self) -> None:
        for controller in self._controllers.values():
            if controller is not None:
                controller.close()
        self._controllers.clear()
        _release(self._direct_input)
        self._user32.DestroyWindow(self._window)

    def _is_key_pressed(self, code: int) -> bool:
        return bool(self._user32.GetAsyncKeyState(code) & 0x8000)

    def _pressed_buttons(self, product: str) -> set[int]:
        controller = self._controllers.get(product)
        if controller is None:
            # Looking for devices is slow, so do not do it on every call.
            if time.monotonic() < self._retry_at.get(product, 0.0):
                return set()
            self._retry_at[product] = time.monotonic() + RECONNECT_SECONDS
            controller = self._open_controller(product)
            self._controllers[product] = controller
            if controller is None:
                return set()
        try:
            return controller.pressed_buttons()
        except OSError as error:
            _log.warning("Lost controller %s: %s", product, error)
            controller.close()
            self._controllers[product] = None
            return set()

    def _open_controller(self, product: str) -> _Controller | None:
        try:
            for device in self._attached():
                if str(device.product) == product:
                    controller = _Controller(
                        self._direct_input, self._window, device.instance
                    )
                    _log.info("Opened controller %s", device.product_name)
                    return controller
        except OSError as error:
            _log.warning("Cannot open controller %s: %s", product, error)
        return None

    def _attached(self) -> list[_DeviceInstance]:
        found: list[_DeviceInstance] = []

        def collect(device, _context):
            # The structure is valid only during the call.
            found.append(_DeviceInstance.from_buffer_copy(device.contents))
            return _DIENUM_CONTINUE

        _enum_devices(
            self._direct_input,
            _DI8DEVCLASS_GAMECTRL,
            _EnumDevicesCallback(collect),
            None,
            _DIEDFL_ATTACHEDONLY,
        )
        return found

    def _create_window(self) -> int:
        # DirectInput wants a window of this process. A message-only window is
        # never shown and gets no broadcasts, so it needs no message loop.
        create = self._user32.CreateWindowExW
        create.restype = wintypes.HWND
        create.argtypes = [
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            wintypes.HMENU,
            wintypes.HINSTANCE,
            wintypes.LPVOID,
        ]
        self._user32.DestroyWindow.argtypes = [wintypes.HWND]
        window = create(
            0, "STATIC", None, 0, 0, 0, 0, 0, _HWND_MESSAGE, None, None, None
        )
        if not window:
            error = ctypes.WinError(ctypes.get_last_error())
            raise InputUnavailableError(f"Cannot create a window: {error}")
        return window

    def _create_direct_input(self) -> ctypes.c_void_p:
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        create = ctypes.WinDLL("dinput8").DirectInput8Create
        create.restype = ctypes.HRESULT
        create.argtypes = [
            wintypes.HINSTANCE,
            wintypes.DWORD,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_void_p,
        ]
        direct_input = ctypes.c_void_p()
        create(
            kernel32.GetModuleHandleW(None),
            _DIRECTINPUT_VERSION,
            _GUID.parse("bf798031-483a-4da2-aa99-5d64ed369700"),
            ctypes.byref(direct_input),
            None,
        )
        return direct_input
