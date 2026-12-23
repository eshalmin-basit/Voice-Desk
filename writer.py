"""Write what was asked for ("write an essay on AI") and type it where the cursor is.

The text comes from the AI on this laptop and is only ever typed as text. It is never run as a
command, and nothing is sent or submitted: new lines are pressed as Enter only in writing apps.
"""
import ctypes
import re
import sys
import time
import agent
import computer
import screen as screens

KIND = (r'(?:essay|paragraph|story|poem|haiku|letter|email|e-mail|message|text|speech|article|report|summary|notes?|list|introduction|intro|conclusion|'
        r'description|caption|post|blog(?: post)?|song|rap|joke|riddle|review|script|dialogue|conversation|biography|bio|plan|outline|explanation|'
        r'definition|comparison|application|complaint|invitation|apology|toast|recipe|quiz|questions?|sentences?|lines?|points|facts|tips|ideas|'
        r'reasons|examples|slogan|advert|advertisement|announcement|proposal|resume|cv|diary entry|journal entry|program|function|code)')
COUNT = r'(?:an?|the|some|my|\d+|one|two|three|four|five|six|seven|eight|nine|ten|twenty|fifty)'
# "an essay", "a short funny poem", "me 5 interesting facts", "a 200 word essay"
PIECE = re.compile(rf'(?:me |us )?(?:(?P<count>{COUNT}) )?(?:[\w-]+ ){{0,4}}?{KIND}\b(?P<rest>.*)', re.I)
ABOUT = re.compile(r'\s*(?:,|:)?\s*(?:on|about|for|to|from|of|explaining|describing|saying|asking|telling|inviting|thanking|comparing|with|in|that|called|titled|why|how)\b', re.I)
STATES = re.compile(r'\s*(?:is|was|are|were|has|have|had|will|would|can|could|should|must|needs?|by)\b', re.I)
# "I have ideas about life" and "the note is late" are things to type, not requests for text.
SENTENCE = re.compile(r'(?:i|you|he|she|it|we|they|this|that|these|those|there|here|dear|hi|hello|is|are|do|does)\b', re.I)
# Pages that can be named in a request. On Windows, notes are the tabs of Notepad.
PAGE = r'(?:(?:a|the|my|apple) )*(?:new )?(?P<page>notepad|notes?|textedit)(?: app)?' if sys.platform == 'darwin' else r'(?:(?:a|the|my) )*(?:new )?(?P<page>notepad|notes?)(?: app)?'
PLACE = re.compile(rf'(?:open|in|go to|start) {PAGE}(?:,| and| then|, and)* ', re.I)
AFTER = re.compile(r',? (?:and|then|and then) (save|send|print|share|post|submit|email) (?:it|that|this)\b.*$', re.I)
PLACE_END = re.compile(rf' (?:in|into|on) {PAGE}$', re.I)
DONE = {'save': 'saved', 'send': 'sent', 'print': 'printed', 'share': 'shared', 'post': 'posted', 'submit': 'submitted', 'email': 'emailed'}

RULES = '''You write text for someone who asked by voice. It is typed straight into their document, so reply with only the text itself:
no greeting to them, no "Here is", no remarks or notes before or after it.
Use plain text with no Markdown, asterisks or hash signs. Separate paragraphs with one blank line. For an essay, article, report, story or
poem, put a short title on the first line. Follow the length, tone and language they ask for. Without a length, write about 250 words for an
essay, article, report or story, and keep everything else as short as its kind usually is. Write in clear, simple English.
Do not make up quotes, sources, statistics or personal details. Where a name is needed and was not given, write it in square brackets, such as [name].'''


def writing_request(text):
    """('compose', what, page, unfinished), ('type', words, ...) to type words as said, or None. page is '', 'notepad' or 'notes'."""
    text = text.strip()
    place = PLACE.match(text)
    if place:
        text = text[place.end():]
    match = re.match(r'(?P<verb>write(?: down| out| up)?|compose|draft|type(?: out| up| down)?|give|make|create)\s+(?P<what>.+)', text, re.I | re.S)
    if not match:
        return None
    verb, what = match['verb'].lower(), match['what'].strip()
    after = AFTER.search(what)
    request = (what[:after.start()] if after else what).rstrip(' .!')
    end = PLACE_END.search(request)
    if end:
        request = request[:end.start()]
    named = (place or end)['page'].lower() if place or end else ''
    page = 'notes' if named.startswith('note') and named != 'notepad' else 'notepad' if named else ''
    unfinished = DONE[after[1].lower()] if after else ''
    piece = PIECE.fullmatch(request)
    asks = piece and (piece['count'] or re.match(r'(?:me|us)\b', request, re.I))
    about = piece and ABOUT.match(piece['rest'])
    if verb.startswith('type') or verb in ('give', 'make', 'create'):
        # "Type a message for Sam" asks for text; "type a list is enough" is dictation.
        if asks and about:
            return 'compose', request, page, unfinished
        return ('type', what, page, '') if verb.startswith('type') and place else None
    if verb in ('compose', 'draft') or verb in ('write', 'write up') and (
            re.match(r'(?:(?:something|anything|more)\b.*\b)?(?:about|on)\s+\w', request, re.I)
            or piece and not SENTENCE.match(request) and not STATES.match(piece['rest']) and (asks or about)):
        return 'compose', request, page, unfinished
    return 'type', re.sub(r'^(?:this|the words?)[:,]\s*', '', what, flags=re.I), page, ''


def tidy(text):
    """Plain text, whatever the model added around it."""
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.S)
    text = ''.join(c for c in text.replace('\t', ' ') if c == '\n' or c.isprintable()).strip()
    text = re.sub(r'^```\w*\n|\n```$', '', text)
    text = re.sub(r'^(?:sure|certainly|of course|okay|ok|here(?:’|\')?s|here is|here are)\b[^\n]{0,120}[:!]\s*\n+', '', text, flags=re.I)
    text = re.sub(r'\*\*(.+?)\*\*|__(.+?)__', lambda m: m[1] or m[2], text)
    text = re.sub(r'^#{1,6}\s+', '', text, flags=re.M)
    text = re.sub(r'^\s*[*•]\s+', '- ', text, flags=re.M)
    text = re.sub(r'\n{3,}', '\n\n', re.sub(r'[ \t]+\n', '\n', text))
    return text.strip()


def settled(raw):
    """The part of an unfinished text that tidy() won't change any more, so it can already be typed."""
    if raw.lstrip()[:1] == '<' and '</think>' not in raw:
        return ''
    text = tidy(raw)
    first, _, rest = text.partition('\n')
    if not rest and (len(first) < 12 or first[0] == '`' or len(first) < 140 and re.match(r'(?:sure|certainly|of course|okay|ok|here)\b', first, re.I)):
        return ''  # It may turn out to be "Here is your essay:".
    before, _, last = text.rpartition('\n')
    if re.fullmatch(r'\s*[#*•`_-]*\s*', last) or last.startswith('```'):
        last = ''
    for mark in ('**', '__'):
        if last.count(mark) % 2:
            last = last[:last.rindex(mark)]
    return (before + '\n' + last).rstrip('*_ \n') if before else last.rstrip('*_ ')


def live_page(desktop, target, page, stop):
    """Somewhere to type the words while they are being written, or None to type them all at the end."""
    if sys.platform == 'win32':
        import win_screen
        return win_screen.Live(desktop, target, page, stop)
    if sys.platform != 'darwin':
        return None
    import mac_screen
    return mac_screen.Live(desktop, target, page, stop)


def compose(request, model, ask_model):
    """Ask the AI on this laptop to write it."""
    if not model or 'cloud' in model.lower():
        raise ValueError('Choose an AI model that runs on this laptop in Settings first.')
    reply = ask_model('chat', {'model': model, 'stream': False, 'keep_alive': '30m',
                               'messages': [{'role': 'system', 'content': RULES}, {'role': 'user', 'content': 'Write ' + request}],
                               'options': {'temperature': 0.7, 'num_ctx': 4096, 'num_predict': 2000}})
    text = tidy(reply['message']['content'])
    if not text:
        raise ValueError('The AI didn’t write anything. Try asking in another way.')
    return text


# ---- typing it -----------------------------------------------------------

NOTEPAD = re.compile(r'\bnotepad\b', re.I)
NEW_LINES_ARE_SAFE = re.compile(r'\b(?:notepad|wordpad|word|winword|onenote|sticky notes|google docs)\b', re.I)


def unsafe(*names):
    return agent.never(*names) or agent.sensitive(*names)


def word_page(handle):
    """Word's page when the cursor is in it. Windows doesn't list it as a text box, so it needs its own check."""
    if sys.platform != 'win32' or computer.program_of(handle) != 'winword':
        return None
    try:
        front = screens.automation().GetFocusedElement()
        if desktop_front() != handle or front.CurrentClassName != '_WwG':
            return None
        box = front.CurrentBoundingRectangle
        return screens.Element(0, 'document', front.CurrentName, (box.left, box.top, box.right, box.bottom), focused=True, editable=True)
    except Exception:
        return None


def word_text(handle):
    """What is on Word's page, to check that a text arrived."""
    from comtypes.gen import UIAutomationClient as uia
    found = screens.automation().GetFocusedElement().GetCurrentPattern(10014)
    return found.QueryInterface(uia.IUIAutomationTextPattern).DocumentRange.GetText(-1) if found else ''


def desktop_front():
    front = ctypes.windll.user32.GetForegroundWindow
    front.restype = ctypes.c_void_p
    return front()


def writing_box(handle):
    """The text box with the cursor in this window, or None when there is nowhere safe to type."""
    window = computer.window_in_front(handle)
    if not window or unsafe(window[2], computer.program_of(handle)):
        return None
    page = word_page(handle)
    if page:
        return page
    view = screens.read(*window, limit=400)
    box = next((e for e in view.elements if e.focused and e.editable), None)
    if not box or box.password or unsafe(box.name) or agent.SAFE_ENTER.search(box.name):
        return None  # A search or address box is no place for an essay.
    return box


def new_note(desktop, stop):
    """Open Notepad with an empty page, never on top of something already written."""
    from desktop import Command
    before = {found[0] for found in computer.open_windows()}
    desktop.execute(Command('open_app', 'notepad'), 0, False, stop)
    for attempt in range(40):
        if stop.wait(0.25):
            raise ValueError('Stopped.')
        handle = desktop.foreground()
        window = computer.window_in_front(handle)
        if attempt > 5 and not (window and NOTEPAD.search(window[2])):
            # Windows sometimes opens it behind the window in front.
            mine = [found[0] for found in computer.open_windows() if NOTEPAD.search(found[2])]
            fresh = [found for found in mine if found not in before] or mine
            if fresh:
                computer.bring_forward(fresh[0])
            continue
        if window and NOTEPAD.search(window[2]):
            time.sleep(0.6)
            box = writing_box(handle)
            if box and box.value:
                screens.mouse().hotkey('ctrl', 'n')
                time.sleep(1.2)
                handle = desktop.foreground()
                box = writing_box(handle)
            if box and not box.value:
                return handle, box
    raise ValueError('I couldn’t open an empty page in Notepad.')


def arrived(handle, text):
    """Whether pasted text can be seen in the box. True when the app doesn't let its text be read."""
    window = computer.window_in_front(handle)
    if word_page(handle):
        last = screens.clean(text.strip().split('\n')[-1])[-30:]
        for _ in range(10):  # Word shows a long text a moment later.
            if last in screens.clean(word_text(handle)):
                return True
            time.sleep(0.2)
        return False
    box = next((e for e in screens.read(*window, limit=400).elements if e.focused and e.editable), None) if window else None
    return not box or not box.value or screens.clean(text)[-30:] in box.value


def type_in(desktop, handle, box, text, stop):
    """Type the text and return what is left over. Esc, or another window coming to the front, stops it."""
    window = computer.window_in_front(handle) or (handle, '', '')
    pressed = ctypes.windll.user32.GetAsyncKeyState
    pressed(0x1B)

    def keep_going():
        return not stop.is_set() and desktop.foreground() == handle and not pressed(0x1B) & 0x8001
    pg = screens.mouse()
    if keep_going() and screens.paste(text):
        return '' if arrived(handle, text) else text
    free = bool(NEW_LINES_ARE_SAFE.search(window[2] + ' ' + window[1]))
    one_line = not free and box.box[3] - box.box[1] < 60
    lines = text.split('\n')
    for number, line in enumerate(lines):
        if number:
            if not keep_going():
                return '\n'.join([''] + lines[number:])
            # Outside writing apps Enter could send a message, so use Shift+Enter, or a space in a one-line box.
            if free:
                pg.press('enter', _pause=False)
            elif not one_line:
                pg.hotkey('shift', 'enter')
            elif line:
                screens.type_text(' ', keep_going)
        typed = screens.type_counted(line, keep_going)
        if typed < len(line):
            return '\n'.join([line[typed:]] + lines[number + 1:])
    return ''


def place(desktop, text, target, page, stop):
    """Type where the cursor was when the owner asked, or on a new page. Returns what is left over."""
    handle, box = target, None
    front = desktop.foreground()
    if sys.platform == 'darwin' and page:  # They named the app, so it doesn't matter which one is in front.
        import mac_screen
        return mac_screen.place(desktop, text, target, page, stop)
    if front != target and not desktop.is_ours(front) and front:
        return text  # The owner moved on to something else, so leave it alone.
    if sys.platform == 'darwin':
        import mac_screen
        return mac_screen.place(desktop, text, target, page, stop)
    if not page and target and not desktop.is_ours(target) and computer.window_in_front(target):
        desktop.focus(target)
        box = writing_box(target)
    if not box:
        handle, box = new_note(desktop, stop)
    return type_in(desktop, handle, box, text, stop)
