"""The voices that come with Windows, kept loaded so that talking starts at once and can be stopped in the middle.

One thread owns the voice, because Windows ties it to the thread that made it. Each sentence is first made in memory,
which takes about a tenth of a second, and then played: Windows can take long to stop a voice that plays by itself.
"""
import math
import queue
import re
import threading

ONE_CORE = r'HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices'  # The newer voices, such as Heera and Mark.
ABOUT = {'Zira': 'US, female', 'David': 'US, male', 'Mark': 'US, male', 'Heera': 'India, female', 'Ravi': 'India, male', 'Hazel': 'UK, female',
         'Susan': 'UK, female', 'George': 'UK, male', 'Catherine': 'Australia, female', 'James': 'Australia, male', 'Linda': 'Canada, female',
         'Richard': 'Canada, male', 'Sean': 'Ireland, male'}
DEFAULT = 'Zira'
MAC_VOICES = {'Samantha', 'Karen', 'Moira', 'Tessa', 'Tara', 'Daniel', 'Rishi', 'Aman'}
RATE, PIECE = 22050, 2205 * 2  # Sound in tenths of a second.


def tokens():
    """{'Heera': its voice} for the English voices on this laptop."""
    import comtypes.client
    found = {}
    for place in (None, ONE_CORE):
        try:
            if place:
                shelf = comtypes.client.CreateObject('SAPI.SpObjectTokenCategory')
                shelf.SetId(place, False)
                listed = shelf.EnumerateTokens('', '')
            else:
                listed = comtypes.client.CreateObject('SAPI.SpVoice').GetVoices('', '')
            for number in range(listed.Count):
                token = listed.Item(number)
                name = re.match(r'(?:Microsoft )?(\w+)', token.GetDescription(0))
                if name and '409' in codes(token) or name and name[1] in ABOUT:
                    found.setdefault(name[1], token)
        except Exception:  # That set of voices isn't installed.
            continue
    return found


def codes(token):
    try:
        return token.GetAttribute('Language').upper().split(';')
    except Exception:
        return []


def label(name):
    if name in MAC_VOICES:  # Settings brought over from a Mac.
        name = DEFAULT
    return f'{name}, {ABOUT[name]}' if name in ABOUT else name


def speed(rate):
    """Words a minute to Windows' -10 to 10."""
    return max(-10, min(10, round(math.log(max(rate, 1) / 170, 1.111))))


class Saying:
    """One sentence being spoken."""
    def __init__(self, text, name, rate, volume):
        self.text, self.name, self.rate, self.volume = text, name, rate, volume
        self.started, self.over, self.stopped, self.error = threading.Event(), threading.Event(), threading.Event(), None

    def poll(self):
        return 0 if self.over.is_set() else None

    def terminate(self):
        self.stopped.set()


class Speaker:
    def __init__(self):
        self.jobs, self.now, self.thread, self.lock = queue.Queue(), None, None, threading.Lock()
        self.names = []

    def say(self, text, name, rate, volume):
        with self.lock:
            if self.now:
                self.now.terminate()  # A new sentence takes over from the one being said.
            job = self.now = Saying(text, name, rate, volume)
            if not self.thread or not self.thread.is_alive():
                self.thread = threading.Thread(target=self.run, daemon=True)
                self.thread.start()
            self.jobs.put(job)
        if not job.started.wait(15) and not job.over.is_set():
            job.terminate()
            raise OSError('The Windows voice didn’t start. Choose another voice in Settings.')
        if job.error:
            raise OSError('The Windows voice didn’t start. Choose another voice in Settings.') from job.error
        return job

    def run(self):
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        voice, known = None, {}
        while True:
            job = self.jobs.get()
            try:
                if voice is None:
                    voice, known = comtypes.client.CreateObject('SAPI.SpVoice'), tokens()
                chosen = known.get(job.name) or known.get(DEFAULT)
                if chosen is not None:
                    voice.Voice = chosen
                sound = self.make(voice, job)
                job.started.set()
                if job.volume:
                    self.play(sound, job)
            except Exception as exc:
                job.error, voice = exc, None
            finally:
                job.started.set()
                job.over.set()

    @staticmethod
    def make(voice, job):
        import comtypes.client
        memory = comtypes.client.CreateObject('SAPI.SpMemoryStream')
        memory.Format.Type = 22  # 22 kHz, 16 bit, one channel.
        voice.AllowAudioOutputFormatChangesOnNextSet = False
        voice.AudioOutputStream = memory
        voice.Rate = speed(job.rate)
        voice.Speak(job.text, 16)  # 16: plain words, never read as markup.
        return bytes(memory.GetData())

    @staticmethod
    def play(sound, job):
        import sounddevice as sd
        with sd.RawOutputStream(samplerate=RATE, channels=1, dtype='int16') as out:
            for start in range(0, len(sound), PIECE):
                if job.stopped.is_set():
                    out.abort()
                    return
                out.write(sound[start:start + PIECE])


SPEAKER = Speaker()


def installed():
    """The names of the voices, looked up on a thread of its own."""
    found = []

    def look():
        import comtypes
        comtypes.CoInitialize()
        found.extend(tokens())
    thread = threading.Thread(target=look, daemon=True)
    thread.start()
    thread.join(10)
    return found or [DEFAULT]


def start_saying(text, name, rate, volume=1.0):
    return SPEAKER.say(text, name, rate, volume)
