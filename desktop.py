"""Windows and macOS controls. No LLM-generated shell, paths, scripts, or arbitrary hotkeys."""
import ctypes
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus
import computer
import file_changes
from online import ONLINE_ACTIONS, QUERY_ACTIONS, parse_online, run_online
from screen import put_text
from writer import writing_request
import mac_desktop as mac
import mac_apps
import mac_notes
import mac_screen
import mac_window

SHORTCUTS = {
    'copy': ('ctrl', 'c'), 'paste': ('ctrl', 'v'), 'cut': ('ctrl', 'x'),
    'undo': ('ctrl', 'z'), 'redo': ('ctrl', 'y'), 'select_all': ('ctrl', 'a'),
    'save': ('ctrl', 's'), 'find': ('ctrl', 'f'), 'new_tab': ('ctrl', 't'),
    'close_tab': ('ctrl', 'w'), 'reopen_tab': ('ctrl', 'shift', 't'),
    'next_tab': ('ctrl', 'tab'), 'previous_tab': ('ctrl', 'shift', 'tab'),
    'address_bar': ('ctrl', 'l'), 'back': ('alt', 'left'), 'forward': ('alt', 'right'),
    'refresh': ('ctrl', 'r'), 'switch_window': ('alt', 'tab'),
    'close_window': ('alt', 'f4'), 'minimize': ('win', 'down'),
    'maximize': ('win', 'up'), 'show_desktop': ('win', 'd'),
    'snap_left': ('win', 'left'), 'snap_right': ('win', 'right'),
    'zoom_in': ('ctrl', '+'), 'zoom_out': ('ctrl', '-'), 'zoom_reset': ('ctrl', '0'),
}
KEYS = {'enter': 'enter', 'escape': 'esc', 'tab': 'tab', 'backspace': 'backspace',
        'space': 'space', 'up': 'up', 'down': 'down', 'left': 'left', 'right': 'right',
        'page_up': 'pageup', 'page_down': 'pagedown', 'home': 'home', 'end': 'end',
        'volume_up': 'volumeup', 'volume_down': 'volumedown', 'mute': 'volumemute',
        'play_pause': 'playpause', 'next_track': 'nexttrack', 'previous_track': 'prevtrack'}
UI_ACTIONS = {'show_grid', 'hide_grid', 'grid', 'confirm_action', 'cancel_action',
              'save_reminder', 'stop_listening', 'show_assistant', 'quit_assistant'}
# These take a name, which is matched against what is on this computer (see computer.py).
NAMED_ACTIONS = {'open_item', 'open_file', 'open_folder', 'find_item', 'switch_to', 'close_app'}
COMPUTER_ACTIONS = NAMED_ACTIONS | {'settings_page', 'brightness_up', 'brightness_down', 'screenshot'}
# These change files. The value is 'file, folder or any|name|new name or place'. They only ever come
# from the user's own words, never from the AI, and are prepared and confirmed in file_changes.py.
FILE_ACTIONS = {'rename_item', 'move_item', 'delete_item'}
# 'compose or type|notepad or notes|what is left to do|request'. Written and typed in writer.py.
WRITING = {'write', 'type_draft'}
# Apple Notes on a Mac: 'action|details'. Only from the user's own words. 'note_remove' clears or deletes a
# whole note, so it is prepared and confirmed first. See mac_notes.py.
NOTE_ACTIONS = {'note_edit', 'note_remove'}
# The window in front: 'action|details', only from the user's own words. See mac_window.py and win_window.py.
WINDOW = {'window_do'}
# "search …" with no place named: app.py searches in the app opened last (a browser, YouTube, Notes, or that app's own search box).
SEARCH_HERE = 'search_here'
CONTROL = 'control_screen'  # A whole task, carried out step by step in agent.py.
# 'play_song' is a song by name: app.py decides whether it is for Apple Music or YouTube. 'music_play' plays from the Music library.
SONGS = {'play_song', 'music_play', 'pause_music', 'resume_music'}
VOLUME = {'volume_up', 'volume_down', 'set_volume', 'mute', 'unmute', 'volume_level'}  # 'set_volume' takes 0 to 100.
GLOBAL_ACTIONS = SONGS | VOLUME | {'play_pause', 'next_track',
                  'previous_track', 'open_app', 'website', 'web_search',
                  'lock', 'shutdown', 'restart', 'cancel_shutdown'} | ONLINE_ACTIONS | COMPUTER_ACTIONS
POINTER = {'click', 'double_click', 'right_click', 'scroll_up', 'scroll_down', 'mouse_up', 'mouse_down', 'mouse_left', 'mouse_right'}
CONFIRM_ACTIONS = {'close_app', 'close_window', 'close_tab', 'lock', 'shutdown', 'restart'}
NAMES = SONGS | set(SHORTCUTS) | set(KEYS) | UI_ACTIONS | GLOBAL_ACTIONS | FILE_ACTIONS | WRITING | NOTE_ACTIONS | WINDOW | {CONTROL, SEARCH_HERE} | {
    'type', 'click', 'double_click', 'right_click', 'scroll_up', 'scroll_down',
    'mouse_up', 'mouse_down', 'mouse_left', 'mouse_right'}
APP_EXES = {'notepad': 'notepad.exe', 'calculator': 'calc.exe', 'explorer': 'explorer.exe',
            'paint': 'mspaint.exe', 'edge': 'msedge.exe', 'word': 'WINWORD.EXE',
            'excel': 'EXCEL.EXE', 'powerpoint': 'POWERPNT.EXE', 'spotify': 'Spotify.exe',
            'vscode': 'Code.exe'}
ALIASES = {
    'switch window': 'switch_window', 'switch windows': 'switch_window',
    'next window': 'switch_window', 'close window': 'close_window',
    'minimize window': 'minimize', 'maximize window': 'maximize',
    'show desktop': 'show_desktop', 'snap left': 'snap_left', 'snap right': 'snap_right',
    'new tab': 'new_tab', 'open new tab': 'new_tab', 'close tab': 'close_tab',
    'reopen tab': 'reopen_tab', 'next tab': 'next_tab', 'previous tab': 'previous_tab',
    'address bar': 'address_bar', 'go back': 'back', 'go forward': 'forward',
    'select all': 'select_all', 'double click': 'double_click', 'right click': 'right_click',
'scroll': 'scroll_down', 'scroll up': 'scroll_up', 'next song': 'next_track', 'skip': 'next_track', 'skip song': 'next_track', 'previous song': 'previous_track', 'scroll down': 'scroll_down',
    'volume up': 'volume_up', 'volume down': 'volume_down', 'mute volume': 'mute',
    'pause music': 'pause_music', 'pause': 'pause_music', 'pause the music': 'pause_music', 'pause the song': 'pause_music', 'pause this song': 'pause_music', 'pause it': 'pause_music',
    'stop the music': 'pause_music', 'stop music': 'pause_music', 'stop the song': 'pause_music', 'stop this song': 'pause_music', 'stop the song please': 'pause_music', 'stop playing': 'pause_music',
    'resume music': 'resume_music', 'resume': 'resume_music', 'resume the music': 'resume_music', 'resume the song': 'resume_music', 'continue the song': 'resume_music', 'continue the music': 'resume_music', 'play pause': 'play_pause',
    'next track': 'next_track', 'previous track': 'previous_track',
    'show grid': 'show_grid', 'hide grid': 'hide_grid',
    'confirm action': 'confirm_action', 'cancel action': 'cancel_action',
    'save reminder': 'save_reminder', 'stop listening': 'stop_listening',
    'show assistant': 'show_assistant', 'show leo': 'show_assistant', 'lock computer': 'lock',
    'shut down computer': 'shutdown', 'shutdown computer': 'shutdown',
    'restart computer': 'restart', 'cancel shutdown': 'cancel_shutdown',
    'louder': 'volume_up', 'make it louder': 'volume_up', 'turn it up': 'volume_up',
    'turn up volume': 'volume_up', 'turn volume up': 'volume_up', 'increase volume': 'volume_up',
    'quieter': 'volume_down', 'make it quieter': 'volume_down', 'turn it down': 'volume_down',
    'turn down volume': 'volume_down', 'turn volume down': 'volume_down', 'decrease volume': 'volume_down',
    'lower volume': 'volume_down', 'brighter': 'brightness_up', 'make it brighter': 'brightness_up',
    'increase brightness': 'brightness_up', 'turn up brightness': 'brightness_up', 'turn brightness up': 'brightness_up',
    'dimmer': 'brightness_down', 'make it dimmer': 'brightness_down', 'decrease brightness': 'brightness_down',
    'lower brightness': 'brightness_down', 'turn down brightness': 'brightness_down', 'turn brightness down': 'brightness_down',
    'take screenshot': 'screenshot', 'take a screenshot': 'screenshot', 'mute sound': 'mute', 'unmute': 'unmute',
}
APP_ALIASES = {'file explorer': 'explorer', 'vs code': 'vscode', 'visual studio code': 'vscode',
               'google chrome': 'chrome', 'microsoft edge': 'edge',
               'microsoft word': 'word', 'microsoft excel': 'excel',
               'power point': 'powerpoint', 'spotify app': 'spotify',
               'textedit': 'notepad', 'finder': 'explorer'}
MISHEARD = {'apple notes': 'notes', 'apple note': 'notes', 'crow': 'Chrome', 'crew': 'Chrome', 'crome': 'Chrome', 'krome': 'Chrome', 'chrom': 'Chrome',
            'spatifia': 'Spotify', 'spotifi': 'Spotify', 'spotty fly': 'Spotify', 'what\'s app': 'WhatsApp',
            'whats app': 'WhatsApp', 'note pad': 'Notepad', 'calculate her': 'Calculator', 'power point': 'PowerPoint'}
WORDS = dict(zip('one two three four five six seven eight nine ten'.split(), range(1, 11)))


@dataclass(frozen=True)
class Command:
    name: str
    value: str = ''


def validate(command):
    if command.name not in NAMES or not isinstance(command.value, str):
        raise ValueError('Unsupported desktop command.')
    if len(command.value) > 500:
        raise ValueError('Use a shorter command or dictation segment.')
    if command.name == 'type':
        if not command.value or not command.value.isprintable():
            raise ValueError('Say the words to type on one line, and say “press enter” separately.')
    elif command.name == 'open_app':
        if not re.fullmatch(r'[a-z][a-z0-9 _-]{0,39}', command.value):
            raise ValueError('Use a configured application name.')
    elif command.name in NAMED_ACTIONS:
        if not re.search(r'[^\W_]', command.value) or len(command.value) > 120 or any(ord(c) < 32 for c in command.value):
            raise ValueError('Say the name of an app, file or folder.')
    elif command.name == 'write':
        if not re.fullmatch(r'(?:compose|type)\|(?:notepad|notes|)\|[a-z]*\|[^\x00-\x1f]{2,}', command.value):
            raise ValueError('Say what to write, such as “write an essay on AI”.')
    elif command.name in WINDOW:
        if not re.fullmatch(r'(?:look|read|apps|(?:search|click|hide)\|[^|]{1,80})', command.value) or not command.value.isprintable():
            raise ValueError('Say what to click, such as “click New Message”.')
    elif command.name in NOTE_ACTIONS:
        if not re.fullmatch(r'(?:note|clear)\|[^|]*' if command.name == 'note_remove' else r'[a-z_]+(?:\|[^|]*){0,4}', command.value) or not command.value.isprintable():
            raise ValueError('Say what to do in Notes, such as “delete the last paragraph”.')
    elif command.name == 'set_volume':
        if not command.value.isdigit() or int(command.value) > 100:
            raise ValueError('Say a volume from 0 to 100, such as “set volume to 50”.')
    elif command.name == CONTROL:
        if len(command.value.split()) < 2:
            raise ValueError('Say what to do, such as “take control and search Google for whales”.')
    elif command.name in FILE_ACTIONS:
        if not re.fullmatch(r'(?:any|file|folder)\|[^|\x00-\x1f]{1,120}\|[^|\x00-\x1f]{0,120}', command.value):
            raise ValueError('Name one file or folder to change.')
    elif command.name == 'settings_page':
        if not re.fullmatch(r'[A-Za-z -]{0,40}', command.value):
            raise ValueError('Say a settings page, such as Bluetooth settings.')
    elif command.name == SEARCH_HERE:
        if not command.value.strip() or len(command.value) > 80 or not command.value.isprintable() or '|' in command.value:
            raise ValueError('Say what to search for, such as “search AI schools”.')
    elif command.name == 'website' or command.name in QUERY_ACTIONS:
        if not command.value.strip() or any(ord(c) < 32 for c in command.value):
            raise ValueError('Specify a website or search phrase.')
        if command.name == 'website' and not re.fullmatch(
                r'(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}', command.value):
            raise ValueError('Say a domain such as wikipedia.org, without a path or URL scheme.')
    elif command.name in SONGS:
        if len(command.value) > 120 or any(ord(c) < 32 for c in command.value) or command.name == 'play_song' and not command.value.strip():
            raise ValueError('Say the name of a song.')
    elif command.name == 'grid':
        if command.value not in list('123456789'):
            raise ValueError('Grid numbers are 1 to 9.')
    elif command.name.startswith(('mouse_', 'scroll_')):
        if command.value and (not command.value.isdigit() or not 1 <= int(command.value) <= 500):
            raise ValueError('Movement must be between 1 and 500.')
    elif command.value:
        raise ValueError('Unexpected argument for desktop command.')
    return command


# Polite words around a command carry no meaning, so they are removed before a second look.
LEAD = re.compile(r"^(?:(?:please|kindly|just|now|can you|could you|would you|will you|i want you to|i'd like you to|go ahead and|help me)\b[\s,]*)+", re.I)
TAIL = re.compile(r'(?:[\s,]+(?:please|for me|right now|now|thanks|thank you))+$', re.I)
SMALL = re.compile(r'\b(?:the|my|this|a bit|a little)\s+', re.I)


def squash(text):
    return re.sub(r'[^a-z]', '', text.lower())


# Speech recognition sometimes splits words oddly ("OpenNote Pad"), so compare letters only.
# Approving a risky action is left out: that always needs the exact phrase.
SQUASHED = {squash(phrase): Command(name) for phrase, name in ALIASES.items() if name != 'confirm_action'}
SQUASHED |= {squash('open ' + said): Command('open_app', app) for said, app in
             [(a, a) for a in [*APP_EXES, 'chrome'] if a != 'spotify'] + list(APP_ALIASES.items())}


def fast_command(text):
    """Understand a command without the AI: first exactly as said, then without polite words."""
    found = exact_command(text)
    if found:
        return found
    plain = LEAD.sub('', text.strip())
    found = exact_command(plain)
    if not found:
        plain = TAIL.sub('', plain.rstrip('.!? '))
        plain = re.sub(r'^(?:open up|launch|start|run)\s+', 'open ', plain, flags=re.I)
        found = exact_command(plain) or exact_command(SMALL.sub('', plain)) or SQUASHED.get(squash(SMALL.sub('', plain))) or named_command(plain)
    return None if found and found.name == 'confirm_action' else found


# "Open Chrome and search for cats" is two requests; those are left to the AI.
TWO_REQUESTS = re.compile(r'\band (?:then |search|play|type|open|close|find|delete|remove|move|rename)', re.I)
SITE = re.compile(r'(?:[a-z0-9-]+\.)+(?:com|org|net|in|edu|gov|io|co|uk|ai|dev|app)', re.I)


def file_command(text):
    """Commands that change a file: "rename draft to final report", "move notes to School", "delete old report"."""
    item = r'(?:the |my |a )?(?:(file|folder) )?(?:called |named )?(.+?)'
    for pattern, name in [(r'(?:rename|change the name of) ' + item + r' (?:to|as) (.+)', 'rename_item'),
                          (r'(?:move|send) ' + item + r' (?:to|into) (?:the )?(?:recycle bin|trash|bin)()', 'delete_item'),
                          (r'move ' + item + r' (?:to|into) (?:the |my )?(?:folder )?(.+)', 'move_item'),
                          (r'(?:delete|remove|trash) ' + item + r'()', 'delete_item')]:
        match = re.fullmatch(pattern, text, re.I)
        if not match:
            continue
        kind, asked, extra = (match[1] or 'any').lower(), match[2].strip(), match[3].strip()
        ending = re.fullmatch(r'(.+) (file|folder)', asked, re.I)
        if ending and kind == 'any':
            asked, kind = ending[1], ending[2].lower()
        # "Move the mouse" and "delete my reminder" are about something else.
        if re.search(r'\b(?:mouse|cursor|pointer|window|tab|reminders?|tasks?)\b', asked, re.I) and kind == 'any':
            return None
        if TWO_REQUESTS.search(asked + ' ' + extra):
            return None
        return validate(Command(name, f'{kind}|{asked}|{extra}'))
    return None


def named_command(text):
    """Commands that name something on this computer: "open Biology notes", "switch to Word"."""
    text = text.strip().rstrip('.!?').strip()
    change = file_command(text)
    if change or re.match(r'(?:rename|move|delete|remove|trash)\b', text, re.I):
        return change
    match = re.fullmatch(r'(?:open |go to )?(?:windows )?(?:the )?(?:(.+?) )?settings', text, re.I)
    if match and not re.search(r'\b(?:and|in|for|close|quit|exit|switch|bring|find|where|locate)\b', match[1] or '', re.I):
        return validate(Command('settings_page', (match[1] or '').replace('-', ' ')))
    for pattern, name in [(r'open (?:the |my |a )?file (?:called |named )?(.+)', 'open_file'),
                          (r'open (?:the |my |a )?(.+?) file', 'open_file'),
                          (r'open (?:the |my |a )?folder (?:called |named )?(.+)', 'open_folder'),
                          (r'open (?:the |my |a )?(.+?) folder', 'open_folder'),
                          (r'(?:find|locate|where is|where\'s) (?:the |my |a )?(?:file |folder )?(?:called |named )?(.+)', 'find_item'),
                          (r'(?:switch to|go to|bring up) (?:the |my )?(.+)', 'switch_to'),
                          (r'(?:close down|close|quit|exit|shut down|shut) (?:the |my )?(.+)', 'close_app'),
                          (r'open (?:the |my |a )?(.+)', 'open_item')]:
        match = re.fullmatch(pattern, text, re.I)
        if match:
            value = match[1].strip()
            if SITE.fullmatch(value) and name in ['open_item', 'switch_to']:
                return validate(Command('website', value))
            if name == 'close_app':
                value = re.sub(r'\band (?:then )?(?:close|quit|exit|shut) ', 'and ', value, flags=re.I)
                # "Shut down the laptop" is about the computer, not an app.
                if re.fullmatch(r'down|(?:down )?(?:computer|laptop|pc|system|machine)', value, re.I):
                    return None
            if TWO_REQUESTS.search(value):
                return None
            # Whisper sometimes mishears app names ("switch to Crow"). A hint to Whisper fixes that but also
            # changes the capitals in everything it writes, dictation included, so names are corrected here.
            value = MISHEARD.get(value.lower(), value)
            if name == 'open_item':
                value = re.sub(r'\s+(?:app|application|program)$', '', value, flags=re.I)  # "open the calculator app"
                if value.lower() == 'notes':
                    return Command('open_app', 'notes')
            if name in ['switch_to', 'close_app']:
                value = re.sub(r'(?<!this)(?<!that)(?<!last)(?<!current)\s+(?:app|window)$', '', value, flags=re.I)
            return validate(Command(name, value))
    return None


TAKE_CONTROL = re.compile(
    r'(?:(?:please|can you|could you)\s+)?(?:(?:take (?:over|control)|control|use)(?: of)?(?: (?:the|my|this))?(?: (?:screen|computer|laptop|pc|mouse))?'
    r'(?:,| and| to)+ |do this(?: task)?(?: for me)?[:,] ?|on (?:the|my) screen,? )', re.I)


# The whole computer, never an app: "shut down Notes" is left to close_app. Both always ask first.
MACHINE = r'(?: (?:down|off))?(?: (?:the|my|this) (?:mac|macbook|computer|laptop|pc|system|machine))?(?: (?:down|off))?(?: now)?'
POWER = re.compile(r'(?P<again>restart|reboot)' + r'(?: (?:the|my|this) (?:mac|macbook|computer|laptop|pc|system|machine))?(?: now)?|(?:shut ?down|power off|power down|(?:shut|turn|switch|power)(?= (?:the|my|this)\b.* (?:down|off)\b|(?: (?:down|off)) (?:the|my|this)\b)' + MACHINE + r')(?: (?:the|my|this) (?:mac|macbook|computer|laptop|pc|system|machine))?(?: now)?')
LOCK = re.compile(r'(?:(?:just|only|please) )?lock (?:it|(?:the|my|this) (?:mac|macbook|computer|laptop|pc|screen|system|machine))(?: (?:instead|now|please))?|lock screen')
QUIT_ME = re.compile(r'(?:(?:close|quit|exit|shut|shut down|turn off|switch off) (?:yourself|voice ?desk|leo|the assistant)(?: (?:down|off))?|(?:turn|switch) (?:yourself|leo) off|go away)')


TENS = dict(zip('ten twenty thirty forty fifty sixty seventy eighty ninety'.split(), range(10, 100, 10)))
LEVELS = {**{str(n): n for n in range(101)}, **WORDS, **TENS, 'zero': 0, 'hundred': 100, 'a hundred': 100, 'one hundred': 100,
          'max': 100, 'maximum': 100, 'full': 100, 'the max': 100, 'the maximum': 100, 'all the way up': 100, 'half': 50, 'halfway': 50,
          'min': 0, 'minimum': 0, 'the minimum': 0}
SOUND = r'(?:the )?(?:volume|sound|audio)(?: level)?'
LEVEL = r'(' + '|'.join(sorted(map(re.escape, LEVELS), key=len, reverse=True)) + r')(?: ?%| percent)?'
# Where the music is: Apple Music or a YouTube video in the browser.
WHERE = r'(?: (?:on|in|from) (?:the )?(apple music|music app|spotify|youtube|chrome|safari|(?:the )?browser))?'
PLAYING = r'(?:(?:the|this|that|my) )?(?:(apple music|youtube(?: video)?|video)|music|song|track|tune|playback)'
APPS = {'apple music': 'Music', 'music app': 'Music'}
SPEAKERS = rf'(?: (?:{SOUND}|it|the mac|my mac|the computer|the speakers?))?'


def media_command(lower):
    """The volume, and pausing, carrying on with or skipping the music or a YouTube video.
    Spotify has its own commands in online.py."""
    lower = lower.strip(' .!?,')
    if 'spotify' in lower:
        return None
    level = re.fullmatch(rf'(?:(?:set|turn|put|change|make) (?:{SOUND}|it) (?:to |at |up to |down to )?|{SOUND} (?:to |at )?){LEVEL}', lower) \
        or re.fullmatch(rf'{LEVEL} volume', lower)  # "Max volume", "50% volume". A number on its own is not about the volume.
    if level:
        return Command('set_volume', str(LEVELS[level[1]]))
    if re.fullmatch(rf'(?:turn {SOUND} all the way up|{SOUND} all the way up|max out {SOUND})', lower):
        return Command('set_volume', '100')
    if re.fullmatch(rf"what(?:'s| is) {SOUND}(?: at| set to)?|how loud is it|(?:tell me|check) {SOUND}", lower):
        return Command('volume_level')
    if re.fullmatch(rf'un ?-?mute{SPEAKERS}|turn {SOUND} (?:back )?on|sound on', lower):
        return Command('unmute')
    if re.fullmatch(rf'mute{SPEAKERS}|turn (?:off {SOUND}|{SOUND} off)|sound off', lower):
        return Command('mute')
    if re.fullmatch(rf'(?:reduce|lower|decrease) {SOUND}|{SOUND} down a (?:bit|little)|(?:much )?(?:quieter|softer)', lower):
        return Command('volume_down')
    if re.fullmatch(rf'(?:raise|increase) {SOUND}|{SOUND} up a (?:bit|little)|much louder', lower):
        return Command('volume_up')
    if re.fullmatch(rf'(?:play |skip to |go to )?(?:the )?next (?:song|track|one){WHERE}|skip (?:this |the )?(?:song|track)', lower):
        return Command('next_track')
    if re.fullmatch(rf'(?:play |go back to |go to )?(?:the )?(?:previous|last) (?:song|track|one){WHERE}|go back a (?:song|track)', lower):
        return Command('previous_track')
    # Not "stop it", which may be about Leo reading aloud.
    stop = re.fullmatch(rf'(?:pause|stop|hold)(?: playing)? {PLAYING}{WHERE}|pause it{WHERE}', lower)
    go = re.fullmatch(rf'(?:resume|unpause|continue(?: playing)?|keep playing|carry on with|play) (?:{PLAYING}|it)(?: again)?{WHERE}(?: again)?|unpause|play again', lower)
    found = stop or go
    if found:
        named = ' '.join(filter(None, found.groups())).lower()
        if go and lower.startswith('play ') and not named and not re.search(r'\b(?:it|again)\b', lower):
            return None  # "Play the song" or "play music" asks for something new, not to carry on.
        app = next((app for words, app in APPS.items() if words in named), 'YouTube' if named else '')
        return Command('pause_music' if stop else 'resume_music', app)
    return None


def notepad_command(raw):
    """What mac_notes.py understands, on Windows, where people also say “notepad”. Opening and closing Notepad itself is left to open_app and close_app."""
    said = re.sub(r'\bnote ?pad\b', 'notes', raw, flags=re.I)
    if re.fullmatch(r'(?:please )?(?:open|start|launch|show|go to|switch to)(?: up)?(?: the| my)? notes?(?: app)?', raw.strip(' .!?'), re.I):
        return 'open_app', 'notepad'
    found = mac_notes.parse(said)
    if re.fullmatch(r'(?:please )?(?:open )?(?:a )?new (?:incognito |private |inprivate )?window', raw.strip(' .!?'), re.I):
        return 'window_do', 'click|' + re.search(r'new .*window', raw, re.I)[0].lower()
    return None if found and said != raw and re.match(r'(?:quit|window)\b', found[1]) else found


def exact_command(text):
    """Exact control phrases bypass Ollama; literal dictation is never rewritten by it."""
    raw = text.strip()
    task = TAKE_CONTROL.match(raw)
    if task:
        return validate(Command(CONTROL, raw[task.end():].strip()))
    lower = raw.lower().rstrip('.!?').strip()
    if lower in {'type it', 'type it here', 'write it here', 'type the rest', 'carry on typing', 'continue typing'}:
        return Command('type_draft')
    power = POWER.fullmatch(lower)
    if power:
        return Command('restart' if power['again'] else 'shutdown')
    if QUIT_ME.fullmatch(lower):
        return Command('quit_assistant')
    if LOCK.fullmatch(lower):
        return Command('lock')
    media = media_command(lower)
    if media:
        return validate(media)
    in_window = mac_window.parse(raw) if sys.platform in ('darwin', 'win32') and lower not in ALIASES and lower[6:].replace(' ', '_') not in KEYS else None
    if in_window:
        return validate(Command('window_do', in_window))
    in_notes = mac_notes.parse(raw) if sys.platform == 'darwin' else notepad_command(raw) if sys.platform == 'win32' else None
    if in_notes:
        return validate(Command(*in_notes))
    writing = writing_request(raw)
    if writing and (writing[0] == 'compose' or writing[2]):
        mode, words, page, unfinished = writing
        return validate(Command('write', '|'.join([mode, page, unfinished, words])))
    if writing:
        return validate(Command('type', writing[1]))
    if lower.startswith('type '):
        return validate(Command('type', raw[5:].strip()))
    online = parse_online(raw)
    if online:
        return validate(Command(*online))
    bare = re.fullmatch(r'(?:search|look up)(?: for)? (.+?)[.!?]?', raw, re.I)
    if bare:
        return validate(Command(SEARCH_HERE, bare[1].strip()))
    if lower in ALIASES:
        return Command(ALIASES[lower])
    simple = lower.replace(' ', '_')
    if simple in NAMES - ({'type', 'open_app', 'website', 'grid', SEARCH_HERE} | NAMED_ACTIONS | FILE_ACTIONS | WRITING | NOTE_ACTIONS | WINDOW | {CONTROL} | QUERY_ACTIONS):
        return Command(simple)
    if lower.startswith('press '):
        key = lower[6:].replace(' ', '_')
        if key in KEYS:
            return Command(key)
    match = re.fullmatch(r'(grid|scroll up|scroll down|mouse up|mouse down|mouse left|mouse right) (\d+|one|two|three|four|five|six|seven|eight|nine|ten)', lower)
    if match:
        number = str(WORDS.get(match[2], match[2]))
        return validate(Command(match[1].replace(' ', '_'), number))
    for prefix, name in [('open website ', 'website'), ('search web for ', 'web_search')]:
        if lower.startswith(prefix):
            return validate(Command(name, raw[len(prefix):].strip().rstrip('.')))
    if lower.startswith('open '):
        app = lower[5:]
        app = APP_ALIASES.get(app, app)
        if app in set(APP_EXES) | set(mac.MAC_APPS):
            return Command('open_app', app)
    return None


def wake_pattern(wake):
    """The wake phrase as a pattern, with the other ways speech recognition writes the same sound."""
    return {'assistant': 'assistan(?:t|ce)', 'leo': '(?:leo|lio|leeo|leel|leon|neo|hellio|paleo|assistan(?:t|ce))'}.get(wake.lower(), re.escape(wake))


def wake_command(text, wake='assistant'):
    # Require the wake phrase at the start, not somewhere in TV audio or dictation. One short word before it is fine:
    # people say "um, assistant", which speech recognition also writes as "arm, assistant" or "I'm assistant".
    said = wake_pattern(wake)
    start = r"^\s*(?:(?:hey|hi|hello|ok|okay|um+|uh+|so|now|yes|please|i'm)[\s,.!]+|[\w']+[,.!?]\s+){0,2}"
    match = re.match(start + said + r'\b[\s,.:;!?-]*(.*)$', text, re.I) \
        or re.match(r'^.*?[.!?]\s+' + said + r'(?:[,.:;!?]+\s*(.*))?$', text, re.I)  # Straight after another sentence.
    if not match:
        return None
    command = (match[1] or '').strip()
    return wake_command(command, wake) if re.match(said + r'\b', command, re.I) else command


def hear(text, wake='assistant', awake=False):
    """Decide what to do with one hands-free utterance: ('run' | 'awake' | 'ignored', words).

    People often say the wake phrase, pause, then give the command. The pause ends the first
    recording, so the wake phrase alone means: take the next utterance as the command.
    """
    command = wake_command(text, wake)
    if command:
        return 'run', command
    if command == '':
        return 'awake', text
    if awake and text:
        return 'run', text
    called = called_later(text, wake)
    return ('run', called) if called else ('ignored', text)


NOT_CALLING = set('the a an my your our their his her this that some any no new personal virtual ai voice teaching shop sales medical google'.split())


def called_later(text, wake='assistant'):
    """The command after a wake phrase in the middle of other talk, such as when people are chatting nearby.

    Only for something that is clearly a command, because "my assistant opened it" is just conversation.
    """
    for match in reversed(list(re.finditer(r'\b' + re.escape(wake) + r'\b[\s,.:;!?-]*', text, re.I))):
        before = re.findall(r"[\w']+", text[:match.start()].lower())
        command = text[match.end():].strip()
        if command and not (before and before[-1] in NOT_CALLING):
            try:
                if fast_command(command):
                    return command
            except ValueError:
                pass
    return ''


def grid_cell(bounds, number):
    x0, y0, x1, y1 = bounds
    row, col = divmod(int(number) - 1, 3)
    return (x0 + (x1-x0)*col/3, y0 + (y1-y0)*row/3,
            x0 + (x1-x0)*(col+1)/3, y0 + (y1-y0)*(row+1)/3)


class Desktop:
    def __init__(self, config):
        self.config = config
        self.opened = []  # What Voice Desk opened: (name, windows that were already there).

    def foreground(self):
        if sys.platform == 'darwin':
            return mac.frontmost()
        if sys.platform != 'win32':
            return 0
        api = ctypes.windll.user32
        api.GetForegroundWindow.restype = ctypes.c_void_p
        return api.GetForegroundWindow() or 0

    def is_ours(self, hwnd):
        if sys.platform == 'darwin':
            return mac.is_ours(hwnd)
        if sys.platform != 'win32' or not hwnd:
            return False
        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
        return pid.value == os.getpid()

    def title(self, hwnd):
        if hwnd and sys.platform == 'darwin':
            return mac.app_name(hwnd)
        if not hwnd or sys.platform != 'win32':
            return 'unknown window'
        buf = ctypes.create_unicode_buffer(512)
        ctypes.windll.user32.GetWindowTextW(ctypes.c_void_p(hwnd), buf, 512)
        return buf.value or 'untitled window'

    def focus(self, target):
        if not target or self.is_ours(target):
            raise ValueError('First select the app you want to control, then speak a command.')
        current = self.foreground()
        if current != target:
            if current and not self.is_ours(current):
                raise ValueError('The active window changed while processing. Repeat the command in the intended app.')
            if sys.platform == 'darwin':
                mac.activate(target)
            else:
                api = ctypes.windll.user32
                if not api.IsWindow(ctypes.c_void_p(target)):
                    raise ValueError('The target window has closed.')
                if api.IsIconic(ctypes.c_void_p(target)):
                    api.ShowWindow(ctypes.c_void_p(target), 9)
                api.SetForegroundWindow(ctypes.c_void_p(target))
            for _ in range(10):
                time.sleep(0.1)
                if self.foreground() == target:
                    break
            else:
                raise ValueError('The system blocked focus restoration. Select the intended app and try hands-free mode.')

    def open_app(self, name):
        if sys.platform == 'darwin':
            return mac.open_app(name, self.config)
        if name == 'chrome':
            from core import chrome_path
            path = chrome_path(self.config)
        elif name in self.config.get('applications', {}):
            # Trusted local config, never model-generated paths/arguments.
            path = self.config['applications'][name]
        elif name in APP_EXES:
            filename = APP_EXES[name]
            path = shutil.which(filename)
            if not path:
                import winreg
                for hive in [winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE]:
                    for access in [winreg.KEY_READ, winreg.KEY_READ | winreg.KEY_WOW64_32KEY]:
                        try:
                            key_path = 'Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\' + filename
                            with winreg.OpenKey(hive, key_path, 0, access) as key:
                                path = winreg.QueryValueEx(key, '')[0].strip('"')
                            break
                        except OSError:
                            pass
                    if path:
                        break
        else:
            path = None
        if path and Path(path).is_file() and Path(path).suffix.lower() == '.exe':
            subprocess.Popen([str(path)])
            return f'Opening {name}.'
        # Not one of the built-in names: look through everything installed.
        score, title, app_id = computer.APPS.match(name)
        if not score:
            raise ValueError(f'I couldn’t find an app called “{name}”.')
        computer.start_app(app_id)
        return f'Opening {title}.'

    def known_folder(self, title):
        from core import folder_path
        return folder_path(title, self.config)

    def prepare_change(self, command, cancel_event=None, target=0):
        """Find the file or windows meant and describe what would happen, without doing it."""
        if command.name == 'note_remove' and sys.platform == 'darwin':
            return mac_notes.prepare(self, validate(command).value, target, cancel_event)
        if command.name == 'note_remove' and sys.platform == 'win32':
            import win_notes
            return win_notes.prepare(self, validate(command).value, target, cancel_event)
        if sys.platform != 'win32':
            raise ValueError('This needs Windows.')
        if command.name == 'close_app':
            return computer.prepare_close(validate(command).value, self.opened, target)
        return file_changes.prepare(validate(command), self.known_folder, cancel_event)

    def use_computer(self, name, value, cancel_event=None):
        if name in ['open_item', 'open_file', 'open_folder']:
            kind = {'open_item': 'any', 'open_file': 'file', 'open_folder': 'folder'}[name]
            own = {app.lower(): app for app in self.config.get('applications', {})}
            if kind == 'any' and value.lower() in own:
                return self.open_app(own[value.lower()])
            return computer.open_anything(value, kind, self.known_folder, cancel_event)
        if name == 'find_item':
            return computer.find_anything(value, cancel_event)
        if name == 'switch_to':
            return computer.switch_to(value)
        if name == 'settings_page':
            return computer.open_settings(value)
        if name == 'screenshot':
            import pyautogui as pg
            pg.hotkey('win', 'printscreen')
            return 'Screenshot saved in Pictures, in the Screenshots folder.'
        return computer.change_brightness(10 if name == 'brightness_up' else -10)

    def execute(self, command, target=0, confirmed=False, cancel_event=None):
        if isinstance(command, file_changes.FileChange) or command.name in FILE_ACTIONS:
            if not confirmed or not isinstance(command, file_changes.FileChange):
                raise ValueError('This change needs to be shown to you and confirmed first.')
            computer.cancelled(cancel_event)
            return file_changes.apply(command, self.known_folder)
        if isinstance(command, mac_notes.NoteChange) or command.name == 'note_remove':
            if not confirmed or not isinstance(command, mac_notes.NoteChange):
                raise ValueError('This change needs to be shown to you and confirmed first.')
            computer.cancelled(cancel_event)
            if sys.platform == 'win32':
                import win_notes
                return win_notes.apply(self, command, cancel_event)
            return mac_notes.apply(self, command, cancel_event)
        if isinstance(command, mac_apps.Ask):
            if not confirmed:
                raise ValueError('This action needs a pending confirmation.')
            computer.cancelled(cancel_event)
            return command.do()
        if isinstance(command, computer.CloseApps):
            if not confirmed:
                raise ValueError('This action needs a pending confirmation.')
            computer.cancelled(cancel_event)
            return computer.close_windows(command)
        validate(command)
        if cancel_event and cancel_event.is_set():
            raise ValueError('Command cancelled.')
        name, value = command.name, command.value
        if name in UI_ACTIONS:
            raise ValueError('This command belongs to the assistant interface.')
        if name in CONFIRM_ACTIONS and not confirmed:
            raise ValueError('This action needs a pending confirmation.')
        if name == 'close_app' and sys.platform == 'darwin':
            if re.fullmatch(r'(?:this|it|that|the|current)(?: (?:app|window|one))?', value, re.I):
                value = mac.app_name(target)
            return mac_apps.close(value)
        if name == 'close_app':
            raise ValueError('The windows to close need to be shown to you first.')
        if sys.platform == 'win32':
            done = self.sound_on_windows(name, value, cancel_event)
            if done:
                return done
        if name == 'play_song':
            # Your own songs play in Apple Music; the rest are searched for there. YouTube only when it is named.
            name = 'music_play' if sys.platform == 'darwin' else 'youtube_play'
            command = Command(name, value)
        if name in ('pause_music', 'resume_music') and sys.platform != 'darwin':
            name, command = 'play_pause', Command('play_pause')
        if name in ('set_volume', 'volume_level') and sys.platform != 'darwin':
            raise ValueError('Setting the volume to a number works on a Mac. Say “volume up” or “volume down”.')
        if name == 'unmute' and sys.platform != 'darwin':
            name, command = 'mute', Command('mute')  # Windows only has the mute key, which switches.
        if name == 'music_play':
            if sys.platform != 'darwin':
                raise ValueError('That needs the Music app on a Mac.')
            try:
                return mac_apps.play_music(value)
            except mac_apps.NotInLibrary:
                try:
                    return mac_apps.play_from_store(re.sub(r'\b(?:the |a )?songs?\b', '', value, flags=re.I).strip() or value)
                except Exception:
                    pass  # Couldn't press play, so show the search instead.
                return mac_apps.search_store(re.sub(r'\b(?:the |a )?songs?\b', '', value, flags=re.I).strip() or value)
        if name.startswith(('spotify_', 'open_spotify')) and name != 'spotify_devices' and sys.platform == 'darwin' and mac_apps.has_spotify():
            return mac_apps.spotify(name, value)
        if name in ONLINE_ACTIONS:
            result = run_online(name, value, self.config, cancel_event)
            if name == 'youtube_play' and sys.platform == 'darwin' and 'first YouTube result' in result:
                # Say it is playing only when the browser really makes sound.
                return f'Playing {value} on YouTube.' if mac_apps.start_browser_video() else f'I’ve opened {value} on YouTube. If it doesn’t start, click play.'
            return result
        if sys.platform not in ('win32', 'darwin'):
            raise ValueError('Desktop controls in this version require Windows or macOS.')
        if name == 'note_edit':
            if sys.platform != 'darwin':
                if sys.platform == 'win32':
                    import win_notes
                    return win_notes.run(self, value, target, cancel_event)
                raise ValueError('This needs Notes on a Mac.')
            return mac_notes.run(self, value, target, cancel_event)
        if name in WINDOW:
            if sys.platform != 'darwin':
                if sys.platform == 'win32':
                    import win_window
                    return win_window.run(value, target)
                raise ValueError('This needs a Mac.')
            return mac_window.run(value, target)
        if name not in GLOBAL_ACTIONS and not (sys.platform == 'darwin' and name == 'show_desktop'):
            self.focus(target)
        if sys.platform == 'darwin':
            return self.execute_mac(command, target, cancel_event)
        if name in ['open_app', 'open_item', 'open_file', 'open_folder']:
            before = {window[0] for window in computer.open_windows()}
            result = self.open_app(value) if name == 'open_app' else self.use_computer(name, value, cancel_event)
            self.opened = [*self.opened[-19:], (value, before)]
            return result
        elif name in COMPUTER_ACTIONS:
            return self.use_computer(name, value, cancel_event)
        elif name == 'website':
            if not self.config.get('allow_web', False):
                raise ValueError('Web browsing is disabled. Enable allow_web in config.json to use it online.')
            url = 'https://' + value
            if not webbrowser.open(url, new=2):
                raise ValueError('Could not open your browser.')
        elif name == 'lock':
            ctypes.windll.user32.LockWorkStation()
        elif name in ['shutdown', 'restart', 'cancel_shutdown']:
            exe = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/shutdown.exe')
            # A positive Windows shutdown timeout implies /f. Use zero, without /f.
            args = ['/a'] if name == 'cancel_shutdown' else ['/s' if name == 'shutdown' else '/r', '/t', '0']
            subprocess.run([exe, *args], check=True, capture_output=True)
        elif name in ['minimize', 'maximize']:
            ctypes.windll.user32.ShowWindow(ctypes.c_void_p(target), 6 if name == 'minimize' else 3)
        else:
            self.pointer_and_keys(name, value, target, cancel_event, SHORTCUTS)
        return self.done(name, value)

    @staticmethod
    def done(name, value):
        if name in ['shutdown', 'restart']:
            return 'Requested immediate ' + name + '. Open apps may ask you to save your work.'
        return 'Done: ' + name.replace('_', ' ') + (f' {value}' if name != 'type' and value else '')

    def sound_on_windows(self, name, value, cancel_event=None):
        """Music, videos and the volume on Windows. None when this is another kind of command, or is done the usual way."""
        import win_apps
        import win_sound
        if name in VOLUME:
            return win_sound.volume(name, int(value)) if name == 'set_volume' else win_sound.volume(name)
        if name in ('pause_music', 'resume_music'):
            return win_apps.pause_or_resume(name, value)
        if name in ('play_song', 'music_play'):
            try:  # Your own songs first.
                return win_apps.play_music(value)
            except win_apps.NotInLibrary:
                if name == 'music_play':
                    return win_apps.search_store(value)
                if self.config.get('allow_spotify') and not self.config.get('spotify_client_id') and win_apps.has_spotify():
                    return win_apps.spotify_play(value)
                return self.play_on_youtube(value, cancel_event)
        if name == 'youtube_play':
            return self.play_on_youtube(value, cancel_event)
        if name.startswith(('spotify_', 'open_spotify')) and name != 'spotify_devices' and not self.config.get('spotify_client_id') and win_apps.has_spotify():
            return win_apps.spotify(name, value)  # The installed app, without setting anything up.
        return None

    def play_on_youtube(self, value, cancel_event=None):
        import win_apps
        result = run_online('youtube_play', value, self.config, cancel_event)
        if 'first YouTube result' not in result:
            return result
        # Say it is playing only when the browser really makes sound.
        return f'Playing {value} on YouTube.' if win_apps.start_browser_video() else f'I’ve opened {value} on YouTube. If it doesn’t start, click play.'

    def execute_mac(self, command, target, cancel_event=None):
        name, value = command.name, command.value
        if name == 'open_app' and value != 'notes' and value not in self.config.get('applications', {}):
            return mac_apps.open_app(value)
        if name in ('open_item', 'open_file', 'open_folder'):
            own = {app.lower(): app for app in self.config.get('applications', {})}
            if name == 'open_item' and value.lower() in own:
                self.open_app(own[value.lower()])
                return f'Opened {value}.'
            return mac_apps.open_anything(value, {'open_item': 'any', 'open_file': 'file', 'open_folder': 'folder'}[name], cancel_event)
        if name == 'find_item':
            found = mac_apps.files(value)
            if not found:
                raise ValueError(f'I couldn’t find anything called {value} in your files.')
            subprocess.run(['open', '-R', str(found[0])], timeout=20)
            return f'Showing {found[0].name} in Finder.'
        if name == 'switch_to':
            return mac_apps.switch_to(value)
        if name == 'settings_page':
            return mac_apps.open_settings(value)
        if name in VOLUME:
            return mac_apps.volume(name, int(value)) if name == 'set_volume' else mac_apps.volume(name)
        if name == 'open_app':
            self.open_app(value)
        elif name == 'website':
            if not self.config.get('allow_web', False):
                raise ValueError('Web browsing is disabled. Enable allow_web in config.json to use it online.')
            if not webbrowser.open('https://' + value, new=2):
                raise ValueError('Could not open your browser.')
        elif name == 'lock':
            mac.lock()
        elif name in ['shutdown', 'restart', 'cancel_shutdown']:
            mac.power(name)
        elif name in ('pause_music', 'resume_music'):
            return mac_apps.pause_or_resume(name, value)
        elif name in mac.MEDIA_KEYS:
            if not mac.keys_allowed() and name != 'mute':
                return mac_apps.player(name)
            mac.media_key(name)
        elif name in mac.WINDOW_ACTIONS:
            if name != 'show_desktop':
                mac_window.allowed(target)
            mac.window_action(name, target)
        elif name in POINTER and not mac.keys_allowed():
            # macOS blocks made-up mouse events, but the chosen apps can be used through Accessibility.
            if name.startswith('mouse_'):
                mac_window.nudge_mouse(name, int(value or 100))
            elif name.startswith('scroll_'):
                return mac_window.scroll(target, name[7:], int(value or 0))
            else:
                return mac_window.click_at(target, name)
        elif name == 'save' and mac_screen.bundle(target) == mac_screen.PAGES['notes']:
            return 'Notes saves everything by itself, so your work is safe.'
        elif not self.without_keys(name, value, target):
            mac.require_keys()
            self.pointer_and_keys(name, value, target, cancel_event, mac.MAC_SHORTCUTS)
        return self.done(name, value)

    @staticmethod
    def without_keys(name, value, target):
        """Typing and ⌘ shortcuts through the app's own text box and menus, which works when macOS only
        allows chosen apps. False when that isn't possible, so key presses are needed."""
        mac_window.allowed(target)
        if name in ('type', 'paste', 'copy', 'cut', 'select_all', 'enter', 'backspace') and mac_screen.bundle(target) == mac_screen.PAGES['notes'] and not mac_screen.writing_box(target):
            # After opening Notes, the list has the keyboard. These words are meant for the note itself.
            notes = mac_notes.Notes(Desktop({}))
            notes.pid = target
            notes.into_text()
        if name == 'type':
            return mac_screen.type_at_cursor(target, value)
        if name in ('enter', 'backspace') and mac_screen.bundle(target) in mac_screen.PAGES.values():
            return mac_screen.type_at_cursor(target, '\n' if name == 'enter' else '', back=int(name == 'backspace'))
        return name in mac.MAC_SHORTCUTS and mac_screen.shortcut(target, mac.MAC_SHORTCUTS[name])

    def pointer_and_keys(self, name, value, target, cancel_event, shortcuts):
        import pyautogui as pg
        pg.FAILSAFE = True
        pg.PAUSE = 0.1
        # PyAutoGUI drops Shift on macOS ("Hello" → "hello"), so type Unicode there.
        write = (lambda text: (pg.failSafeCheck(), mac.type_text(text))) if sys.platform == 'darwin' \
            else (lambda text: pg.write(text, interval=0.02))
        if name in shortcuts:
            pg.hotkey(*shortcuts[name], interval=0.05)
        elif name in KEYS:
            pg.press(KEYS[name])
        elif name == 'type' and sys.platform != 'darwin':
            pg.failSafeCheck()
            if not put_text(value, lambda: self.foreground() == target and not (cancel_event and cancel_event.is_set())):
                raise ValueError('Typing stopped because the window changed or you cancelled.')
        elif name == 'type':
            # Chunk typing so corner fail-safe is checked throughout a long sentence.
            for offset in range(0, len(value), 20):
                if cancel_event and cancel_event.is_set():
                    raise ValueError('Dictation cancelled.')
                if self.foreground() != target:
                    raise ValueError('Window changed during dictation; stopped typing.')
                write(value[offset:offset+20])
        elif name in ['click', 'double_click', 'right_click']:
            pg.click(clicks=2 if name == 'double_click' else 1,
                     button='right' if name == 'right_click' else 'left', interval=0.12)
        elif name.startswith('scroll_'):
            pg.scroll(min(int(value or 5), 30) * (1 if name == 'scroll_up' else -1))
        elif name.startswith('mouse_'):
            amount = int(value or 100)
            dx, dy = {'mouse_left': (-amount, 0), 'mouse_right': (amount, 0),
                      'mouse_up': (0, -amount), 'mouse_down': (0, amount)}[name]
            pos = pg.position()
            width, height = pg.size()
            pg.moveTo(max(1, min(width-2, pos.x+dx)), max(1, min(height-2, pos.y+dy)), 0.2)
        else:
            raise ValueError('This command is not available on this computer.')
