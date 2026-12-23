"""Natural Indian voices from Sarvam (https://docs.sarvam.ai). Online: the words being spoken are sent there, never your own voice.

The key is kept in the macOS Keychain or the Windows Credential Manager, not in a file. If Sarvam is slow or can't be reached, the computer's own voice speaks instead.
To add the key on Windows, run this once and paste the key when it asks:  cmdkey /generic:"Voice Desk Sarvam" /user:VoiceDesk /pass
"""
import http.client
import json
import subprocess
import sys
import threading

VOICES = {'sarvam:priya': 'Priya, natural, female (online)', 'sarvam:ritu': 'Ritu, natural, female (online)', 'sarvam:kavya': 'Kavya, natural, female (online)',
          'sarvam:shubh': 'Shubh, natural, male (online)', 'sarvam:rahul': 'Rahul, natural, male (online)', 'sarvam:aditya': 'Aditya, natural, male (online)'}
KEYCHAIN = 'Voice Desk Sarvam'
RATE, CHUNK = 24000, 4800  # A tenth of a second of sound.
_key, _connection, _lock, _remembered = None, None, threading.Lock(), {}


def key():
    global _key
    if _key is None and sys.platform == 'win32':
        try:
            import win32cred
            _key = win32cred.CredRead(KEYCHAIN, win32cred.CRED_TYPE_GENERIC)['CredentialBlob'].decode('utf-16-le').strip()
        except Exception:
            _key = ''  # There is none, so the voices of Windows are used.
    elif _key is None:
        try:
            _key = subprocess.run(['security', 'find-generic-password', '-s', KEYCHAIN, '-w'], capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            _key = ''
    return _key


def sound(text, voice, pace):
    """The speech as raw sound, in pieces, as it is made. Common short replies are remembered."""
    global _connection
    name = (text, voice, pace)
    if name in _remembered:
        yield from _remembered[name]
        return
    body = json.dumps({'text': text[:2500], 'target_language_code': 'en-IN', 'model': 'bulbul:v3', 'speaker': voice.split(':')[1], 'pace': pace,
                       'output_audio_codec': 'linear16', 'speech_sample_rate': RATE})
    with _lock:  # One connection, kept open, because connecting again takes as long as the speech.
        for attempt in range(2):
            try:
                if _connection is None:
                    _connection = http.client.HTTPSConnection('api.sarvam.ai', timeout=2.5)
                _connection.request('POST', '/text-to-speech/stream', body, {'api-subscription-key': key(), 'Content-Type': 'application/json'})
                reply = _connection.getresponse()
                break
            except (OSError, http.client.HTTPException):
                _connection = None  # It was closed while nothing was said. Once more with a new one.
                if attempt:
                    raise
        finished = False
        try:
            if reply.status != 200:
                raise OSError(f'Sarvam answered {reply.status}')
            pieces = []
            while piece := reply.read(CHUNK):
                pieces.append(piece)
                yield piece
            finished = True
        finally:
            if not finished:
                _connection.close()
                _connection = None
    if len(text) < 90 and len(_remembered) < 80:
        _remembered[name] = pieces


class Saying:
    """One sentence being spoken. `instead()` starts the computer's own voice when Sarvam can't."""
    def __init__(self, text, voice, pace, instead):
        self.stopped, self.other, self.instead = threading.Event(), None, instead
        self.thread = threading.Thread(target=self.run, args=(text, voice, pace), daemon=True)
        self.thread.start()

    def run(self, text, voice, pace):
        import sounddevice as sd
        heard = False
        try:
            pieces = sound(text, voice, pace)
            first = next(pieces, b'')
            if not first:
                raise OSError('Sarvam sent no sound')
            with sd.RawOutputStream(samplerate=RATE, channels=1, dtype='int16') as out:
                while first and not self.stopped.is_set():
                    out.write(first[:len(first) // 2 * 2])
                    heard = True
                    first = next(pieces, b'')
                if self.stopped.is_set():
                    out.abort()
            pieces.close()
        except Exception:
            if not heard and not self.stopped.is_set():
                self.other = self.instead()

    def poll(self):
        if self.thread.is_alive():
            return None
        return self.other.poll() if self.other else 0

    def terminate(self):
        self.stopped.set()
        if self.other:
            self.other.terminate()


def warm_up(voice, pace, phrases):
    """Fetch the replies it gives most, so they start at once."""
    for phrase in phrases:
        try:
            for _ in sound(phrase, voice, pace):
                pass
        except Exception:
            return
