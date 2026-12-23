"""See-through windows for Leo's capsule and the wake-up light on Windows.

Each one is a borderless window drawn from an array of pixels with their own transparency. It floats above every app, never
takes the keyboard, and shows no button in the taskbar.
"""
import ctypes
import tkinter as tk
from ctypes import wintypes
import numpy as np

TOOL, LAYERED, NO_ACTIVATE, TOPMOST, THROUGH = 0x80, 0x80000, 0x8000000, 0x8, 0x20


class Blend(ctypes.Structure):
    _fields_ = [(name, ctypes.c_byte) for name in ('operation', 'flags', 'alpha', 'format')]


class Header(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('width', wintypes.LONG), ('height', wintypes.LONG), ('planes', wintypes.WORD), ('bits', wintypes.WORD),
                *((name, wintypes.DWORD) for name in ('compression', 'bytes', 'across', 'down', 'used', 'important'))]


def rgb(shade):
    return np.array([int(shade[n:n+2], 16) / 255 for n in (1, 3, 5)], 'float32')


def calm():
    """True when the person turned animations off in Windows."""
    moving = wintypes.BOOL(True)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(moving), 0)
    return not moving.value


def bytes_of(pixels):
    return pixels if pixels.dtype == np.uint8 else (np.minimum(pixels, 1) * 255 + 0.5).astype('uint8')


class Layer:
    def __init__(self, root, through=True):
        self.window = window = tk.Toplevel(root)
        window.withdraw()
        window.overrideredirect(True)
        window.geometry('1x1+0+0')
        window.update_idletasks()
        user = ctypes.windll.user32
        user.GetParent.restype = ctypes.c_void_p
        self.handle = ctypes.c_void_p(user.GetParent(ctypes.c_void_p(window.winfo_id())) or window.winfo_id())
        self.through = None
        self.shown = False
        self.ignore_mouse(through)

    def ignore_mouse(self, through):
        """Let clicks fall through to whatever is underneath."""
        if through == self.through:
            return
        self.through = through
        ctypes.windll.user32.SetWindowLongW(self.handle, -20, TOOL | LAYERED | NO_ACTIVATE | TOPMOST | (THROUGH if through else 0))

    def draw(self, pixels, x, y):
        """Show this picture here. `pixels` is height × width × (red, green, blue, alpha), 0 to 1, with the colours already dimmed by alpha."""
        height, width = pixels.shape[:2]
        data = bytes_of(pixels)[:, :, [2, 1, 0, 3]].tobytes()
        user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
        user.GetDC.restype = gdi.CreateCompatibleDC.restype = gdi.CreateDIBSection.restype = gdi.SelectObject.restype = ctypes.c_void_p
        screen = ctypes.c_void_p(user.GetDC(None))
        memory = ctypes.c_void_p(gdi.CreateCompatibleDC(screen))
        header, bits = Header(ctypes.sizeof(Header), width, -height, 1, 32), ctypes.c_void_p()
        bitmap = ctypes.c_void_p(gdi.CreateDIBSection(memory, ctypes.byref(header), 0, ctypes.byref(bits), None, 0))
        try:
            if not bits.value:
                return
            ctypes.memmove(bits, data, len(data))
            before = ctypes.c_void_p(gdi.SelectObject(memory, bitmap))
            user.UpdateLayeredWindow(self.handle, screen, ctypes.byref(wintypes.POINT(int(x), int(y))), ctypes.byref(wintypes.SIZE(width, height)),
                                     memory, ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(Blend(0, 0, -1, 1)), 2)
            gdi.SelectObject(memory, before)
        finally:
            gdi.DeleteObject(bitmap)
            gdi.DeleteDC(memory)
            user.ReleaseDC(None, screen)
        if not self.shown:
            self.shown = True
            user.ShowWindow(self.handle, 4)  # Without taking the keyboard.
        user.SetWindowPos(self.handle, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    def move(self, x, y):
        ctypes.windll.user32.SetWindowPos(self.handle, ctypes.c_void_p(-1), int(x), int(y), 0, 0, 0x0001 | 0x0010)

    def close(self):
        try:
            self.window.destroy()
        except tk.TclError:
            pass  # The app is closing.
