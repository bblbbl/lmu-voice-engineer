"""Read-only access to named shared memory. Import only on Windows."""

import ctypes
from ctypes import wintypes

_FILE_MAP_READ = 0x0004
_ERROR_FILE_NOT_FOUND = 2

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
_kernel32.OpenFileMappingW.restype = wintypes.HANDLE
_kernel32.MapViewOfFile.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_size_t,
]
_kernel32.MapViewOfFile.restype = ctypes.c_void_p
_kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def read_shared_memory(name: str, size: int) -> bytes | None:
    """Copy the memory, or return None if nobody has created it.

    It is opened for every read: holding it open would keep stale data alive
    after the game has closed. Raises OSError if it cannot be read, for example
    because it is smaller than `size`.
    """
    handle = _kernel32.OpenFileMappingW(_FILE_MAP_READ, False, name)
    if not handle:
        error = ctypes.get_last_error()
        if error == _ERROR_FILE_NOT_FOUND:
            return None
        raise ctypes.WinError(error)
    try:
        view = _kernel32.MapViewOfFile(handle, _FILE_MAP_READ, 0, 0, size)
        if not view:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.string_at(view, size)
        finally:
            _kernel32.UnmapViewOfFile(view)
    finally:
        _kernel32.CloseHandle(handle)
