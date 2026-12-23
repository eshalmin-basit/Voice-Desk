"""Apps, music and videos on Windows: the same things mac_apps.py does on a Mac.

Finding, opening and closing apps and files is in computer.py. This adds hiding them, opening pages in the browser that was
used last, playing songs from the Music folder, Spotify, pausing whatever plays, and friendly offers.
"""
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode
import computer
import mac_apps
import win_sound
from win_screen import wait_until
from mac_apps import NotInLibrary, WISH, find_song, playlist_asked

# What people call a browser, and the program it is.
BROWSERS = {'Google Chrome': 'chrome.exe', 'Microsoft Edge': 'msedge.exe', 'Firefox': 'firefox.exe', 'Brave Browser': 'brave.exe', 'Opera': 'opera.exe',
            'Vivaldi': 'vivaldi.exe', 'Zen': 'zen.exe', 'Arc': 'arc.exe'}
SONGS = {'.mp3', '.m4a', '.flac', '.wav', '.wma', '.aac', '.ogg', '.opus'}
PLAYLISTS = {'.m3u', '.m3u8', '.wpl', '.zpl', '.pls'}


def running():
    """Open windows, front to back, as (app name, window handle). Each app once."""
    found = {}
    for handle, _, app in computer.open_windows():
        found.setdefault(computer.shown_name(app), handle)
    return list(found.items())


def installed():
    if not computer.APPS.found:
        computer.APPS.load()
    return computer.APPS.found


def browser_of(handle):
    """'Google Chrome' for a Chrome window, or ''."""
    exe = computer.program_of(handle) + '.exe' if handle else ''
    return next((name for name, program in BROWSERS.items() if program == exe), '')


def browser_named(name):
    """The browser this name means, such as "chrome" for Google Chrome, or ''."""
    name = re.sub(r' (?:browser|app)$', '', (name or '').lower().strip())
    return next((full for full in BROWSERS if name and name in (full.lower(), re.sub(r'^(?:google|microsoft) | browser$', '', full.lower()))), '')


def program_path(exe):
    """Where Windows says this program is, or ''."""
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, 'Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\' + exe) as key:
                path = winreg.QueryValueEx(key, '')[0].strip('"')
            if Path(path).is_file():
                return path
        except OSError:
            pass
    return ''


def default_browser():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice') as key:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, winreg.QueryValueEx(key, 'ProgId')[0] + r'\shell\open\command') as command:
                exe = re.search(r'([^\\"]+\.exe)', winreg.QueryValueEx(command, '')[0], re.I)
        return next((name for name, program in BROWSERS.items() if exe and program == exe[1].lower()), '')
    except OSError:
        return ''


def open_in(browser, url):
    """Open a page in this browser. False when it isn't there, so the default one is used."""
    path = program_path(BROWSERS.get(browser, '')) if browser in BROWSERS else ''
    if not path or not re.match(r'https://', url):
        return False
    subprocess.Popen([path, url])
    return True


def hide(asked):
    """Windows has no hiding, so the app's windows go down to the taskbar."""
    import ctypes
    windows = computer.named_windows(asked, computer.open_windows())
    if not windows:
        raise ValueError(f'{asked} isn’t open.')
    for handle, _, _ in windows:
        ctypes.windll.user32.ShowWindow(ctypes.c_void_p(handle), 6)
    return f'Hid {computer.shown_name(windows[0][2])}.'


# ---- your own songs ------------------------------------------------------

def music_folder():
    from core import folder_path
    try:
        return str(folder_path('Music', {}))
    except ValueError:
        return ''


def library(folder=None):
    """[(song, artist, path)] from the names in the Music folder: "Arijit Singh - Tum Hi Ho.mp3", or folders per artist."""
    folder, found = folder if folder is not None else music_folder(), []
    for name, path, is_folder in computer.walk([folder] if folder else [], True, seconds=6):
        stem, ending = os.path.splitext(name)
        if is_folder or ending.lower() not in SONGS:
            continue
        stem = re.sub(r'^\d{1,3}(?:[.)]| -)?\s+', '', stem)  # The number of the track.
        artist, dash, title = stem.partition(' - ')
        above = '' if os.path.dirname(path) == folder else ', '.join(Path(path).relative_to(folder).parts[:-1])
        found.append((title, artist, path) if dash else (stem, above, path))
    return found


def playlists(folder=None):
    folder = folder if folder is not None else music_folder()
    return [(os.path.splitext(name)[0], '', path) for name, path, is_folder in computer.walk([folder] if folder else [], True, seconds=6)
            if not is_folder and os.path.splitext(name)[1].lower() in PLAYLISTS]


def play_music(asked=''):
    """Play a song or playlist from the Music folder, or carry on with the music when nothing is named."""
    if not asked.strip():
        try:
            return player('resume_music', 'Music')
        except ValueError:
            pass
        songs = library()
        if not songs:
            raise ValueError('There are no songs in your Music folder yet. Say “play”, and the name of a song, to find it on YouTube.')
        os.startfile(songs[0][2])
        return f'Playing {songs[0][0]}.'
    wanted = playlist_asked(asked)
    song = None if wanted else find_song(asked, library())
    if song:
        os.startfile(song[2])
        artist = re.split(r',| & ', song[1])[0].strip()
        return f'Playing {song[0]}' + (f' by {artist}' if artist else '') + '.'
    lists = playlists()
    chosen = find_song(wanted or asked, lists) or (lists[0] if wanted == '' and lists else None)
    if chosen:
        os.startfile(chosen[2])
        return f'Playing your {chosen[0]} playlist.'
    if wanted is not None:
        raise ValueError(f'I couldn’t find a playlist called {wanted}. Your playlists are {", ".join(name for name, _, _ in lists[:6])}.' if lists
                         else 'There are no playlists in your Music folder yet.')
    raise NotInLibrary(asked)


def search_store(asked):
    """Look for a song in Apple Music, for one that isn't in the Music folder."""
    import webbrowser
    if not webbrowser.open('https://music.apple.com/search?' + urlencode({'term': asked}), new=2):
        raise ValueError('Could not open your browser.')
    return f'{asked[:1].upper()}{asked[1:]} isn’t in your Music folder, so I’ve searched for it in Apple Music.'


# ---- whatever is playing -------------------------------------------------

SWITCH = 'I couldn’t see what is playing, so I pressed the play and pause key.'
NOTHING = 'Nothing is playing. Open a song or a video first.'


def press_play_key():
    import pyautogui as pg
    pg.press('playpause')
    return SWITCH


def meant(app, items):
    wanted = {'YouTube': 'browser'}.get(app, app)
    return [item for item in items if not app or item['kind'] == wanted]


def said(item):
    return 'video' if item['kind'] == 'browser' else 'music'


def pause_or_resume(name, app=''):
    """Pause or carry on with a YouTube video, Spotify or another player, whichever was asked for or is playing."""
    if name == 'resume_music' and app == 'Music':
        return play_music('')
    return player(name, app)


def player(name, app=''):
    """Play, pause or skip in the player that was meant: the one playing, then the one that was paused."""
    try:
        items = meant(app, win_sound.sessions())
    except win_sound.NoControls:
        return press_play_key() if name in ('pause_music', 'resume_music', 'play_pause') else 'I couldn’t reach the player.'
    playing, paused = ([item for item in items if item['status'] == status] for status in ('Playing', 'Paused'))
    if name == 'pause_music' or name == 'play_pause' and playing:
        if not playing:
            raise ValueError(NOTHING) if not paused else ValueError(f'The {said(paused[0])} is already paused.')
        done = [item for item in playing if win_sound.tell(item['app'], 'pause')]
        if not done:
            raise ValueError('That player didn’t pause. Try its own button.')
        return f'Paused the {said(done[0])}.'
    if name in ('resume_music', 'play_pause'):
        if playing:
            raise ValueError(f'The {said(playing[0])} is already playing.')
        # A player that was stopped can often be started again as well.
        for item in paused + [item for item in items if item not in paused]:
            if win_sound.tell(item['app'], 'play'):
                return 'Playing the video again.' if item['kind'] == 'browser' else f'Now playing {item["title"]}.' if item['title'] else 'Playing your music again.'
        raise ValueError(NOTHING)
    for item in playing + paused:
        if win_sound.tell(item['app'], {'next_track': 'next', 'previous_track': 'previous'}[name]):
            time.sleep(0.8)
            now = next((s for s in win_sound.sessions() if s['app'] == item['app']), item)
            return f'Now playing {now["title"]}.' if now['title'] else 'Skipped to the next one.' if name == 'next_track' else 'Went back one.'
    raise ValueError(NOTHING)


def music_playing():
    """Whether a music app is playing right now. A video in a browser is left alone."""
    return any(item['status'] == 'Playing' and item['kind'] != 'browser' for item in win_sound.sessions())


def start_browser_video(seconds=6):
    """Whether the video that was just opened starts by itself. Browsers often block that, and then it is started once."""
    asked, deadline = False, time.monotonic() + seconds
    while True:
        try:
            videos = [item for item in win_sound.sessions() if item['kind'] == 'browser']
        except win_sound.NoControls:
            return False
        if any(item['status'] == 'Playing' for item in videos):
            return True
        if time.monotonic() >= deadline:
            if asked or not videos:
                return False
            asked, deadline = win_sound.tell(videos[0]['app'], 'play'), time.monotonic() + 3
        time.sleep(0.4)


# ---- Spotify, for when no Spotify account is connected in Settings --------

def has_spotify():
    try:
        return any(name.lower() == 'spotify' for name in installed())
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def open_spotify():
    computer.start_app(next(app for name, app in installed().items() if name.lower() == 'spotify'))


def spotify(name, asked=''):
    """Spotify commands, in the Spotify app."""
    if name == 'open_spotify':
        open_spotify()
        return 'Opened Spotify.'
    if name == 'spotify_search':
        spotify_find(asked)
        return f'Here’s {asked} in Spotify.'
    if name == 'spotify_play':
        return spotify_play(asked)
    return player({'spotify_pause': 'pause_music', 'spotify_resume': 'resume_music', 'spotify_next': 'next_track', 'spotify_previous': 'previous_track'}[name], 'Spotify')


_searched = ['']  # The last search that worked.


def spotify_window():
    return next((handle for handle, _, _ in computer.open_windows() if computer.program_of(handle) == 'spotify'), 0)


def spotify_results(window):
    """(what is in the search box, [(title, 'Song • Artist', its Play button)]), from the top down."""
    import win_window
    found = win_window.each(window, everything=True)
    box = next((element for number, name, element in found if number in (win_window.COMBO, win_window.EDIT) and 'want to play' in name.lower()), None)
    results, start = [], next((n for n, item in enumerate(found) if item[1] == 'Search results'), len(found))
    for number, name, element in found[start:]:
        if number == 50026 and name:  # A new result begins with a group that has its name.
            results.append([name, '', None])
        elif results and number == 50029 and ' • ' in name and not results[-1][1]:
            results[-1][1] = name
        elif results and number == 50000 and results[-1][2] is None and re.match(r'(?:play|pause)\b', name, re.I):
            results[-1][2] = element
    return box, [tuple(result) for result in results if result[2] is not None]


def pick(asked, results):
    """The result with all the words that were said, and otherwise Spotify's own first choice: it copes with misheard names."""
    wanted = said_words(asked)
    return next((r for r in results if wanted and wanted <= set(re.findall(r'\w+', f'{r[0]} {r[1]}'.lower()))), results[0] if results else None)


def spotify_find(asked):
    """Search in the Spotify app. Its search links are ignored once it shows a search, so the words go into its own search box."""
    asked = ' '.join(re.sub(r'[^\w\s]+', ' ', re.sub(r"['’]", '', asked)).split()) or asked  # An apostrophe makes Spotify keep the old page.
    import screen
    import win_window
    screen.start_thread()
    window = spotify_window()
    if not window:
        open_spotify()
        window = wait_until(spotify_window, 15, 0.3)
        if not window:
            raise ValueError('Spotify didn’t open.')
    computer.bring_forward(window)

    def look():
        try:
            return spotify_results(window)
        except Exception:  # The page is changing right now.
            return None, []
    box, before = wait_until(lambda: (found := look())[0] is not None and found, 12, 0.3) or (None, [])
    if box is None:
        raise ValueError('I couldn’t find Spotify’s search box.')
    titles = [result[:2] for result in before]
    for pause in (0.8, 1.2, 1.6):  # Spotify sometimes misses a search, so do it again, a little slower.
        field = win_window.pattern(box, win_window.VALUE)
        same = field.CurrentValue == asked == _searched[0]  # These results are for this very search.
        box.SetFocus()
        field.SetValue('')
        time.sleep(pause / 2)
        field.SetValue(asked)
        time.sleep(pause)
        if win_window.enter_in(window, box):
            results = settled(lambda: look()[1], asked, titles, same, 4.0)
            if results:
                _searched[0] = asked
                return results
        box = look()[0] or box
    raise ValueError(f'I couldn’t find {asked} on Spotify.')


def said_words(asked):
    return {word for word in re.findall(r'\w+', re.sub(r"['’]", '', asked.lower())) if word not in ('the', 'a', 'song', 'by', 'and', 'of', 'i', 'im')}


def settled(look, asked, before, same=False, seconds=9.0):
    """Wait for the results of this search. The old ones stay on the page for a while, and are never played by mistake."""
    wanted, last, began = said_words(asked), None, time.monotonic()
    while time.monotonic() < began + seconds:
        time.sleep(0.35)
        results = look()
        names = [result[:2] for result in results]
        found = [set(re.findall(r'\w+', ' '.join(name).lower())) for name in names[:8]]
        waited = time.monotonic() - began > seconds / 2
        if names[:8] == before[:8]:  # Perhaps still the old list, such as another song by the same singer.
            right = same or any(wanted <= words for words in found)
        else:  # Misheard names may not be in the results at all, so a new list without them is taken too, after a longer wait.
            right = any(wanted & words for words in found) or waited
        if names and names == last and right:
            return results
        last = names
    return []


def spotify_play(asked):
    """Find a song in the Spotify app and play it. Says so only when it really plays."""
    import win_window
    result = pick(asked, spotify_find(asked))
    if not result:
        raise ValueError(f'I couldn’t find {asked} on Spotify.')
    title, about, button = result
    was = [item['title'] for item in win_sound.sessions() if item['kind'] == 'Spotify']
    if not button.CurrentName.lower().startswith('pause'):  # That would stop it: it is playing already.
        win_window.activate(button)
    else:
        was = []

    def playing():
        return next((item for item in win_sound.sessions() if item['kind'] == 'Spotify' and item['status'] == 'Playing'), None)
    simple = lambda text: re.sub(r'\W', '', text.lower())
    now = wait_until(lambda: (item := playing()) and (simple(title)[:8] in simple(item['title']) or item['title'] not in was) and item, 6, 0.3)
    if not now:
        raise ValueError(f'Spotify found {title}, but it didn’t start playing.')
    return f'Playing {now["title"] or title}' + (f' by {now["artist"]}' if now['artist'] else '') + ' on Spotify.'


# ---- friendly offers -----------------------------------------------------

INVITES = {
    'Spotify': 'Shall I put Spotify on for you?', 'Apple Music': 'Shall I open Apple Music to lift your mood?', 'Notepad': 'Shall I open Notepad so you can jot something down?',
    'Photos': 'Fancy a look through your photos?', 'WhatsApp': 'Want me to open WhatsApp so you can catch up with friends?', 'Calendar': 'Shall I open your calendar to see what’s coming up?',
    'Outlook': 'Want me to open Outlook so you can check your inbox?', 'Weather': 'Want me to open Weather before you head out?', 'Prime Video': 'Movie time? I can open Prime Video for you.',
    'Netflix': 'Movie time? I can open Netflix for you.', 'Calculator': 'Any sums to do? I can open Calculator.', 'Visual Studio Code': 'Ready to write some code? I can open Visual Studio Code.',
    'Word': 'Writing a longer document? I can open Word.', 'Excel': 'Need a spreadsheet? I can open Excel.', 'PowerPoint': 'Got a presentation coming up? I can open PowerPoint.',
    'Clock': 'Need a timer or an alarm? I can open Clock.', 'Paint': 'Got an idea to sketch? I can open Paint.', 'Sticky Notes': 'Need a quick sticky note? I can open Sticky Notes.',
    'Sound Recorder': 'Want to record a thought? I can open Sound Recorder.', 'Camera': 'How about a quick selfie? I can open Camera.', 'Zoom': 'Got a meeting? I can open Zoom for you.',
    'Discord': 'Want to see what your friends are up to? I can open Discord.', 'GitHub Desktop': 'Want to check your code changes? I can open GitHub Desktop.'}
CHEERING = ['Spotify', 'Apple Music', 'Prime Video', 'Netflix', 'Photos']


def invitations(cheer=False, window=False):
    """[(friendly question, command)] for apps on this laptop. `cheer` is for someone who is tired, sad or bored."""
    try:
        apps = installed()
    except (OSError, ValueError, subprocess.SubprocessError):
        apps = {}
    found = [(INVITES[name], 'open ' + name) for name in (CHEERING if cheer else INVITES) if name in apps]
    study = mac_apps.SKILLS[0]
    if cheer:
        return [found[0], study, *found[1:]] if found else [study]
    browser = default_browser()
    if browser:
        found.insert(3, (f'Want to look something up? I can open {browser}.', f'open {browser}'))
    skills = [skill for skill in mac_apps.SKILLS if skill[1] != 'open Spotify']  # It is among the apps, when it is here.
    skills = [*skills[:4], *(mac_apps.WINDOW_SKILLS if window else []), *skills[4:]]
    mixed = []  # Take turns: an app, then something else it can do.
    for place, idea in enumerate(found):
        mixed += [idea, *skills[place:place+1]]
    return mixed + skills[len(found):]


def choose(text, model, ask_model):
    """The installed app that fits a wish, picked by the AI from the real list, or ''."""
    if not model or 'cloud' in model.lower():
        return ''
    names = sorted(installed())
    schema = {'type': 'object', 'properties': {'app': {'type': 'string', 'enum': ['none', *names]}}, 'required': ['app']}
    prompt = (f'These apps are installed on a Windows laptop: {", ".join(names)}.\nThe default web browser is {default_browser() or "Microsoft Edge"}.\n'
              'Which one app does the person need for what they want to do? Answer "none" when no app clearly fits, or when they want information, a chat, or help with a text.')
    reply = ask_model('chat', {'model': model, 'stream': False, 'keep_alive': '30m', 'format': schema,
                               'messages': [{'role': 'system', 'content': prompt}, {'role': 'user', 'content': text}], 'options': {'temperature': 0, 'num_ctx': 4096, 'num_predict': 30}})
    name = json.loads(reply['message']['content']).get('app', '')
    return name if name in names else ''
