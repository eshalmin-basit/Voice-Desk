"""Offline utterance recording with silence endpoints and cached Whisper loading."""
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent


# Shows the speech model what people say here, so "open notes" isn't heard as "open nose". The name comes only a few times,
# after ordinary sentences: with the name in front of every example, "Really, open the door" was heard as "Leo, open the door".
EXAMPLES = ('Really? The oil is hot. Assistant, open Notes. Assistant, yes. Assistant, no. Assistant, stop. Open Chrome. Open Downloads. Open WhatsApp. '
            'Open Notepad. Write an essay on AI. Delete the last paragraph. Make the title bold. Type hello. Copy. Paste. Undo. Save. Snap left. '
            'Show grid. Five. Scroll. Click. New tab. Next track. Show my tasks. Shut down. Close Notes.')


class Voice:
    def __init__(self, config, audio_lock):
        self.config = config
        self.audio_lock = audio_lock
        self.model_lock = threading.Lock()
        self.model = None
        self.level = 0.0  # Loudness right now, for the meter. Zero when not recording.
        self.heard = []  # How loud the last seconds were, to tell the room (fans, music, a crowd) from the person at the microphone.

    def load(self):
        with self.model_lock:
            if self.model is not None:
                return
            from faster_whisper import WhisperModel
            name = self.config.get('whisper_model', 'base.en')
            errors = []
            # Prefer project cache, then reuse any existing default Hugging Face cache.
            for folder in [str(ROOT / 'models'), None]:
                for device, kind in self.devices():
                    try:
                        model = WhisperModel(name, device=device, compute_type=kind, cpu_threads=4,
                            download_root=folder, local_files_only=True)
                        if device != 'cpu':
                            import numpy as np
                            list(model.transcribe(np.zeros(16000, 'float32'), language='en')[0])  # Fails here if the chip can't run it.
                        self.model = model
                        return
                    except Exception as exc:
                        errors.append(str(exc))
            raise RuntimeError('Cannot load cached speech model. Run download_voice_model.py once online. '
                               + errors[-1])

    def devices(self):
        """Where Whisper runs, best first. On an Apple chip the graphics part runs it about twice as fast as the CPU."""
        import platform
        import sys
        wanted = self.config.get('whisper_device', 'auto')
        chip = sys.platform == 'darwin' and platform.machine() == 'arm64'
        return ([('mps', 'float16')] if wanted in ('auto', 'mps') and chip else []) + [('cpu', 'int8')]

    @staticmethod
    def refresh_microphones():
        """Look again at which microphones there are, such as after a headset was unplugged."""
        import sounddevice as sd
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            pass  # The next recording reports what is wrong.

    def record(self, stop_event, status=None, pause=None, own_voice=None, overheard=None):
        """One utterance, or None after a silence. Gives up the microphone when `pause()` is true and nobody is talking.

        While `own_voice()` is true the app itself is talking: then `overheard(audio)` gets the last seconds, every second,
        to notice the owner interrupting, and only the last seconds are kept."""
        try:
            return self._record(stop_event, status, pause, own_voice, overheard)
        finally:
            self.level = 0.0

    def room(self):
        """How loud the room is. A crowd talks all the time and the person at the microphone stops between commands,
        so the quieter third of the last seconds is the room, whoever was talking."""
        return sorted(self.heard)[len(self.heard) // 3] if len(self.heard) >= 30 else 0.0

    @staticmethod
    def speech_detector(rate):
        """Tells talking from noise: a function of the last second of sound. None if it can't be loaded."""
        import numpy as np
        try:
            from faster_whisper.vad import get_vad_model
            model = get_vad_model()
        except Exception:
            return None  # Loudness alone decides.
        def chance(blocks):
            sound = np.concatenate(blocks)
            length = int(len(sound) * 16000 / rate)
            sound = np.interp(np.arange(length) * rate / 16000, np.arange(len(sound)), sound).astype('float32')
            sound = sound[length % 512:]
            return float(np.max(model(sound)[-5:])) if len(sound) else 0.0
        return chance

    @staticmethod
    def resampled(audio, rate):
        import numpy as np
        if rate == 16000:
            return audio
        # Linear resampling keeps the dependency set small for speech commands.
        length = max(1, round(len(audio) * 16000 / rate))
        return np.interp(np.arange(length) * rate / 16000, np.arange(len(audio)), audio).astype('float32')

    def _record(self, stop_event, status, pause, own_voice=None, overheard=None):
        import numpy as np
        import sounddevice as sd
        device = self.config.get('microphone_device')
        rate = int(sd.query_devices(device, 'input')['default_samplerate'])
        size = max(1, int(rate * 0.03))
        threshold = float(self.config.get('voice_threshold', 0.012))
        # Only a voice this many times louder than the room counts: the person at the microphone, not the crowd around it.
        margin = float(self.config.get('noise_margin', 2.5))
        maximum = max(3, min(30, float(self.config.get('max_utterance_seconds', 12))))
        with self.audio_lock:
            if stop_event.is_set():
                return None
            if status:
                status('Listening now. Say one command, then pause.')
            chunks, lead, recent = [], [], []
            voiced = talking = False
            count, speech = 0, self.speech_detector(rate)
            checked, checking = 0, None
            silent = 0
            started = time.monotonic()
            speech_start = None
            with sd.InputStream(samplerate=rate, channels=1, dtype='float32', device=device,
                                blocksize=size) as stream:
                while not stop_event.is_set():
                    block, _ = stream.read(size)  # A busy computer may drop a moment of sound. Carry on.
                    block = block[:, 0].copy()
                    self.level = float(np.sqrt(np.mean(block * block)))
                    if not (own_voice and own_voice()):
                        self.heard = (self.heard + [self.level])[-300:]  # Nine seconds.
                    need = max(threshold, self.room() * margin)
                    active = self.level >= need
                    if speech:
                        # A fan, music or a noisy room is louder than the line too, so also check that it is talking.
                        recent = (recent + [block])[-32:]
                        count += 1
                        if count % 3 == 0:
                            loud = max(float(np.sqrt(np.mean(b * b))) for b in recent[-10:]) >= need
                            talking = speech(recent) >= (0.35 if voiced else 0.5) and loud
                        active = talking
                    if not voiced:
                        if pause and pause():
                            return None
                        lead.append(block)
                        lead = lead[-20:]
                        if active:
                            voiced, speech_start = True, time.monotonic()
                            chunks.extend(lead)
                        elif time.monotonic() - started >= 8:
                            return None
                    else:
                        chunks.append(block)
                        if own_voice and own_voice():
                            chunks = chunks[-133:]  # Four seconds.
                            speech_start = time.monotonic()
                            if len(chunks) >= 22 and time.monotonic() - checked >= 0.35 and not (checking and checking.is_alive()):
                                checked = time.monotonic()
                                sound = self.resampled(np.concatenate(chunks[-70:]), rate)
                                checking = threading.Thread(target=overheard, args=(sound,), daemon=True)
                                checking.start()
                        silent = 0 if active else silent + size/rate
                        if silent >= 0.6 or time.monotonic() - speech_start >= maximum:
                            break
            if not chunks or stop_event.is_set():
                return None
            audio = np.concatenate(chunks).astype('float32')
        return self.resampled(audio, rate)

    def transcribe(self, audio, examples=True):
        """The words in a recording. Leave the examples out for scraps of the app's own voice, or it may imagine them there."""
        if audio is None:
            return ''
        self.load()
        with self.model_lock:
            segments, _ = self.model.transcribe(audio, language='en', vad_filter=True,
                beam_size=5, without_timestamps=True, condition_on_previous_text=False,
                initial_prompt=EXAMPLES.replace('Assistant', self.config.get('wake_phrase', 'assistant').capitalize()) if examples else None)
            return ' '.join(s.text.strip() for s in segments).strip()
