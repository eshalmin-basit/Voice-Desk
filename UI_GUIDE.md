# Voice Desk — using the desktop dashboard

The project has a local desktop interface. You do not need a terminal open for
everyday use. Existing Python packages, Ollama, downloaded speech weights, and any
optional service dependencies are still required; this is not a standalone .exe.

## Open it

Extract the ZIP completely. Double-click **Start_Assistant.pyw** in the extracted
folder. Windows should open the dashboard without a Command Prompt window.

If Windows opens an editor or asks which application to use, choose your Python 3.12
`pythonw.exe`, from the same installation where the voice packages were installed.
On the laptop described in this conversation, that executable is:

```text
C:\Users\Eshalminbasit\AppData\Local\Programs\Python\Python312\pythonw.exe
```

The dashboard may not appear: Voice Desk opens as just Leo's capsule at the top of the screen.
Right-click the capsule and choose **Open Voice Desk**, or double-click Start_Assistant.pyw again.
To always open the dashboard, turn off "Open as just the capsule" in Settings.

You can create a Windows shortcut to Start_Assistant.pyw and put it on your desktop.
The fallback launch command remains `python app.py` for troubleshooting.

## Five sections

| Section | What you see and do |
| --- | --- |
| Assistant | Start hands-free or record one command, type requests, inspect the last command/result, save a reminder preview, and confirm/cancel a pending action |
| Reminders | See every stored task with its due date/time and status; cancel selected tasks |
| Commands | Browse examples; click one to place it in the input field without executing it |
| Activity | Read commands, results, setup output, and error messages from this session |
| Settings | Choose models and microphone, adjust wake phrase/voice, toggle online services, download speech weights, and connect Spotify |

The meter on the Assistant page shows your real microphone level while it is recording.
Bars above the dashed speech line are loud enough to count as speech. If your voice stays
below it, lower the Speech line setting or move closer to the microphone. Bars are blue while
waiting for the wake phrase and amber while taking a command.
"Hands-free is on" means the voice session is enabled; capture may briefly pause
while transcription, a command, or a spoken reply is being processed.

## First run

1. Start Ollama on Windows, then open Voice Desk.
2. Open Settings. Click Refresh list beside AI model; select llama3.2:latest.
3. Click Find microphones and choose your microphone, or leave the system default.
4. Click Test voice. You should hear a sentence.
5. Click Check setup at the bottom. Results appear in Activity; this check makes
   no installations or downloads. Missing Python packages still require the install
   commands in README.md.
6. Click Save settings. If speech weights are missing, click Download beside Speech recognition.
   That button explicitly uses internet and may take several minutes. It downloads
   the selected model, not Python packages.
7. Return to Assistant. Type "Open Notepad" and send it, or use Record one command.
8. Start hands-free and say "Assistant, open Notepad". Wait for the action, then try
   "Assistant, type This is my project."

You can also say "Hey Assistant", or say "Assistant", wait for "Yes? Say your command now.",
and then give the command.

While hands-free is on, the page says "Waiting for Assistant". The microphone has to stay on
to notice that word, but only the first 2.5 seconds of any speech are checked, on this laptop.
Speech that does not start with the wake phrase is dropped and never shown or saved.

Keep the dashboard open (minimized is fine) and the laptop awake. The navigation
sidebar shows a Stop listening button on other pages while hands-free is on. Esc stops listening while the dashboard
has keyboard focus; it is not a global Windows hotkey. Voice stop and the existing
PyAutoGUI corner fail-safe remain available.

## Settings

Stop listening and let the current command finish before applying settings. Settings
are saved locally and apply immediately; changing the speech model causes it to load
on the next recording. Advanced custom application/folder paths are preserved.

- **Microphone:** Find microphones lists input-capable devices by index and name.
- **Speech line:** lower values pick up quieter audio but may detect noise.
- **Longest command:** the longest individual utterance, 3–30 seconds.
- **Speaking speed:** system speech rate, 80–300.
- **Online switches:** enable/disable web, YouTube, and Spotify commands individually.
  These use the internet; understanding your commands stays on the laptop.
- **Controlling the screen:** turn it on or off, and save, test or remove your Claude key.
  While it runs, the text in the window in front is sent to Anthropic.

Changing values in the form does not save them until you click Save settings, except
the Spotify Connect/Download buttons, which first save the form before starting.
The original CLI setup scripts remain included for troubleshooting.

## Connect Spotify in the interface

Your Spotify Premium account needs a Spotify developer app for direct playback.

1. Open Settings > Spotify connection > Setup instructions.
2. Create the developer app in your browser and register:
   `http://127.0.0.1:8888/callback`.
3. Paste its Client ID into Settings and click Connect Spotify.
4. Complete Spotify's consent page in your browser, then return to Voice Desk.
5. Open Spotify on the laptop and start a song once if no player is listed.
6. Select the laptop under Play on and click Use this player.

No password or client secret is entered in the dashboard. Tokens are cached locally
outside the project, as described in SPOTIFY_SETUP.md. On later runs, the initial
label says setup is saved but not verified; Connect Spotify checks the connection
and refreshes the player list. It reuses valid cached authorization when available.

## Reach anything on the computer

Say the name of what you want. You do not need to set anything up.

- **Apps:** "open WhatsApp", "switch to Chrome", "close Calculator" (closing asks you first).
- **Closing more:** "close it" (the last thing Voice Desk opened), "close this app" (the one in front),
  "close Notepad and Calculator", "close the apps you opened", "close all apps", "close all apps except Chrome".
- **Files and folders:** "open biology notes", "open file science report", "open folder projects",
  "open E drive". "Find maths homework" shows it in File Explorer without opening it.
- **Windows:** "Bluetooth settings", "brightness up", "take a screenshot".

Names are searched fresh each time across every drive, so new files work straight away. Only
names are read, not what is inside files. If two files have the same name, the newest opens. If
a name fits several different files, Voice Desk lists them and asks for more of the name.

Limits, on purpose:

- It cannot edit what is inside files, or run typed commands.
- Programs and scripts found as files are shown in their folder, not run. Installed apps open normally.
- Apps running as administrator and the Windows sign-in screens ignore it.

## Rename, move and delete

- "rename draft to final report" keeps the file type, so the file still opens.
- "move homework to Documents", "move folder photos to E drive".
- "delete file old report" needs the full name, and sends it to the Recycle Bin.

Voice Desk finds the item first, then shows its name and location and waits for you. Check it,
then press **Confirm** or say "Assistant, confirm action". It expires after 45 seconds.

- If several things fit, it lists them and changes nothing. Add the place: "delete report in Downloads".
- It never overwrites a file, and stops if the file changed after you asked.
- It refuses to touch Windows and program folders, your main folders themselves (such as
  Documents), and Voice Desk's own folder.
- It refuses to delete anything the Recycle Bin cannot keep, such as files on a USB stick.
- Only your own words can start a change. The AI model cannot suggest one.

To undo a delete, open the Recycle Bin, right-click the item and choose Restore.

## Let it use the screen

Say or type “take control and …” followed by the whole task. The window steps aside and a
banner at the top shows the current step. Press Esc, move the mouse, or say “Assistant, stop”
to stop it at once.

When a step looks like sending, buying, deleting, signing in or accepting something, the window
comes back with a question. Click **Confirm** or say “Assistant, confirm action”. No answer in
45 seconds means no. The README lists what is sent to Claude.

## Confirmation and reminders

Reminder previews still show the interpreted full date/time. Click Save reminder
or say "Assistant, save reminder". For an action such as closing a window, the
Confirm action button is enabled only when a request is pending; spoken confirmation
still works. Another normal request replaces the pending request. Expired confirmations
are rejected by the action handler.

The dashboard's pending-reminder count and next-due summary come from the task database.
It does not use sample tasks. Activity is session-only; saved reminders survive restarts.

## Validation limits

The code and settings validations are tested automatically. Visual layout, Windows
file associations, microphone capture, native desktop control, and Spotify login still
need acceptance testing on the Windows laptop. The UI was not visually rendered in
the build environment, which has no desktop display.
