"""The volume, and whatever is playing, on Windows.

The volume goes through Windows' own sound service, so it can be set to a number. Playing and pausing go through the
media controls Windows shows next to the volume slider: every player that appears there (Spotify, Media Player,
Apple Music, a YouTube video in a browser) can be paused exactly, instead of pressing a key that only switches.
"""
import ctypes
import json
import queue
import re
import subprocess
import threading
from ctypes import wintypes
import computer

# ---- the volume ----------------------------------------------------------


def endpoint():
    """Windows' volume control for the speakers in use."""
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    comtypes.CoInitialize()

    class Volume(IUnknown):
        _iid_ = GUID('{5CDF2C82-841E-4546-9722-0CF74078229A}')
        _methods_ = [COMMETHOD([], HRESULT, name) for name in ('RegisterControlChangeNotify', 'UnregisterControlChangeNotify', 'GetChannelCount', 'SetMasterVolumeLevel')] + [
            COMMETHOD([], HRESULT, 'SetMasterVolumeLevelScalar', (['in'], ctypes.c_float, 'level'), (['in'], ctypes.POINTER(GUID), 'context')),
            COMMETHOD([], HRESULT, 'GetMasterVolumeLevel'),
            COMMETHOD([], HRESULT, 'GetMasterVolumeLevelScalar', (['out'], ctypes.POINTER(ctypes.c_float), 'level')),
            *(COMMETHOD([], HRESULT, name) for name in ('SetChannelVolumeLevel', 'SetChannelVolumeLevelScalar', 'GetChannelVolumeLevel', 'GetChannelVolumeLevelScalar')),
            COMMETHOD([], HRESULT, 'SetMute', (['in'], wintypes.BOOL, 'mute'), (['in'], ctypes.POINTER(GUID), 'context')),
            COMMETHOD([], HRESULT, 'GetMute', (['out'], ctypes.POINTER(wintypes.BOOL), 'mute'))]

    class Device(IUnknown):
        _iid_ = GUID('{D666063F-1587-4E43-81F1-B948E807363F}')
        _methods_ = [COMMETHOD([], HRESULT, 'Activate', (['in'], ctypes.POINTER(GUID), 'iid'), (['in'], wintypes.DWORD, 'context'),
                               (['in'], ctypes.c_void_p, 'options'), (['out'], ctypes.POINTER(ctypes.POINTER(IUnknown)), 'found'))]

    class Devices(IUnknown):
        _iid_ = GUID('{A95664D2-9614-4F35-A746-DE8DB63617E6}')
        _methods_ = [COMMETHOD([], HRESULT, 'EnumAudioEndpoints'),
                     COMMETHOD([], HRESULT, 'GetDefaultAudioEndpoint', (['in'], wintypes.DWORD, 'flow'), (['in'], wintypes.DWORD, 'role'),
                               (['out'], ctypes.POINTER(ctypes.POINTER(Device)), 'device'))]

    devices = comtypes.CoCreateInstance(GUID('{BCDE0395-E52F-467C-8E3D-C4579291692E}'), Devices, comtypes.CLSCTX_ALL)
    speakers = devices.GetDefaultAudioEndpoint(0, 1)  # What plays sound, for music.
    return speakers.Activate(ctypes.byref(Volume._iid_), comtypes.CLSCTX_ALL, None).QueryInterface(Volume)


def volume(name, level=None):
    """Change or tell the volume, and say where it is now."""
    try:
        control = endpoint()
        now, muted = round(control.GetMasterVolumeLevelScalar() * 100), bool(control.GetMute())
        wanted = {'volume_up': min(100, now + 12), 'volume_down': max(0, now - 12), 'set_volume': level}.get(name)
        if wanted is not None:
            control.SetMasterVolumeLevelScalar(wanted / 100, None)
        if name in ('mute', 'unmute', 'volume_up', 'set_volume'):
            control.SetMute(name == 'mute' or name == 'set_volume' and level == 0, None)
        now = round(control.GetMasterVolumeLevelScalar() * 100)
    except OSError:
        raise ValueError('I couldn’t reach the speakers. Check that they are connected.') from None
    return {'mute': 'Muted.', 'unmute': f'Sound is back on, at {now}%.', 'set_volume': f'Volume set to {now}%.',
            'volume_up': f'Turned it up to {now}%.', 'volume_down': f'Turned it down to {now}%.',
            'volume_level': f'The sound is muted. The volume is set to {now}%.' if muted else f'The volume is at {now}%.'}[name]


# ---- what is playing -----------------------------------------------------

BROWSER = re.compile(r'chrome|chromium|edge|firefox|308046B0AF4A39CB|brave|opera|vivaldi|zen|\barc\b', re.I)  # The number is Firefox.
VERBS = {'pause': 'TryPauseAsync', 'play': 'TryPlayAsync', 'next': 'TrySkipNextAsync', 'previous': 'TrySkipPreviousAsync'}
# Reads one line at a time: 'verb<tab>player'. The verb is looked up in a list, and the player is only compared with the open ones.
SCRIPT = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-For($operation, $type) { $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation)); if (-not $task.Wait(4000)) { throw 'too slow' }; $task.Result }
$manager = Wait-For ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
while ($null -ne ($line = [Console]::In.ReadLine())) {
  try {
    $verb, $player = $line -split "`t", 2
    if ($verb -eq 'list') {
      $found = @(foreach ($s in $manager.GetSessions()) {
        $title = ''; $artist = ''
        try { $about = Wait-For ($s.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]); $title = $about.Title; $artist = $about.Artist } catch { }
        @{ app = $s.SourceAppUserModelId; status = [string]$s.GetPlaybackInfo().PlaybackStatus; title = $title; artist = $artist }
      })
      $answer = ConvertTo-Json -Compress @{ found = $found }
    } else {
      $s = $manager.GetSessions() | Where-Object { $_.SourceAppUserModelId -eq $player } | Select-Object -First 1
      $done = $false
      if ($s) { switch ($verb) {
        'pause' { $done = Wait-For ($s.TryPauseAsync()) ([bool]) } 'play' { $done = Wait-For ($s.TryPlayAsync()) ([bool]) }
        'next' { $done = Wait-For ($s.TrySkipNextAsync()) ([bool]) } 'previous' { $done = Wait-For ($s.TrySkipPreviousAsync()) ([bool]) } } }
      $answer = ConvertTo-Json -Compress @{ done = [bool]$done }
    }
  } catch { $answer = '{"error":true}' }
  [Console]::Out.WriteLine($answer); [Console]::Out.Flush()
}
'''


class NoControls(Exception):
    """Windows' media controls can't be reached."""


class Controls:
    """A small hidden helper that stays open, because starting it takes a second. It ends when Voice Desk does."""
    def __init__(self):
        self.lock, self.process, self.answers = threading.Lock(), None, None

    def start(self):
        import base64
        encoded = base64.b64encode(SCRIPT.encode('utf-16-le')).decode()
        self.process = subprocess.Popen([computer.POWERSHELL, '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding='utf-8', creationflags=computer.HIDDEN)
        self.answers = queue.Queue()

        def read(process, answers):
            for line in process.stdout:
                answers.put(line)
            answers.put('')
        threading.Thread(target=read, args=(self.process, self.answers), daemon=True).start()

    def ask(self, verb, player=''):
        with self.lock:
            try:
                if self.process is None or self.process.poll() is not None:
                    self.start()
                self.process.stdin.write(f'{verb}\t{player}\n')
                self.process.stdin.flush()
                answer = json.loads(self.answers.get(timeout=12) or '{"error":true}')
            except (OSError, ValueError, queue.Empty):
                self.close()  # A late answer must not be taken for the next question's.
                raise NoControls from None
            if answer.get('error'):
                raise NoControls
            return answer

    def close(self):
        if self.process:
            self.process.kill()
        self.process = None


CONTROLS = Controls()


def kind(player):
    """'browser', 'Spotify' or 'Music', from the name Windows has for a player."""
    return 'browser' if BROWSER.search(player) else 'Spotify' if 'spotify' in player.lower() else 'Music'


def sessions():
    """[{app, status, title, artist, kind}] for everything Windows shows media controls for."""
    return [item | {'kind': kind(item['app'])} for item in CONTROLS.ask('list')['found']]


def tell(player, verb):
    if verb not in VERBS or not player.isprintable():
        raise ValueError('Unknown media command.')
    return CONTROLS.ask(verb, player)['done']
