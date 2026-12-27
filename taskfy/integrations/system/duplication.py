"""The image of a monitor straight from the graphics card, with the public Desktop Duplication of Windows (DXGI).

It takes a few milliseconds where the common copy takes tens, and says when nothing changed. Everything here is COM
called by hand: each number is the place of a function in the table of its interface, as in the headers of Windows.
Any refusal becomes an OSError, and then `screen.Grabber` does the work.
"""

from __future__ import annotations

import ctypes
import sys
import uuid
from contextlib import suppress
from ctypes import byref, c_int, c_long, c_uint, c_void_p, wintypes

import numpy as np

from taskfy.integrations.system.screen import SAME, Grabber, Monitor

_TIMEOUT = 0x887A0027
_BGRA = 87
_STAGING, _CPU_READ, _MAP_READ = 3, 0x20000, 1
_SDK = 7
_WAIT_MS = 30


class _Guid(ctypes.Structure):
    _fields_ = (("data", ctypes.c_ubyte * 16),)

    def __init__(self, text: str):
        super().__init__((ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le))


_FACTORY = _Guid("770aae78-f26f-4dba-a829-253c83d1b387")
_OUTPUT1 = _Guid("00cddea8-939b-4b83-a340-a685226666cc")
_TEXTURE = _Guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c")


class _OutputInfo(ctypes.Structure):
    _fields_ = (
        ("name", wintypes.WCHAR * 32), ("area", wintypes.RECT), ("attached", wintypes.BOOL), ("turned", c_int),
        ("monitor", c_void_p),
    )  # fmt: skip


class _Mode(ctypes.Structure):
    _fields_ = (
        ("width", c_uint), ("height", c_uint), ("rate", c_uint * 2), ("format", c_int), ("order", c_int), ("scaling", c_int),
    )  # fmt: skip


class _DuplicationInfo(ctypes.Structure):
    _fields_ = (("mode", _Mode), ("turned", c_int), ("in_memory", wintypes.BOOL))


class _Frame(ctypes.Structure):
    _fields_ = (
        ("presented", ctypes.c_longlong), ("mouse", ctypes.c_longlong), ("count", c_uint), ("joined", wintypes.BOOL),
        ("masked", wintypes.BOOL), ("x", c_int), ("y", c_int), ("visible", wintypes.BOOL), ("metadata", c_uint),
        ("shape", c_uint),
    )  # fmt: skip


class _TextureInfo(ctypes.Structure):
    _fields_ = (
        ("width", c_uint), ("height", c_uint), ("levels", c_uint), ("count", c_uint), ("format", c_int),
        ("samples", c_uint), ("quality", c_uint), ("usage", c_int), ("bind", c_uint), ("cpu", c_uint), ("misc", c_uint),
    )  # fmt: skip


class _Mapped(ctypes.Structure):
    _fields_ = (("place", c_void_p), ("line", c_uint), ("depth", c_uint))


class _Refused(OSError):
    def __init__(self, code: int):
        super().__init__(f"DXGI 0x{code:08X}")
        self.code = code


class _Thing:
    """One COM object, released once."""

    def __init__(self, place: c_void_p):
        self.place = place

    def call(self, number: int, types: tuple, *values, result=c_long):
        table = ctypes.cast(self.place, ctypes.POINTER(ctypes.POINTER(c_void_p))).contents
        return ctypes.WINFUNCTYPE(result, c_void_p, *types)(table[number])(self.place, *values)

    def must(self, number: int, types: tuple, *values) -> None:
        if code := self.call(number, types, *values) & 0xFFFFFFFF:
            raise _Refused(code)

    def give(self, number: int, types: tuple, *values) -> _Thing:
        """For the functions whose last argument receives another object."""
        found = c_void_p()
        self.must(number, (*types, c_void_p), *values, byref(found))
        return _Thing(found)

    def turn_into(self, kind: _Guid) -> _Thing:
        return self.give(0, (c_void_p,), byref(kind))

    def release(self) -> None:
        if self.place:
            self.call(2, (), result=c_uint)
            self.place = c_void_p()


def _find_output(monitor: Monitor) -> tuple[_Thing, _Thing]:
    """The graphics card and its exit where this monitor is."""
    dxgi = ctypes.WinDLL("dxgi")
    found = c_void_p()
    if code := dxgi.CreateDXGIFactory1(byref(_FACTORY), byref(found)) & 0xFFFFFFFF:
        raise _Refused(code)
    factory = _Thing(found)
    try:
        for card in range(8):
            try:
                adapter = factory.give(12, (c_uint,), card)
            except _Refused:
                break
            for exit_number in range(16):
                try:
                    output = adapter.give(7, (c_uint,), exit_number)
                except _Refused:
                    break
                info = _OutputInfo()
                output.must(7, (c_void_p,), byref(info))
                area = info.area
                # One that stands on its side comes lying down. The common copy already gives it right.
                if (area.left, area.top, area.right - area.left, area.bottom - area.top, info.turned) in (
                    (monitor.x, monitor.y, monitor.width, monitor.height, turned) for turned in (0, 1)
                ):
                    return adapter, output
                output.release()
            adapter.release()
    finally:
        factory.release()
    raise OSError("Nenhuma placa de vídeo mostra este monitor.")


class Duplicator:
    """The same as `screen.Grabber`, and `SAME` when nothing changed. Belongs to a single thread."""

    def __init__(self, monitor: Monitor):
        if sys.platform != "win32":
            raise OSError("Só no Windows.")
        self.monitor = monitor
        self._things: list[_Thing] = []
        self._duplication: _Thing | None = None
        self._image = np.zeros((monitor.height, monitor.width, 4), np.uint8)
        self._fresh = True
        try:
            self._open()
        except BaseException:
            self.close()
            raise

    def _keep(self, thing: _Thing) -> _Thing:
        self._things.append(thing)
        return thing

    def _open(self) -> None:
        adapter, output = _find_output(self.monitor)
        self._keep(adapter)
        self._keep(output)
        device, context = c_void_p(), c_void_p()
        create = ctypes.WinDLL("d3d11").D3D11CreateDevice
        create.argtypes = [c_void_p, c_int, c_void_p, c_uint, c_void_p, c_uint, c_uint, c_void_p, c_void_p, c_void_p]
        create.restype = c_long
        if code := create(adapter.place, 0, None, 0, None, 0, _SDK, byref(device), None, byref(context)) & 0xFFFFFFFF:
            raise _Refused(code)
        self._device, self._context = self._keep(_Thing(device)), self._keep(_Thing(context))
        self._output = self._keep(output.turn_into(_OUTPUT1))
        info = _TextureInfo(
            self.monitor.width, self.monitor.height, 1, 1, _BGRA, 1, 0, _STAGING, 0, _CPU_READ, 0
        )
        self._copy = self._keep(self._device.give(5, (c_void_p, c_void_p), byref(info), None))
        self._begin()

    def _begin(self) -> None:
        self._duplication = self._output.give(22, (c_void_p,), self._device.place)
        info = _DuplicationInfo()
        self._duplication.call(7, (c_void_p,), byref(info), result=None)
        mode = info.mode
        if (mode.width, mode.height, mode.format) != (self.monitor.width, self.monitor.height, _BGRA):
            raise OSError(f"A placa de vídeo entrega a tela em outro formato: {mode.width}x{mode.height}, {mode.format}.")
        self._fresh = True

    def grab(self):
        """Height x width x 4, reused by the next call, `SAME`, or None while Windows shows something else."""
        if self._duplication is None:
            try:
                self._begin()  # The resolution changed, a game took the whole screen, or the computer was locked.
            except OSError:
                self._drop()
                return None
        frame, found = _Frame(), c_void_p()
        code = self._duplication.call(
            8, (c_uint, c_void_p, c_void_p), _WAIT_MS, byref(frame), byref(found)
        ) & 0xFFFFFFFF
        if code == _TIMEOUT:
            return self._borrow() if self._fresh else SAME
        if code:
            self._drop()
            return None
        resource = _Thing(found)
        try:
            # Without a presentation only the mouse moved.
            if not frame.presented and not self._fresh:
                return SAME
            self._read(resource)
        finally:
            resource.release()
            self._duplication.call(14, ())
        # Cards begin with an empty image, without even the opacity that a black screen has.
        if not self._image[::32, ::32].any():
            return self._borrow()
        self._fresh = False
        return self._image

    def _borrow(self):
        """The common copy, once: the card only sends the next image when something moves on the screen."""
        grabber = Grabber(self.monitor)
        try:
            image = grabber.grab()
            if image is None:
                return None
            np.copyto(self._image, image)
        finally:
            grabber.close()
        self._fresh = False
        return self._image

    def _read(self, resource: _Thing) -> None:
        texture = resource.turn_into(_TEXTURE)
        try:
            self._context.call(47, (c_void_p, c_void_p), self._copy.place, texture.place, result=None)
        finally:
            texture.release()
        mapped = _Mapped()
        self._context.must(14, (c_void_p, c_uint, c_int, c_uint, c_void_p), self._copy.place, 0, _MAP_READ, 0, byref(mapped))
        try:
            height, width = self._image.shape[:2]
            data = (ctypes.c_ubyte * (mapped.line * height)).from_address(mapped.place)
            lines = np.frombuffer(data, np.uint8).reshape(height, mapped.line)
            np.copyto(self._image, lines[:, : width * 4].reshape(height, width, 4))
        finally:
            self._context.call(15, (c_void_p, c_uint), self._copy.place, 0, result=None)

    def _drop(self) -> None:
        if self._duplication:
            self._duplication.release()
            self._duplication = None

    def close(self) -> None:
        with suppress(OSError):
            self._drop()
            while self._things:
                self._things.pop().release()
