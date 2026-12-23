"""Colours, type and rounded widget styles for the dashboard. Tk only, no image files.

Rounded shapes are drawn pixel by pixel into small images. ttk then stretches each
image to the size of the widget, so buttons keep their normal keyboard behaviour.
"""
import math
import sys
import tkinter as tk
from tkinter import ttk

# An audio desk: pale enamel body, one dark meter window, amber signal.
BODY, RAIL, PANEL, FIELD = '#dde2e1', '#d0d7d6', '#f4f6f5', '#ffffff'
INK, MUTED, LINE = '#18202e', '#535d6d', '#c0c9c9'
WELL, WELL_KEY, WELL_TEXT, WELL_MUTED = '#16203a', '#2a3860', '#eef2fa', '#a9b5cf'
SIGNAL, SIGNAL_SOFT = '#f5b335', '#ffefc9'
ACTION, STOP, GOOD = '#2747c9', '#c23a2d', '#1f7a4d'

MAC = sys.platform == 'darwin'
CAPSULE = sys.platform in ('darwin', 'win32')  # Leo's capsule, the voices to choose from and interrupting it work on both.
# Bahnschrift, Segoe UI and Consolas are Windows fonts; macOS has its own equivalents.
DISPLAY, DISPLAY_BOLD = ('Helvetica Neue', 'Helvetica Neue Medium') if MAC else ('Bahnschrift', 'Bahnschrift SemiBold')
TEXT_FACE, MONO = ('Helvetica Neue', 'Menlo') if MAC else ('Segoe UI', 'Consolas')


def font(size, weight='normal', family=None):
    # Tk on macOS draws points at 72 dpi, so the same size looks smaller than on Windows.
    return (family or TEXT_FACE, size + 2 if MAC else size, weight)


def sharpen():
    """Ask Windows for real pixels. Call before creating the Tk window.

    Without this, text is blurry on scaled displays, and the click grid is measured in
    different units from the mouse.
    """
    if sys.platform != 'win32':
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('VoiceDesk.Dashboard')
    except (AttributeError, OSError):
        pass


def blend(low, high, amount):
    a, b = (tuple(int(c[i:i+2], 16) for i in (1, 3, 5)) for c in (low, high))
    return '#%02x%02x%02x' % tuple(round(x + (y-x)*amount) for x, y in zip(a, b))


def meter_height(level):
    """Loudness (RMS, 0 to 1) to a 0 to 1 bar height on a decibel scale, as ears hear it."""
    return 0.0 if level <= 0.001 else min(1.0, (20*math.log10(level) + 60) / 60)


class Theme:
    def __init__(self, root):
        self.root = root
        self.scale = max(1.0, root.winfo_fpixels('1i') / 96)
        self.images = []  # Tk drops images that Python no longer references.
        self.style = ttk.Style()
        self.style.theme_use('clam')
        self.build()

    def px(self, value):
        return round(value * self.scale)

    def rounded(self, fill, behind, radius=8, border=None, width=1, middle=12):
        """A rounded square with smooth edges, meant to be stretched from its middle."""
        r, line = self.px(radius), self.px(width) if border else 0
        size = 2*r + middle
        rows = []
        for y in range(size):
            row = []
            dy = max(r - y - 0.5, y + 0.5 - (size-r), 0)
            for x in range(size):
                dx = max(r - x - 0.5, x + 0.5 - (size-r), 0)
                inset = r - math.hypot(dx, dy) if dx and dy else min(x, y, size-1-x, size-1-y) + 0.5
                outer = max(0, min(1, inset + 0.5))
                inner = max(0, min(1, inset - line + 0.5))
                color = blend(border or fill, fill, inner)
                row.append(blend(behind, color, outer))
            rows.append('{' + ' '.join(row) + '}')
        image = tk.PhotoImage(master=self.root, width=size, height=size)
        image.put(' '.join(rows))
        self.images.append(image)
        return image

    def element(self, name, default, *states, radius=8, padding=0):
        edge = self.px(radius) + 1
        self.style.element_create(name, 'image', default, *states, border=edge, sticky='nsew',
                                  padding=padding, width=2*edge, height=2*edge)

    def button(self, name, behind, fill, text, hover, ring=ACTION, off=None, off_text=None,
               font=(TEXT_FACE, 10, 'bold'), padding=(16, 9), anchor='center'):
        off = off or blend(behind, fill, 0.35)
        self.element(name + '.face', self.rounded(fill, behind),
            ('disabled', self.rounded(off, behind)),
            ('focus', self.rounded(fill, behind, border=ring, width=2)),
            ('pressed', self.rounded(blend(fill, hover, 1.6) if fill == behind else hover, behind)),
            ('active', self.rounded(hover, behind)))
        self.style.layout(name, [(name + '.face', {'sticky': 'nsew', 'children': [
            ('Button.padding', {'sticky': 'nsew', 'children': [('Button.label', {'sticky': 'nsew'})]})]})])
        self.style.configure(name, background=behind, foreground=text, font=font, anchor=anchor,
                             padding=tuple(self.px(p) for p in padding))
        self.style.map(name, background=[('active', hover)],
                       foreground=[('disabled', off_text or blend(behind, text, 0.5))])

    def switch(self, on):
        """A small on/off switch used for checkboxes."""
        h, w, gap = self.px(18), self.px(34), self.px(8)
        r, knob = h/2, h/2 - self.px(3)
        track = ACTION if on else '#8a95a3'
        rows = []
        for y in range(h):
            row = []
            for x in range(w + gap):
                cx = min(max(x + 0.5, r), w - r)
                cover = max(0, min(1, r - math.hypot(x + 0.5 - cx, y + 0.5 - r) + 0.5))
                kx = w - r if on else r
                white = max(0, min(1, knob - math.hypot(x + 0.5 - kx, y + 0.5 - r) + 0.5))
                row.append(blend(blend(PANEL, track, cover), '#ffffff', white))
            rows.append('{' + ' '.join(row) + '}')
        image = tk.PhotoImage(master=self.root, width=w + gap, height=h)
        image.put(' '.join(rows))
        self.images.append(image)
        return image

    def chevron(self):
        """The arrow on dropdowns."""
        w, h, half = self.px(26), self.px(16), self.px(5)
        thick = 0.9 * self.scale
        rows = []
        for y in range(h):
            row = []
            for x in range(w):
                across = abs(x + 0.5 - w/2 + self.px(3))
                away = abs((y + 0.5 - h/2 - half/2) + across) / math.sqrt(2) if across <= half else 9
                row.append(blend(FIELD, INK, max(0, min(1, thick - away + 0.5))))
            rows.append('{' + ' '.join(row) + '}')
        image = tk.PhotoImage(master=self.root, width=w, height=h)
        image.put(' '.join(rows))
        self.images.append(image)
        return image

    def icon(self):
        """Window icon: five meter bars on the dark meter window."""
        size, rows = 32, []
        heights = [8, 16, 22, 12, 6]
        for y in range(size):
            row = []
            for x in range(size):
                slot, inside = divmod(x - 4, 5)
                bar = 0 <= slot < 5 and inside < 3 and abs(y + 0.5 - 16) < heights[slot]/2
                row.append(SIGNAL if bar else WELL)
            rows.append('{' + ' '.join(row) + '}')
        image = tk.PhotoImage(master=self.root, width=size, height=size)
        image.put(' '.join(rows))
        self.images.append(image)
        return image

    def build(self):
        s, px = self.style, self.px
        s.configure('.', font=(TEXT_FACE, 10), background=BODY, foreground=INK)

        for name, fill, behind in [('Panel.TFrame', PANEL, BODY), ('Well.TFrame', WELL, BODY),
                                   ('Ask.TFrame', SIGNAL_SOFT, BODY)]:
            edge = LINE if fill == PANEL else SIGNAL if fill == SIGNAL_SOFT else None
            self.element(name + '.face', self.rounded(fill, behind, 12, edge, middle=48), radius=12)
            s.layout(name, [(name + '.face', {'sticky': 'nsew'})])
            s.configure(name, background=fill)

        self.button('Primary.TButton', PANEL, ACTION, '#ffffff', '#1c36a3', ring=SIGNAL, off='#c9d0d6', off_text='#6b7683')
        self.button('BodyPrimary.TButton', BODY, ACTION, '#ffffff', '#1c36a3', ring=SIGNAL, off='#c3cbd0', off_text='#65707d')
        self.button('TButton', PANEL, '#e0e6e6', INK, '#ced7d8')
        self.button('Body.TButton', BODY, PANEL, INK, '#ffffff')
        self.button('Signal.TButton', WELL, SIGNAL, INK, '#ffc95f', ring='#ffffff', off='#4b4a45', off_text='#b9b3a3',
                    font=(TEXT_FACE, 11, 'bold'), padding=(20, 11))
        self.button('WellStop.TButton', WELL, STOP, '#ffffff', '#dc5143', ring='#ffffff',
                    font=(TEXT_FACE, 11, 'bold'), padding=(20, 11))
        self.button('Well.TButton', WELL, WELL_KEY, WELL_TEXT, '#394a7b', ring=SIGNAL, off_text='#7f8cab',
                    font=(TEXT_FACE, 11), padding=(20, 11))
        self.button('Ask.TButton', SIGNAL_SOFT, INK, '#ffffff', '#33405a', ring=ACTION)
        self.button('AskNo.TButton', SIGNAL_SOFT, '#f7dc9d', INK, '#f0cd7d')
        self.button('RailStop.TButton', RAIL, STOP, '#ffffff', '#a52e22', ring=INK)
        self.button('Rail.TButton', RAIL, '#bfc9c9', INK, '#b0bcbc', font=(TEXT_FACE, 9), padding=(12, 6))
        self.button('Nav.TButton', RAIL, RAIL, MUTED, '#c3cccc', font=(DISPLAY, 12), padding=(14, 10), anchor='w')
        self.button('NavOn.TButton', RAIL, PANEL, INK, PANEL, font=(DISPLAY_BOLD, 12), padding=(14, 10), anchor='w')
        self.button('Phrase.TButton', PANEL, PANEL, INK, '#dfe6f5', font=(TEXT_FACE, 10), padding=(10, 7), anchor='w')

        plain = self.rounded(FIELD, PANEL, 7, '#8d98a5')
        focus = self.rounded(FIELD, PANEL, 7, ACTION, 2)
        off = self.rounded('#e6eaea', PANEL, 7, LINE)
        self.element('Round.field', plain, ('disabled', off), ('focus', focus), radius=7, padding=px(2))
        inner = [('Entry.padding', {'sticky': 'nsew', 'children': [('Entry.textarea', {'sticky': 'nsew'})]})]
        s.layout('TEntry', [('Round.field', {'sticky': 'nsew', 'children': inner})])
        s.configure('TEntry', foreground=INK, fieldbackground=FIELD, insertcolor=INK, padding=px(7),
                    selectbackground=ACTION, selectforeground='#ffffff')
        s.element_create('Chevron.arrow', 'image', self.chevron(), sticky='')
        s.layout('TCombobox', [('Round.field', {'sticky': 'nsew', 'children': [
            ('Chevron.arrow', {'side': 'right', 'sticky': ''}),
            ('Combobox.padding', {'sticky': 'nsew', 'children': [('Combobox.textarea', {'sticky': 'nsew'})]})]})])
        s.configure('TCombobox', foreground=INK, fieldbackground=FIELD, background=FIELD,
                    borderwidth=0, relief='flat', padding=px(7),
                    selectbackground=FIELD, selectforeground=INK)
        s.map('TCombobox', fieldbackground=[('disabled', '#e6eaea'), ('readonly', FIELD)],
              foreground=[('disabled', MUTED)], background=[('disabled', '#e6eaea')],
              selectbackground=[('readonly', FIELD)], selectforeground=[('readonly', INK)])
        for option, value in [('background', FIELD), ('foreground', INK), ('selectBackground', ACTION),
                              ('selectForeground', '#ffffff'), ('font', (TEXT_FACE, 10)), ('relief', 'flat')]:
            self.root.option_add('*TCombobox*Listbox.' + option, value)

        s.element_create('Switch.knob', 'image', self.switch(False), ('selected', self.switch(True)), sticky='w')
        s.layout('TCheckbutton', [('Checkbutton.focus', {'sticky': 'nsew', 'children': [
            ('Checkbutton.padding', {'sticky': 'nsew', 'children': [
                ('Switch.knob', {'side': 'left'}), ('Checkbutton.label', {'side': 'left'})]})]})])
        s.configure('TCheckbutton', background=PANEL, foreground=INK, padding=px(4), focuscolor=ACTION)
        s.map('TCheckbutton', background=[('active', PANEL)])

        s.layout('Treeview', [('Treeview.treearea', {'sticky': 'nsew'})])
        s.configure('Treeview', background=PANEL, fieldbackground=PANEL, foreground=INK,
                    rowheight=px(38), borderwidth=0)
        s.configure('Treeview.Heading', background=PANEL, foreground=MUTED, relief='flat', borderwidth=0,
                    padding=(4, px(8)), font=(TEXT_FACE, 9, 'bold'))
        s.map('Treeview.Heading', background=[('active', PANEL)])
        s.map('Treeview', background=[('selected', ACTION)], foreground=[('selected', '#ffffff')])

        s.layout('Vertical.TScrollbar', [('Vertical.Scrollbar.trough', {'sticky': 'ns', 'children': [
            ('Vertical.Scrollbar.thumb', {'expand': '1', 'sticky': 'nsew'})]})])
        s.configure('Vertical.TScrollbar', background='#a3aeb3', troughcolor=BODY, bordercolor=BODY,
                    lightcolor='#a3aeb3', darkcolor='#a3aeb3', borderwidth=0, gripcount=0,
                    arrowsize=px(10), width=px(10))
        s.map('Vertical.TScrollbar', background=[('disabled', BODY), ('active', '#7f8b93')],
              lightcolor=[('disabled', BODY)], darkcolor=[('disabled', BODY)])
        s.configure('Panel.Vertical.TScrollbar', troughcolor=PANEL, bordercolor=PANEL)
        s.map('Panel.Vertical.TScrollbar', background=[('disabled', PANEL), ('active', '#7f8b93')],
              lightcolor=[('disabled', PANEL)], darkcolor=[('disabled', PANEL)])
