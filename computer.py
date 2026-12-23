"""Reach anything on this computer by name: apps, files, folders, open windows and settings.

A name is only ever compared with things that already exist here. It is never used as a
command or a path, so a misheard word can fail to match but cannot run something new.
Nothing in this file deletes, moves or changes a file; that is file_changes.py.
"""
import ctypes
import difflib
import json
import os
import re
import string
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

POWERSHELL = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
HIDDEN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
# Programs and scripts are shown in their folder instead of being run by voice.
RUNNABLE = {'.exe', '.msi', '.msix', '.appx', '.bat', '.cmd', '.com', '.ps1', '.psm1', '.vbs', '.vbe', '.js', '.jse', '.wsf',
            '.wsh', '.hta', '.scr', '.pif', '.reg', '.jar', '.py', '.pyw', '.lnk', '.url', '.cpl', '.msc', '.inf', '.sh',
            '.application', '.appref-ms', '.gadget', '.scf', '.chm'}
# Searched only when nothing turns up elsewhere: huge, and rarely what someone means.
SYSTEM_FOLDERS = {'windows', 'program files', 'program files (x86)', 'programdata', 'appdata', 'node_modules', '__pycache__',
                  'venv', 'site-packages', 'system volume information', 'recovery', 'perflogs', 'msocache', 'config.msi'}
SETTINGS = {'wifi': 'network-wifi', 'wi fi': 'network-wifi', 'internet': 'network', 'network': 'network', 'vpn': 'network-vpn',
            'bluetooth': 'bluetooth', 'display': 'display', 'screen': 'display', 'brightness': 'display', 'night light': 'nightlight',
            'sound': 'sound', 'audio': 'sound', 'volume': 'sound', 'microphone': 'privacy-microphone', 'camera': 'camera',
            'notification': 'notifications', 'notifications': 'notifications', 'battery': 'batterysaver', 'power': 'powersleep',
            'storage': 'storagesense', 'apps': 'appsfeatures', 'default apps': 'defaultapps', 'startup': 'startupapps',
            'mouse': 'mousetouchpad', 'touchpad': 'devices-touchpad', 'keyboard': 'keyboard', 'printer': 'printers', 'printers': 'printers',
            'background': 'personalization-background', 'wallpaper': 'personalization-background', 'theme': 'themes',
            'taskbar': 'taskbar', 'date': 'dateandtime', 'time': 'dateandtime', 'language': 'regionlanguage',
            'update': 'windowsupdate', 'windows update': 'windowsupdate', 'privacy': 'privacy', 'accounts': 'accounts', 'about': 'about'}
EXE_NAMES = {'msedge': 'edge', 'winword': 'word', 'powerpnt': 'powerpoint', 'code': 'visual studio code', 'calculatorapp': 'calculator',
             'mspaint': 'paint', 'explorer': 'file explorer', 'windowsterminal': 'terminal', 'ms-teams': 'teams', 'olk': 'outlook',
             'whatsapp.root': 'whatsapp', 'taskmgr': 'task manager'}


def words(text):
    """Split a spoken or written name into plain words: 'Maths_Homework-2.pdf' → maths homework 2 pdf."""
    text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text)
    return re.findall(r'[^\W_]+', text.lower())


def closeness(asked, name):
    """How well a name matches what was asked: 4 same, 3 starts with it, 2 has every word, 1 sounds close, 0 no."""
    a, n = words(asked), words(name)
    if not a or not n:
        return 0
    joined, full = ''.join(a), ''.join(n)
    if joined == full:
        return 4
    if n[:len(a)] == a or len(joined) >= 4 and full.startswith(joined):
        return 3
    if all(word in n for word in a) or len(joined) >= 5 and joined in full:
        return 2
    return 1 if len(joined) >= 5 and difflib.SequenceMatcher(None, joined, full).ratio() >= 0.82 else 0


def cancelled(event):
    if event and event.is_set():
        raise ValueError('Command cancelled.')


# ---- apps ----------------------------------------------------------------

class Apps:
    """Every app in the Start menu, including Microsoft Store apps."""
    def __init__(self):
        self.lock = threading.Lock()
        self.found = {}

    def load(self):
        script = '[Console]::OutputEncoding=[Text.Encoding]::UTF8; ConvertTo-Json -Compress @(Get-StartApps)'
        with self.lock:
            result = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True,
                                    encoding='utf-8', timeout=30, creationflags=HIDDEN)
            apps = json.loads(result.stdout or '[]')
            self.found = {app['Name']: app['AppID'] for app in apps
                          if not re.search(r'uninstall|read ?me|release notes|documentation', app['Name'], re.I)
                          and not app['AppID'].lower().startswith(('http:', 'https:'))}

    def match(self, asked):
        """Best app as (closeness, name, id). Shorter names win ties: 'Excel' before 'Excel Viewer'."""
        if not self.found:
            self.load()
        # People say “Chrome”, not “Google Chrome”, so also compare without the maker's name.
        maker = re.compile(r'^(?:google|microsoft|adobe|mozilla|apple) ', re.I)
        ranked = sorted(((max(closeness(asked, name), closeness(asked, maker.sub('', name))), -len(name), name)
                         for name in self.found), reverse=True)
        score, _, name = ranked[0] if ranked else (0, 0, '')
        return score, name, self.found.get(name, '')


APPS = Apps()


def start_app(app_id):
    os.startfile('shell:AppsFolder\\' + app_id)


# ---- files and folders ---------------------------------------------------

def drives():
    return [letter + ':\\' for letter in string.ascii_uppercase
            if ctypes.windll.kernel32.GetDriveTypeW(letter + ':\\') in (2, 3)]  # removable and fixed


def walk(roots, skip, cancel=None, seconds=12):
    """Yield (name, path, is_folder) level by level, so nearby things come before deeply buried ones."""
    queue, deadline = deque(roots), time.monotonic() + seconds
    while queue and time.monotonic() < deadline:
        cancelled(cancel)
        try:
            with os.scandir(queue.popleft()) as entries:
                for entry in entries:
                    try:
                        folder = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    hidden = entry.name[0] in '.$' or entry.name.lower() in SYSTEM_FOLDERS
                    if folder and hidden and skip:
                        continue
                    if folder:
                        queue.append(entry.path)
                    yield entry.name, entry.path, folder
        except OSError:
            continue  # No permission, or the drive was removed.


def search(asked, kind='any', cancel=None, roots=None, system=True):
    """Matches as (closeness, path, is_folder), best first. Reads names only, never what is inside files."""
    roots = roots or [str(Path.home()), *drives()]
    for skip in [True, False] if system else [True]:
        found, seen = [], set()
        for name, path, folder in walk(roots, skip, cancel):
            if path in seen or kind == 'file' and folder or kind == 'folder' and not folder:
                continue
            seen.add(path)
            stem = name if folder else os.path.splitext(name)[0]
            score = max(closeness(asked, stem), closeness(asked, name))
            if score:
                found.append((score, path, folder))
        if found:
            return sorted(found, key=lambda f: (-f[0], len(os.path.basename(f[1])), -modified(f[1])))
    return []


def modified(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


def pick(matches, asked):
    """Choose one match, or say what the choices are. The same name twice means the newest one."""
    best = [m for m in matches if m[0] == matches[0][0]]
    names = list(dict.fromkeys(os.path.basename(m[1]) for m in best))
    if best[0][0] == 4 or len(names) == 1:
        return best[0]
    more = f', and {len(names)-4} more' if len(names) > 4 else ''
    raise ValueError(f'I found {len(names)} matches for “{asked}”: ' + ', '.join(names[:4]) + more + '. Say more of the name.')


def place(path):
    return os.path.basename(os.path.dirname(path)) or os.path.dirname(path)


def show_in_folder(path):
    # Windows needs this exact quoting. The path comes from the disk, where names cannot contain quotes.
    subprocess.Popen(f'explorer.exe /select,"{path}"')


def open_found(path, folder):
    name = os.path.basename(path) or path
    if not folder and os.path.splitext(path)[1].lower() in RUNNABLE:
        show_in_folder(path)
        return f'{name} is a program or script, so I’m showing it in its folder instead of running it.'
    os.startfile(path)
    return f'Opened {name} from {place(path)}.'


def open_anything(asked, kind, known_folder, cancel=None):
    """Open whatever best fits the name: an app, then a well-known folder, then any file or folder."""
    drive = re.fullmatch(r'([a-z]) drive|drive ([a-z])', asked.strip().lower())
    if drive and kind != 'file':
        path = (drive[1] or drive[2]).upper() + ':\\'
        if os.path.isdir(path):
            os.startfile(path)
            return f'Opened {path}'
    score, name, app_id = APPS.match(asked) if kind == 'any' else (0, '', '')
    if score >= 3:
        cancelled(cancel)
        start_app(app_id)
        return f'Opening {name}.'
    if kind != 'file':
        for title in ['Documents', 'Downloads', 'Desktop', 'Music', 'Pictures', 'Videos']:
            if closeness(re.sub(r'\s*folder$', '', asked, flags=re.I), title) == 4:
                os.startfile(str(known_folder(title)))
                return f'Opened {title}.'
    matches = search(asked, kind, cancel)
    cancelled(cancel)
    # Part of an app's name beats part of a file's name, but a file with exactly that name wins.
    if score and (not matches or matches[0][0] <= score or score == 2 and matches[0][0] < 4):
        start_app(app_id)
        return f'Opening {name}.'
    if not matches:
        where = {'file': 'files', 'folder': 'folders'}.get(kind, 'apps, files or folders')
        raise ValueError(f'I couldn’t find “{asked}” in your {where}.')
    _, path, folder = pick(matches, asked)
    return open_found(path, folder)


def find_anything(asked, cancel=None):
    """Show a file or folder in File Explorer without opening it."""
    matches = search(asked, 'any', cancel)
    if not matches:
        raise ValueError(f'I couldn’t find “{asked}” in your files or folders.')
    _, path, _ = matches[0]
    cancelled(cancel)
    show_in_folder(path)
    others = len(matches) - 1
    return f'Found {os.path.basename(path)} in {place(path)}.' + (f' There are {others} other matches.' if others > 1 else ' There is 1 other match.' if others else '')


# ---- open windows --------------------------------------------------------

def program_of(handle):
    """The file name of the program that owns a window, such as 'notepad'."""
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    size, path = ctypes.c_ulong(1024), ctypes.create_unicode_buffer(1024)
    process = kernel.OpenProcess(0x1000, False, process_of(handle))
    if process:
        kernel.QueryFullProcessImageNameW(ctypes.c_void_p(process), 0, path, ctypes.byref(size))
        kernel.CloseHandle(ctypes.c_void_p(process))
    return Path(path.value).stem.lower()


def window_in_front(handle):
    """(handle, title, app) for a window, including dialogs such as Save as, which have no taskbar button."""
    if not handle:
        return None
    listed = next((w for w in open_windows() if w[0] == handle), None)
    if listed:
        return listed
    user = ctypes.windll.user32
    title, kind = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(128)
    user.GetWindowTextW(ctypes.c_void_p(handle), title, 512)
    user.GetClassNameW(ctypes.c_void_p(handle), kind, 128)
    if kind.value in ('Progman', 'WorkerW', 'Shell_TrayWnd'):
        return None
    exe = program_of(handle)
    return handle, title.value, title.value if exe == 'applicationframehost' else EXE_NAMES.get(exe, exe)


def open_windows():
    """Windows you could see in the taskbar, front to back, as (handle, title, app name)."""
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    kernel.OpenProcess.restype = user.GetWindow.restype = ctypes.c_void_p
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def visit(handle, _):
        window = ctypes.c_void_p(handle)
        title, kind, cloaked = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(128), ctypes.c_int(0)
        user.GetWindowTextW(window, title, 512)
        user.GetClassNameW(window, kind, 128)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(window, 14, ctypes.byref(cloaked), 4)
        if not user.IsWindowVisible(window) or not title.value or cloaked.value or kind.value in ['Progman', 'WorkerW', 'Shell_TrayWnd']:
            return True
        # Overlays and helper windows are not apps: keep only what has a taskbar button.
        style = user.GetWindowLongW(window, -20)
        if not style & 0x40000 and (style & 0x80 or style & 0x8000000 or user.GetWindow(window, 4)):
            return True
        pid, size, path = ctypes.c_ulong(), ctypes.c_ulong(1024), ctypes.create_unicode_buffer(1024)
        user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if pid.value == os.getpid():
            return True
        process = kernel.OpenProcess(0x1000, False, pid)
        if process:
            kernel.QueryFullProcessImageNameW(ctypes.c_void_p(process), 0, path, ctypes.byref(size))
            kernel.CloseHandle(ctypes.c_void_p(process))
        exe = Path(path.value).stem.lower()
        # Store apps share one host program, so their window title is the app name.
        found.append((handle, title.value, title.value if exe == 'applicationframehost' else EXE_NAMES.get(exe, exe)))
        return True

    user.EnumWindows(visit, None)
    return found


def app_windows(asked, windows):
    """Windows that belong to the named app. Titles count only by their last part ('Notes - Notepad')."""
    scored = [(max(closeness(asked, app), closeness(asked, re.split(r' [-–—] ', title)[-1])), handle, title, app)
              for handle, title, app in windows]
    top = max((s[0] for s in scored), default=0)
    return [s[1:] for s in scored if s[0] == top] if top >= 2 else []


def switch_to(asked):
    windows = open_windows()
    matches = app_windows(asked, windows) or [w for w in windows if closeness(asked, w[1]) >= 2]
    if not matches:
        raise ValueError(f'“{asked}” isn’t open. Say “open {asked}” to start it.')
    handle, title, _ = matches[0]
    bring_forward(handle)
    return f'Switched to {title[:80]}.'


def bring_forward(handle):
    user, window = ctypes.windll.user32, ctypes.c_void_p(handle)
    if user.IsIconic(window):
        user.ShowWindow(window, 9)
    user.GetForegroundWindow.restype = ctypes.c_void_p
    if user.GetForegroundWindow() == handle:
        return
    # Windows only lets a program change the front window after a key press. Alt would open the app's
    # menu and swallow the next letter typed, so tap a key that does nothing (0xE8 is unassigned).
    user.keybd_event(0xE8, 0, 0, 0)
    user.SetForegroundWindow(window)
    user.keybd_event(0xE8, 0, 2, 0)


def process_of(handle):
    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.byref(pid))
    return pid.value


def popups(handle):
    """Menus and dropdown lists of a window. Windows shows them as small windows of their own."""
    user, found, owner = ctypes.windll.user32, [], process_of(handle)
    user.GetWindow.restype = ctypes.c_void_p

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def visit(other, _):
        if other == handle:
            return False  # Anything further back is behind the window, so it is not its menu.
        window, kind, cloaked, box = ctypes.c_void_p(other), ctypes.create_unicode_buffer(64), ctypes.c_int(0), (ctypes.c_long * 4)()
        if not user.IsWindowVisible(window):
            return True
        user.GetClassNameW(window, kind, 64)
        user.GetWindowRect(window, box)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(window, 14, ctypes.byref(cloaked), 4)
        menu = kind.value in ('#32768', 'Xaml_WindowedPopupClass', 'DropDown', 'ComboLBox')
        if not cloaked.value and box[2] - box[0] > 8 and box[3] - box[1] > 8 and process_of(other) != os.getpid() \
                and (menu or user.GetWindow(window, 4) == handle or process_of(other) == owner):
            found.append(other)
        return True

    user.EnumWindows(visit, None)
    return found[:4]


def belongs(x, y, handle):
    """Whether a click at this point would reach the window, rather than something on top of it."""
    user = ctypes.windll.user32
    user.WindowFromPoint.restype = user.GetAncestor.restype = ctypes.c_void_p
    user.WindowFromPoint.argtypes = [ctypes.c_longlong]
    hit = user.WindowFromPoint((y << 32) | (x & 0xFFFFFFFF))
    top = user.GetAncestor(ctypes.c_void_p(hit), 2) if hit else None
    return top == handle or top in popups(handle)


@dataclass(frozen=True)
class CloseApps:
    """The exact windows to close, waiting for a yes."""
    windows: tuple  # (handle, title, app name)
    note: str = ''
    name: str = 'close_app'
    value: str = ''

    @property
    def apps(self):
        return list(dict.fromkeys(shown_name(app) for _, _, app in self.windows))

    @property
    def question(self):
        apps = self.apps
        if len(apps) > 3:
            return f'Close {len(apps)} apps?'
        return f'Close {" and ".join([", ".join(apps[:-1]), apps[-1]] if apps[1:] else apps)}?'

    @property
    def detail(self):
        apps, titles = self.apps, [title if len(title) < 50 else title[:48] + '…' for _, title, _ in self.windows]
        what = ', '.join(apps) if len(apps) > 3 else '; '.join(titles[:3]) + (f'; and {len(titles)-3} more windows' if len(titles) > 3 else '')
        return f'{what}\nApps may ask you to save your work.{self.note}'


def shown_name(app):
    return app if app != app.lower() else app.title()


SPOKEN_NAMES = {'vscode': 'visual studio code', 'vs code': 'visual studio code', 'explorer': 'file explorer'}
ALL = re.compile(r'(?:all|everything|every app|apps|windows|(?:all )?(?:of )?(?:the |my )?(?:open |opened |running )?(?:apps|windows|programs|applications)'
                 r'(?: (?:that (?:are|is|have been|were) )?(?:open|opened|running))?)', re.I)
OURS = re.compile(r'(?:all |everything )?(?:of )?(?:the |my )?(?:apps? |windows? |programs? |ones? )?(?:that )?(?:you|you have|you\'ve|assistant) (?:just )?(?:opened|open|started)', re.I)


def named_windows(asked, windows):
    """Windows of an app, or else windows whose title has the name, such as an open document."""
    asked = SPOKEN_NAMES.get(asked.lower(), asked)
    return app_windows(asked, windows) or [w for w in windows if closeness(asked, w[1]) >= 2]


def opened_windows(opened, windows):
    """Windows that appeared after Voice Desk opened something. Ones that were there before are left alone."""
    found = []
    for asked, before in opened:
        found += [w for w in named_windows(asked, [w for w in windows if w[0] not in before]) if w not in found]
    return found


def prepare_close(asked, opened=(), front=0):
    """Work out which windows are meant. Nothing is closed yet."""
    windows, note = open_windows(), ''
    asked = re.sub(r'^(?:the|my) ', '', asked.strip(), flags=re.I)
    group, _, keep = [part.strip() for part in re.split(r'\s+(except|but not|apart from|but)\s+', asked + ' ', maxsplit=1, flags=re.I) + ['', '']][:3]
    if OURS.fullmatch(group):
        found = opened_windows(opened, windows)
        if not found:
            raise ValueError('Nothing I opened is still open.')
    elif ALL.fullmatch(group):
        found = windows
        if not found:
            raise ValueError('No apps are open.')
    elif group.lower() in ['it', 'that', 'that app', 'last app']:
        found = next(filter(None, (opened_windows([one], windows) for one in reversed(opened))), None) or [w for w in windows if w[0] == front]
        if not found:
            raise ValueError('Say which app to close, such as “close Calculator”.')
    elif group.lower() in ['this', 'this app', 'app', 'this one', 'current app']:
        found = [w for w in windows if w[0] == front]
        if not found:
            raise ValueError('Say which app to close, such as “close Calculator”.')
    else:
        found, missing = named_windows(group, windows), []
        if not found:
            for name in filter(None, re.split(r',\s*(?:and\s+)?|\s+and\s+', group)):
                name = re.sub(r'^(?:the|my) |\s+(?:app|window)$', '', name, flags=re.I)
                hit = named_windows(name, windows)
                found += [w for w in hit if w not in found]
                missing += [] if hit else [name]
        if not found:
            names = sorted({shown_name(app) for _, _, app in windows})
            raise ValueError(f'“{group}” isn’t open.' + (f' Open now: {", ".join(names[:6])}.' if names else ''))
        if missing:
            note = f' {" and ".join(missing)} isn’t open.'
    for name in filter(None, re.split(r',\s*|\s+and\s+', keep)):
        kept = named_windows(name, windows)
        if not kept:
            raise ValueError(f'“{name}” isn’t open, so I’m not sure what to keep. Nothing was closed.')
        found = [w for w in found if w not in kept]
    if not found:
        raise ValueError('That leaves nothing to close.')
    return CloseApps(tuple(found), note)


def close_windows(change, seconds=4):
    """Ask the confirmed windows to close, then look whether they really did."""
    now = {(handle, app) for handle, _, app in open_windows()}
    for handle, _, app in change.windows:
        if (handle, app) in now:  # A polite close: apps can still ask to save. Nothing is forced.
            ctypes.windll.user32.PostMessageW(ctypes.c_void_p(handle), 0x0010, None, None)
    deadline = time.monotonic() + seconds
    while True:
        now = {(handle, app) for handle, _, app in open_windows()}
        left = [app for handle, _, app in change.windows if (handle, app) in now]
        if not left or time.monotonic() >= deadline:
            break
        time.sleep(0.2)
    stuck = list(dict.fromkeys(shown_name(app) for app in left))
    closed = [app for app in change.apps if app not in stuck]
    done = f'Closed {", ".join(closed)}. ' if closed else ''
    return (done + (f'{", ".join(stuck)} {"is" if len(stuck) == 1 else "are"} still open, perhaps asking you to save.' if stuck else '')).strip()


# ---- settings and screen -------------------------------------------------

def open_settings(asked):
    name = ' '.join(words(asked))
    page = SETTINGS.get(name) or SETTINGS.get(name.replace(' ', ''))
    if name and not page:
        close = difflib.get_close_matches(name, SETTINGS, 1, 0.8)
        page = SETTINGS[close[0]] if close else None
    os.startfile('ms-settings:' + (page or ''))
    return f'Opened {name} settings.' if page else 'Opened Settings.'


def change_brightness(step):
    script = ('$b=(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction Stop | Select-Object -First 1).CurrentBrightness;'
              f'$n=[Math]::Max(5,[Math]::Min(100,$b+({int(step)})));'
              'Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | '
              'Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=[uint32]1;Brightness=[byte]$n} | Out-Null; $n')
    result = subprocess.run([POWERSHELL, '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True, text=True,
                            timeout=20, creationflags=HIDDEN)
    if result.returncode or not result.stdout.strip().isdigit():
        raise ValueError('This screen’s brightness can’t be changed from here. Try its own buttons.')
    return f'Brightness is now {result.stdout.strip()}%.'


def available():
    return sys.platform == 'win32'
