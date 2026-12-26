"""Talk to a USB HID device with Windows' own functions, so nothing needs to be installed.

Only what deck.py needs: find a device by its ids and usage page, open it for ourselves alone, read and write reports."""
import ctypes as c
import sys
from ctypes import wintypes as w

IO_PENDING, WAIT_OK = 997, 0


class NotFound(OSError):
    """The device isn't plugged in."""


class InUse(OSError):
    """Another program has the device open."""


class _Guid(c.Structure):
    _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", c.c_ubyte * 8)]


class _Interface(c.Structure):
    _fields_ = [("size", w.DWORD), ("guid", _Guid), ("flags", w.DWORD), ("reserved", c.c_void_p)]


class _Caps(c.Structure):
    _fields_ = [("usage", w.USHORT), ("page", w.USHORT), ("input", w.USHORT), ("output", w.USHORT), ("feature", w.USHORT),
                ("rest", w.USHORT * 27)]


class _Overlapped(c.Structure):
    _fields_ = [("internal", c.c_void_p), ("high", c.c_void_p), ("offset", w.DWORD), ("offset_high", w.DWORD), ("event", w.HANDLE)]


if sys.platform == "win32":
    _hid, _setup, _k32 = c.WinDLL("hid"), c.WinDLL("setupapi"), c.WinDLL("kernel32", use_last_error=True)
    _p = c.c_void_p
    _setup.SetupDiGetClassDevsW.restype = _p
    _setup.SetupDiGetClassDevsW.argtypes = [_p, c.c_wchar_p, _p, w.DWORD]
    _setup.SetupDiEnumDeviceInterfaces.argtypes = [_p, _p, _p, w.DWORD, _p]
    _setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [_p, _p, _p, w.DWORD, _p, _p]
    _setup.SetupDiDestroyDeviceInfoList.argtypes = [_p]
    _k32.CreateFileW.restype = _p
    _k32.CreateFileW.argtypes = [c.c_wchar_p, w.DWORD, w.DWORD, _p, w.DWORD, w.DWORD, _p]
    _k32.CreateEventW.restype = w.HANDLE
    _k32.CreateEventW.argtypes = [_p, w.BOOL, w.BOOL, c.c_wchar_p]
    for _f in (_k32.ReadFile, _k32.WriteFile):
        _f.argtypes = [_p, _p, w.DWORD, _p, _p]
    _k32.GetOverlappedResult.argtypes = [_p, _p, _p, w.BOOL]
    _k32.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    _k32.CancelIoEx.argtypes = [_p, _p]
    _k32.CloseHandle.argtypes = [_p]
    for _name in ("HidD_GetPreparsedData", "HidP_GetCaps"):
        getattr(_hid, _name).argtypes = [_p, _p]
    _hid.HidD_FreePreparsedData.argtypes = [_p]
INVALID = c.c_void_p(-1).value


def _paths():
    """The path of every HID interface that is plugged in."""
    guid = _Guid()
    _hid.HidD_GetHidGuid(c.byref(guid))
    devices = _setup.SetupDiGetClassDevsW(c.byref(guid), None, None, 0x12)  # present, with an interface
    try:
        n = 0
        while True:
            item = _Interface(size=c.sizeof(_Interface))
            if not _setup.SetupDiEnumDeviceInterfaces(devices, None, c.byref(guid), n, c.byref(item)):
                return
            n += 1
            size = w.DWORD()
            _setup.SetupDiGetDeviceInterfaceDetailW(devices, c.byref(item), None, 0, c.byref(size), None)
            detail = c.create_string_buffer(size.value)
            c.cast(detail, c.POINTER(w.DWORD))[0] = 8 if c.sizeof(c.c_void_p) == 8 else 6  # the size Windows expects here
            if _setup.SetupDiGetDeviceInterfaceDetailW(devices, c.byref(item), detail, size, None, None):
                yield c.wstring_at(c.addressof(detail) + 4)
    finally:
        _setup.SetupDiDestroyDeviceInfoList(devices)


def _caps(path):
    handle = _k32.CreateFileW(path, 0, 3, None, 3, 0, None)  # no access: enough to ask questions, even if it's in use
    if handle == INVALID:
        return None
    data, caps = c.c_void_p(), _Caps()
    try:
        if not _hid.HidD_GetPreparsedData(handle, c.byref(data)):
            return None
        _hid.HidP_GetCaps(data, c.byref(caps))
        _hid.HidD_FreePreparsedData(data)
        return caps
    finally:
        _k32.CloseHandle(handle)


def open_first(ids, usage_page):
    """Open the first device whose (vendor, product) is in `ids`. Returns (ids it has, Device)."""
    if sys.platform != "win32":
        raise NotFound("only Windows is supported")
    for path in _paths():
        for vendor, product in ids:
            if f"vid_{vendor:04x}&pid_{product:04x}" in path.lower():
                caps = _caps(path)
                if caps and caps.page == usage_page:
                    return (vendor, product), Device(path, caps.input, caps.output)
    raise NotFound("not plugged in")


class Device:
    def __init__(self, path, input_size, output_size):
        self.input_size, self.output_size = input_size, output_size
        # Not shared: two programs drawing on one deck would only disturb each other
        self._handle = _k32.CreateFileW(path, 0xC0000000, 0, None, 3, 0x40000000, None)
        if self._handle == INVALID:
            code = c.get_last_error()
            self._handle = None
            raise InUse("another program is using it") if code in (5, 32) else c.WinError(code)

    def _do(self, function, buffer, size, timeout_ms):
        """One read or write. Returns the number of bytes, or None if it took too long."""
        if not self._handle:
            raise OSError("closed")
        job, done = _Overlapped(event=_k32.CreateEventW(None, True, False, None)), w.DWORD()
        try:
            if not function(self._handle, buffer, size, None, c.byref(job)) and c.get_last_error() != IO_PENDING:
                raise c.WinError(c.get_last_error())
            if _k32.WaitForSingleObject(job.event, timeout_ms) != WAIT_OK:
                _k32.CancelIoEx(self._handle, c.byref(job))
                # It may have finished just now, and until this returns Windows may still write into our buffer
                return done.value if _k32.GetOverlappedResult(self._handle, c.byref(job), c.byref(done), True) else None
            if not _k32.GetOverlappedResult(self._handle, c.byref(job), c.byref(done), False):
                raise c.WinError(c.get_last_error())
            return done.value
        finally:
            _k32.CloseHandle(job.event)

    def write(self, payload):
        """Send one report. `payload` is what comes after the report number, padded with zeros."""
        data = (b"\0" + payload).ljust(self.output_size, b"\0")
        if self._do(_k32.WriteFile, c.create_string_buffer(data, len(data)), len(data), 2000) is None:
            raise OSError("the deck doesn't answer")

    def read(self, timeout_ms):
        """One report, or None if none came."""
        buffer = c.create_string_buffer(self.input_size)
        size = self._do(_k32.ReadFile, buffer, self.input_size, timeout_ms)
        return None if size is None else buffer.raw[:size]

    def cancel(self):
        """End a read() that is waiting in another thread."""
        if self._handle:
            _k32.CancelIoEx(self._handle, None)

    def close(self):
        handle, self._handle = self._handle, None
        if handle:
            _k32.CloseHandle(handle)
