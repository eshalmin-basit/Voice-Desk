"""Read-only checks. Does not install packages, download models, or open a mic."""
import importlib
import importlib.util
import json
import sys
import urllib.request

print('Python:', sys.version.split()[0])
print('Executable:', sys.executable)
for module in ['tkinter', 'numpy', 'sounddevice', 'faster_whisper', 'pyttsx3', 'pyautogui']:
    try:
        importlib.import_module(module)
        print('OK:', module)
    except Exception as exc:
        print('CHECK:', module, '-', type(exc).__name__ + ':', exc)
try:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open('http://127.0.0.1:11434/api/tags', timeout=5) as response:
        names = [m['name'] for m in json.load(response).get('models', [])]
    print('Ollama models:', ', '.join(names) or '(none)')
except Exception as exc:
    print('CHECK: Ollama -', exc)
if sys.platform == 'darwin':
    import shutil
    print('OK: say (Mac voice)' if shutil.which('say') else 'CHECK: say command missing')
    try:
        import mac_desktop
        if mac_desktop.accessibility_trusted():
            print('OK: Accessibility permission')
        else:
            print('CHECK: Accessibility - allow the app running Python (e.g. Terminal) in System Settings >'
                  ' Privacy & Security > Accessibility, then restart it. Needed to type, click and move windows.')
    except Exception as exc:
        print('CHECK: pyobjc -', type(exc).__name__ + ':', exc)
    print('NOTE: macOS asks for Microphone permission the first time you record.')
if sys.platform == 'win32':
    for module, use in [('comtypes', 'reading and using windows'), ('win32cred', 'online voices and keys'), ('PIL', 'the capsule: python -m pip install Pillow')]:
        print('OK:' if importlib.util.find_spec(module) else 'CHECK:', module, '-', use)
    try:
        import win_voice
        print('Voices:', ', '.join(win_voice.installed()))
    except Exception as exc:
        print('CHECK: Windows voices -', type(exc).__name__ + ':', exc)
for module in ['yt_dlp', 'spotipy']:
    print('OPTIONAL:', module, 'installed' if importlib.util.find_spec(module) else 'not installed')
print('No changes made. Voice output and microphone recording still need separate tests.')
