# Voice Desk

A voice assistant for Windows 10/11 and macOS. You say "Leo, …" and your laptop does it: open apps and folders, type what you say, press keys, scroll, click, control windows and music, search Google/YouTube/Spotify, and set spoken reminders.

Speech recognition (Whisper) and command understanding (Ollama) both run on your own computer, and no audio is saved or uploaded. Only the Google, YouTube and Spotify commands and [screen control](#let-it-use-the-screen) use the internet, and you can switch those off.

**Teaching this?** The `learn/` folder has a 12-step course in which students rebuild Voice Desk from scratch with a coding agent, learning each part first. See the [course map](#course-map) below, or start with [learn/README.md](learn/README.md).

## Run it

You need **Windows 10/11** or **macOS** (see [On a Mac](#on-a-mac)), **Python 3.12** with tkinter (included in the python.org installer), and **[Ollama](https://ollama.com/download)**.

**1. Clone and install**

```cmd
git clone https://github.com/eshalmin-basit/Voice-Desk.git
cd Voice-Desk
python -m pip install -r requirements.txt
```

Optional, for playing YouTube videos and Spotify songs directly:

```cmd
python -m pip install -r requirements-online.txt
```

**2. Get the AI models (once, with internet)**

```cmd
ollama pull llama3.2
python download_voice_model.py
```

**3. Check your setup.** This reads your setup and changes nothing.

```cmd
python check_setup.py
```

**4. Start it**

```cmd
python app.py
```

You can also double-click **`Start_Assistant.pyw`** to open it without a command window.

**5. Try it.** Click **Test voice** (Settings page), then **Start hands-free** and say:

> Leo, open Notepad
> Leo, type Hello, this is my voice project.
> Leo, stop listening

The [UI_GUIDE.md](UI_GUIDE.md) file walks through the dashboard on first run. To play Spotify songs directly, see [SPOTIFY_SETUP.md](SPOTIFY_SETUP.md) (needs Spotify Premium).

### On Windows

Voice Desk opens as just Leo's **capsule**: two eyes at the top of the screen that show what it is doing. Click it to talk, or right-click it for **Open Voice Desk**, **Settings…** and **Quit**. Starting Voice Desk again also opens its window. To always open the window instead, turn off "Open as just the capsule" in Settings.

- **Voices:** it uses the voices built into Windows; choose one in Settings. For the natural online voices from [Sarvam](https://www.sarvam.ai), store your key once and restart Voice Desk. This asks for the key and keeps it in Windows Credential Manager:

  ```cmd
  cmdkey /generic:"Voice Desk Sarvam" /user:VoiceDesk /pass
  ```
- **Notes** are the tabs of Notepad. Bold, italic, headings and lists need the Notepad of Windows 11. Notepad has no underline, highlight or pinned notes, so Leo says so when you ask. Formatting a `.txt` note makes Notepad offer to save it as `.md`.
- **Music:** "play Yellow" plays it from your Music folder when it is there. Otherwise it plays in the Spotify app, if you have it, without setting anything up, and on YouTube if you don't. Say "on YouTube" to choose that.

### On a Mac

The steps are the same, with `python3` in place of `python`. Python from python.org includes tkinter; with Homebrew, also run `brew install python-tk@3.12`. To start it by double-click, use **`Start_Assistant.command`**.

macOS asks for two permissions, for the app you start Voice Desk from (Terminal, VS Code, …):

- **Microphone:** asked the first time you record. Allow it.
- **Accessibility:** needed to type, click, press keys and move windows. Add the app in **System Settings → Privacy & Security → Accessibility**, then quit and reopen it. `python3 check_setup.py` tells you if this is still missing.
  - Newer macOS versions call this **System & App Protection Override** and ask which apps it may control. Pick **Choose Apps** and add the ones you want written in, such as Notes. Don't pick the full override: it opens up your messages, photos and browsing too. With chosen apps only, writing works, but typing, clicking, shortcuts and volume keys don't.

Commands work the same, with Mac equivalents: "open Notepad" opens TextEdit, "open File Explorer" opens Finder, and "open Paint" opens Preview. You can also say "open Safari", "open Finder" or "open TextEdit". Shortcuts use ⌘ (copy is ⌘C, back is ⌘[). Minimize, maximize, snap left/right and close window act on the front window directly. "Show desktop" hides other apps, and "lock computer" uses Control-⌘-Q. "Cancel shutdown" only exists on Windows. Shut down and restart go through the normal macOS request, so apps can still ask you to save.

With a note open in Notes, say "write an essay on AI" and the words appear at the cursor as they are written. "Open Notes and write an essay on AI" starts a new note straight away. You can use other apps meanwhile; if you type in that note or open another one, it stops, and "type the rest" carries on. Screen control, changing files, and opening or closing apps and files by any name are Windows only for now.

## What you can say

Start every command with **"Leo,"** in hands-free mode. Say one command at a time, then pause. "Hey Leo" works too, and so does pausing after "Leo". Voice Desk starts listening for it when it opens (turn that off in Settings, or with `listen_on_start`), and keeps listening while it works: "Leo, stop" interrupts writing. What it hears is checked for the word on this computer, and dropped if it isn't a command. Commands build on the last one: after "open notes", "write an essay on AI" goes into Notes. A capsule with two eyes at the top of the screen shows what it is doing: a green glow is listening to you, purple is working or speaking, amber is asking you something, a green edge is done, red went wrong (`show_pill`). It also answers out loud, and you can ask it questions or chat; say "Leo" to interrupt it. Voices ending in "(online)" come from [Sarvam](https://www.sarvam.ai): the words it speaks are sent there, never your own voice. They need a key. On Windows, see [On Windows](#on-windows). On a Mac it is kept in the Keychain: `security add-generic-password -a VoiceDesk -s "Voice Desk Sarvam" -w` asks for it.

**Notes (Notepad on Windows, Apple Notes on a Mac):** "new note called shopping list", "open note shopping list", "delete the last paragraph", "remove the word very", "replace cat with dog", "make the title bold", "make a checklist", "undo", "clear the note", "delete this note", "close notes". Clearing or deleting a whole note asks first. The Commands page has more; `mac_notes.py` has them all.

**The window in front:** "what's on this window", "click Save draft", "search for whales here", "read this page", "what's open", "hide Music". Buttons that could send, buy or delete something ask first. Password boxes are never read, and password managers and terminals are off limits.

| Area | Example phrases |
|---|---|
| Apps | open Notepad · open Chrome · open Word · open Visual Studio Code · open Spotify app |
| Inside an app *(Windows)* | open Canva and create a poster about music *(picks a design and writes its words)* · in Canva, add a text box · open Word and write a letter about a school trip · create a presentation in PowerPoint · in WhatsApp, search for Mom |
| Any app | open WhatsApp · switch to Chrome · close Calculator · close it · close all apps except Chrome *(closing asks first)* |
| Any file or folder | open Downloads · open file science report · open folder projects · find maths homework |
| Change files | rename draft to final report · move homework to Documents · delete file old report *(always asks first)* |
| Computer | Bluetooth settings · brightness up · take a screenshot |
| Whole tasks on screen | take control and search Google for whales |
| Write for me | write an essay on AI · write a short poem about rain · write an email to my teacher about being late · type the rest |
| Dictation | type Hello, this is my project. |
| Editing | copy · paste · cut · select all · undo · redo · save · find |
| Keys | press enter · press tab · press escape · page down · home · end |
| Browser | new tab · next tab · close tab · go back · refresh · zoom in |
| Windows | switch window · minimize window · maximize window · snap left · show desktop |
| Mouse | scroll down · mouse right 100 · click · double click · right click |
| Precise clicking | show grid → grid five → grid two → click |
| Audio | volume up · set volume to 50 · max volume · what's the volume · mute · unmute · pause Apple Music · play Apple Music · pause the video · resume the video · next song |
| Google / YouTube | search for whales *(in your browser)* · search Google for solar systems · play study music on YouTube |
| Spotify | search Spotify for Ocean · play Ocean by Artist on Spotify · pause Spotify |
| Reminders | remind me to stretch in 2 minutes · save reminder · show my tasks |
| Confirm | confirm action · cancel action |
| Power | lock computer · restart computer · shut down computer *(asks for confirmation first)* |

Closing windows, lock, restart and shut down only run after you say **"Leo, yes"** (or "confirm action") within 45 seconds. Moving the mouse to the top-left corner of the screen stops any further mouse/keyboard actions (the PyAutoGUI fail-safe).

## Let it write for you

Say “Leo, write an essay on AI”. The AI on this laptop writes the text, so nothing is sent online, and Voice Desk puts it where your cursor is. If the cursor isn't in a text box, it uses an empty Notepad page (on a Mac, a new note in Notes). You can give a length or tone: “write a funny 100 word story about a cat”.

- The words appear in the Voice Desk window as they are written. **Stop** ends it early, and **Copy text** copies it. On a Mac without Accessibility permission the text stays in the window for you to copy.
- Words that aren't a request are typed as you say them: “type Hello, Sam”.
- It never sends, posts or saves the text. Read it first: a small AI can get facts wrong.
- Press Esc to stop typing, then say “Leo, type the rest”. If you switch windows while it is writing, click where you want the text and say “Leo, type it”.
- In Notepad and Notes the words appear as they are written, and you can use other apps meanwhile. Apps that don't take text live, such as browsers and Word, get it pasted at the end. Whatever you had copied is put back afterwards.

## Let it use the screen

Say “Leo, take control and search Google for whales”. Voice Desk looks at the window in front, does one step with the real mouse and keyboard, looks again, and carries on until the task is done. A request with two parts, such as “open Notepad and type hello”, is offered the same way and waits for your yes.

- **Who chooses the steps:** the AI on your laptop, free and private. A small model is best at short tasks and stops after 12 steps. For longer tasks you can add a Claude key under Settings → Controlling the screen; you pay Anthropic per use, and the key is kept in Windows Credential Manager.
- **What is sent when you use Claude** (nothing otherwise): your task, the steps so far, and the names, text and typed contents of the controls in the window in front. No pictures and no sound. Password boxes are never read.
- **Which apps:** all of them, except Claude and Voice Desk itself. Terminals, password managers, Windows Security and similar apps need your yes before they are read, and again before every click, key or text in them.
- **To stop it:** press Esc, move the mouse, or say “Leo, stop”. A banner stays at the top while it works.
- **It asks first** before steps that look like sending, buying, deleting, signing in, accepting or installing, and before opening websites you didn't mention. This goes by the words on the button, so watch it when a task matters.
- It stops after 30 steps or 5 minutes. Some apps and games don't tell Windows what is on screen, and it can't use those.

## How the code is organised

```
Voice-Desk/
├── Start_Assistant.pyw        double-click launcher on Windows (no command window)
├── Start_Assistant.command    double-click launcher on macOS
├── app.py                     entry point: voice session, command flow, confirmations, grid overlay
├── dashboard.py               the window: Leo, Reminders, Commands, Activity, Settings pages
├── theme.py                   colours, fonts and rounded widget styles for the window
├── voice.py                   microphone recording, silence detection, offline Whisper transcription
├── desktop.py                 exact phrases → commands, and the Windows keyboard/mouse/window actions
├── computer.py                finds and opens any app, file, folder, window or settings page by name
├── agent.py                   whole tasks on screen: look, choose a step, check it, do it, look again
├── mac_screen.py              the macOS side of writing: the text box with the cursor, pasting, new notes
├── screen.py                  reads the controls in a window; real mouse and typing
├── writer.py                  writes text with the local AI and types it where the cursor is
├── claude_online.py           asks Claude for the next step; keeps the key in Windows Credential Manager
├── file_changes.py            renames, moves and recycles one confirmed file or folder
├── mac_desktop.py             the macOS versions: front app, open -a, ⌘ shortcuts, media keys, window moves
├── win_notes.py               the same note commands for Notepad (its tabs are the notes)
├── win_window.py              uses the window in front on Windows: look, read, search, click by name
├── win_screen.py              the Windows side of writing live, through the text box's own messages
├── canva_design.py           picks a Canva design and fills in its words with the AI on your laptop (Windows)
├── local_brain.py            the AI on your laptop choosing steps for screen control
├── in_app.py                  does tasks inside an app you name, such as Canva or Word (Windows)
├── win_apps.py                open apps, browsers, music and Spotify on Windows
├── win_sound.py               volume, and pausing whatever is playing, on Windows
├── win_voice.py               the voices built into Windows, which can be interrupted
├── win_pill.py, win_wake.py   Leo's capsule and the wake-up light on Windows (win_layer.py draws them)
├── mac_*.py                   the same for macOS; mac_notes.py also understands the note phrases for both
├── core.py                    local Ollama for free-form wording, reminder dates, task database
├── online.py                  Google, YouTube and Spotify search commands
├── spotify_control.py         optional Spotify playback through the official API
├── setup_spotify.py           one-time Spotify sign-in and player selection
├── check_setup.py             read-only check of packages and Ollama
├── download_voice_model.py    downloads the Whisper model into models/
├── config.json                every setting (model names, mic, wake phrase, app paths, online switches)
├── requirements.txt           core packages
├── requirements-online.txt    optional yt-dlp + spotipy
├── UI_GUIDE.md                dashboard walkthrough
├── SPOTIFY_SETUP.md           Spotify setup
├── learn/                     12-step course: teacher guide, tutor rules, one lesson per step
└── test_*.py                  automated tests (no real keyboard/mouse input)
```

### One command, start to finish

```
record()           microphone → audio until you pause                       (voice.py)
transcribe()       audio → text with offline Whisper                        (voice.py)
wake_command()     keep it only if it starts with "Leo"               (desktop.py)
fast_command()     exact phrase? → command straight away, no AI needed      (desktop.py, online.py)
parse_command()    otherwise → local Ollama turns the wording into a command (core.py)
handle_control()   confirm if risky, then run it on the window you were in  (app.py → desktop.py)
```

Typed commands and the **Record voice** button enter at `process_text()` in `app.py` and follow the same path from `wake_command()` onwards.

### Where each concept lives

| Concept | File |
|---|---|
| Wake phrase "Leo" | `desktop.py` → `wake_command` |
| Recording until you stop talking | `voice.py` → `Voice.record` |
| Offline speech-to-text | `voice.py` → `Voice.transcribe` |
| Fast exact-phrase commands | `desktop.py` → `fast_command`, `validate` |
| AI understanding of free wording | `core.py` → `parse_command` (Ollama on 127.0.0.1 only) |
| Typing, keys, mouse, windows | `desktop.py` → `Desktop.execute` |
| Acting on the right window | `desktop.py` → `Desktop.focus`, `app.py` → `target` |
| Numbered click grid | `app.py` → `show_grid`, `draw_grid`; `desktop.py` → `grid_cell` |
| Confirm before risky actions | `app.py` → `handle_control`, `execute_control` |
| Reminders and their times | `core.py` → `resolve_due`, `TaskStore` (saved in `tasks.sqlite3`) |
| Google / YouTube | `online.py` → `parse_online`, `run_online`, `youtube_play` |
| Spotify playback | `spotify_control.py` → `SpotifyControl.run` |
| Dashboard pages and settings | `dashboard.py` → `Dashboard` |
| Live voice meter | `voice.py` → `Voice.level`, `dashboard.py` → `draw_meter` |
| Colours and fonts | `theme.py` |

## Course map

Students rebuild the app from an empty folder in 12 steps. Each step has a lesson in [`learn/steps/`](learn/steps/) with the idea, an offline activity, design questions, explain-back questions, tinkering and a checklist. The teacher guide is [learn/README.md](learn/README.md).

| Step | Students build | Big idea |
|---|---|---|
| [01 Talk back](learn/steps/01-talk-back/LESSON.md) | Type a sentence, the laptop says it | The GUI event loop; text-to-speech |
| [02 Listen](learn/steps/02-listen/LESSON.md) | Record until you stop talking | Sound is numbers; loudness, thresholds |
| [03 Speech to text](learn/steps/03-speech-to-text/LESSON.md) | Your words appear on screen | How a speech model works; offline AI |
| [04 Wake word](learn/steps/04-wake-word/LESSON.md) | Hands-free, only reacts to "Leo, …" | Threads; anchored pattern matching |
| [05 Exact commands](learn/steps/05-exact-commands/LESSON.md) | Copy, new tab, volume up, type … | Allow-lists and validation |
| [06 The right window](learn/steps/06-right-window/LESSON.md) | Commands land in the app you meant | Focus; refuse rather than guess |
| [07 Local AI](learn/steps/07-local-ai/LESSON.md) | Free wording understood by Ollama | An LLM as a classifier; never trust its output |
| [08 Reminders](learn/steps/08-reminders/LESSON.md) | Spoken reminders that survive restarts | Dates and times; databases |
| [09 Confirm and grid](learn/steps/09-confirm-and-grid/LESSON.md) | "Confirm action" and a 3×3 click grid | Human in the loop; divide and conquer |
| [10 Online services](learn/steps/10-online-services/LESSON.md) | Google, YouTube, Spotify search | URL encoding; privacy switches |
| [11 Dashboard](learn/steps/11-dashboard/LESSON.md) | Pages, settings, a double-click launcher | Separating UI from logic |
| [12 Spotify (bonus)](learn/steps/12-spotify/LESSON.md) | Play an exact song by voice | OAuth sign-in, tokens and scopes |

## Settings

Change settings on the dashboard's **Settings** page, or close the app and edit `config.json`:

| Key | What it does |
|---|---|
| `ollama_model` | local Ollama model (default `llama3.2:latest`) |
| `whisper_model` | speech model: `base.en` (fast) or `small.en` (more accurate, rerun `download_voice_model.py`) |
| `microphone_device` | input device number from `python -m sounddevice`, or `null` for default |
| `voice_threshold` | lower (e.g. `0.006`) if a quiet voice isn't picked up; raise it in a noisy room |
| `wake_phrase` | the word that starts every command (default `leo`) |
| `listen_on_start` | start listening for the wake phrase when the app opens |
| `allow_web`, `allow_youtube`, `allow_spotify` | set to `false` to keep it fully offline |
| `allow_screen_control` | set to `false` to turn off screen control |
| `control_model` | Claude model for screen control (default `claude-opus-5-5`) |
| `applications` | extra apps by name, e.g. `"obs": "C:/Program Files/obs-studio/bin/64bit/obs64.exe"` |
| `folders`, `chrome_path` | override folder and Chrome locations |

To stop Ollama itself from using cloud models, quit Ollama, run this once, then reopen it:

```cmd
powershell -NoProfile -Command "[Environment]::SetEnvironmentVariable('OLLAMA_NO_CLOUD', '1', 'User')"
```

## Tests

```cmd
python -m unittest -v
```

The tests cover command checks, reminders, confirmations and the app flow, with the keyboard and mouse faked.

## Troubleshooting

- **Missing voice model:** run `python download_voice_model.py` once with internet.
- **No microphone:** allow desktop apps to use the microphone in Windows Settings → Privacy (on a Mac: System Settings → Privacy & Security → Microphone). Run `python -m sounddevice` and put your device number in `microphone_device`.
- **Wrong words heard:** use a headset or a quieter room, or switch `whisper_model` to `small.en`.
- **Hands-free misses commands:** start with "Leo", pause after the command, and wait for the reply before the next one.
- **Input goes to the wrong window:** click the app you want first, then speak.
- **Mac: nothing gets typed or clicked:** give Accessibility permission (see [On a Mac](#on-a-mac)) and restart the Terminal or editor you started it from.
- **Phrase not understood:** use the exact phrases from the table above. The transcript appears on the Activity page.
- **Slow:** keep `llama3.2`, close heavy apps, and prefer exact phrases (they skip the AI step).

## Limits

- Reminders only fire while the app is open (minimizing it is fine) and the laptop is awake.
- Admin windows and the Windows sign-in/UAC screens ignore its input. On a Mac, password fields and the login screen ignore it.
- The grid clicks where you point it. Finding buttons on its own needs [screen control](#let-it-use-the-screen).
- Mouse and grid control use the primary monitor only.
