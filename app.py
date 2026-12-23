"""Run with: python app.py. Microphone audio remains in memory on this laptop."""
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent



def speak_process(text):
    config = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
    if sys.platform == 'darwin':
        # The built-in macOS voice; pyttsx3's Mac driver is unreliable on recent Python.
        subprocess.run(['say', '-r', str(config.get('speech_rate', 170)), text], check=True)
        return
    import pyttsx3
    engine = pyttsx3.init()
    engine.setProperty('rate', config.get('speech_rate', 170))
    engine.say(text)
    engine.runAndWait()


if __name__ == '__main__' and len(sys.argv) > 1 and sys.argv[1] == '--speak':
    speak_process(sys.argv[2])
    sys.exit(0)

# Only the separate, explicitly run download script can download speech models.
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
import tkinter as tk
from tkinter import ttk, messagebox
from core import Stopped, TaskStore, parse_command, quick_reminder, rephrase, resolve_due, run_action, ollama_api, ollama_stream
from desktop import Desktop, Command, fast_command, hear, wake_command, wake_pattern, grid_cell, CONFIRM_ACTIONS, CONTROL, FILE_ACTIONS, NAMED_ACTIONS, NOTE_ACTIONS, SEARCH_HERE, TWO_REQUESTS, WINDOW, WRITING
from voice import Voice
import claude_online
import computer
import mac_apps
import mac_window
import screen as screens
import talk
import writer
from online import ONLINE_ACTIONS
from theme import font


def talks_back():
    """Macs and Windows laptops: the voice can be interrupted, and Leo answers, offers and follows along. Other systems get the plain version."""
    return sys.platform in ('darwin', 'win32')


def apps_here():
    """The apps, browsers and music of this computer: mac_apps.py, or win_apps.py with the same functions."""
    if sys.platform == 'win32':
        import win_apps
        return win_apps
    return mac_apps


def window_here():
    """Uses the window in front: mac_window.py, or win_window.py with the same functions."""
    if sys.platform == 'win32':
        import win_window
        return win_window
    return mac_window


STOP_WORDS = {'stop', 'stop it', 'stop now', 'stop control', 'stop controlling', 'cancel', 'cancel action', 'stop listening'}



def corrected(text, app=''):
    """Put right what speech recognition often mishears, and what "it" means after the last command."""
    text = re.sub(r'^(?:right|rite|wright|ride)\s+(?=(?:an?|me|some|about|essay|poem|story|letter|email|note|paragraph|something)\b)', 'write ', text.strip(), flags=re.I)
    text = re.sub(r'^write (?:(?:an?|as|and|in|the) )?(?:s\.? ?a\.?|as a|a say|assay|essays?|and essay) (?=(?:on|about)\b)', 'write an essay ', text, flags=re.I)
    text = re.sub(r'\b(on|about) (?:a\.? ?i\.?|i\.?e\.?|i|eye|an eye)[.!]?$', r'\1 AI', text, flags=re.I)
    text = re.sub(r'^(open|start|show|launch) (?:up )?(?:the |my |a )?(?:notes?|nodes?|knots?|nots)(?: app)?[.!]?$', r'\1 notes', text, flags=re.I)
    text = re.sub(r'^(?:not|net|snack|snap|nap) (?:left|lift|learn)[.!]?$', 'snap left', text, flags=re.I)
    text = re.sub(r'^(?:not|net|snack|nap) (?:right|write)[.!]?$', 'snap right', text, flags=re.I)
    text = re.sub(r'^play[.,!]+\s+', 'play ', text, flags=re.I)  # "Play. I have been down."
    text = re.sub(r'^(?:roll|stroll|school)( up| down)?[.!]?$', r'scroll\1', text, flags=re.I)
    text = re.sub(r'^(?:stop|pause) (?:this|the) (?:on|son|sun|sung|soon|one)[.!]?$', 'stop the song', text, flags=re.I)
    if app:
        text = re.sub(r'^(close|quit|exit|open|reopen) (?:it|that|this|that app|this app)(?: again)?[.!]?$', lambda m: ('open' if m[1].lower() == 'reopen' else m[1]) + ' ' + app, text, flags=re.I)
    return text


def understood(said, text):
    """A command in the AI's rewording of `text`, unless it must come from the owner's own words,
    or names something they never said (a small model sometimes copies a name from its examples)."""
    if not said or re.search(r'[<>]', said) or said.lower().strip(' .') in {'empty', 'none', 'nothing'}:
        return None
    try:
        command = fast_command(said)
    except ValueError:
        return None
    if not command or command.name in FILE_ACTIONS | NOTE_ACTIONS | WINDOW | {'type', 'type_draft', CONTROL, 'confirm_action', 'cancel_action', 'save_reminder', 'stop_listening'}:
        return None
    heard = {word.rstrip('s') for word in re.findall(r'[a-z0-9]+', text.lower())}
    named = command.value.split('|')[-1] if command.name == 'write' else command.value
    if any(word.rstrip('s') not in heard for word in re.findall(r'[a-z0-9]+', named.lower()) if word not in SMALL_WORDS):
        return None
    if command.name == 'youtube_play' and 'youtube' not in text.lower():
        return Command('play_song', command.value)  # The AI guessed YouTube; the owner didn't say it.
    if command.name in ('youtube_search', 'spotify_search', 'web_search') and not re.search(r'youtube|spotify|google|web|internet|online', text, re.I):
        return Command(SEARCH_HERE, command.value[:80])  # The AI guessed where; search in the app opened last instead.
    return command


def browser_named(name):
    """The browser this name means, such as "chrome" for Google Chrome, or ''."""
    name = re.sub(r' (?:browser|app)$', '', (name or '').lower().strip())
    for browser in apps_here().BROWSERS:
        full = browser.lower()
        if name and name in (full, re.sub(r'^(?:google|microsoft) | browser$', '', full)):
            return browser
    return ''


NOTES_APP = {'notes', 'notepad'}  # Where notes are kept: Notes on a Mac, Notepad on Windows.
BROWSER_WORDS = r'(?:the |my )?((?:google )?chrome|(?:microsoft )?edge|firefox|brave|opera|vivaldi)(?: browser| app)?'
OPEN_AND_SEARCH = re.compile(rf'(?:please )?(?:open|go to|start|launch) {BROWSER_WORDS} and (?:then )?(?:search|look up|google)(?: for| about)? (.+?)[.!?]?', re.I)
SEARCH_NOTHING = re.compile(rf'(?:please )?(?:(?:open|go to|start) {BROWSER_WORDS} and )?(?:search|look up)(?: something)?(?: (?:on|in|with|using) {BROWSER_WORDS})?', re.I)


def named_in_search(words):
    """(browser, what to look for) in "whales on chrome" and "chrome for whales". The browser is '' when none is named."""
    match = re.fullmatch(rf'(?:for |about )?(?P<what>.+?) (?:on|in|with|using) {BROWSER_WORDS}', words, re.I) \
        or re.fullmatch(rf'(?:on |in )?{BROWSER_WORDS} (?:for|about) (?P<what>.+)', words, re.I)
    browser = browser_named(match[2] if match and match.start('what') == match.start(1) else match[1]) if match else ''
    return (browser, match['what']) if browser else ('', words)


SMALL_WORDS = {'a', 'an', 'the', 'my', 'to', 'of', 'on', 'in', 'for', 'about', 'and', 'with', 'me', 'some', 'short'}

def already_running():
    """On Windows: None when Voice Desk runs already, after asking that one to show its window. Otherwise a check for being asked."""
    import ctypes
    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.CreateEventW.restype = ctypes.c_void_p
    signal = ctypes.c_void_p(api.CreateEventW(None, False, False, 'Local\\VoiceDeskShowWindow'))
    if ctypes.get_last_error() == 183:  # It exists, so another one made it.
        api.SetEvent(signal)
        return None
    return lambda: api.WaitForSingleObject(signal, 0) == 0


class StepQuestion:
    """A step on screen that waits for a yes. The task's own thread waits here for the answer."""
    def __init__(self, question, detail):
        self.question, self.detail = question, detail
        self.answer, self.answered = False, threading.Event()

    def reply(self, yes):
        self.answer = yes
        self.answered.set()


TASKS = re.compile(r"(?:please )?(?:show|list|read|tell|what(?:'s| are|’s))(?: me)?(?: all)? (?:my|the) (?:tasks?|reminders?|to-?do list)", re.I)
# A box of the grid, with the words that sound the same.
GRID_WORDS = {w: n for n, ws in enumerate(['one won', 'two to too', 'three tree', 'four for', 'five fire fine file find', 'six', 'seven', 'eight ate', 'nine'], 1) for w in ws.split()}


class Assistant:
    def __init__(self, root):
        self.root = root
        self.config = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
        self.store = TaskStore(ROOT / 'tasks.sqlite3')
        self.events = queue.Queue()
        self.speech = queue.Queue()
        self.audio_lock = threading.Lock()
        self.stop = threading.Event()
        self.voice_stop = threading.Event()
        self.voice_stop.set()
        self.voice_thread = self.recorder = None
        self.awake = False  # Hands-free only: the wake phrase was heard, so the next words are a command.
        self.cycle_done = threading.Event()
        self.cycle_done.set()
        self.speaking = threading.Event()
        self.saying, self.saying_process = '', None
        self.spoken, self.spoke_at = '', 0  # What it said lately, to recognise its own voice in the microphone.
        self.invited = []  # Apps it already offered to open.
        self.offer, self.offer_time, self.offered = '', 0, []  # A suggestion it made, which a yes carries out.
        self.last_value = self.offer_words = ''
        self.expecting, self.expected_at = '', 0  # It asked what to write or change, and is waiting for the answer.
        self.chatting = None  # Stops the answer being thought of.
        self.awake_since = 0
        self.summoned = False  # Called by a click on the capsule, so a moment of silence doesn't end it.
        self.history, self.last_result = [], ''  # The conversation so far, and what was last done.
        self.voice = Voice(self.config, self.audio_lock)
        self.desktop = Desktop(self.config)
        self.last_target = 0
        self.last_app, self.last_command, self.last_said, self.last_time = '', '', '', 0  # So the next command can build on it.
        self.pending_action = None
        self.draft = ''  # Written text that still has to be typed.
        self.writing = False
        self.agent = None  # The task being carried out on screen, if any.
        self.action_cancel = threading.Event()
        self.grid_window = None
        self.grid_bounds = None
        self.grid_target = 0
        self.pending = None
        self.busy = False
        from dashboard import Dashboard
        self.dashboard = Dashboard(self)
        self.refresh()
        threading.Thread(target=self.speaker_loop, daemon=True).start()
        self.root.after(200, self.poll)
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        if sys.platform == 'darwin':
            # macOS asking Voice Desk to quit (shutting down, logging out, Quit in the Dock): close properly, so the
            # microphone and speech threads stop before Python does. Without this Tk exits at once and Python crashed.
            self.root.createcommand('::tk::mac::Quit', self.quit)
        self.load_models()
        threading.Thread(target=self.warm_up, daemon=True).start()
        if self.config.get('listen_on_start', False):
            self.root.after(500, self.toggle_handsfree)
        if computer.available():
            # Read the list of installed apps early, so the first "open …" is quick.
            threading.Thread(target=self.load_apps, daemon=True).start()

    def warm_up(self):
        """Load the voice and the AI before the first question, so it answers in about a second instead of ten."""
        if talks_back():
            try:
                talk.start_saying('Ready', self.config, volume=0.0)
            except Exception:
                pass  # It is reported when there is something to say.
        voice = self.config.get('voice_name', '')
        if talks_back() and voice in talk.sarvam_voice.VOICES and talk.sarvam_voice.key():
            threading.Thread(target=talk.sarvam_voice.warm_up, args=(voice, talk.pace(float(self.config.get('speech_rate', 170))), talk.COMMON), daemon=True).start()
        try:
            ollama_api('generate', {'model': self.config['ollama_model'], 'stream': False, 'keep_alive': '30m', 'options': {'num_ctx': 4096}})
        except Exception:
            pass  # The Settings page shows whether Ollama is running.

    @staticmethod
    def load_apps():
        try:
            computer.APPS.load()
        except Exception:
            pass  # Tried again, with a message, when an app is asked for.

    def load_models(self):
        def work():
            try:
                models = ollama_api('tags').get('models', [])
                names = [m['name'] for m in models if 'cloud' not in m['name'].lower()
                         and not m.get('remote_host') and not m.get('remote_model')]
                self.events.put(('models', names))
            except Exception as exc:
                self.events.put(('model_error', 'Start Ollama, then click Refresh models. ' + str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def choose_model(self, event=None):
        self.config['ollama_model'] = self.model_name.get()
        (ROOT / 'config.json').write_text(json.dumps(self.config, indent=2), encoding='utf-8')
        self.report('Selected model: ' + self.model_name.get())

    def report(self, text):
        self.log.configure(state='normal')
        self.log.insert('end', f'{datetime.now():%H:%M:%S}  {text}\n')
        self.log.see('end')
        self.log.configure(state='disabled')
        try:  # Kept on this computer only, so a problem can be looked into afterwards.
            folder = Path.home() / ('Library/Logs/Voice Desk' if sys.platform == 'darwin' else 'AppData/Local/Voice Desk')
            folder.mkdir(parents=True, exist_ok=True)
            with open(folder / 'activity.log', 'a', encoding='utf-8') as log:
                log.write(f'{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n')
        except OSError:
            pass
        if hasattr(self, 'dashboard'):
            self.dashboard.on_report(text)

    def say(self, text):
        self.speech.put(text)

    def hush(self):
        """Stop talking at once, because the owner is."""
        if self.chatting:
            self.chatting.set()
        while not self.speech.empty():
            try:
                self.speech.get_nowait()
            except queue.Empty:
                break
        process = self.saying_process
        if process and process.poll() is None:
            process.terminate()

    def speak_here(self, text):
        """Talk with the microphone still on, so the owner can interrupt. See talk.without_echo."""
        self.saying = talk.aloud(text, self.config.get('wake_phrase', 'assistant'))
        self.spoken = (self.spoken + ' ' + self.saying)[-600:] if time.monotonic() - self.spoke_at < 3 else self.saying
        self.spoke_at = time.monotonic()
        if self.offer and text == self.offer_words:
            self.offer_time = time.monotonic()
        self.speaking.set()
        try:
            self.saying_process = process = talk.start_saying(self.saying, self.config)
            while process.poll() is None and not self.stop.is_set():
                self.spoke_at = time.monotonic()
                time.sleep(0.03)
            if process.poll() is None:
                process.terminate()
        except Exception as exc:
            self.events.put(('speech_error', str(exc)))
        finally:
            self.spoke_at = time.monotonic()
            waiting = self.expecting and text == talk.ASK.get(self.expecting) or text.rstrip().endswith('?') and (self.pending_action or self.pending or self.offer and text == self.offer_words)
            if waiting and not self.voice_stop.is_set():
                self.expected_at = self.awake_since = time.monotonic()
                self.awake = True  # It asked you something, so the answer needs no wake phrase.
            self.speaking.clear()

    def speaker_loop(self):
        # A separate process owns the OS speech engine, avoiding GUI/thread driver conflicts.
        from dashboard import console_python
        while not self.stop.is_set():
            try:
                text = self.speech.get(timeout=0.3)
            except queue.Empty:
                continue
            if talks_back():
                self.speak_here(text)
                continue
            try:
                self.speaking.set()
                with self.audio_lock:
                    if self.stop.is_set():
                        return
                    result = subprocess.run([console_python(), str(ROOT / 'app.py'), '--speak', text],
                        capture_output=True, text=True, timeout=45,
                        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
                    time.sleep(0.2)
                if result.returncode:
                    raise RuntimeError(result.stderr.strip()[-500:])
            except Exception as exc:
                self.events.put(('speech_error', str(exc)))
            finally:
                self.speaking.clear()

    def set_busy(self, value):
        self.busy = value
        self.models.configure(state='disabled' if value else 'readonly')
        for button in [self.send, self.record]:
            button.configure(state='disabled' if value else 'normal')
        if not self.voice_stop.is_set():
            self.record.configure(state='disabled')  # It is already listening. Typing still works.

    def begin(self):
        self.action_cancel = threading.Event()
        self.pending = None
        self.pending_action = None
        self.confirm.configure(state='disabled')
        self.preview.set('Processing your next request…')
        self.set_busy(True)

    def finish(self):
        self.set_busy(False)
        self.cycle_done.set()

    def interpret(self, text, target):
        try:
            command = fast_command(text)
            if sys.platform == 'win32' and (not command or command.name in ('open_app', 'open_item', 'switch_to')) and not OPEN_AND_SEARCH.fullmatch(text.strip()) and self.in_named_app(text, target):
                return
            if command:
                self.events.put(('control', (command, target)))
            elif TASKS.fullmatch(text.strip(' .?!')):
                self.events.put(('list', None))
            elif sys.platform == 'win32' and not self.can_control() and (both := OPEN_AND_SEARCH.fullmatch(text.strip())):
                self.events.put(('control', (Command(SEARCH_HERE, f'{both[2]} in {both[1]}'), target)))
            elif TWO_REQUESTS.search(text) and self.can_control():
                self.events.put(('offer_control', (text, target)))
            elif talks_back() and self.in_open_apps(text, target):
                pass
            elif talk.is_talk(text) and not quick_reminder(text):
                self.converse(text)
            else:
                intent = quick_reminder(text)
                if not intent:
                    self.events.put(('status', 'Understanding your command with local Ollama…'))
                    before = self.last_said if self.recent_app() else ''
                    said = rephrase(text, self.config['ollama_model'], before)
                    command = understood(said, f'{text} {before}')
                    self.last_said = text
                    if command:
                        self.events.put(('status', f'Understood as “{said}”.'))
                        self.events.put(('control', (command, target)))
                        return
                    intent = quick_reminder(said) or parse_command(text, self.config['ollama_model'])
                if intent['action'] == 'help' and len(text.split()) > 2 and self.can_control():
                    self.events.put(('offer_control', (text, target)))
                    return
                if intent['action'] == 'help':
                    change = None
                    if talks_back():
                        try:
                            change = window_here().choose(text, target, self.config['ollama_model'], ollama_api)
                        except ValueError:
                            pass  # There is no window it may use.
                    if change:
                        self.events.put(('prepared', (change, target, self.action_cancel)))
                        return
                    self.converse(text)
                    return
                self.events.put(('intent', (intent, target)))
        except Exception as exc:
            self.events.put(('error', str(exc) if isinstance(exc, ValueError) else f'{type(exc).__name__}: {exc}'))

    def in_named_app(self, text, target):
        """“Open Canva and create a poster”, or “create a poster” with Canva in front. True when it was dealt with. See in_app.py."""
        import in_app
        task = in_app.parse(text)
        if task:
            asked, steps = task
            found = in_app.installed(asked)
            if not found:
                raise ValueError(f'I couldn’t find an app called “{asked}” on this laptop.')
            self.last_app, self.last_time = found[0].lower(), time.monotonic()
            self.events.put(('status', f'Opening {found[0]}…'))
            self.say(f'Okay, in {found[0]}.')
            try:
                result = in_app.run(self.desktop, asked, steps, self.action_cancel, tell=lambda step: self.events.put(('status', step)))
            except in_app.NotThere as exc:
                if self.can_control() and exc.rest:  # Claude can look for another way, after a yes.
                    self.events.put(('offer_control', (f'In {exc.app}, which is open: {exc.rest}', target)))
                    return True
                raise ValueError(f'{exc} {exc.app} is open, so you can say “click”, and the name of a button.') from None
        else:
            if quick_reminder(text) or not self.recent_app():
                return False
            result = in_app.here(self.desktop, text, target, self.action_cancel)
            if not result:
                return False
        if isinstance(result, in_app.Write):
            self.events.put(('control', (Command('write', f'compose|window||{result.request}'), result.window)))
        elif isinstance(result, mac_apps.Ask):
            self.events.put(('prepared', (result, target, self.action_cancel)))
        else:
            self.events.put(('desktop_result', result))
        return True

    def in_open_apps(self, text, target):
        """A wish that needs an app, or the name of something in the window in front. True when it was dealt with."""
        if quick_reminder(text) or talk.ABILITIES.fullmatch(text.strip(' ?.!,')) or talk.FEELING.search(text):
            return False
        if apps_here().WISH.match(text) and not re.search(r'\b(?:know|learn|about|tell|explain|why|how|joke|story|poem|essay)\b', text, re.I):
            name = apps_here().choose(text, self.config['ollama_model'], ollama_api)
            if name:
                self.events.put(('idea', (f'I can open {name} for that. Shall I?', f'open {name}')))
                return True
        if len(text.split()) <= 5 and not talk.is_talk(text):
            found = window_here().exactly(text, target)
            if found:
                result = window_here().careful(target, found)
                self.events.put(('prepared', (result, target, self.action_cancel)) if isinstance(result, mac_apps.Ask) else ('desktop_result', result))
                return True
        return False

    def converse(self, text):
        """Answer a question or small talk, out loud, one sentence at a time."""
        stop = self.action_cancel
        reply = talk.small_talk(text, self.wake_word())
        if reply:
            self.say(reply)
            self.events.put(('chatted', (text, reply)))
            return
        self.events.put(('status', 'Thinking…'))
        said_already = set()
        waiting = threading.Timer(3.0, lambda: stop.is_set() or self.say(next(talk.THINKING)))
        waiting.daemon = True
        waiting.start()
        def say(sentence):
            waiting.cancel()
            sentence = talk.gentle(sentence)
            if not said_already:
                sentence = re.sub(r'^(?:however|but|instead),?\s+(\w)', lambda m: m[1].upper(), sentence, flags=re.I)
            if not sentence or sentence in said_already:
                return
            said_already.add(sentence)
            if not stop.is_set() and not (talk.OFFERS.search(sentence) and sentence.endswith('?')):  # It makes its own offers, which a yes can carry out.
                self.say(sentence)
        self.chatting = stop
        sentences, written = talk.Sentences(say), ['']
        def show(text):
            written[0] = text
            sentences.add(text)
        try:
            reply = talk.chat(text, self.history[-8:], self.config.get('ollama_model', ''),
                              lambda route, body: ollama_stream(route, body, show, stop), self.last_result, self.wake_word())
            sentences.add(written[0] or reply, last=True)
        except Stopped:
            self.events.put(('chat_stopped', None))
            return
        finally:
            waiting.cancel()
            self.chatting = None
        self.history = (self.history + [{'role': 'user', 'content': text}, {'role': 'assistant', 'content': reply}])[-8:]
        self.events.put(('chatted', (text, reply)))

    def can_control(self):
        return bool(self.config.get('allow_screen_control', True)) and claude_online.ready()

    def local_model(self):
        """The AI model on this laptop, or an empty string when none is chosen or it runs in the cloud."""
        model = self.config.get('ollama_model') or ''
        return '' if 'cloud' in model.lower() else model

    def offer_control(self, task, target):
        """No single command fits. Ask before taking over the mouse and keyboard."""
        if not self.action_cancel.is_set():
            self.pending_action = (Command(CONTROL, task), target, time.monotonic() + 45)
            self.preview.set(f'Take control to do this? {task}')
            self.say(self.asking('Shall I take control of the screen to do that?'))
        self.finish()

    def start_control(self, task, target):
        """Carry out a task on screen. The window steps aside, and a banner shows how to stop."""
        if not self.config.get('allow_screen_control', True):
            raise ValueError('Controlling the screen is turned off in Settings.')
        if not claude_online.ready():
            if not self.local_model():
                raise ValueError('To control the screen, choose an AI model on this laptop in Settings, or add your Claude key.')
        from agent import Agent
        if claude_online.ready():
            claude, limit = claude_online.Claude(self.config.get('control_model') or claude_online.MODEL), 30
        else:  # The AI on this laptop: free and private, but slower and best at short tasks.
            from local_brain import Local
            claude, limit = Local(self.local_model(), ollama_api), 12
        self.agent = agent = Agent(task, self.desktop, claude, lambda step: self.events.put(('agent_step', step)), self.ask_step, max_steps=limit)
        self.set_busy(True)
        self.status.set('Starting…')
        self.dashboard.show_control(True)
        self.report('On screen: ' + task)
        if target and not self.desktop.is_ours(target):
            computer.bring_forward(target)
        self.cycle_done.set()  # Keep listening meanwhile, for “stop” and “confirm action”.

        def run():
            try:
                result = agent.run()
            except Exception as exc:
                result = f'I had to stop: {exc}'
            cost = f' (about ${claude.spent:.2f})' if claude.spent >= 0.005 else ''
            self.events.put(('agent_done', (agent, result, cost)))
        threading.Thread(target=run, daemon=True).start()

    def ask_step(self, question, detail):
        """Called from the task's thread. Waits for the owner; no answer means no."""
        asked = StepQuestion(question, detail)
        self.events.put(('agent_ask', asked))
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline and not self.agent.stop.is_set() and not asked.answered.wait(0.1):
            pass
        return asked.answer

    def stop_control(self, why='Stopped.'):
        if self.agent:
            self.agent.halt(why)

    def start_writing(self, command, target):
        """Write what was asked for with the AI on this laptop, then type it where the cursor was."""
        if command.name == 'type_draft':
            if not self.draft:
                raise ValueError('There’s nothing waiting to be typed. Say “write an essay on …” first.')
            mode, where, unfinished, words = 'type', '', '', self.draft
        else:
            mode, where, unfinished, words = command.value.split('|', 3)
        stop = self.action_cancel
        self.writing = True
        if mode == 'compose':
            self.draft = ''  # An older text must not be offered if this one fails.
            self.dashboard.start_draft()
        self.set_busy(True)
        self.status.set('Writing it. A long text can take half a minute…' if mode == 'compose' else 'Typing…')
        if mode == 'compose' and talks_back():
            self.say(talk.starting(words))

        def run():
            live = None
            try:
                blocked = False
                try:
                    screens.start_thread()
                except ValueError:  # macOS permission is missing. A new text can still be written and copied.
                    if mode == 'type':
                        raise
                    blocked = True
                if mode == 'compose' and not blocked:
                    live = writer.live_page(self.desktop, target, where, stop)  # Opens it now, before the first word.
                text = words if mode == 'type' else self.compose_live(words, stop, live)
                if stop.is_set():
                    raise Stopped('Stopped. Nothing was typed.')
                self.draft = text  # Kept until all of it is on the page.
                if blocked:
                    self.events.put(('result', 'It’s ready in the Voice Desk window. Click Copy text to use it. To put text straight into your apps, allow Accessibility in System Settings.'))
                    return
                self.events.put(('status', 'Typing it. Press Esc to stop.'))
                left = live.finish(text) if live else writer.place(self.desktop, text, target, where, stop)
                self.draft = left = left.strip()
                if left == text.strip():
                    result = f'It’s ready, but you switched windows. Click where you want it, then say “{self.wake_word()}, type it”.'
                elif left:
                    result = f'I stopped typing. Say “{self.wake_word()}, type the rest” to carry on.'
                else:
                    result = f'Done. I haven’t {unfinished} it.' if unfinished else 'Done. Read it through, because the AI can get facts wrong.' if mode == 'compose' else 'Done.'
                self.events.put(('result', result))
            except Stopped as exc:
                self.events.put(('desktop_result', 'Stopped. What was written so far is still there.' if live and live.written else str(exc)))
            except Exception as exc:
                self.events.put(('error', str(exc) + (f' The text is ready. Click where you want it, then say “{self.wake_word()}, type it”.' if self.draft else '')))
            finally:
                self.writing = False
                if live:
                    live.finished.set()
        threading.Thread(target=run, daemon=True).start()

    def compose_live(self, request, stop, live=None):
        """Write it with the AI on this laptop, showing the words as they come, here and in the owner's app."""
        shown = 0.0

        def show(text):
            nonlocal shown
            if time.monotonic() - shown >= 0.1:  # The window is redrawn a few times a second at most.
                shown = time.monotonic()
                self.events.put(('draft_text', (stop, writer.tidy(text))))
                if live:
                    live.add(writer.settled(text))
        text = writer.compose(request, self.config.get('ollama_model', ''), lambda route, body: ollama_stream(route, body, show, stop))
        self.events.put(('draft_text', (stop, text)))
        return text

    def stop_writing(self):
        self.action_cancel.set()
        self.status.set('Stopping…')

    def wake_word(self):
        return self.config.get('wake_phrase', 'assistant').capitalize()

    def handle_intent(self, intent, target):
        if self.action_cancel.is_set():
            self.finish()
            return
        if intent['action'] == 'add_task':
            due = resolve_due(intent)
            self.events.put(('task', (intent['title'].strip(), due)))
        elif intent['action'] == 'list_tasks':
            self.events.put(('list', None))
        elif intent['action'] == 'help':
            self.events.put(('result', 'I can’t do that one. The Commands page shows what you can say. For a reminder, include a clear time, such as 5 pm.'))
        elif intent['action'] == 'play_youtube' and talks_back():
            self.handle_control(Command('play_song', intent['query']), target)  # Only the AI said YouTube.
        elif intent['action'] == 'desktop':
            self.handle_control(Command(intent['query'], intent['title']), target)
        else:
            def run():
                try:
                    self.events.put(('result', run_action(intent, self.config)))
                except Exception as exc:
                    self.events.put(('error', str(exc)))
            threading.Thread(target=run, daemon=True).start()

    def record_once(self, target):
        try:
            self.events.put(('status', 'Loading cached speech model…'))
            self.voice.load()
            audio = self.voice.record(self.action_cancel, lambda s: self.events.put(('status', s)))
            self.events.put(('status', 'Transcribing locally…'))
            text = self.voice.transcribe(audio)
            if not text:
                raise ValueError('No speech detected. Check the microphone and try again.')
            self.events.put(('recorded', (text, target)))
        except Exception as exc:
            self.events.put(('error', f'{type(exc).__name__}: {exc}'))

    def target(self):
        foreground = self.desktop.foreground()
        return self.last_target if self.desktop.is_ours(foreground) else foreground

    def process_text(self, text, target):
        text = wake_command(text, self.config.get('wake_phrase', 'assistant')) or text
        text, remark = talk.for_mac(text) if sys.platform == 'darwin' else talk.for_windows(text) if sys.platform == 'win32' else (text, '')
        text = corrected(text, self.recent_app())
        answer = text.lower().strip(' .!?,').replace(',', '')
        if answer in talk.HUSH and talks_back():
            self.hush()
            self.offer = ''
            self.finish()
            return
        if self.pending_action or self.pending:  # A plain yes or no, in the owner's own words, answers the question on screen.
            if answer in talk.YES:
                text = 'confirm action' if self.pending_action else 'save reminder'
            elif answer in talk.NO:
                text = 'cancel action'
        elif self.offer and time.monotonic() - self.offer_time < 90 and (talk.agrees(text) or answer in talk.NO):
            offer, self.offer = self.offer, ''
            if answer in talk.NO:
                self.report('You: ' + text)
                self.say('No problem. I’m here if you need me.')
                self.finish()
                return
            if offer in talk.ASK:
                self.report('You: ' + text)
                self.expecting = offer
                self.say(talk.ASK[offer])
                self.finish()
                return
            text = offer
        elif self.offer == 'ask:write' and re.match(r'(?:yes|yeah|yep|sure|okay|ok)\b', text, re.I) and not fast_command(re.sub(r'^\w+[, ]+', '', text)):
            text = talk.to_write(text) or text  # "Yes, about climate change."
        elif self.expecting and time.monotonic() - self.expected_at < 45:
            if answer in talk.NO | {'nothing', 'nothing else'}:
                self.report('You: ' + text)
                self.expecting = ''
                self.say('No problem. I’m here if you need me.')
                self.finish()
                return
            if self.expecting == 'ask:write' and not fast_command(text):
                text = talk.to_write(text) or text
            elif self.expecting == 'ask:type' and not fast_command(text):
                text = 'type ' + text.strip()
            elif self.expecting == 'ask:remind' and not fast_command(text):
                text = talk.to_remind(text)
            elif self.expecting == 'ask:song' and not fast_command(text):
                text = 'play ' + re.sub(r'^(?:play|maybe|um+|uh+|please|let\'s hear|how about)[, ]+', '', text.strip(' .!?'), flags=re.I)
            elif self.expecting == 'ask:search' and not fast_command(text):
                text = 'search Google for ' + re.sub(r'^(?:look up|search(?: for)?|find) ', '', text.strip(' .!?'), flags=re.I)
        self.offer = self.expecting = ''
        self.report('You: ' + text)
        if remark:
            self.report(remark)
            self.say(remark)
        if re.fullmatch(r"(?:please |can you |could you )?(?:play|put on)(?: me)? (?:a |the |some |any |my )?(?:song|songs|music|something|a tune|tunes)(?: (?:on|from) youtube)?(?: for me)?(?: please)?|play (?:it|that|the video)(?: on youtube)?", text.lower().strip(' .!?,')):
            if talks_back() and self.music_is_open(target):
                self.begin()
                threading.Thread(target=self.interpret, args=('play music on Apple Music', target), daemon=True).start()
                return
            self.expecting = 'ask:song'
            self.say(talk.ASK['ask:song'])
            self.finish()
            return
        if talks_back() and re.fullmatch(r'(?:please )?(?:remind me|(?:set|add|make|create) (?:a |me a )?(?:new )?reminder|new reminder)', text.lower().strip(' .!?,')):
            self.expecting = 'ask:remind'
            self.say(talk.ASK['ask:remind'])
            self.finish()
            return
        nothing = SEARCH_NOTHING.fullmatch(text.strip(' .!?,')) if sys.platform == 'win32' else None
        if nothing and (nothing[1] or nothing[2]):  # "Search on Chrome": for what?
            self.last_app, self.last_time = (nothing[1] or nothing[2]).lower(), time.monotonic()
            self.expecting = 'ask:search'
            self.say(talk.ASK['ask:search'])
            self.finish()
            return
        if self.grid_window and re.fullmatch(r'(?:number |box )?(?:\d|' + '|'.join(GRID_WORDS) + ')', answer):  # Just the number of a box.
            number = answer.split()[-1]
            text = f'grid {GRID_WORDS.get(number, number)}'
        command = fast_command(text)
        # Only exact user phrases can approve pending work; never LLM-generated consent.
        if command and command.name in {'confirm_action', 'cancel_action', 'save_reminder', 'stop_listening'}:
            self.handle_control(command, target)
            return
        self.begin()
        threading.Thread(target=self.interpret, args=(text, target), daemon=True).start()

    def submit(self):
        if self.busy:
            return
        text = self.input.get().strip()
        if not text:
            return
        try:
            self.process_text(text, self.target())
        except Exception as exc:
            self.events.put(('error', str(exc)))

    def listen(self):
        if not self.busy:
            self.action_cancel = threading.Event()
            self.set_busy(True)
            threading.Thread(target=self.record_once, args=(self.target(),), daemon=True).start()

    def toggle_handsfree(self):
        if self.voice_thread and self.voice_thread.is_alive():
            self.stop_microphone()
            return
        if self.busy:
            self.report('Wait for the current command to finish before starting hands-free mode.')
            return
        self.voice_stop = threading.Event()
        self.handsfree.configure(text='Stop listening')
        self.record.configure(state='disabled')
        self.voice_thread = threading.Thread(target=self.handsfree_loop, args=(self.voice_stop,), daemon=True)
        self.voice_thread.start()

    def stop_microphone(self):
        """The Stop listening buttons. A text being written carries on; it has its own Stop button."""
        if not self.writing:
            self.stop_handsfree()
            return
        self.voice_stop.set()
        self.handsfree.configure(text='Start hands-free')
        self.set_busy(self.busy)

    def stop_handsfree(self):
        self.stop_control('Stopped, because you stopped listening.')
        self.voice_stop.set()
        self.action_cancel.set()
        self.cycle_done.set()
        self.pending_action = None
        self.hide_grid()
        self.handsfree.configure(text='Start hands-free')
        self.set_busy(self.busy)
        self.status.set('Listening stopped. Queued actions cancelled; an already-issued key or click cannot be undone.')

    def keep_recording(self, stop_event, heard):
        """Record one utterance after another, so nothing is missed while the last one is being understood.

        Only pauses while Voice Desk itself speaks, so that it doesn't hear its own voice.
        """
        def talking():
            if talks_back():
                return False  # Its own words are recognised and removed, so you can interrupt it.
            return self.speaking.is_set() or not self.speech.empty()
        wake = re.compile(r'\b' + wake_pattern(self.config.get('wake_phrase', 'assistant')) + r'\b', re.I)
        def overheard(audio):
            if self.speaking.is_set() and not wake.search(self.saying) and wake.search(self.voice.transcribe(audio, examples=False)):
                self.hush()  # You said its name while it was talking, so it stops and listens.
        interrupt = dict(own_voice=self.speaking.is_set, overheard=overheard) if talks_back() else {}
        failures = 0
        while not stop_event.is_set() and not self.stop.is_set():
            if talking():
                stop_event.wait(0.1)
                continue
            started = time.monotonic()
            try:
                audio = self.voice.record(stop_event, pause=talking, **interrupt)
                failures = 0
            except Exception as exc:
                # A busy computer or a changed headset can interrupt the microphone for a moment.
                failures += 1
                if failures >= 5:
                    heard.put(exc)
                    return
                stop_event.wait(failures / 2)
                self.voice.refresh_microphones()
                continue
            if not stop_event.is_set() and not (audio is None and talking()):
                # Its own voice can only be in there if it was still talking when this sound began.
                began = started if audio is None else max(started, time.monotonic() - len(audio) / 16000)
                heard.put((audio, self.target(), self.spoken if self.spoke_at > began - 0.2 else ''))

    def handsfree_loop(self, stop_event):
        try:
            self.events.put(('status', 'Loading cached speech model for hands-free control…'))
            self.voice.load()
            wake = self.config.get('wake_phrase', 'assistant')
            heard = queue.Queue()
            self.recorder = threading.Thread(target=self.keep_recording, args=(stop_event, heard), daemon=True)
            self.recorder.start()
            while not stop_event.is_set() and not self.stop.is_set():
                try:
                    recording = heard.get(timeout=0.1)
                except queue.Empty:
                    continue
                if isinstance(recording, Exception):
                    raise recording
                audio, target, echo = recording
                was_awake = self.awake
                if audio is None:
                    if was_awake and (self.expecting or self.pending_action or self.offer or self.summoned) and time.monotonic() - self.awake_since < 7:
                        continue  # The silence was while it was still asking.
                    self.awake = False
                    if was_awake:
                        self.events.put(('asleep', None))
                        self.bring_back_music()  # Called, then nothing was said.
                    continue
                # All of it is checked, on this computer, because the wake phrase may come after other talk.
                # What isn't a command is dropped here: never shown, kept or sent anywhere.
                words = self.voice.transcribe(audio, examples=False) if echo else self.voice.transcribe(audio)
                if echo:  # Its own voice never says the wake phrase, so anything from there on is the owner.
                    words = talk.without_echo(words, echo)
                    called = list(re.finditer(r'\b' + wake_pattern(wake) + r'\b', words, re.I))
                    words = words[called[-1].start():] if called else words
                kind, command_text = hear(words, wake, was_awake)
                if echo and kind == 'run' and wake_command(words, wake) is None and command_text.lower().strip(' .!?,') in talk.YES | {'confirm action'}:
                    kind, command_text = 'ignored', ''  # Never take a yes that could be its own voice.
                if stop_event.is_set():
                    break
                if was_awake and not command_text and time.monotonic() - self.awake_since < 8:
                    continue  # A cough or a click, not words: still waiting for the command.
                self.awake = kind == 'awake'
                self.summoned = False
                if kind in ('awake', 'run') and talks_back():
                    self.quiet_music(command_text)
                interrupted = kind in ('awake', 'run') and (self.chatting or self.speaking.is_set() or not self.speech.empty())
                if interrupted and talks_back():
                    self.hush()
                    if command_text.lower().strip(' .!?,') in STOP_WORDS | talk.HUSH and not self.busy:
                        self.offer = ''
                        continue  # “Stop” only meant: stop talking.
                if kind == 'awake':
                    self.awake_since = time.monotonic()
                    self.events.put(('awake', None))
                elif kind == 'ignored' and was_awake:
                    self.events.put(('asleep', None))
                    self.bring_back_music()
                if kind == 'run':
                    self.take_command(command_text, target, stop_event)
        except Exception as exc:
            self.events.put(('voice_error', str(exc)))
        finally:
            self.awake = False
            self.events.put(('voice_stopped', stop_event))

    MUSIC_WORDS = re.compile(r'\b(?:play|resume|continue|next|skip|previous|volume|louder|quieter|softer|turn (?:it )?(?:up|down)|mute|unmute)\b', re.I)

    def quiet_music(self, command_text):
        """Pause the music when the wake word is heard, so the owner is heard, unless the command is about the music."""
        if self.MUSIC_WORDS.search(command_text or '') or getattr(self, 'hushed_music', False):
            return
        def pause():
            try:
                if apps_here().music_playing():
                    apps_here().player('pause_music')
                    self.hushed_music, self.hushed_at = True, time.monotonic()
            except Exception:
                pass
        threading.Thread(target=pause, daemon=True).start()

    def bring_back_music(self):
        """Carry on with the song when the owner called but then said nothing, or only changed the volume."""
        if getattr(self, 'hushed_music', False):
            self.hushed_music = False
            if time.monotonic() - getattr(self, 'hushed_at', 0) > 20:
                return  # Too long ago: the song was paused for a command.
            threading.Thread(target=lambda: apps_here().player('resume_music'), daemon=True).start()

    def take_command(self, text, target, stop_event):
        """Hand over a spoken command. One at a time: the next waits, but “stop” gets through at once."""
        if re.search(r'\b(?:volume|louder|quieter|softer|turn (?:it )?(?:up|down))\b', text, re.I):
            self.bring_back_music()
        else:
            self.hushed_music = False  # A real command: the song stays paused, as asked.
        while not stop_event.is_set():
            if self.agent:
                self.events.put(('agent_voice', text))
                return
            if self.cycle_done.is_set() and not self.busy:
                self.cycle_done.clear()
                self.events.put(('heard', (text, target, stop_event)))
                return
            words = text.lower().strip(' .!?,')
            if words in STOP_WORDS | {'stop writing', 'cancel that'}:
                self.events.put(('stop_listening' if words == 'stop listening' else 'stop_work', None))
                return
            if self.writing:
                self.events.put(('status', f'Still writing. Say “{self.wake_word()}, stop” to stop.'))
                return
            stop_event.wait(0.1)

    def invitation(self, cheer=False):
        """A friendly offer to open one of the apps on this computer, each one once before any comes again."""
        try:
            window = bool(window_here().allowed(self.target()))
        except ValueError:
            window = False  # The system doesn't let it use the window in front, so it doesn't offer to.
        ideas = apps_here().invitations(cheer, window)
        fresh = [idea for idea in ideas if idea[0] not in self.invited]
        if not fresh:
            self.invited, fresh = [], ideas
        self.invited += [fresh[0][0]] if fresh else []
        return fresh[:1]

    def suggest(self, ideas):
        """Offer the next step out loud, and remember it for a yes. Not the same offer again and again."""
        idea = next((idea for idea in ideas if idea[0] not in self.offered[-1:]), None)
        if idea and talks_back():
            self.offer, self.offer_time = idea[1], time.monotonic() + 900  # Counts from when it is said: a long text may be read first.
            self.offer_words = idea[0]
            if idea[1] == 'ask:do':  # Not a yes or no question: it listens for the answer straight away.
                self.offer, self.expecting = '', idea[1]
            self.offered.append(idea[0])
            self.say(idea[0])

    def recent_app(self):
        """The app the last command was about, until another one is opened or nothing is said for half an hour."""
        return self.last_app if time.monotonic() - self.last_time < 1800 else ''

    def music_is_open(self, target):
        """The Music app is the one in front, or the one the last command was about."""
        recent = self.recent_app()
        return 'music' in recent and 'youtube' not in recent or self.desktop.title(target) == 'Music'

    def search_where(self, words, target):
        """A search with no place named goes to the app opened last: a browser searches Google there, YouTube,
        Spotify and Notes search themselves, and any other app uses its own search box, or says it has none."""
        place = self.recent_app()
        if sys.platform == 'win32':
            browser, words = named_in_search(words)
            if browser:
                import online
                online.BROWSER = browser
                return Command('web_search', words), target
        if place == 'youtube':
            return Command('youtube_search', words), target
        if place == 'spotify':
            return Command('spotify_search', words), target
        if sys.platform == 'win32':  # The browser in front or opened last, and otherwise the default one. “Search … here” searches inside an app.
            import online
            online.BROWSER = apps_here().browser_of(target) or browser_named(place) or online.BROWSER
            return Command('web_search', words), target
        if place in NOTES_APP and talks_back():
            return Command('note_edit', 'search|' + words), target
        if browser_named(place) or place in ('browser', 'google') or not talks_back():
            return Command('web_search', words), target
        pid = target
        if place:  # That app, even when another one has come in front since.
            pid = next((int(app.processIdentifier()) for name, app in mac_apps.running() if name.lower() == place or browser_named(place) == name), target)
        front = browser_named(mac_window.mac.app_name(pid)) if pid else ''
        if front:
            import online
            online.BROWSER = front
            return Command('web_search', words), target
        return Command('window_do', 'search|' + words), pid

    def in_context(self, command, target):
        """Build on the last command: after "open notes", an essay goes into Notes."""
        name, value = command.name, command.value
        place = self.recent_app()
        if talks_back():
            import online
            online.BROWSER = browser_named(place) or (online.BROWSER if place in ('youtube', 'browser') else '')
        if name == SEARCH_HERE:
            command, target = self.search_where(value, target)
            name, value = command.name, command.value
        if name == 'play_song':  # A song goes to the app that was opened last, until another one is.
            if 'youtube' in place or any(place == browser.lower() for browser in apps_here().BROWSERS) or place in ('browser', 'google'):
                command = Command('youtube_play', value)
            elif 'spotify' in place:
                command = Command('spotify_play', value)
            name = command.name
        if name == 'resume_music' and not value and place == 'youtube':  # Carry on with the video that was playing.
            command = Command(name, 'YouTube')
        if sys.platform == 'darwin' and self.recent_app() == 'notes':
            import mac_screen
            notes = mac_screen.running('notes')
            if name == 'write' and not value.split('|')[1]:
                if self.last_command == 'open_app':
                    mode, _, rest = value.split('|', 2)
                    command = Command(name, f'{mode}|notes|{rest}')  # A new note, not in the middle of an old one.
                else:
                    target = notes or target
            elif name in NOTE_ACTIONS:
                target = notes or target
        if sys.platform == 'win32' and (self.recent_app() in NOTES_APP or name in NOTE_ACTIONS):
            command, target = self.in_notepad(command, target)
        if name in NOTE_ACTIONS or name == 'write' and (command.value.split('|')[1] in NOTES_APP or self.recent_app() in NOTES_APP):
            self.last_app = '' if value == 'quit' else 'notes'
        elif name in ('open_app', 'switch_to', 'open_item'):
            self.last_app = value.lower()
        elif name.startswith(('youtube_', 'open_youtube')) or name == 'website' and 'youtube' in value.lower():
            self.last_app = 'youtube'
        elif name.startswith(('spotify_', 'open_spotify')):
            self.last_app = 'spotify'
        elif name == 'music_play' and talks_back() or name == 'play_song' and sys.platform == 'darwin':
            self.last_app = 'music'
        elif name in ('open_google', 'web_search', 'website'):
            self.last_app = 'browser'
        if name not in ('confirm_action', 'cancel_action', 'stop_listening'):
            self.last_command, self.last_value, self.last_time = name, value, time.monotonic()
            self.report(f'Command: {command.name} {command.value}'.strip())
            self.last_said = self.last_said if name == 'type' else f'{name.replace("_", " ")} {value.replace("|", " ")}'[:120]
        return command, target

    def in_notepad(self, command, target):
        """The same on Windows, where notes are the tabs of Notepad: commands about a note go there, also when another app is in front."""
        import win_notes
        if win_notes.is_notepad(target):
            return command, target
        open_now = win_notes.windows()
        if command.name == 'write' and not command.value.split('|')[1]:
            mode, _, rest = command.value.split('|', 2)
            if self.last_command == 'open_app' or not open_now:
                return Command(command.name, f'{mode}|notes|{rest}'), target
            computer.bring_forward(open_now[0][0])
            return command, open_now[0][0]
        if command.name in NOTE_ACTIONS and open_now and self.recent_app() in NOTES_APP:
            return command, open_now[0][0]
        return command, target

    def handle_control(self, command, target):
        name = command.name
        if self.action_cancel.is_set() and name not in {'stop_listening', 'cancel_action'}:
            self.finish()
            return
        command, target = self.in_context(command, target)
        if name == CONTROL:
            self.start_control(command.value, target)
            return
        if name in WRITING:
            self.start_writing(command, target)
            return
        if name == 'save_reminder':
            if self.pending:
                self.save_task()
            else:
                self.say('There is no pending reminder to save.')
            self.finish()
            return
        waiting = self.pending_action and self.pending_action[0]
        if isinstance(waiting, StepQuestion) and name in {'confirm_action', 'cancel_action'}:
            self.pending_action = None
            self.dashboard.show_control(True)
            waiting.reply(name == 'confirm_action')
            return  # The task goes on, or ends itself.
        if name == 'cancel_action':
            self.pending_action = None
            self.pending = None
            self.confirm.configure(state='disabled')
            self.preview.set('Pending action cancelled.')
            if talks_back():
                self.say('Okay, I’ve left it as it was.')
            self.finish()
            return
        if name == 'confirm_action':
            pending = self.pending_action
            self.pending_action = None
            if not pending or time.monotonic() > pending[2]:
                self.preview.set('No valid pending action. Repeat the original request.')
                self.say('No valid pending action.')
                self.finish()
                return
            if getattr(pending[0], 'name', '') == CONTROL:
                self.start_control(pending[0].value, pending[1])
            elif getattr(pending[0], 'name', '') == 'quit_assistant':
                self.finish()
                self.quit()
            else:
                self.execute_control(pending[0], pending[1], confirmed=True)
            return
        if name == 'quit_assistant':
            self.pending_action = (command, target, time.monotonic() + 45)
            message = self.asking('You would have to open me again yourself. Shall I close completely?')
            self.preview.set(message)
            self.report(message)
            self.say(message)
            self.finish()
            return
        if name == 'stop_listening':
            self.stop_handsfree()
            self.finish()
            return
        if name == 'show_assistant':
            self.root.deiconify()
            self.root.lift()
            self.finish()
            return
        if name == 'show_grid':
            self.show_grid(target)
            self.finish()
            return
        if name == 'hide_grid':
            self.hide_grid()
            self.finish()
            return
        if name == 'grid':
            if not self.grid_window:
                raise ValueError('Say show grid first.')
            if min(self.grid_bounds[2]-self.grid_bounds[0], self.grid_bounds[3]-self.grid_bounds[1]) < 9:
                raise ValueError('Grid is already precise. Say click, or show grid to reset it.')
            self.grid_bounds = grid_cell(self.grid_bounds, command.value)
            self.draw_grid()
            x0, y0, x1, y1 = self.grid_bounds
            if sys.platform == 'darwin':
                mac_window.move_mouse(int((x0+x1)/2), int((y0+y1)/2))
            else:
                import pyautogui as pg
                pg.moveTo(int((x0+x1)/2), int((y0+y1)/2), 0.2)
            self.finish()
            return
        if name in ['click', 'double_click', 'right_click'] and self.grid_window:
            target = self.grid_target
        self.hide_grid()
        if name == 'close_app' and sys.platform == 'darwin':
            self.execute_control(command, target, confirmed=True)  # Closes nothing yet: it comes back with the exact question to ask.
            return
        if name in FILE_ACTIONS or name in ('close_app', 'note_remove'):
            self.prepare_change(command, target)
        elif name == 'lock' and self.power_question():
            self.pending_action = None  # "Lock" as the answer to "shut down?": that is the yes, for locking.
            self.say(f'Okay, locking your {talk.machine()}.')
            self.execute_control(command, target, confirmed=True)
        elif name in CONFIRM_ACTIONS:
            self.pending_action = (command, target, time.monotonic() + 45)
            suffix = f' in {self.desktop.title(target)}' if name in ['close_tab', 'close_window'] else ''
            warning = ' Save your work first; this starts immediately after confirmation.' if name in ['shutdown', 'restart'] else ''
            message = f'Request: {name.replace("_", " ")}{" " + command.value if command.value else ""}{suffix}.{warning} Say {self.wake_word()}, confirm action, or {self.wake_word()}, cancel action.'
            if talks_back():
                message = {'shutdown': f'Shall I shut down your {talk.machine()}? Say yes, or say lock to just lock it.',
                           'restart': f'Shall I restart your {talk.machine()}? Say yes, or say lock to just lock it.',
                           'lock': f'Shall I lock your {talk.machine()}?'}.get(name, f'Shall I {name.replace("_", " ")}{suffix}?')
            self.preview.set(message)
            self.report(message)
            self.say(message)
            self.finish()
        else:
            self.execute_control(command, target)

    def power_question(self):
        """True while Leo is waiting for a yes to shut down or restart."""
        pending = self.pending_action
        return bool(pending) and getattr(pending[0], 'name', '') in ('shutdown', 'restart') and time.monotonic() <= pending[2]

    def prepare_change(self, command, target):
        """Find the exact file or windows first, so the question names what will really happen."""
        self.set_busy(True)
        asked = command.value.split('|')[1] if '|' in command.value else ''
        self.status.set(f'Looking for {asked}…' if asked else 'One moment…')
        cancel = self.action_cancel
        def run():
            try:
                self.events.put(('prepared', (self.desktop.prepare_change(command, cancel, target), target, cancel)))
            except Exception as exc:
                self.events.put(('error', str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def asking(self, question):
        """A question that waits for a yes. A plain “yes” or “no” answers it, without the name."""
        if talks_back():
            return question if question.rstrip().endswith('?') else question.rstrip() + ' Should I go ahead?'
        return question + f' Say {self.wake_word()}, confirm action, or {self.wake_word()}, cancel action.'

    def ask_change(self, change, target, cancel):
        if not cancel.is_set():
            self.pending_action = (change, target, time.monotonic() + 45)
            self.preview.set(change.question)
            self.report(change.question + ' ' + change.detail.replace('\n', '. '))
            self.say(self.asking(change.question))
        self.finish()

    def execute_control(self, command, target, confirmed=False):
        self.set_busy(True)
        self.status.set('Looking for ' + command.value + '…' if command.name in NAMED_ACTIONS else 'One moment…')
        def run():
            try:
                result = self.desktop.execute(command, target, confirmed, self.action_cancel)
                if isinstance(result, mac_apps.Ask):
                    self.events.put(('prepared', (result, target, self.action_cancel)))
                    return
                self.events.put(('result' if command.name in ONLINE_ACTIONS else 'desktop_result', result))
            except Exception as exc:
                self.events.put(('error', str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def hide_grid(self):
        if self.grid_window:
            self.grid_window.destroy()
            self.grid_window = None
        self.grid_bounds = None

    def show_grid(self, target):
        self.hide_grid()
        self.grid_target = target
        width, height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.grid_bounds = (0, 0, width, height)
        self.grid_window = tk.Toplevel(self.root)
        self.grid_window.overrideredirect(True)
        self.grid_window.geometry(f'{width}x{height}+0+0')
        self.grid_window.attributes('-topmost', True)
        self.grid_window.attributes('-alpha', 0.35)
        self.grid_canvas = tk.Canvas(self.grid_window, bg='#101722', highlightthickness=0)
        self.grid_canvas.pack(fill='both', expand=True)
        self.draw_grid()

    def draw_grid(self):
        canvas = self.grid_canvas
        canvas.delete('all')
        for number in range(1, 10):
            x0, y0, x1, y1 = grid_cell(self.grid_bounds, number)
            canvas.create_rectangle(x0, y0, x1, y1, outline='#67ffff', width=3)
            canvas.create_text((x0+x1)/2, (y0+y1)/2, text=str(number), fill='white',
                               font=font(max(10, min(38, int((y1-y0)/2))), 'bold'))

    def save_task(self):
        if not self.pending:
            return
        title, due = self.pending
        if due <= datetime.now():
            self.pending = None
            self.confirm.configure(state='disabled')
            self.preview.set('That time has passed. Please submit the reminder again.')
            return
        self.store.add(title, due)
        self.pending = None
        self.confirm.configure(state='disabled')
        message = f'Saved: {title}. Due {due:%A, %d %B at %I:%M %p}.'
        self.preview.set(message)
        self.report(message)
        self.say(message)
        self.refresh()

    def refresh(self):
        self.table.delete(*self.table.get_children())
        tasks = self.store.all()
        if hasattr(self, 'dashboard'):
            self.dashboard.update_tasks(tasks)
        for task in tasks:
            self.table.insert('', 'end', iid=str(task['id']), values=(task['title'],
                datetime.fromtimestamp(task['due']).strftime('%a %d %b, %I:%M %p'),
                {'pending': 'Scheduled', 'notified': 'Done', 'cancelled': 'Cancelled'}[task['state']]),
                tags=() if task['state'] == 'pending' else ('done',))

    def cancel(self):
        for selected in self.table.selection():
            self.store.mark(int(selected), 'cancelled')
        self.refresh()

    def handle_event(self, kind, value):
        if kind.startswith('ui_'):
            self.dashboard.handle_event(kind, value)
            return
        if kind == 'draft_text':
            if value[0] is self.action_cancel and not value[0].is_set():  # Not from a request that was stopped.
                self.dashboard.show_draft(value[1])
            return
        if kind == 'models':
            self.dashboard.show_ollama(bool(value), 'Ollama is running' if value else 'Ollama has no models yet')
            self.models.configure(values=value)
            if not value:
                self.report('No local models found. Download a local model with Ollama first.')
            elif self.model_name.get() not in value:
                self.report('Select one of your installed models in the dropdown.')
        elif kind == 'model_error':
            self.dashboard.show_ollama(False, 'Ollama isn’t running')
            self.report(value)
            self.status.set(value)
        elif kind == 'status':
            self.status.set(value)
        elif kind in ['heard', 'recorded']:
            if kind == 'heard' and value[2].is_set():
                self.cycle_done.set()
                return
            if kind == 'recorded' and self.action_cancel.is_set():
                self.finish()
                return
            if kind == 'heard' and self.busy:  # A typed command got in first.
                self.root.after(200, lambda: self.events.put((kind, value)))
                return
            text, target = value[:2]
            self.input.delete(0, 'end')
            self.input.insert(0, text)
            self.process_text(text, target)
        elif kind in ['awake', 'asleep']:
            self.dashboard.show_wake(kind == 'awake')
            if kind == 'awake' and talks_back():
                self.say(next(talk.LISTENING))
        elif kind == 'chatted':
            asked, reply = value
            self.preview.set(reply)
            self.report(reply)
            about = talk.topic(asked)
            if about:
                self.suggest([(f'Do you want me to write about {about} in your notes?', f'write a paragraph about {about}')])
            elif talks_back() and (talk.FEELING.search(asked) or reply.startswith(('Hello', 'Hi', 'I’m', 'I can', 'Lots'))):
                self.suggest(self.invitation(bool(talk.FEELING.search(asked))))
            self.finish()
        elif kind == 'stop_listening':
            self.stop_microphone()
        elif kind == 'idea':
            self.preview.set(value[0])
            self.report(value[0])
            self.offered = []
            self.suggest([value])
            self.finish()
        elif kind == 'chat_stopped':
            self.preview.set('Stopped.')
            self.finish()
        elif kind == 'stop_work':
            if self.busy:
                self.stop_writing()
        elif kind == 'offer_control':
            self.offer_control(*value)
        elif kind == 'agent_step':
            self.status.set(value)
            self.report(value)
            self.dashboard.show_step(value)
        elif kind == 'agent_ask':
            self.pending_action = (value, 0, time.monotonic() + 45)
            self.dashboard.show_control(False)
            self.report(value.question + ' ' + value.detail)
            self.say(self.asking(value.question))
        elif kind == 'agent_voice':
            words = value.lower().strip(' .!?,')
            if words in STOP_WORDS:
                self.stop_control('Stopped, because you asked me to.')
            elif words in {'confirm action', 'confirm'} and self.pending_action:
                self.handle_control(Command('confirm_action'), 0)
        elif kind == 'agent_done':
            agent, result, cost = value
            if agent is self.agent:
                self.agent = None
                self.pending_action = None
                self.dashboard.show_control(False)
                self.preview.set(result)
                self.report(result + cost)
                self.say(result)
                self.finish()
        elif kind == 'prepared':
            self.ask_change(*value)
        elif kind == 'control':
            self.handle_control(*value)
        elif kind == 'intent':
            self.handle_intent(*value)
        elif kind == 'task':
            if not self.action_cancel.is_set():
                self.pending = value
                title, due = value
                self.preview.set(f'Check: {title} — {due:%A, %d %B %Y at %I:%M %p} (laptop time)')
                self.confirm.configure(state='normal')
                self.say(f'{title}, on {due:%A, %d %B at %I:%M %p}. Say {self.wake_word()}, save reminder, or click Save reminder.')
            self.finish()
        elif kind == 'list':
            self.refresh()
            pending = [t for t in self.store.all() if t['state'] == 'pending']
            message = f'You have {len(pending) or "no"} reminder{"" if len(pending) == 1 else "s"}{":" if pending else "."}'
            if pending:
                message += ' ' + '; '.join(t['title'] + ' at ' + datetime.fromtimestamp(t['due']).strftime('%I:%M %p on %d %B') for t in pending[:5])
            self.report(message)
            self.say(message)
            self.finish()
        elif kind in ['result', 'desktop_result']:
            self.dashboard.outcome = ('done', value, time.monotonic())
            self.preview.set(value)
            self.report(value)
            if talks_back():  # It can be interrupted, so it always answers.
                self.last_result = value[:200]
                answer = talk.friendly(value)
                if answer:
                    self.say(answer)
                for passage in talk.passages(getattr(value, 'words', '')):
                    self.say(passage)
                if not value.startswith(('Stopped', 'I stopped', 'It’s ready')):
                    self.suggest(talk.suggestions(self.last_command, self.last_value))
            elif kind == 'result':  # Short navigation actions do not talk over the next voice command.
                self.say(value)
            self.finish()
        elif kind == 'voice_stopped':
            if value is self.voice_stop:
                self.voice_stop.set()
                self.handsfree.configure(text='Start hands-free')
                self.set_busy(self.busy)
        elif kind in ['error', 'speech_error', 'voice_error']:
            prefix = 'Speech output failed: ' if kind == 'speech_error' else ''
            self.dashboard.outcome = ('error', value, time.monotonic())
            self.report(prefix + value)
            self.status.set(prefix + value)
            if kind == 'voice_error':
                self.stop_handsfree()
            if kind != 'speech_error' and talks_back():
                from dashboard import plain_error
                self.say(talk.sorry(plain_error(value)))
            if kind != 'speech_error':
                self.preview.set('Request not completed. See the activity log.')
                self.finish()

    def poll(self):
        foreground = self.desktop.foreground()
        if foreground and not self.desktop.is_ours(foreground):
            self.last_target = foreground
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            try:
                self.handle_event(kind, value)
            except Exception as exc:
                self.report('Command failed: ' + str(exc))
                self.status.set(str(exc))
                self.finish()
        due_tasks = self.store.due()
        for task in due_tasks:
            message = 'Reminder: ' + task['title']
            self.alert.set(message)
            self.report(message)
            self.say(message)
            self.store.mark(task['id'], 'notified')
        if due_tasks:
            self.refresh()
        self.dashboard.sync_state()
        if not self.stop.is_set():
            self.root.after(200, self.poll)

    def summon(self):
        """Listen for a command now, as if its name had been said. Only while hands-free listening is on."""
        if self.voice_stop.is_set():
            return
        self.awake, self.summoned, self.awake_since = True, True, time.monotonic()
        if talks_back():
            self.hush()  # Stop talking, so it hears you.

    def close(self):
        from dashboard import pill_only
        if pill_only(self.config):
            self.root.withdraw()  # The capsule stays. Its menu has Quit.
            return
        if messagebox.askokcancel(f'Close {self.wake_word()}?',
                'Spoken reminders stop while the app is closed. Overdue reminders appear when you reopen it.'):
            self.quit()

    def quit(self):
        if getattr(self, 'quitting', False):
            return
        self.quitting = True
        self.stop.set()
        self.stop_control()
        self.voice_stop.set()
        self.action_cancel.set()
        self.cycle_done.set()
        if self.audio_lock.acquire(timeout=1.5):  # Let the microphone close first, or Python crashes on the way out.
            self.audio_lock.release()
        for thread in (getattr(self, 'recorder', None), self.voice_thread):
            if thread and thread.is_alive() and thread is not threading.current_thread():
                thread.join(2.0)  # The speech detector must not be running while Python closes its libraries.
        self.dashboard.shutdown()
        self.store.db.close()
        self.root.destroy()


if __name__ == '__main__':
    from theme import sharpen
    sharpen()
    called = None
    if sys.platform == 'win32':
        called = already_running()
        if not called:  # The capsule is easy to miss, so starting it again opens the window of the one that runs.
            sys.exit(0)
    root = tk.Tk()
    assistant = Assistant(root)
    if called:
        def show_when_called():
            if called():
                assistant.dashboard.open_window()
            root.after(400, show_when_called)
        root.after(400, show_when_called)
    root.mainloop()
