"""The Windows side of writing live: the words appear in the owner's app while the AI is still thinking of them.

Text goes in through the messages Windows' own text boxes understand (Notepad, WordPad and many others), so there are no key
presses and the clipboard is left alone. It keeps going when the owner switches to another app. Apps that draw their own text
boxes, such as browsers and Word, get the finished text pasted at the end, as writer.py does.
"""
import ctypes
import time
from ctypes import wintypes
import computer
import mac_screen
import screen as screens
from mac_screen import size

# Kinds of text box that take these messages. 'Edit' counts a new line as two letters, the others as one.
BOXES = {'RichEditD2DPT', 'RICHEDIT50W', 'RICHEDIT60W', 'RichEdit20W', 'Edit'}
GET_SELECTION, SELECT, REPLACE, UNDO, GET_TEXT, GET_LENGTH = 0xB0, 0xB1, 0xC2, 0xC7, 0xD, 0xE


def send(handle, message, first=0, second=0):
    """Ask another app's text box something. Gives up after three seconds when that app hangs."""
    api = ctypes.windll.user32.SendMessageTimeoutW
    api.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    answer = ctypes.c_size_t()
    if not api(handle, message, first, second, 2, 3000, ctypes.byref(answer)):
        raise ValueError('That app didn’t answer.')
    return answer.value


def class_of(handle):
    name = ctypes.create_unicode_buffer(64)
    ctypes.windll.user32.GetClassNameW(ctypes.c_void_p(handle), name, 64)
    return name.value


class GuiThread(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('flags', wintypes.DWORD), *((name, wintypes.HWND) for name in ('active', 'focus', 'capture', 'menu', 'moving', 'caret')), ('box', wintypes.RECT)]


def focused_box(handle):
    """The text box with the cursor in this window, when it is one that takes messages, or 0."""
    user, info = ctypes.windll.user32, GuiThread(size=ctypes.sizeof(GuiThread))
    thread = user.GetWindowThreadProcessId(ctypes.c_void_p(handle), None)
    if not user.GetGUIThreadInfo(thread, ctypes.byref(info)) or not info.focus:
        return 0
    return info.focus if class_of(info.focus) in BOXES else 0


class TextBox:
    """One text box in another app. Places in the text are counted the way mac_screen.TextBox does: a new line is one letter."""
    def __init__(self, handle):
        self.handle, self.pairs = handle, class_of(handle) == 'Edit'

    def raw(self):
        length = send(self.handle, GET_LENGTH)
        text = ctypes.create_unicode_buffer(length + 2)
        send(self.handle, GET_TEXT, length + 1, ctypes.addressof(text))
        return text.value

    def text(self):
        return self.raw().replace('\r\n', '\n').replace('\r', '\n')

    def length(self):
        return size(self.text())

    def there(self, place):
        """Our place in the text, as this box counts it."""
        return place + self.text().encode('utf-16-le')[:place*2].decode('utf-16-le', 'ignore').count('\n') if self.pairs else place

    def selection(self):
        start, end = wintypes.DWORD(), wintypes.DWORD()
        send(self.handle, GET_SELECTION, ctypes.addressof(start), ctypes.addressof(end))
        start, end = start.value, end.value
        if self.pairs:
            before = self.raw().encode('utf-16-le')
            start, end = (place - before[:place*2].decode('utf-16-le', 'ignore').count('\n') for place in (start, end))
        return start, end - start

    def choose(self, start, length):
        send(self.handle, SELECT, self.there(start), self.there(start + length))
        return True

    def replace(self, start, length, text):
        self.choose(start, length)
        new = ctypes.create_unicode_buffer(text.replace('\n', '\r\n' if self.pairs else '\r'))
        send(self.handle, REPLACE, 1, ctypes.addressof(new))  # 1: it can be undone.
        return True


def escape_pressed():
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000)


class Live(mac_screen.Live):
    """Adds the words as they are written, with the same care as on a Mac: it stops when the text changes in any other way."""
    def open(self, target, page):
        import writer
        try:
            screens.start_thread()
            box = None
            if not page and target and not self.desktop.is_ours(target) and computer.window_in_front(target):
                self.desktop.focus(target)
                box = wait_until(lambda: writer.writing_box(target), 0.8, 0.15)  # Windows reports the cursor a moment after switching.
            if page == 'window':  # They named the app, so write there or not at all.
                self.desktop.focus(target)
                box = wait_until(lambda: writer.writing_box(target), 6, 0.3)
                if not box:
                    raise ValueError('I couldn’t find a place to write in that app.')
            self.pid = target
            if not box:
                import win_notes
                self.pid = win_notes.new_page(self.desktop, self.stop)
            handle = wait_until(lambda: focused_box(self.pid), 0.5)
            if handle:
                found = TextBox(handle)
                self.start, self.selected = found.selection()
                self.expected = found.length()
                self.box = found  # Last, because the writing thread starts using it now.
        except Exception as exc:
            self.error = exc

    def watch_escape(self):
        while not self.finished.wait(0.03):
            if escape_pressed() and (self.desktop.foreground() == self.pid or self.desktop.is_ours(self.desktop.foreground())):
                self.stop.set()

    def put(self, old, new):
        # Notepad shows every tab in the same box, so check that our words are still where they were put.
        if self.written:
            text = self.box.text().encode('utf-16-le')[self.start*2:(self.start + size(self.written))*2].decode('utf-16-le', 'ignore')
            if text != self.written:
                self.interrupted = True
                return False
        return super().put(old, new)

    def finish(self, text):
        import writer
        self.opening.join()
        if self.error or self.stop.is_set() or self.box:
            try:
                left = super().finish(text)
            except ValueError:
                if self.error or not self.box:
                    raise
                return text[len(self.written):]  # The app closed or hangs.
            if self.box or self.stop.is_set():
                return left
        try:  # This app doesn't take text live.
            if self.desktop.foreground() != self.pid:
                return text
            box = writer.writing_box(self.pid)
            return writer.type_in(self.desktop, self.pid, box, text, self.stop) if box else text
        finally:
            self.finished.set()


def wait_until(check, seconds=2.0, step=0.05):
    deadline = time.monotonic() + seconds
    while True:
        found = check()
        if found or time.monotonic() > deadline:
            return found
        time.sleep(step)
