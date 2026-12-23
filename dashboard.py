"""Local Tk desktop dashboard. All widget updates run on the UI thread."""
import json
import os
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import ttk, messagebox
import claude_online
import talk
from desktop import Command
from theme import (Theme, meter_height, MAC, CAPSULE, BODY, RAIL, PANEL, FIELD, INK, LINE, MUTED, WELL, WELL_KEY, WELL_TEXT,
                   WELL_MUTED, SIGNAL, ACTION, STOP, GOOD, DISPLAY, DISPLAY_BOLD, TEXT_FACE, MONO)

ROOT = Path(__file__).resolve().parent


def console_python():
    executable = Path(sys.executable)
    candidate = executable.with_name('python.exe')
    return str(candidate) if executable.name.lower() == 'pythonw.exe' and candidate.exists() else str(executable)


def validated_settings(current, values, microphone):
    result = dict(current)
    wake = values['wake_phrase'].strip().lower()
    if not re.fullmatch(r'[a-z]+(?: [a-z]+){0,2}', wake):
        raise ValueError('Use a wake phrase of one to three English words.')
    try:
        threshold = float(values['voice_threshold'])
        duration = int(values['max_utterance_seconds'])
        rate = int(values['speech_rate'])
    except (ValueError, TypeError):
        raise ValueError('Sensitivity, recording length, and voice speed must be numbers.') from None
    if not 0.001 <= threshold <= 0.2 or not 3 <= duration <= 30 or not 80 <= rate <= 300:
        raise ValueError('Use sensitivity 0.001–0.2, recording length 3–30 seconds, and voice speed 80–300.')
    model = values['whisper_model']
    if model not in ['base.en', 'small.en']:
        raise ValueError('Choose one of the supported English speech models.')
    result.update(wake_phrase=wake, voice_threshold=threshold, max_utterance_seconds=duration,
                  speech_rate=rate, whisper_model=model, microphone_device=microphone,
                  ollama_model=values['ollama_model'].strip(),
                  spotify_client_id=values['spotify_client_id'].strip())
    for key in ['allow_web', 'allow_youtube', 'allow_spotify', 'allow_screen_control']:
        result[key] = bool(values[key])
    result['listen_on_start'] = bool(values.get('listen_on_start', current.get('listen_on_start', False)))
    if 'voice_name' in values:
        result['voice_name'] = values['voice_name']
    for key in ['show_pill', 'pill_only', 'pill_roam']:
        if key in values:
            result[key] = bool(values[key])
    if 'wake_on_start' in values:
        on = current.get('wake_effect', 'start') if current.get('wake_effect', 'start') != 'off' else 'start'
        result['wake_effect'] = on if values['wake_on_start'] else 'off'
    return result


def pill_only(config):
    """Voice Desk opens as just the capsule unless that is turned off."""
    return CAPSULE and config.get('show_pill', True) and config.get('pill_only', True)


def plain_error(text):
    """Turn a raw exception into what went wrong and what to do about it."""
    if 'urlopen error' in text:
        return 'Can’t reach Ollama, the AI on this laptop. Open Ollama from the Start menu, then try again. Exact commands such as “Open Notepad” still work.'
    if 'HTTP Error 404' in text:
        return 'Ollama doesn’t have the AI model chosen in Settings. Pick an installed model there.'
    return re.sub(r'^\w*(?:Error|Exception): ', '', text)


def action_question(command, window_title):
    """The question and detail to show before a risky action runs."""
    if hasattr(command, 'detail'):
        return command.question, command.detail
    return {'close_tab': ('Close this tab?', window_title),
            'close_window': ('Close this window?', window_title),
            'close_app': (f'Close {command.value}?', 'All its windows will close. It may ask you to save your work.'),
            'control_screen': (f'Take control to {command.value[:1].lower()}{command.value[1:].rstrip(".")}?', 'I’ll use the mouse and keyboard. ' + ('What’s on screen is sent to Claude.' if claude_online.ready() else 'Everything stays on this laptop.') + ' Esc stops it.'),
            'quit_assistant': ('Close completely?', 'You would have to open it again yourself.'),
            'lock': ('Lock this computer?', 'You will need to sign in again.'),
            'shutdown': ('Shut down this computer?', 'Save your work first. It starts straight away.'),
            'restart': ('Restart this computer?', 'Save your work first. It starts straight away.'),
            }.get(command.name, (command.name.replace('_', ' ').capitalize() + '?', window_title))


class Dashboard:
    def __init__(self, app):
        self.app, self.root = app, app.root
        self.page_name = ''
        self.setup_busy = False
        self.job_process = None
        self.spotify_devices = []
        self.shown_pending = None
        self.banner = None
        self.pill, self.outcome, self.was_awake = None, None, False
        self.ask_context = ''
        self.theme = Theme(self.root)
        px = self.px = self.theme.px
        self.root.title('Voice Desk')
        self.root.iconphoto(True, self.theme.icon())
        width = min(px(1080), self.root.winfo_screenwidth() - px(40))
        height = min(px(760), self.root.winfo_screenheight() - px(90))
        self.root.geometry(f'{width}x{height}')
        self.root.minsize(min(px(880), width), min(px(620), height))
        self.root.configure(bg=BODY)
        self.ollama_status = tk.StringVar(value='Checking Ollama…')
        self.spotify_status = tk.StringVar(value='Set up, not checked yet' if app.config.get('spotify_client_id') else 'Not connected')
        self.voice_state = tk.StringVar(value='Ready')
        self.voice_hint = tk.StringVar()
        self.last_heard = tk.StringVar(value='Nothing yet')
        self.last_result = tk.StringVar(value='Say or type a command, for example “Open Notepad”.')
        self.next_task = tk.StringVar()
        self.service_label = tk.StringVar()
        self.ask_title, self.ask_detail = tk.StringVar(), tk.StringVar()
        app.status = tk.StringVar()
        app.preview = tk.StringVar()
        app.alert = tk.StringVar()
        self.build_shell()
        self.build_home()
        self.build_reminders()
        self.build_commands()
        self.build_activity()
        self.build_settings()
        self.show_page('Assistant')
        self.update_services()
        self.root.bind('<Escape>', lambda e: app.stop_handsfree())
        self.draw_meter()
        if CAPSULE:
            self.root.after(300, self.draw_pill)
        if MAC:
            self.root.createcommand('::tk::mac::ReopenApplication', self.open_window)  # Clicking Voice Desk in the Dock.
        if pill_only(app.config):
            self.root.withdraw()  # Just the capsule. Its menu opens this window.

    # ---- building blocks -------------------------------------------------

    def back(self, parent):
        if isinstance(parent, ttk.Widget):
            return self.theme.style.lookup(str(parent.cget('style')) or 'TFrame', 'background')
        return parent.cget('bg')

    def label(self, parent, text=None, var=None, size=10, color=INK, bold=False, face=TEXT_FACE, wrap=False, **kwargs):
        options = {'text': text} if var is None else {'textvariable': var}
        label = tk.Label(parent, bg=self.back(parent), fg=color, anchor='w', justify='left', bd=0, padx=0,
                         font=(face, size, 'bold') if bold else (face, size), **options, **kwargs)
        if wrap:
            label.bind('<Configure>', lambda e: label.configure(wraplength=max(80, e.width)))
        return label

    def row(self, parent):
        return tk.Frame(parent, bg=self.back(parent))

    def panel(self, parent, style='Panel.TFrame', pad=(22, 18)):
        return ttk.Frame(parent, style=style, padding=tuple(self.px(p) for p in pad))

    def scrolling(self, page):
        """A page body that scrolls with the wheel, so nothing is lost on short screens.

        Returns the body and a function to call once the body is full.
        """
        canvas = tk.Canvas(page, bg=BODY, highlightthickness=0, yscrollincrement=self.px(40))
        bar = ttk.Scrollbar(page, command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y', padx=(self.px(8), 0))
        canvas.pack(side='left', fill='both', expand=True)
        body = tk.Frame(canvas, bg=BODY)
        window = canvas.create_window(0, 0, anchor='nw', window=body)
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(window, width=e.width))
        body.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        tag = 'Wheel' + str(canvas)

        def wheel(event):
            if body.winfo_height() > canvas.winfo_height():
                canvas.yview_scroll(-1 if event.delta > 0 else 1, 'units')
            return 'break'

        def attach(widget=canvas):
            # First in line, so the wheel scrolls the page instead of changing a dropdown.
            widget.bindtags((tag,) + widget.bindtags())
            for child in widget.winfo_children():
                attach(child)

        canvas.bind_class(tag, '<MouseWheel>', wheel)
        return body, attach

    # ---- shell -----------------------------------------------------------

    def build_shell(self):
        px = self.px
        rail = tk.Frame(self.root, bg=RAIL, width=px(200))
        rail.pack(side='left', fill='y')
        rail.pack_propagate(False)
        self.label(rail, 'Voice Desk', size=18, face=DISPLAY_BOLD).pack(anchor='w', padx=px(26), pady=(px(26), px(20)))
        self.nav = {}
        for name in ['Assistant', 'Reminders', 'Commands', 'Activity', 'Settings']:
            button = ttk.Button(rail, text=self.wake() if name == 'Assistant' else name, style='Nav.TButton', cursor='hand2',
                                command=lambda n=name: self.show_page(n))
            button.pack(fill='x', padx=px(12), pady=(0, px(4)))
            self.nav[name] = button
        lower = tk.Frame(rail, bg=RAIL)
        lower.pack(side='bottom', fill='x', padx=px(26), pady=px(22))
        self.rail_stop = ttk.Button(lower, text='Stop listening', style='RailStop.TButton', command=self.app.stop_microphone)
        self.ollama_row = self.row(lower)
        self.ollama_row.pack(fill='x')
        self.dots = {color: self.theme.rounded(color, RAIL, 5, middle=0) for color in [MUTED, GOOD, STOP]}
        self.ollama_dot = tk.Label(self.ollama_row, image=self.dots[MUTED], bg=RAIL, bd=0)
        self.ollama_dot.pack(side='left', padx=(0, px(8)), pady=(px(4), 0), anchor='n')
        self.label(self.ollama_row, var=self.ollama_status, size=9, wrap=True).pack(side='left', fill='x', expand=True)
        self.ollama_retry = ttk.Button(lower, text='Check again', style='Rail.TButton', command=self.app.load_models)
        self.service_text = self.label(lower, var=self.service_label, size=9, color=MUTED, wrap=True)
        self.service_text.pack(fill='x', pady=(px(8), 0))
        self.page_host = tk.Frame(self.root, bg=BODY)
        self.page_host.pack(side='left', fill='both', expand=True, padx=px(24), pady=px(24))
        self.page_host.grid_propagate(False)
        self.page_host.grid_rowconfigure(0, weight=1)
        self.page_host.grid_columnconfigure(0, weight=1)
        self.pages = {}
        for name in self.nav:
            page = tk.Frame(self.page_host, bg=BODY)
            page.grid(row=0, column=0, sticky='nsew')
            self.pages[name] = page

    def heading(self, page, title, note):
        self.label(page, title, size=22, face=DISPLAY_BOLD).pack(anchor='w')
        self.label(page, note, color=MUTED, wrap=True).pack(fill='x', pady=(self.px(2), self.px(16)))

    def show_page(self, name):
        self.page_name = name
        # Take the other pages away so Tab only reaches controls that are on screen.
        for page, frame in self.pages.items():
            if page == name:
                frame.grid()
            else:
                frame.grid_remove()
            self.nav[page].configure(style='NavOn.TButton' if page == name else 'Nav.TButton')

    # ---- Assistant -------------------------------------------------------

    def build_home(self):
        page, app, px = self.pages['Assistant'], self.app, self.px
        well = self.panel(page, 'Well.TFrame', (26, 22))
        well.pack(fill='both', expand=True)
        self.state_label = self.label(well, var=self.voice_state, size=26, color=WELL_TEXT, face=DISPLAY_BOLD)
        self.state_label.pack(fill='x')
        self.label(well, var=self.voice_hint, size=11, color=WELL_MUTED, wrap=True).pack(fill='x', pady=(px(2), 0))
        self.meter = tk.Canvas(well, height=px(48), bg=WELL, highlightthickness=0)
        self.meter.pack(fill='both', expand=True, pady=(px(16), px(20)))
        self.levels, self.bars, self.meter_moving = [], [], True
        self.meter.bind('<Configure>', lambda e: self.layout_meter(e.width, e.height))
        buttons = self.row(well)
        buttons.pack(fill='x')
        app.handsfree = ttk.Button(buttons, text='Start hands-free', style='Signal.TButton', command=app.toggle_handsfree)
        app.handsfree.pack(side='left', padx=(0, px(10)))
        app.record = ttk.Button(buttons, text='Record one command', style='Well.TButton', command=app.listen)
        app.record.pack(side='left')

        composer = self.panel(page, pad=(16, 14))
        composer.pack(side='bottom', fill='x')
        app.send = ttk.Button(composer, text='Send', style='Primary.TButton', command=app.submit)
        app.send.pack(side='right', padx=(px(10), 0))
        app.input = ttk.Entry(composer, font=(TEXT_FACE, 11))
        app.input.pack(side='left', fill='x', expand=True)
        app.input.bind('<Return>', lambda e: app.submit())
        self.input_hint = self.label(composer, 'Type a command', size=11, color='#6b7683', cursor='xterm')
        self.input_hint.configure(bg=FIELD)
        self.input_hint.bind('<Button-1>', lambda e: app.input.focus_set())

        self.ask = self.panel(page, 'Ask.TFrame', (26, 16))
        self.ask_buttons = self.row(self.ask)
        self.ask_buttons.pack(side='right', padx=(px(16), 0))
        ttk.Button(self.ask_buttons, text='Cancel', style='AskNo.TButton',
                   command=lambda: self.control('cancel_action')).pack(side='right')
        app.confirm = ttk.Button(self.ask_buttons, text='Save reminder', style='Ask.TButton', command=app.save_task, state='disabled')
        self.confirm_action = ttk.Button(self.ask_buttons, text='Confirm', style='Ask.TButton', command=self.confirm_pending)
        self.label(self.ask, var=self.ask_title, size=14, face=DISPLAY_BOLD, wrap=True).pack(fill='x')
        self.label(self.ask, var=self.ask_detail, color='#5a4a1c', wrap=True).pack(fill='x', pady=(px(2), 0))

        self.talk = self.panel(page, pad=(26, 20))
        self.talk.pack(fill='x', pady=px(14))
        self.talk.grid_columnconfigure(1, weight=1)
        self.label(self.talk, 'You', color=MUTED).grid(row=0, column=0, sticky='nw', padx=(0, px(22)), pady=(px(5), 0))
        self.heard_label = self.label(self.talk, var=self.last_heard, size=15, color=MUTED, face=DISPLAY, wrap=True)
        self.heard_label.grid(row=0, column=1, sticky='ew')
        self.label(self.talk, 'Voice Desk', color=MUTED).grid(row=1, column=0, sticky='nw', padx=(0, px(22)), pady=(px(17), 0))
        self.label(self.talk, var=self.last_result, size=12, wrap=True).grid(row=1, column=1, sticky='ew', pady=(px(14), 0))
        self.build_draft()
        self.label(self.talk, 'Next reminder', color=MUTED).grid(row=3, column=0, sticky='nw', padx=(0, px(22)), pady=(px(18), 0))
        self.label(self.talk, var=self.next_task, wrap=True).grid(row=3, column=1, sticky='new', pady=(px(18), 0))

    def build_draft(self):
        """What the AI is writing, shown word by word. Hidden until something is written."""
        px = self.px
        self.draft = self.row(self.talk)
        self.draft.grid(row=2, column=1, sticky='ew', pady=(px(12), 0))
        self.draft.grid_remove()
        buttons = self.row(self.draft)
        buttons.pack(side='bottom', fill='x', pady=(px(8), 0))
        self.draft_copy = ttk.Button(buttons, text='Copy text', style='Primary.TButton', command=self.copy_draft)
        self.draft_copy.pack(side='left', padx=(0, px(10)))
        self.draft_end = ttk.Button(buttons, text='Stop', command=self.end_draft)
        self.draft_end.pack(side='left')
        self.draft_text = tk.Text(self.draft, height=8, wrap='word', state='disabled', font=(TEXT_FACE, 12), bg=FIELD, fg=INK,
                                  relief='flat', highlightthickness=1, highlightbackground=LINE, padx=px(12), pady=px(10))
        scroll = ttk.Scrollbar(self.draft, style='Panel.Vertical.TScrollbar', command=self.draft_text.yview)
        self.draft_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.draft_text.pack(side='left', fill='both', expand=True)

    def start_draft(self):
        self.show_draft('')
        self.draft_copy.configure(text='Copy text', state='disabled')
        self.draft.grid()

    def show_draft(self, text):
        """Add the new words. Keeps the place of someone who has scrolled up to read."""
        box = self.draft_text
        following, old = box.yview()[1] >= 0.999, box.get('1.0', 'end-1c')
        if text == old:
            return
        box.configure(state='normal')
        if not text.startswith(old):  # Tidying changed something earlier.
            box.delete('1.0', 'end')
            old = ''
        box.insert('end', text[len(old):])
        box.configure(state='disabled')
        if following:
            box.see('end')
        self.draft_copy.configure(text='Copy text', state='normal' if text else 'disabled')

    def copy_draft(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.draft_text.get('1.0', 'end-1c'))
        self.draft_copy.configure(text='Copied')

    def end_draft(self):
        """Stop while it is being written, Close afterwards."""
        if self.app.busy:
            self.app.stop_writing()
        else:
            self.draft.grid_remove()

    def layout_meter(self, width, height):
        """Rebuild the bars for a new width. Bars grow up from the bottom edge."""
        px, canvas = self.px, self.meter
        canvas.delete('all')
        step, base = px(7), height - 1
        count = max(1, width // step)
        self.levels = ([0.0]*count + self.levels)[-count:]
        self.bars = [canvas.create_rectangle(i*step, base - px(3), i*step + px(4), base, width=0, fill=WELL_KEY)
                     for i in range(count)]
        self.speech_line = canvas.create_line(0, 0, width, 0, fill=WELL_MUTED, dash=(px(4), px(4)))
        canvas.create_text(width, 0, anchor='ne', fill=WELL_MUTED, font=(TEXT_FACE, 9),
                           text='Above the dashed line counts as speech')
        self.meter_moving = True

    def in_front(self):
        import AppKit
        return bool(AppKit.NSApplication.sharedApplication().isActive())

    def draw_meter(self):
        """Show the real microphone level while recording, and stay still otherwise."""
        if self.app.stop.is_set():
            return
        level = self.app.voice.level
        if MAC and not self.in_front() or self.root.state() == 'withdrawn':  # Nobody sees it behind other apps, and drawing it keeps the processor busy.
            self.root.after(300, self.draw_meter)
            return
        if self.bars and (level or self.meter_moving):
            self.levels = self.levels[1:] + [level]
            self.meter_moving = any(self.levels)
            canvas, px = self.meter, self.px
            base = canvas.winfo_height() - 1
            reach = base - px(22)
            threshold = float(self.app.config.get('voice_threshold', 0.012))
            # Amber means it is taking a command. While waiting for the wake phrase the meter stays blue.
            waiting = not self.app.voice_stop.is_set() and not self.app.awake
            loud = '#8fa3d6' if waiting else SIGNAL
            for bar, value in zip(self.bars, self.levels):
                x0, _, x1, _ = canvas.coords(bar)
                canvas.coords(bar, x0, base - max(px(3), meter_height(value)*reach), x1, base)
                canvas.itemconfigure(bar, fill=loud if value >= threshold else '#5a6c9e' if value else WELL_KEY)
            y, width = base - meter_height(threshold)*reach, canvas.winfo_width()
            canvas.coords(self.speech_line, 0, y, width, y)
        self.root.after(80, self.draw_meter)

    # ---- Reminders -------------------------------------------------------

    def build_reminders(self):
        page, app, px = self.pages['Reminders'], self.app, self.px
        self.heading(page, 'Reminders', 'Voice Desk reads these aloud when they’re due, as long as it’s open and the laptop is awake.')
        self.alert_label = self.label(page, var=app.alert, size=12, bold=True, color='#7a4b00', wrap=True)
        row = tk.Frame(page, bg=BODY)
        row.pack(side='bottom', fill='x', pady=(px(14), 0))
        ttk.Button(row, text='Add a reminder', style='BodyPrimary.TButton',
                   command=lambda: self.fill_command('Remind me to study in 10 minutes')).pack(side='left', padx=(0, px(10)))
        self.cancel_task = ttk.Button(row, text='Cancel selected', style='Body.TButton', command=app.cancel, state='disabled')
        self.cancel_task.pack(side='left')
        frame = self.task_frame = self.panel(page, pad=(14, 8))
        frame.pack(fill='both', expand=True)
        app.table = ttk.Treeview(frame, columns=('task', 'due', 'state'), show='headings', height=8)
        for col, label, width in [('task', 'Reminder', 320), ('due', 'Due', 200), ('state', 'Status', 110)]:
            app.table.heading(col, text=label, anchor='w')
            app.table.column(col, width=px(width), minwidth=px(80), anchor='w', stretch=col == 'task')
        app.table.tag_configure('done', foreground='#6b7683')
        scroll = ttk.Scrollbar(frame, style='Panel.Vertical.TScrollbar', command=app.table.yview)
        app.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        app.table.pack(side='left', fill='both', expand=True)
        app.table.bind('<<TreeviewSelect>>', lambda e: self.cancel_task.configure(
            state='normal' if any('done' not in app.table.item(i, 'tags') for i in app.table.selection()) else 'disabled'))
        self.no_tasks = self.label(frame, 'No reminders yet. Try “Remind me to stretch in 2 minutes”.', size=12, color=MUTED)

    # ---- Commands --------------------------------------------------------

    def build_commands(self):
        page, px = self.pages['Commands'], self.px
        self.heading(page, 'Commands', 'Click one to put it in the command box. Nothing runs until you send it. In hands-free mode, say your wake phrase first.')
        body, attach = self.scrolling(page)
        groups = [('Any app', ['Open Notepad', 'Switch to Chrome', 'Close Notepad', 'Close all apps']),
                  ('Any file or folder', ['Open Downloads', 'Open file report', 'Open folder projects', 'Find homework']),
                  ('Change files', ['Rename draft to final report', 'Move homework to Documents', 'Delete file old report']),
                  ('Computer', ['Bluetooth settings', 'Brightness up', 'Take a screenshot', 'Lock computer']),
                  ('Whole tasks on screen', ['Take control and search Google for whales', 'Take control and turn on night light']),
                  ('Write for me', ['Write an essay on AI', 'Write a short poem about rain', 'Write an email to my teacher about being late']),
                  ('Typing and editing', ['Type This is my project.', 'Select all', 'Copy', 'Undo']),
                  ('Windows', ['Switch window', 'Snap left', 'Show desktop']),
                  ('Browser', ['New tab', 'Next tab', 'Go back', 'Scroll down']),
                  ('Mouse', ['Show grid', 'Grid five', 'Click', 'Hide grid']),
                  ('Sound', ['Set volume to 50', 'Unmute', 'Pause Apple Music', 'Pause the video', 'Next song']),
                  ('Google and YouTube', ['Search Google for Python tutorials', 'Search YouTube for science experiments',
                                          'Play relaxing piano music on YouTube']),
                  ('Spotify', ['Search Spotify for Ocean', 'Play Yellow by Coldplay on Spotify', 'Pause Spotify']),
                  ('Reminders', ['Remind me to stretch in 2 minutes', 'Save reminder', 'Show my tasks'])]
        if CAPSULE:
            groups[:5] = [('Open anything', ['Open WhatsApp', 'Open Downloads', 'I want to listen to music', 'Switch to Safari', 'Close Calculator', 'What’s open?']),
                          ('In the open window', ['What’s on this window?', 'Click New Message', 'Search for whales here', 'Read this page', 'New window']),
                          ('Computer', ['Bluetooth settings', 'Volume up', 'Hide Music', 'Close all apps'])]
            groups[:0] = [('Notes', ['Open Notes', 'New note called shopping list', 'Open note shopping list', 'Search notes for budget', 'Delete this note', 'Close Notes']),
                          ('Edit a note', ['Delete last paragraph', 'Remove the word very', 'Replace cat with dog', 'Change title to My Day', 'Clear the note', 'Undo']),
                          ('Format a note', ['Make the title bold', 'Highlight the last sentence', 'Make the last paragraph a heading', 'Make a checklist', 'Read my note'])]
        for column in range(3):
            body.grid_columnconfigure(column, weight=1, uniform='groups')
        for index, (title, phrases) in enumerate(groups):
            card = self.panel(body, pad=(10, 14))
            card.grid(row=index//3, column=index % 3, sticky='nsew', pady=(0, px(12)),
                      padx=[(0, px(8)), (px(4), px(4)), (px(8), 0)][index % 3])
            self.label(card, title, size=12, face=DISPLAY_BOLD).pack(anchor='w', padx=px(10), pady=(0, px(6)))
            for phrase in phrases:
                ttk.Button(card, text=self.fold(phrase), style='Phrase.TButton', cursor='hand2',
                           command=lambda p=phrase: self.fill_command(p)).pack(fill='x')
        attach()

    @staticmethod
    def fold(phrase, limit=25):
        """Buttons do not wrap on their own, so split long phrases over two lines."""
        if len(phrase) <= limit:
            return phrase
        cut = phrase.rfind(' ', 0, limit + 1)
        return phrase[:cut] + '\n' + phrase[cut+1:]

    # ---- Activity --------------------------------------------------------

    def build_activity(self):
        page, px = self.pages['Activity'], self.px
        self.heading(page, 'Activity', 'Commands, results and errors since you opened Voice Desk. Audio is never saved.')
        ttk.Button(page, text='Clear this list', style='Body.TButton', command=self.clear_activity).pack(side='bottom', anchor='w', pady=(px(14), 0))
        frame = self.panel(page, pad=(10, 10))
        frame.pack(fill='both', expand=True)
        self.app.log = tk.Text(frame, wrap='word', state='disabled', font=(MONO, 10), bg=PANEL, fg=INK, relief='flat',
                              highlightthickness=0, padx=px(12), pady=px(10), spacing3=px(5),
                              selectbackground=ACTION, selectforeground='#ffffff', height=5)
        bar = ttk.Scrollbar(frame, style='Panel.Vertical.TScrollbar', command=self.app.log.yview)
        self.app.log.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        self.app.log.pack(fill='both', expand=True)

    # ---- Settings --------------------------------------------------------

    def settings_card(self, body, title):
        card = self.panel(body, pad=(24, 18))
        card.pack(fill='x', pady=(0, self.px(14)))
        card.grid_columnconfigure(0, minsize=self.px(270))
        card.grid_columnconfigure(1, weight=1)
        card.grid_columnconfigure(2, minsize=self.px(160))
        self.label(card, title, size=14, face=DISPLAY_BOLD).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, self.px(6)))
        return card

    def field(self, card, row, title, note, widget, button=None):
        px = self.px
        words = self.row(card)
        words.grid(row=row, column=0, sticky='new', padx=(0, px(20)), pady=px(8))
        self.label(words, title).pack(anchor='w')
        if note:
            self.label(words, note, size=9, color=MUTED, wraplength=px(250)).pack(anchor='w')
        if widget:
            widget.grid(row=row, column=1, sticky='new', pady=px(8))
        if button:
            button.grid(row=row, column=2, sticky='new', padx=(px(10), 0), pady=px(8))

    def build_settings(self):
        page, app, px = self.pages['Settings'], self.app, self.px
        self.heading(page, 'Settings', 'Stop listening before you change anything. Settings are saved on this laptop.')
        bar = tk.Frame(page, bg=BODY)
        bar.pack(side='bottom', fill='x', pady=(px(14), 0))
        ttk.Button(bar, text='Save settings', style='BodyPrimary.TButton', command=self.save_settings).pack(side='left', padx=(0, px(14)))
        self.setup_status = tk.StringVar()
        self.label(bar, var=self.setup_status, color=MUTED, wrap=True).pack(side='left', fill='x', expand=True)
        area = tk.Frame(page, bg=BODY)
        area.pack(fill='both', expand=True)
        body, attach = self.scrolling(area)
        self.vars = {}
        for key, default in [('wake_phrase', 'assistant'), ('voice_threshold', 0.012), ('max_utterance_seconds', 12),
                             ('speech_rate', 170), ('whisper_model', 'base.en'), ('spotify_client_id', '')]:
            self.vars[key] = tk.StringVar(value=str(app.config.get(key, default)))

        card = self.settings_card(body, 'Listening')
        self.field(card, 1, 'Wake phrase', 'The word that starts every command.', ttk.Entry(card, textvariable=self.vars['wake_phrase']))
        self.microphones = {'Default microphone': None}
        selected = 'Default microphone'
        if app.config.get('microphone_device') is not None:
            selected = f"Microphone {app.config['microphone_device']}"
            self.microphones[selected] = app.config['microphone_device']
        self.mic_name = tk.StringVar(value=selected)
        self.mic_select = ttk.Combobox(card, textvariable=self.mic_name, state='readonly', values=list(self.microphones))
        self.field(card, 2, 'Microphone', None, self.mic_select, ttk.Button(card, text='Find microphones', command=self.find_microphones))
        self.field(card, 3, 'Speech line', 'The dashed line on the meter, 0.001 to 0.2. Lower it if your voice is missed, raise it in a noisy room.',
                   ttk.Entry(card, textvariable=self.vars['voice_threshold']))
        self.field(card, 4, 'Longest command', 'In seconds, 3 to 30.', ttk.Entry(card, textvariable=self.vars['max_utterance_seconds']))
        self.field(card, 5, 'Speech recognition', 'base.en is faster, small.en is more accurate. Download after changing.',
                   ttk.Combobox(card, textvariable=self.vars['whisper_model'], values=['base.en', 'small.en'], state='readonly'),
                   ttk.Button(card, text='Download', command=self.download_model))
        self.vars['listen_on_start'] = tk.BooleanVar(value=app.config.get('listen_on_start', False))
        ttk.Checkbutton(card, text='Start listening for the wake phrase when Voice Desk opens', variable=self.vars['listen_on_start']).grid(
            row=6, column=0, columnspan=3, sticky='w', pady=(px(6), 0))
        if CAPSULE:
            for row, (key, default, text) in enumerate([
                    ('show_pill', True, 'Show Leo’s capsule at the top of the screen'),
                    ('pill_only', True, 'Open as just the capsule (this window opens from its menu)'),
                    ('pill_roam', True, 'Let the capsule wander along the top while it waits'),
                    ('wake_on_start', True, 'Play the wake-up wave across the screen when Voice Desk starts')], start=7):
                value = app.config.get('wake_effect', 'start') != 'off' if key == 'wake_on_start' else app.config.get(key, default)
                self.vars[key] = tk.BooleanVar(value=value)
                ttk.Checkbutton(card, text=text.replace('Leo', self.wake()), variable=self.vars[key]).grid(
                    row=row, column=0, columnspan=3, sticky='w', pady=(px(6), 0))

        card = self.settings_card(body, 'Answering')
        app.model_name = tk.StringVar(value=app.config.get('ollama_model', ''))
        app.models = ttk.Combobox(card, textvariable=app.model_name, state='readonly', values=[app.model_name.get()])
        self.field(card, 1, 'AI model', 'Runs in Ollama on this laptop.', app.models, ttk.Button(card, text='Refresh list', command=app.load_models))
        self.field(card, 2, 'Speaking speed', '80 is slow, 300 is fast.', ttk.Entry(card, textvariable=self.vars['speech_rate']),
                   ttk.Button(card, text='Test voice', command=self.test_voice))
        if CAPSULE:
            self.voices = {talk.label(name): name for name in talk.installed_voices()}
            chosen = app.config.get('voice_name', 'Samantha')
            self.voice_choice = tk.StringVar(value=talk.label(chosen))
            self.field(card, 3, 'Voice', 'How Voice Desk sounds.', ttk.Combobox(card, textvariable=self.voice_choice, state='readonly', values=list(self.voices)))

        card = self.settings_card(body, 'Online services')
        self.label(card, 'Searches and playback use the internet, and you can turn each one off.',
                   color=MUTED, wrap=True).grid(row=1, column=0, columnspan=3, sticky='ew', pady=(0, px(8)))
        flags = self.row(card)
        flags.grid(row=2, column=0, columnspan=3, sticky='w')
        for key, name in [('allow_web', 'Google and websites'), ('allow_youtube', 'YouTube'), ('allow_spotify', 'Spotify')]:
            self.vars[key] = tk.BooleanVar(value=app.config.get(key, False))
            ttk.Checkbutton(flags, text=name, variable=self.vars[key]).pack(side='left', padx=(0, px(26)))

        card = self.settings_card(body, 'Controlling the screen')
        self.label(card, 'Say “take control and …” for a whole task. The AI on this laptop chooses each step: free and private, but best at short tasks. '
                   'With a Claude key, Claude chooses instead. It is better at long tasks, but the words on your screen are sent to Anthropic and you pay per use. '
                   'Either way it asks before sending, buying or deleting.',
                   color=MUTED, wrap=True).grid(row=1, column=0, columnspan=3, sticky='ew', pady=(0, px(8)))
        self.vars['allow_screen_control'] = tk.BooleanVar(value=app.config.get('allow_screen_control', True))
        ttk.Checkbutton(card, text='Allow Voice Desk to control the screen', variable=self.vars['allow_screen_control']).grid(row=2, column=0, columnspan=3, sticky='w')
        self.claude_key = tk.StringVar()
        self.claude_status = tk.StringVar(value='A key is saved in Windows.' if claude_online.saved_key() else 'No key saved yet.')
        self.field(card, 3, 'Claude key', 'Not needed. From platform.claude.com, kept in Windows Credential Manager, not in a file.',
                   ttk.Entry(card, textvariable=self.claude_key, show='•'), ttk.Button(card, text='Save and test', command=self.save_claude_key))
        line = self.row(card)
        line.grid(row=4, column=1, columnspan=2, sticky='ew', pady=px(6))
        ttk.Button(line, text='Remove key', command=self.remove_claude_key).pack(side='left', padx=(0, px(14)))
        self.label(line, var=self.claude_status, color=MUTED, wrap=True).pack(side='left', fill='x', expand=True)

        card = self.settings_card(body, 'Spotify playback')
        self.label(card, var=self.spotify_status, color=MUTED, wrap=True).grid(row=1, column=0, columnspan=3, sticky='ew', pady=(0, px(6)))
        self.field(card, 2, 'Client ID', 'From your Spotify developer app. Needs Spotify Premium.',
                   ttk.Entry(card, textvariable=self.vars['spotify_client_id']),
                   ttk.Button(card, text='How to get one', command=self.open_spotify_guide))
        ttk.Button(card, text='Connect Spotify', command=self.connect_spotify).grid(row=3, column=1, sticky='w', pady=px(8))
        self.player_name = tk.StringVar(value=app.config.get('spotify_device_name', ''))
        self.player_select = ttk.Combobox(card, textvariable=self.player_name, state='readonly')
        self.field(card, 4, 'Play on', 'Connect first, then choose this laptop.', self.player_select,
                   ttk.Button(card, text='Use this player', command=self.save_player))

        card = self.settings_card(body, 'Something not working?')
        self.field(card, 1, 'Check setup', 'Looks for missing parts and changes nothing. Results appear in Activity.', None,
                   ttk.Button(card, text='Check setup', command=self.diagnostics))
        attach()

    def save_claude_key(self):
        if not self.idle_for_setup():
            return
        try:
            if self.claude_key.get().strip():
                claude_online.save_key(self.claude_key.get())
                self.claude_key.set('')  # Never keep it on screen or in memory longer than needed.
            elif not claude_online.ready():
                raise ValueError('Paste your Claude key first.')
        except Exception as exc:
            self.claude_status.set(str(exc))
            return
        self.claude_status.set('Key saved. See below for the test result.')
        model = self.app.config.get('control_model') or claude_online.MODEL
        self.start_job('Checking the Claude key…', lambda: claude_online.Claude(model).check())

    def remove_claude_key(self):
        claude_online.remove_key()
        self.claude_key.set('')
        self.claude_status.set('No key saved.')

    def idle_for_setup(self):
        app = self.app
        if self.setup_busy or app.busy or (app.voice_thread and app.voice_thread.is_alive()):
            messagebox.showinfo('Finish the current task', 'Stop listening and wait for the current command or setup task to finish first.', parent=self.root)
            return False
        return True

    def save_settings(self):
        if not self.idle_for_setup():
            return False
        try:
            values = {k: v.get() for k, v in self.vars.items()}
            values['ollama_model'] = self.app.model_name.get()
            if CAPSULE:
                values['voice_name'] = self.voices.get(self.voice_choice.get(), 'Samantha')
            updated = validated_settings(self.app.config, values, self.microphones[self.mic_name.get()])
            old_model = self.app.config.get('whisper_model')
            (ROOT / 'config.json').write_text(json.dumps(updated, indent=2), encoding='utf-8')
            self.app.config.update(updated)
            if old_model != updated['whisper_model']:
                self.app.voice.model = None
            self.update_services()
            self.setup_status.set('Settings saved.')
            self.app.report('Settings saved.')
            return True
        except Exception as exc:
            messagebox.showerror('Settings not saved', str(exc), parent=self.root)
            return False

    def start_job(self, label, function):
        if not self.idle_for_setup():
            return
        self.setup_busy = True
        self.setup_status.set(label)
        self.app.set_busy(True)
        def work():
            try:
                result = function()
                self.app.events.put(('ui_job_done', result or label + ' finished.'))
            except Exception as exc:
                self.app.events.put(('ui_job_error', str(exc)))
        threading.Thread(target=work, daemon=True).start()

    def find_microphones(self):
        def work():
            import sounddevice as sd
            devices = {f"{i}: {d['name']}": i for i, d in enumerate(sd.query_devices()) if d['max_input_channels'] > 0}
            self.app.events.put(('ui_microphones', devices))
            return 'Microphone list refreshed.'
        self.start_job('Finding microphone inputs…', work)

    def run_script(self, filename, online=False):
        env = dict(os.environ)
        if online:
            env['HF_HUB_OFFLINE'] = '0'
        self.job_process = subprocess.Popen([console_python(), str(ROOT / filename)], cwd=str(ROOT),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0)
        try:
            output, _ = self.job_process.communicate(timeout=600)
        except subprocess.TimeoutExpired:
            self.job_process.kill()
            self.job_process.communicate()
            raise RuntimeError('Setup timed out. Check your connection and try again.') from None
        code = self.job_process.returncode
        self.job_process = None
        self.app.events.put(('ui_job_log', output[-10000:]))
        if code:
            raise RuntimeError('Setup did not complete. Open Activity for details.')
        return 'Check finished. Open Activity for the results.' if filename == 'check_setup.py' else 'Speech model downloaded. Voice recording is ready to test.'

    def diagnostics(self):
        self.start_job('Checking installed requirements…', lambda: self.run_script('check_setup.py'))

    def download_model(self):
        if self.save_settings():
            self.start_job('Downloading the speech model. This needs internet and may take several minutes…',
                           lambda: self.run_script('download_voice_model.py', online=True))

    def connect_spotify(self):
        if not self.vars['spotify_client_id'].get().strip():
            self.open_spotify_guide()
            return
        if not self.save_settings():
            return
        config = dict(self.app.config)
        def work():
            from spotify_control import auth_manager
            from setup_spotify import authorize
            manager = auth_manager(config)
            cached = manager.cache_handler.get_cached_token()
            try:
                token = manager.validate_token(cached) if cached else None
            except Exception:
                token = None
            if not token:
                authorize(manager, notify=lambda msg: self.app.events.put(('ui_job_status', msg)), cancel_event=self.app.stop)
                token = manager.validate_token(manager.cache_handler.get_cached_token())
            if not token:
                raise ValueError('Spotify connection could not be verified. Try connecting again.')
            import spotipy
            client = spotipy.Spotify(auth=token['access_token'], requests_timeout=15, retries=0, status_retries=0)
            try:
                devices = client.devices().get('devices', [])
            except Exception:
                raise ValueError('Spotify did not return player information. Check account access and internet.') from None
            devices = [d for d in devices if d.get('id') and not d.get('is_restricted')]
            self.app.events.put(('ui_spotify_ready', devices))
            return 'Spotify connected. Choose this laptop under Play on, then click Use this player.' if devices else 'Connected, but no players found. Open Spotify and start a song, then click Connect Spotify again.'
        self.start_job('Connecting Spotify…', work)

    def save_player(self):
        if not self.idle_for_setup():
            return
        index = self.player_select.current()
        if not 0 <= index < len(self.spotify_devices):
            messagebox.showinfo('Choose a player', 'Connect Spotify first, then choose your laptop from the list.', parent=self.root)
            return
        device = self.spotify_devices[index]
        updated = dict(self.app.config, spotify_device_id=device['id'], spotify_device_name=device.get('name', ''), allow_spotify=True)
        try:
            (ROOT / 'config.json').write_text(json.dumps(updated, indent=2), encoding='utf-8')
        except OSError as exc:
            messagebox.showerror('Player not saved', str(exc), parent=self.root)
            return
        self.app.config.update(updated)
        self.vars['allow_spotify'].set(True)
        self.update_services()
        self.spotify_status.set('Connected. Playing on ' + device.get('name', 'Selected player'))
        self.setup_status.set('Player saved. Try a Spotify playback command in Assistant.')

    def open_spotify_guide(self):
        dialog = tk.Toplevel(self.root)
        dialog.title('Connect Spotify')
        dialog.geometry(f'{self.px(600)}x{self.px(400)}')
        dialog.configure(bg=PANEL)
        side = self.px(26)
        self.label(dialog, 'Connect Spotify once', size=18, face=DISPLAY_BOLD).pack(anchor='w', padx=side, pady=(self.px(24), self.px(12)))
        self.label(dialog, '1. Create an app in the Spotify Developer Dashboard.\n2. Add the redirect address below to it.\n3. Paste its Client ID in Settings, then click Connect Spotify.\n4. Sign in in your browser, then choose this laptop under Play on.\n\nYou need Spotify Premium. You don’t need a client secret.', wrap=True, color=MUTED).pack(fill='x', padx=side)
        field = ttk.Entry(dialog)
        field.insert(0, 'http://127.0.0.1:8888/callback')
        field.configure(state='readonly')
        field.pack(fill='x', padx=side, pady=self.px(16))
        ttk.Button(dialog, text='Open Spotify Developer Dashboard', style='Primary.TButton',
                   command=lambda: webbrowser.open('https://developer.spotify.com/dashboard')).pack(anchor='w', padx=side)

    def handle_event(self, kind, value):
        if kind == 'ui_microphones':
            current = self.app.config.get('microphone_device')
            self.microphones = {'Default microphone': None, **value}
            self.mic_select.configure(values=list(self.microphones))
            self.mic_name.set(next((name for name, index in self.microphones.items() if index == current), 'Default microphone'))
        elif kind == 'ui_spotify_ready':
            self.spotify_devices = value
            self.player_select.configure(values=[f"{i+1}. {d.get('name', 'Player')} ({d.get('type', 'device')})" for i, d in enumerate(value)])
            if value:
                self.player_select.current(0)
            else:
                self.player_name.set('')
            self.spotify_status.set('Connected. Choose a player below.' if value else 'Connected, but no players are open.')
        elif kind == 'ui_job_log':
            self.app.report(value)
        elif kind == 'ui_job_status':
            self.setup_status.set(value)
        elif kind in ['ui_job_done', 'ui_job_error']:
            self.setup_busy = False
            self.app.set_busy(False)
            self.setup_status.set(value)
            self.app.report(value)
            if kind == 'ui_job_error':
                messagebox.showerror('Setup needs attention', value, parent=self.root)

    def update_services(self):
        enabled = [name for key, name in [('allow_web', 'Google'), ('allow_youtube', 'YouTube'), ('allow_spotify', 'Spotify')] if self.app.config.get(key)]
        self.service_label.set('Online: ' + ', '.join(enabled) if enabled else 'Online services are off')
        self.meter_moving = True  # Redraw once, in case the speech line moved.

    def show_ollama(self, connected, text):
        self.ollama_status.set(text)
        self.ollama_dot.configure(image=self.dots[GOOD if connected else STOP])
        if connected:
            self.ollama_retry.pack_forget()
        else:
            self.ollama_retry.pack(anchor='w', pady=(self.px(8), 0), before=self.service_text)

    def update_tasks(self, tasks):
        pending = [task for task in tasks if task['state'] == 'pending']
        self.nav['Reminders'].configure(text='Reminders' + (f'  ({len(pending)})' if pending else ''))
        if pending:
            self.next_task.set(pending[0]['title'][:70] + ', ' + datetime.fromtimestamp(pending[0]['due']).strftime('%a %d %b at %I:%M %p'))
        else:
            self.next_task.set('None set')
        self.cancel_task.configure(state='disabled')
        if tasks:
            self.no_tasks.place_forget()
        else:
            self.no_tasks.place(relx=0.5, rely=0.45, anchor='center')

    def wake(self):
        return self.app.config.get('wake_phrase', 'assistant').capitalize()

    def sync_pending(self):
        """Show the confirmation panel only while something is waiting for an answer."""
        app, action = self.app, self.app.pending_action
        seconds = int(action[2] - time.monotonic()) if action else 0
        waiting = None if app.busy and not (app.agent and action) else app.pending or (action if seconds > 0 else None)
        if waiting is not self.shown_pending:
            self.shown_pending = waiting
            self.ask.pack_forget()
            app.confirm.pack_forget()
            self.confirm_action.pack_forget()
            if waiting is not None:
                if waiting is action:
                    title, self.ask_context = action_question(action[0], app.desktop.title(action[1]))
                    button = self.confirm_action
                else:
                    title = f'Remind you: {waiting[0]}?'
                    self.ask_detail.set(f'{waiting[1]:%A, %d %B at %I:%M %p}. Or say “{self.wake()}, save reminder”.')
                    button = app.confirm
                self.ask_title.set(title)
                self.last_result.set('Waiting for your answer above.')
                button.pack(side='right', padx=(0, self.px(10)))
                self.ask.pack(fill='x', pady=(self.px(14), 0), before=self.talk)
        if waiting is not None and waiting is action:
            self.ask_detail.set(f'{self.ask_context}\nOr say “{self.wake()}, confirm action”. Expires in {seconds} seconds.')

    def test_voice(self):
        if CAPSULE:  # The voice chosen here, before it is saved.
            talk.start_saying('Hello! This is how I sound.', self.app.config | {'voice_name': self.voices.get(self.voice_choice.get(), 'Samantha')})
        else:
            self.app.say('Your offline voice is working.')

    def pill_state(self):
        """(look, title, detail) for the pill on screen."""
        app, heard = self.app, self.last_heard.get()
        heard = heard[:1].upper() + heard[1:]
        listening = not app.voice_stop.is_set()
        if app.pending_action:
            return 'asking', self.ask_title.get() or 'Are you sure?', f'Say “{self.wake()}, yes” or “{self.wake()}, no”'
        if app.awake:
            return 'awake', 'Yes? I’m listening', 'Say your command now'
        if app.writing:
            return 'working', heard, f'Writing… Say “{self.wake()}, stop” to stop'
        if app.busy:
            return 'working', heard, 'Working on it…'
        if self.outcome and time.monotonic() - self.outcome[2] < (6 if self.outcome[0] == 'error' else 3.5):
            return self.outcome[0], heard, re.sub(r'^Done: .*', 'Done', plain_error(self.outcome[1]))  # "Done: open app notes" reads oddly here.
        if app.speaking.is_set():
            return 'speaking', app.saying or 'Speaking', f'Say “{self.wake()}” to interrupt'
        if not listening:
            return 'off', 'Not listening', 'Click Start hands-free in Voice Desk'
        if app.voice.model is None:
            return 'loading', 'Voice Desk', 'Getting ready…'
        if app.offer and time.monotonic() - app.offer_time < 90:
            return 'asking', app.offer_words, f'Say “{self.wake()}, yes” or “{self.wake()}, no”'
        return 'waiting', f'Say “{self.wake()}”', 'Then your command'

    def draw_pill(self):
        """Keep the pill at the top right of the screen up to date, so you can see it from any app."""
        if self.app.stop.is_set():
            if self.pill:
                self.pill.close()
            return
        try:
            if self.app.config.get('show_pill', True):
                if not self.pill:
                    chosen = dict(on_click=self.pill_clicked, menu=self.pill_menu, roam=self.app.config.get('pill_roam', True))
                    if MAC:
                        import mac_pill
                        self.pill = mac_pill.Pill(**chosen)
                    else:
                        import win_pill
                        self.pill = win_pill.Pill(self.root, scale=max(1.0, self.root.winfo_fpixels('1i') / 96), **chosen)
                    if self.app.config.get('wake_effect', 'start') in ('start', 'every'):
                        self.play_wake()
                state = self.pill_state()
                if state[0] == 'awake' and not self.was_awake and self.app.config.get('wake_effect', 'start') == 'every':
                    self.play_wake()
                self.was_awake = state[0] == 'awake'
                self.pill.show(*state)
                self.pill.level(self.app.voice.level)
                self.pill.tick()
            elif self.pill:
                self.pill.close()
                self.pill = None
        except Exception as exc:  # The pill is only for show. Never let it stop the app.
            self.app.report(f'The pill on screen stopped: {exc}')
            if not MAC and self.root.state() == 'withdrawn':
                self.root.deiconify()  # Without the capsule there would be nothing left to click.
            return
        self.root.after(100, self.draw_pill)

    def play_wake(self):
        try:
            leo = self.pill.capsule_on_screen() if self.pill else None
            if MAC:
                import mac_wake as wake
                wake.play(leo)
            else:
                import win_wake as wake
                wake.play(self.root, leo, max(1.0, self.root.winfo_fpixels('1i') / 96))
            if self.pill:
                for arrival in wake.ARRIVALS:  # The capsule takes in the light as it arrives.
                    self.root.after(int(arrival * 1000), self.pill.flash)
            self.root.after(int((wake.SECONDS + 0.8) * 1000), wake.finish_all)
        except Exception as exc:  # Only for show.
            self.app.report(f'The wake-up effect didn’t play: {exc}')

    def pill_clicked(self):
        """A click on the capsule: start listening, or, when it already is, listen for a command now, as if you said its name."""
        if self.app.voice_stop.is_set():
            self.app.toggle_handsfree()
        else:
            self.app.summon()

    def pill_menu(self):
        listening = not self.app.voice_stop.is_set()
        talk_now = [(f'Talk to {self.wake()} now', self.pill_clicked)] if listening else []
        return talk_now + [('Stop listening' if listening else 'Start listening', self.app.toggle_handsfree),
                None,
                ('Open Voice Desk', self.open_window),
                ('Settings…', lambda: self.open_window('Settings')),
                None,
                ('Quit Voice Desk', self.app.quit)]

    def open_window(self, page=None):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        if page in self.pages:
            self.show_page(page)

    def sync_state(self):
        app = self.app
        listening = not app.voice_stop.is_set()
        if self.setup_busy:
            state, hint, color = 'Setting up', self.setup_status.get(), SIGNAL
        elif app.agent and app.pending_action:
            state, hint, color = 'Waiting for your yes', 'It carries on once you answer below. No answer means no.', SIGNAL
        elif app.agent:
            state, hint, color = 'Using your screen', app.status.get().rstrip('.…') + '. Press Esc or move the mouse to stop.', SIGNAL
        elif app.speaking.is_set():
            state, hint, color = 'Speaking', f'Say “{self.wake()}” to interrupt.' if CAPSULE else 'Wait for the reply to finish before your next command.', WELL_TEXT
        elif listening and not app.busy and app.voice.model is None:
            state, hint, color = 'Getting ready', 'Loading speech recognition. This takes a few seconds.', WELL_TEXT
        elif listening and not app.busy and not app.awake:
            state, color = f'Waiting for “{self.wake()}”', WELL_TEXT
            hint = f'Say “{self.wake()}”, then your command. Anything else is ignored.'
        elif app.voice.level:
            state, hint, color = 'Listening', 'Say one command, then pause.', SIGNAL
        elif app.busy or listening:
            state, hint, color = 'Working on it', app.status.get(), SIGNAL
        else:
            state, color = 'Ready', WELL_TEXT
            hint = f'Start hands-free, then say “{self.wake()}, open Notepad”.'
        self.voice_state.set(state)
        self.voice_hint.set(hint)
        self.state_label.configure(fg=color)
        app.handsfree.configure(style='WellStop.TButton' if listening else 'Signal.TButton')
        if listening and self.page_name != 'Assistant':
            self.rail_stop.pack(fill='x', pady=(0, self.px(16)), before=self.ollama_row)
        else:
            self.rail_stop.pack_forget()
        if app.alert.get() and not self.alert_label.winfo_manager():
            self.alert_label.pack(fill='x', pady=(0, self.px(12)), before=self.task_frame)
        if app.input.get() or self.root.focus_get() is app.input:
            self.input_hint.place_forget()
        else:
            self.input_hint.place(in_=app.input, x=self.px(11), rely=0.5, anchor='w')
        self.draft_end.configure(text='Stop' if app.busy else 'Close')
        self.sync_pending()
        if self.last_result.get() == '…' and not app.busy:
            self.last_result.set('Done.')

    def show_control(self, active):
        """While the screen is being controlled: this window steps aside and a banner stays on top."""
        if not active:
            if self.banner:
                self.banner.destroy()
                self.banner = None
            self.root.deiconify()
            self.root.lift()
            return
        self.root.iconify()
        if self.banner:
            return
        self.banner_text = tk.StringVar(value='Looking at the screen…')
        box = self.banner = tk.Toplevel(self.root, bg=WELL)
        box.overrideredirect(True)
        box.attributes('-topmost', True, '-alpha', 0.94)
        tk.Label(box, textvariable=self.banner_text, bg=WELL, fg=SIGNAL, font=(DISPLAY_BOLD, 13), anchor='w').pack(fill='x', padx=self.px(20), pady=(self.px(10), 0))
        tk.Label(box, text='Voice Desk is using your computer. Press Esc or move the mouse to stop.', bg=WELL, fg=WELL_TEXT,
                 font=(TEXT_FACE, 10), anchor='w').pack(fill='x', padx=self.px(20), pady=(0, self.px(10)))
        width = self.px(560)
        box.geometry(f'{width}x{self.px(66)}+{(self.root.winfo_screenwidth() - width) // 2}+{self.px(6)}')
        box.update_idletasks()
        # Clicks pass straight through the banner, and it never takes the keyboard.
        import ctypes
        user = ctypes.windll.user32
        user.GetParent.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(user.GetParent(ctypes.c_void_p(box.winfo_id())) or box.winfo_id())
        user.SetWindowLongW(handle, -20, user.GetWindowLongW(handle, -20) | 0x80000 | 0x20 | 0x8000000 | 0x80)

    def show_step(self, text):
        if self.banner:
            self.banner_text.set(text if len(text) < 62 else text[:60] + '…')

    def show_wake(self, awake):
        """The wake phrase was heard on its own, or no command followed it."""
        self.last_result.set('Yes? Say your command now.' if awake
                             else f'I didn’t catch a command. Say “{self.wake()}” to try again.')

    def on_report(self, text):
        if text.startswith('You: '):
            self.last_heard.set(text[5:])
            self.heard_label.configure(fg=INK)
            self.last_result.set('…')
        else:
            self.last_result.set(plain_error(text)[:350])

    def fill_command(self, text):
        self.show_page('Assistant')
        self.app.input.delete(0, 'end')
        self.app.input.insert(0, text)
        self.app.input.focus_set()
        self.app.input.icursor('end')

    def control(self, name):
        if self.app.busy and not (self.app.agent and self.app.pending_action):
            return
        try:
            self.app.handle_control(Command(name), self.app.target())
        except Exception as exc:
            self.app.report(str(exc))

    def confirm_pending(self):
        self.control('confirm_action')

    def clear_activity(self):
        self.app.log.configure(state='normal')
        self.app.log.delete('1.0', 'end')
        self.app.log.configure(state='disabled')

    def shutdown(self):
        if self.job_process and self.job_process.poll() is None:
            self.job_process.terminate()
