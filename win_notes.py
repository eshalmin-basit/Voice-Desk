"""Notes on Windows: Notepad by voice. Each tab is a note.

What people say is understood by mac_notes.py, so the same sentences work on both. The text is changed through the messages
Notepad's own text box takes, and its menus and buttons through UI Automation: no key presses, no clicks and no clipboard.
Notepad often has many tabs, some never saved, so every change first checks that the same tab is still showing. These commands
only ever come from the owner's own words, never from the AI. Clearing or deleting a note is prepared first, and only done after
a yes; a deleted note goes to the Recycle Bin, also when it had never been saved.
"""
import ctypes
import os
import re
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
import computer
import mac_notes
import screen as screens
import win_window as ui
from mac_notes import MENUS, STYLES, TEXT_MENUS, Reading, in_text, locate, phrase, with_gap
from mac_screen import size
from win_screen import BOXES, TextBox, class_of, focused_box, wait_until

TAB, LIST_ITEM, BUTTON, SCROLL = 50019, 50007, 50000, 10004
OPEN_BOX, DONE_BOX = '☐ ', '☑ '
# Where Notepad has each style: a button that is on or off, or a choice in one of its lists.
TOGGLES = {'Bold': 'Bold', 'Italic': 'Italic', 'Strikethrough': 'Strikethrough'}
CHOICES = {'Title': ('Headings', 'Title'), 'Heading': ('Headings', 'Heading'), 'Subheading': ('Headings', 'Subheading'), 'Body': ('Headings', 'Body'),
           'Bulleted List': ('Lists', 'Bulleted list'), 'Dashed List': ('Lists', 'Bulleted list'), 'Numbered List': ('Lists', 'Numbered list')}
NOT_HERE = 'Notepad can’t do {}. It can do bold, italic, strikethrough, titles, headings, lists and checklists.'
PLAIN_TEXT = {'.txt', '.md', '.text', '.log'}


@dataclass(frozen=True)
class NoteChange(mac_notes.NoteChange):
    """Clearing or deleting one exact note, waiting for a yes."""
    text: str = ''  # What it said when the question was asked.
    path: str = ''  # Its file, when it is a saved one.

    @property
    def detail(self):
        if self.action == 'clear':
            return 'Say “undo” straight afterwards to get it back.'
        return (f'The file in {computer.place(self.path)}' if self.path else 'It') + ' goes to the Recycle Bin, so you can restore it.'


def windows():
    return [window for window in computer.open_windows() if computer.program_of(window[0]) == 'notepad']


def is_notepad(handle):
    return bool(handle) and computer.program_of(handle) == 'notepad'


def closeness(asked, title):
    return computer.closeness(asked, re.sub(r'\.\w{2,4}$', '', title))


class Notes:
    def __init__(self, desktop, stop=None):
        self.desktop, self.stop, self.handle, self.folded = desktop, stop, 0, None

    def pause(self, seconds=0.05):
        time.sleep(seconds)
        computer.cancelled(self.stop)

    # -- getting there --

    def come_forward(self, target=None, must_run=False):
        """Bring Notepad to the front. For changes to the text, it must be the app the owner was in."""
        screens.start_thread()
        if target is not None and not is_notepad(target):
            raise ValueError('Click in your note first, so I change the right one.')
        open_now = windows()
        if not open_now:
            if must_run:
                raise ValueError('Notepad isn’t open.')
            self.desktop.open_app('notepad')
            open_now = wait_until(windows, 8, 0.2)
            if not open_now:
                raise ValueError('I couldn’t open Notepad.')
            self.pause(1.0)
        self.handle = target or open_now[0][0]
        computer.bring_forward(self.handle)
        if not wait_until(lambda: self.desktop.foreground() == self.handle, 2):
            raise ValueError('I couldn’t bring Notepad to the front.')
        if self.tabs() and self.current()[1] == (self.handle,):  # The open tab was scrolled out of sight.
            any(self.current()[1] != (self.handle,) for _ in self.sweep())

    # -- tabs --

    def tabs(self):
        """[(title, key, element)] for the tabs, from left to right. With many tabs, Notepad only lists those near the ones you see: see sweep().
        The Notepad of Windows 10 has none."""
        # The name ends in ". Modified." or ". Unmodified.", in the language of Windows.
        return [(re.sub(r'\.\s[^.\s]+\.$', '', name), ui.key_of(element), element) for _, name, element in ui.each(self.handle, TAB, everything=True)]

    def strip(self):
        """What scrolls the row of tabs, or None when they all fit."""
        from comtypes.gen import UIAutomationClient as api
        tabs = ui.each(self.handle, TAB, everything=True)
        found = screens.automation().RawViewWalker.GetParentElement(tabs[0][2]).GetCurrentPattern(SCROLL) if tabs else None
        scroll = found.QueryInterface(api.IUIAutomationScrollPattern) if found else None
        return scroll if scroll and scroll.CurrentHorizontallyScrollable else None

    def sweep(self):
        """The tabs in every part of the row, one part after another. The row scrolls along, and stays where the caller stops."""
        yield self.tabs()
        scroll = self.strip()
        if not scroll:
            return
        was, step = scroll.CurrentHorizontalScrollPercent, min(20, max(4, 3 * scroll.CurrentHorizontalViewSize))
        for place in range(int(100 // step) + 2):
            scroll.SetScrollPercent(min(100, place * step), -1)
            self.pause(0.12)
            yield self.tabs()
        scroll.SetScrollPercent(was, -1)

    def current(self):
        """The tab that is showing, as (title, key)."""
        for title, key, element in self.tabs():
            state = ui.pattern(element, ui.SELECT)
            if state and state.CurrentIsSelected:
                return title, key
        window = computer.window_in_front(self.handle)
        return re.sub(r'^\*| - [^-]*$', '', window[1]) if window else '', (self.handle,)

    def show(self, element, key):
        if self.current()[1] == key:
            return
        ui.pattern(element, ui.SELECT).Select()
        if not wait_until(lambda: self.current()[1] == key, 2):
            raise ValueError('That note didn’t open.')
        self.pause(0.25)

    def named(self, asked, only_one=False):
        """The tab with this name. Removing never guesses between two."""
        scored = [(closeness(asked, title), title, key, element) for title, key, element in self.tabs()]
        top = max((s[0] for s in scored), default=0)
        if top < 2 or not only_one and top < 3:  # Look in the rest of the row too.
            titles = {title for part in self.sweep() for title, _, _ in part}
            best = max(titles, key=lambda title: closeness(asked, title), default='')
            if closeness(asked, best) > top:
                part = next(part for part in self.sweep() if any(tab[0] == best for tab in part))
                top, scored = closeness(asked, best), [(closeness(asked, tab[0]), *tab) for tab in part]
        found = [s[1:] for s in scored if s[0] == top]
        if top < 2 or only_one and len(found) > 1:
            raise ValueError(f'{len(found)} notes are called something like “{asked}”. Open the right one, then say “delete this note”.' if top >= 2
                             else f'I couldn’t find an open note called “{asked}”.')
        return found[0]

    # -- the text --

    def box_handle(self):
        found = focused_box(self.handle)
        if found:
            return found
        inside = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def visit(child, _):
            if class_of(child) in BOXES and ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(child)):
                inside.append(child)
            return True
        ctypes.windll.user32.EnumChildWindows(ctypes.c_void_p(self.handle), visit, None)
        return inside[0] if inside else 0

    def open_text(self):
        """Read the note that is showing."""
        handle = wait_until(self.box_handle, 2)
        if not handle:
            raise ValueError('Open a note first. Say “new note”.')
        self.box = TextBox(handle)
        self.text = self.box.text()
        self.note = self.current()
        start, length = self.box.selection()
        self.selection = self.index(start), self.index(start + length)

    def index(self, units):
        """Windows counts an emoji as two letters; Python counts one."""
        return len(self.text.encode('utf-16-le')[:units*2].decode('utf-16-le', 'ignore'))

    def unchanged(self):
        """The same tab is still showing, with the same text in it."""
        return self.current()[1] == self.note[1] and self.box.text() == self.text

    def change(self, start, end, new, check=True):
        if check and not self.unchanged():
            raise ValueError('The note changed meanwhile, so I stopped.')
        self.box.replace(size(self.text[:start]), size(self.text[start:end]), new)
        self.text = self.text[:start] + new + self.text[end:]
        if not wait_until(lambda: self.box.text() == self.text, 1.5):
            raise ValueError('Notepad didn’t accept all of that change. Say “undo” if it looks wrong.')

    def select(self, start, end):
        self.box.choose(size(self.text[:start]), size(self.text[start:end]))
        self.pause(0.1)

    def back_to_text(self):
        """Put the keyboard back in the note after using a menu or a tab, so typing goes on where it was."""
        try:
            box = next((element for _, _, element in ui.each(self.handle, ui.DOCUMENT, ui.EDIT) if element.CurrentClassName in BOXES), None)
            if box is not None and not box.CurrentHasKeyboardFocus:
                box.SetFocus()
        except Exception:
            pass  # The note is done either way.

    # -- menus and styles --

    def menu(self, menu, *names):
        """Choose an item from a menu at the top."""
        top, items = ui.open_menu(self.handle, menu)
        item = next((item for item in items if item.name in names), None)
        if item is None or not item.element.CurrentIsEnabled:
            if top is not None:
                ui.close_menu(top)
            raise ValueError(f'I couldn’t find “{names[0]}” in Notepad’s menus.')
        ui.activate(item.element)
        self.pause(0.2)

    def button(self, name):
        """A button above the text. In a narrow window Notepad keeps them inside one called Formatting, or More options."""
        def find(*places):
            for place in places:
                try:
                    return next(element for _, title, element in ui.each(place, BUTTON) if title == name or title.startswith(name + ' ('))
                except Exception:  # Not there, or it has just closed.
                    continue
            return None
        found = find(self.handle, *computer.popups(self.handle))
        for more in ('Formatting', 'More options') if found is None and name != 'More options' else ():
            folded = next((element for _, title, element in ui.each(self.handle, BUTTON) if title == more), None)
            if folded is not None:
                self.folded = folded
                ui.activate(folded)
                found = wait_until(lambda: find(*computer.popups(self.handle)), 1.2)
                if found is not None:
                    return found
        return found

    def fold(self):
        """Close the popup that button() opened."""
        folded, self.folded = self.folded, None
        if folded is not None and computer.popups(self.handle):
            ui.activate(folded)
            self.pause(0.15)

    def style(self, title):
        """Give the selected text a style. True when Notepad had to turn its formatting on, which starts a new text box."""
        before = self.box_handle()
        if title in TOGGLES:
            button = self.button(TOGGLES[title])
            state = ui.pattern(button, ui.TOGGLE) if button is not None else None
            if state is None:
                raise ValueError('This Notepad can’t format text. Update it in the Microsoft Store.')
            if state.CurrentToggleState != 1:  # Saying "bold" twice must not take it away again.
                state.Toggle()
        else:
            place, choice = CHOICES[title]
            button = self.button(place)
            if button is None:
                raise ValueError('This Notepad can’t format text. Update it in the Microsoft Store.')
            ui.pattern(button, ui.EXPAND).Expand()
            item = wait_until(lambda: next((e for popup in computer.popups(self.handle) for _, name, e in ui.each(popup, LIST_ITEM) if name == choice), None), 1.5)
            if item is None:
                raise ValueError(f'I couldn’t find “{choice}” in Notepad.')
            ui.activate(item)
            self.pause(0.15)
            try:
                ui.pattern(button, ui.EXPAND).Collapse()
            except Exception:
                pass  # It closed by itself.
        self.fold()
        self.pause(0.3)
        return self.box_handle() != before


def new_page(desktop, stop=None):
    """An empty page: a new tab when Notepad is open, and otherwise Notepad itself. Gives its window."""
    import writer
    open_now = windows()
    if open_now:
        notes = Notes(desktop, stop)
        try:
            notes.come_forward()
            before = notes.current()[1]
            notes.menu('File', 'New tab')
            if wait_until(lambda: notes.current()[1] != before, 2):
                notes.pause(0.2)
                notes.open_text()
                if not notes.text:
                    return notes.handle
        except ValueError:
            computer.cancelled(stop)  # An older Notepad without tabs.
    return writer.new_note(desktop, stop or threading.Event())[0]


# ---- files ---------------------------------------------------------------

def places(desktop):
    found = []
    for name in ('Documents', 'Desktop', 'Downloads'):
        try:
            found.append(str(desktop.known_folder(name)))
        except (ValueError, OSError):
            pass
    return found


def saved_notes(desktop, stop=None):
    return [path for _, path, folder in computer.walk(places(desktop), True, stop, 6) if not folder and os.path.splitext(path)[1].lower() in PLAIN_TEXT]


def read_file(path, most=2_000_000):
    try:
        if os.path.getsize(path) > most:
            return None
        data = Path(path).read_bytes()
    except OSError:
        return None
    for coding in ('utf-8-sig', 'utf-16' if data[:2] in (b'\xff\xfe', b'\xfe\xff') else 'cp1252'):
        try:
            return data.decode(coding).replace('\r\n', '\n').replace('\r', '\n')
        except UnicodeError:
            continue
    return None


def file_of(desktop, title, text, stop=None):
    """The file behind a tab: one with exactly this name and exactly this text. '' when there isn't just one."""
    found = [path for _, path, folder in computer.search(title, 'file', stop, system=False)
             if os.path.basename(path).lower() == title.lower() and read_file(path) == text]
    return found[0] if len(found) == 1 else ''


def open_note(desktop, notes, asked, stop):
    title = ''
    for window in windows():
        notes.handle = window[0]
        try:
            title, key, element = notes.named(asked)
            break
        except ValueError:
            continue
    if title:
        computer.bring_forward(notes.handle)
    else:
        found = sorted(((computer.closeness(asked, Path(path).stem), computer.modified(path), path) for path in saved_notes(desktop, stop)), reverse=True)
        if not found or found[0][0] < 2:
            raise ValueError(f'I couldn’t find a note called “{asked}”.')
        path = found[0][2]
        subprocess.Popen([os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'notepad.exe'), path])
        return f'Opened “{Path(path).stem}”.'
    notes.show(element, key)
    return f'Opened “{title}”.'


def search_notes(desktop, notes, words, stop):
    """Names of the notes with these words in their name or text. Only the names are told."""
    if not words:
        return 'Cleared the search.'
    found = [title for part in notes.sweep() for title, _, _ in part if phrase(words).search(title)]
    for path in saved_notes(desktop, stop):
        if phrase(words).search(Path(path).stem) or phrase(words).search(read_file(path) or ''):
            found.append(Path(path).stem)
    found = list(dict.fromkeys(found))
    if not found:
        raise ValueError(f'I couldn’t find “{words}” in your open notes’ names or your saved notes.')
    more = f', and {len(found)-3} more' if len(found) > 3 else ''
    return f'I found “{words}” in {", ".join(found[:3])}{more}. Say “open note”, and its name.'


# ---- commands ------------------------------------------------------------

def line_at(text, place):
    start = text.rfind('\n', 0, place) + 1
    end = text.find('\n', place)
    return start, len(text) if end < 0 else end


def ticks(notes, name):
    """Checklists: Notepad has none, so they are little boxes in front of the lines."""
    text = notes.text
    if name == 'check':
        start, end = line_at(text, notes.selection[0])
        now = text[start:start+2]
        if now not in (OPEN_BOX, DONE_BOX):
            raise ValueError('This line isn’t part of a checklist. Say “make a checklist” first.')
        notes.change(start, start + 2, DONE_BOX if now == OPEN_BOX else OPEN_BOX)
    elif name == 'delete_checked':
        found = list(re.finditer(rf'(?m)^{DONE_BOX}.*(?:\n|$)', text))
        for match in reversed(found[-200:]):
            notes.change(match.start(), match.end(), '')
    else:
        old, new = (OPEN_BOX, DONE_BOX) if name == 'check_all' else (DONE_BOX, OPEN_BOX)
        for match in reversed(list(re.finditer(rf'(?m)^{old}', text))[-200:]):
            notes.change(match.start(), match.end(), new)
    return MENUS[name][2]


def menu_command(notes, name):
    if name in TEXT_MENUS:
        notes.open_text()
    if name in ('check', 'check_all', 'uncheck_all', 'delete_checked'):
        return ticks(notes, name)
    if name == 'divider':
        start, end = line_at(notes.text, notes.selection[0])
        notes.change(end, end, '\n' + '─' * 30 + '\n')
        notes.select(end + 32, end + 32)
        return MENUS[name][2]
    if name == 'table':
        table = notes.button('Table')
        if table is None:
            raise ValueError('This Notepad can’t make tables. Update it in the Microsoft Store.')
        ui.activate(table)
        return 'Notepad’s table menu is open. Choose Insert table, and its size.'
    if name == 'duplicate':
        notes.open_text()
        text = notes.text
        notes.handle = new_page(notes.desktop, notes.stop)
        notes.open_text()
        notes.change(0, 0, text)
        return MENUS[name][2]
    if name == 'stop_reading':
        return MENUS[name][2]
    raise ValueError({'pin': 'Notepad can’t pin notes.', 'unpin': 'Notepad can’t pin notes.'}.get(name, 'Notepad has no list of folders. Its tabs are at the top.'))


def run(desktop, value, target, stop=None):
    """Carry out one 'note_edit' command and return what was done."""
    notes = Notes(desktop, stop)
    result = carry_out(notes, desktop, value, target, stop)
    if not value.startswith(('quit', 'window', 'menu|table')):
        notes.back_to_text()
    return result


def carry_out(notes, desktop, value, target, stop):
    action, *rest = value.split('|')
    if action == 'new':
        screens.start_thread()
        notes.handle = new_page(desktop, stop)
        if rest[0]:
            notes.open_text()
            notes.change(0, 0, rest[0] + '\n')
            notes.select(len(notes.text), len(notes.text))
        return f'Started a new note called “{rest[0]}”.' if rest[0] else 'Started a new note.'
    if action in ('quit', 'window'):
        open_now = windows()
        if not open_now:
            raise ValueError('Notepad isn’t open.')
        front = target if is_notepad(target) else open_now[0][0]
        user = ctypes.windll.user32
        if action == 'quit' or rest[0] == 'close':  # A polite close: Notepad keeps its tabs, or asks to save.
            for handle in [window[0] for window in open_now] if action == 'quit' else [front]:
                user.PostMessageW(ctypes.c_void_p(handle), 0x0010, None, None)
            time.sleep(0.8)
            if any(window[0] == front for window in windows()):
                return 'Notepad is asking you something. Please answer it there.'
            return 'Closed Notepad.'
        user.ShowWindow(ctypes.c_void_p(front), 3 if rest[0] == 'maximize' else 6)
        return {'hide': 'Hid Notepad.', 'minimize': 'Minimized Notepad.'}.get(rest[0], 'Made Notepad bigger.')
    notes.come_forward(target if in_text(value) else None)
    if action == 'open':
        return open_note(desktop, notes, rest[0], stop)
    if action == 'search':
        return search_notes(desktop, notes, rest[0], stop)
    if action == 'step':
        tabs, here = notes.tabs(), notes.current()[1]
        place = next((n for n, tab in enumerate(tabs) if tab[1] == here), -1) + (1 if rest[0] == 'next' else -1)
        if not tabs or not 0 <= place < len(tabs):
            raise ValueError(f'There is no {rest[0]} note.')
        notes.show(tabs[place][2], tabs[place][1])
        return f'Opened “{tabs[place][0]}”.'
    if action == 'menu':
        return menu_command(notes, rest[0])

    notes.open_text()
    text = notes.text
    if action == 'cursor':
        place = {'start': 0, 'end': len(text), 'here': notes.selection[1]}[rest[0]]
        notes.select(place, place)
        return 'Moved to the ' + rest[0] + ' of the note.' if rest[0] != 'here' else 'Nothing is selected now.'
    if action == 'insert':
        notes.change(*notes.selection, '\n' if rest[0] == 'line' else '\n\n')
        return f'Started a new {rest[0]}.'
    if action == 'title':
        start, end = locate(text, notes.selection, 'title||') if text.strip() else (0, 0)
        notes.change(start, end, rest[0])
        return f'The title is now “{rest[0]}”.'
    if action == 'add_title':
        notes.change(0, 0, rest[0] + '\n')
        notes.select(0, len(rest[0]))
        try:
            restyle(notes, 'Title', 'title||')
        except ValueError:
            pass  # A Notepad without formatting still gets the words.
        notes.select(len(notes.text), len(notes.text))
        return f'Added the title “{rest[0]}”.'
    if action == 'replace':
        found = [m.span() for m in phrase(rest[0]).finditer(text)]
        if not found:
            raise ValueError(f'I couldn’t find “{rest[0]}” in this note.')
        for start, end in reversed(found[-200:]):  # From the end, so earlier places stay where they are.
            computer.cancelled(stop)
            notes.change(start, end, rest[1])
        return f'Replaced “{rest[0]}” with “{rest[1]}”' + (f' in {len(found)} places.' if len(found) > 1 else '.')
    style = rest.pop(0) if action == 'style' else ''
    part = '|'.join(rest)
    kind, words = rest[0], rest[1]
    if style and kind == 'selection' and STYLES[style][1] and notes.selection[0] == notes.selection[1]:
        start, end = notes.selection  # A heading or list applies to the line with the cursor.
    else:
        start, end = locate(text, notes.selection, part)
    what = {'text': f'“{words}”', 'every': f'every “{words}”', 'selection': 'the selected text', 'all': 'the whole note', 'title': 'the title'}.get(kind) or {
        'this': f'this {kind}', 'nth': f'{kind} {rest[2]}'}.get(words) or f'the {words} {kind if rest[2] == "1" else rest[2] + " " + kind + "s"}'
    if action == 'delete':
        spots = [m.span() for m in phrase(words).finditer(text)] if kind in ('text', 'every') else []
        for start, end in reversed(spots[-200:]) if kind == 'every' else [(start, end)]:
            notes.change(*with_gap(notes.text, start, end, kind), '')
        more = f' It is still there {len(spots)-1} more time{"s" if len(spots) > 2 else ""}; say “remove every {words}” to delete them all.' if kind == 'text' and len(spots) > 1 else ''
        return f'Deleted {what}.{more}'
    if action == 'read':
        result = Reading(f'Reading {what}. Say “stop” to stop.')
        result.words = text[start:end]
        return result
    if action == 'style':
        apply_style(notes, style, part, start, end)
        return f'Changed {what if start != end else "this line"}: {style}.'
    notes.select(start, end)
    if action in ('copy', 'cut'):
        ctypes.windll.user32.SendMessageW(ctypes.c_void_p(notes.box.handle), 0x0301 if action == 'copy' else 0x0300, None, None)
        return f'{"Copied" if action == "copy" else "Cut"} {what}.'
    return f'Selected {what}.'


def apply_style(notes, style, part, start, end):
    title = STYLES[style][0][0]
    if title in ('Make Upper Case', 'Make Lower Case'):
        words = notes.text[start:end]
        notes.change(start, end, words.upper() if title == 'Make Upper Case' else words.lower())
    elif title == 'Checklist':
        first, last = line_at(notes.text, start)[0], line_at(notes.text, end)[1]
        lines = notes.text[first:last].split('\n')
        notes.change(first, last, '\n'.join(line if not line.strip() and len(lines) > 1 or line[:2] in (OPEN_BOX, DONE_BOX) else OPEN_BOX + line for line in lines))
        if start == end:
            notes.select(line_at(notes.text, first)[1], line_at(notes.text, first)[1])
    elif title in TOGGLES or title in CHOICES:
        notes.select(start, end)
        restyle(notes, title, part)
    else:
        raise ValueError(NOT_HERE.format(style))


def restyle(notes, title, part):
    """Style the selected text. In a plain note Notepad first turns its formatting on, so find the same part again and check it."""
    keep = notes.selection
    if notes.style(title):
        notes.pause(0.3)
        notes.open_text()
        start, end = notes.selection if part == 'selection||' else locate(notes.text, notes.selection, part)
        if part == 'selection||' and keep[0] != keep[1]:
            start, end = keep
        notes.select(start, min(end, len(notes.text)))
        notes.style(title)


def prepare(desktop, value, target, stop=None):
    """Work out exactly which note is meant. Nothing changes yet."""
    action, asked = value.split('|')
    notes = Notes(desktop, stop)
    notes.come_forward(None if asked else target)
    if asked:
        _, key, element = notes.named(asked, only_one=True)
        notes.show(element, key)  # So the owner sees which one the question is about.
    notes.open_text()
    title, key = notes.note
    if action == 'clear' and not notes.text.strip():
        raise ValueError('This note is already empty.')
    path = ''
    if action == 'note' and re.search(r'\.\w{1,8}$', title):
        path = file_of(desktop, title, notes.text, stop)
        if not path:
            raise ValueError(f'“{title}” is a saved file, and I can’t tell for certain which one. Say “delete file {title}” instead.')
    first = re.search(r'\S[^\n]*', notes.text)
    return NoteChange(action, repr(key), (title if path else first[0].strip()[:60] if first else 'New note'), text=notes.text, path=path)


def apply(desktop, change, stop=None):
    """Runs only after a yes, and only on the note that was named in the question, when it still says the same."""
    import file_changes
    notes = Notes(desktop, stop)
    notes.come_forward()
    tab = next(((key, element) for _, key, element in notes.tabs() if repr(key) == change.note), None)
    if tab:
        notes.show(tab[1], tab[0])
    notes.open_text()
    if repr(notes.note[1]) != change.note or notes.text != change.text:
        raise ValueError('That note changed or closed since you asked, so I left it alone. Ask again.')
    if change.action == 'clear':
        notes.change(0, len(notes.text), '')
        return f'Cleared “{change.title}”. Say “undo” to get it back.'
    if change.path:
        file_changes.check_allowed(change.path, file_changes.known_places(desktop.known_folder))
        if read_file(change.path) != change.text:
            raise ValueError('That file changed since you asked, so I left it alone. Ask again.')
        if not file_changes.shell_change(change.path) or os.path.lexists(change.path):
            raise ValueError('That note was not deleted. It may be open in another app.')
    elif change.text.strip():
        to_recycle_bin(desktop, change.title, change.text)
        notes.change(0, len(notes.text), '')  # An empty new note closes without asking.
    close_tab(notes, tab)
    notes.back_to_text()
    return f'Deleted “{change.title}”. It is in the Recycle Bin.' if change.path or change.text.strip() else 'Deleted the empty note.'


def to_recycle_bin(desktop, title, text):
    """A note that was never saved has no file, so make one and put that in the Recycle Bin."""
    import file_changes
    name = re.sub(r'[^\w .-]', '', title).strip(' .')[:50] or 'Note'
    folder = desktop.known_folder('Documents')
    path = next(path for n in range(1, 1000) if not (path := folder / (f'{name}.txt' if n == 1 else f'{name} ({n}).txt')).exists())
    with open(path, 'x', encoding='utf-8') as file:
        file.write(text)
    if not file_changes.shell_change(str(path)) or path.exists():
        raise ValueError(f'I couldn’t put it in the Recycle Bin, so I left the note alone. A copy is in Documents, called {path.name}.')


def close_tab(notes, tab):
    if not tab:
        return  # The Notepad of Windows 10: an empty page is left open.
    before = notes.current()
    notes.menu('File', 'Close tab')
    closed = lambda: notes.handle not in [window[0] for window in windows()]
    if not wait_until(lambda: closed() or notes.current() != before, 2):
        raise ValueError('Notepad is asking you something about this note. Please answer it there.')
