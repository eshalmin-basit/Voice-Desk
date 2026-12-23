"""Do things inside an app the owner names: "open Canva and create a poster about music", "in Word, make a new document".

The app is found among the installed ones, and each step is matched with the buttons that app really shows. Nothing is guessed
by an AI: when no button fits, it says so. Steps that could send, buy or delete something still wait for a yes. Windows only.
"""
import json
import re
import time
from dataclasses import dataclass, replace
import computer
import screen as screens
import win_window as ui
from mac_apps import Ask
from win_screen import wait_until

VERBS = r'(?:create|make|design|start|build|draw|add|insert|new|click|press|choose|select|pick|search|find|look up|type|write|go to|open|show|save|export|undo|redo|copy|paste|play|scroll|zoom|draft|send|edit|change|apply|use|put|delete|remove|close|print|share|upload|download)'
POLITE = r'(?:(?:hey|ok|okay|please|can you|could you|would you|i want you to|i want to|help me)[, ]+)*'
OPEN = re.compile(rf'{POLITE}(?:open|launch|start|run|use|go to|go into|switch to|bring up)(?: up)? (?:the |my )?(?P<app>[\w][\w .+&-]{{0,38}}?)(?: app| application)?(?:,? and then|,? and|,? then|,| to) (?P<steps>{VERBS}\b.+)', re.I)
INSIDE = re.compile(rf'{POLITE}(?:in|inside|on|using|with) (?:the |my )?(?P<app>[\w][\w .+&-]{{0,38}}?)(?: app| application)?,? (?P<steps>{VERBS}\b.+)', re.I)
AFTER = re.compile(rf'{POLITE}(?P<steps>(?:create|make|design|start|build|draw)\b.+?) (?:in|inside|on|using|with) (?:the |my )?(?P<app>[\w][\w .+&-]{{0,38}}?)(?: app| application)?[.!?]?', re.I)
NEXT = re.compile(rf',? and then |,? then |(?:,| and|, and) (?={VERBS}\b)', re.I)
CREATE = re.compile(r'(?:create|make|design|start|build|open|new)(?: me)?(?: (?:a|an|the|one|some))?(?: (?:new|blank|empty|simple|nice|beautiful))* (?P<thing>.+?)'
                    r'(?: (?:about|for|on|of|called|named|titled|saying|that says|with|regarding) (?:the |a |an |my )?(?P<topic>.+))?', re.I)
# Things on the web or handled elsewhere, never "not installed".
ELSEWHERE = {'youtube', 'google', 'gmail', 'browser', 'my browser', 'internet', 'notes', 'notepad', 'chrome', 'google chrome', 'edge', 'firefox', 'brave', 'opera', 'vivaldi', 'music', 'it', 'this', 'that', 'spotify'}
# What starting something new is called when the thing itself has no button.
ANY_NEW = ['blank document', 'blank workbook', 'blank presentation', 'blank database', 'new file', 'new project', 'new design', 'create new', 'create a design', 'new']
# Things that are a file of their own. "Create a table" is not one, so it never starts a new document.
WHOLE = re.compile(r'\b(?:document|doc|file|page|workbook|spreadsheet|sheet|presentation|slides?|slideshow|deck|drawing|painting|canvas|image|picture|project|design|poster|flyer|banner|logo|card|invitation|'
                   r'letter|essay|report|poem|story|resume|cv|brochure|thumbnail|post|one)$', re.I)
NEW_BY_KEYS = {'winword', 'excel', 'powerpnt', 'mspaint', 'photoshop', 'illustrator', 'indesign', 'gimp', 'wordpad', 'soffice', 'afterfx', 'code'}
WRITES = {'winword', 'wordpad'}


class NotThere(ValueError):
    """The app shows nothing that fits this step. `rest` is what is left to do."""
    def __init__(self, message, app, rest):
        super().__init__(message)
        self.app, self.rest = app, rest


@dataclass
class Write:
    """The last step is a text to write with the AI on this laptop, in this window."""
    request: str
    window: int
    said: str = ''


def installed(asked):
    """(name, id) of the installed app that was meant, or None. Forgives a slightly misheard name."""
    asked = re.sub(r'^(?:microsoft|ms|adobe) ', '', asked.strip(), flags=re.I)
    score, name, app = computer.APPS.match(asked)
    return (name, app) if score >= 1 else None


MIDDLE = re.compile(rf'{POLITE}(?P<first>(?:create|make|design|start|build)\b.+?) (?:in|inside|on|using|with) (?:the |my )?(?P<app>[\w][\w .+&-]{{0,38}}?)(?: app| application)? (?P<last>(?:about|for|called|saying|that says) .+)', re.I)


def parse(text):
    """(what the app was called, [steps]), or None when no app and task are named."""
    text = text.strip().rstrip('.!?')
    match = OPEN.fullmatch(text) or INSIDE.fullmatch(text)
    if match and match['app'].lower() not in ELSEWHERE:
        return match['app'].strip(), split(match['steps'])
    match = AFTER.fullmatch(text)
    if match and match['app'].lower() not in ELSEWHERE and installed(match['app']):
        return match['app'].strip(), split(match['steps'])
    match = MIDDLE.fullmatch(text)
    if match and match['app'].lower() not in ELSEWHERE and computer.APPS.match(match['app'])[0] >= 2:
        return match['app'].strip(), split(f'{match["first"]} {match["last"]}')
    return None


def split(steps):
    return [step.strip() for step in NEXT.split(steps) if step and step.strip()]


def window_of(name, app):
    """This app's window, the one used last."""
    wanted = {computer.words(name)[-1] if computer.words(name) else '', *computer.words(name), ''.join(computer.words(name))}
    for handle, title, shown in computer.open_windows():
        words = computer.words(computer.shown_name(shown))
        if words and (''.join(words) == ''.join(computer.words(name)) or set(words) <= wanted):
            return handle
    return 0


def its_own(window, name, app):
    """Whether a window that has just opened is this app's, and not something else that opened meanwhile."""
    program = computer.program_of(window[0])
    return len(program) > 2 and program in str(app).lower() or plain(name) in plain(window[1])


def bring_up(asked, stop=None):
    """Open the app, or bring it forward when it is open. Gives (shown name, window)."""
    found = installed(asked)
    if not found:
        raise ValueError(f'I couldn’t find an app called “{asked}” on this laptop.')
    name, app = found
    handle = window_of(name, app)
    if not handle:
        before = {window[0] for window in computer.open_windows()}
        computer.start_app(app)

        def fresh():
            computer.cancelled(stop)
            return window_of(name, app) or next((w[0] for w in computer.open_windows() if w[0] not in before and its_own(w, name, app)), 0)
        handle = wait_until(fresh, 25, 0.3)
        if not handle:
            raise ValueError(f'{name} is taking too long to open. Ask again when it is ready.')
        time.sleep(1.0)
        handle = window_of(name, app) or handle  # A welcome picture closes when the real window comes.
    ui.allowed(handle)
    computer.bring_forward(handle)
    time.sleep(0.4)
    return name, handle


# ---- one step ------------------------------------------------------------

def plain(name):
    return ' '.join(computer.words(name))


def named(controls, names):
    """The first control called exactly one of these names, in this order."""
    by_name = {}
    for control in controls:
        by_name.setdefault(plain(control.name), control)
    return next((by_name[plain(name)] for name in names if plain(name) in by_name), None)


def names_for(thing):
    one = re.sub(r's$', '', thing)
    return [f'{start}{word}' for word in dict.fromkeys([thing, one]) for start in ('create new ', 'create a new ', 'new ', 'create a ', 'create ', 'blank ')]


def usable(handle):
    """What can be pressed. An app that is still loading or changing shows nothing for a moment."""
    try:
        return [c for c in ui.controls(handle) if c.name]
    except Exception:
        return []


def create(name, handle, thing, topic, stop, seconds=15, sure=False):
    """Start something new in the app. With `sure`, only when the app has a button for exactly this thing."""
    if sure and not WHOLE.search(thing):
        return None

    def direct():
        computer.cancelled(stop)
        shown = usable(handle)
        return named(shown, names_for(thing)) or (not sure and named([c for c in shown if c.kind in ('list item', 'button')], [thing]))
    home = named(usable(handle), ['home tab'])
    if home and home.kind == 'tab':  # Canva keeps its start page in a tab of its own.
        for _ in range(3):  # Just after starting, Canva can miss the first click.
            ui.press(handle, home)
            if wait_until(lambda: named(usable(handle), ['create a design']), 5, 0.4):
                break
    program, before = computer.program_of(handle), (computer.window_in_front(handle) or (0, '', ''))[1]
    known = program in NEW_BY_KEYS
    counts = []

    def settled():  # Found it, or everything has loaded and it is not there.
        found = direct()
        counts.append(len(usable(handle)))
        return found or len(counts) > 3 and counts[-1] > 12 and len(set(counts[-4:])) == 1 and 'none'
    choice = wait_until(settled, (4 if home else 0.3) if sure else 3 if known else seconds, 0.6)
    choice = None if choice == 'none' else choice
    if not choice and sure:
        return None
    if not choice and not WHOLE.search(thing):
        return None
    if not choice:
        choice = wait_until(lambda: named(usable(handle), ANY_NEW), 2, 0.5)
        thing = re.sub(r'^(?:essay|letter|report|poem|story)$', 'document', thing) if known else thing
        if choice and not known and not re.search(r'\b(?:file|project|document|design)\b', thing):
            ui.press(handle, choice)  # Something like "Create a design" opens a list to choose from.
            choice = wait_until(lambda: listed(handle, thing), 3, 0.5) or searched(handle, thing)
            if not choice:
                raise ValueError(f'I opened what {name} can create, but I can’t see “{thing}” there. Say “click”, and the name of the one you want.')
    seen = {window[0] for window in computer.open_windows()}
    if choice:
        ui.press(handle, choice)
    elif known:
        computer.bring_forward(handle)
        ui.screens.mouse().hotkey('ctrl', 'n')
    else:
        raise NotThere(f'I can’t see a way to create {article(thing)} in {name}.', name, '')
    def opened():
        new_window = next((w[0] for w in computer.open_windows() if w[0] not in seen and computer.program_of(w[0]) == program), 0)
        return new_window or known and (computer.window_in_front(handle) or (0, before))[1] != before and handle
    front = wait_until(opened, 6 if known else 2, 0.3)
    if not front and known and not before.lstrip('*').lower().startswith('untitled'):  # An empty page keeps its name.
        raise NotThere(f'{name} didn’t open {article(thing)}. It may be showing a message first.', name, '')
    front = front or handle
    made = f'I’ve started {article(thing)} in {name}.'
    if not topic:
        return front, made
    if program in WRITES:
        return front, Write(f'{thing} about {topic}', front, made)
    tab = wait_until(lambda: templates(front, stop), 15, 0.7)
    if tab:
        ui.press(front, tab)
    box = wait_until(lambda: template_box(front), 8 if tab else 1, 0.5)
    if not box:
        return front, f'{made} I can’t fill it in about {topic} by myself, so tell me what to click or type.'
    ui.fill_in(front, box, topic)
    return front, f'{made} Here are designs for {topic}. Pick the one you like.'


def listed(handle, thing):
    """In a list of things to create: "Flyer", or a size of it such as "Flyer (A4, Portrait)"."""
    shown = usable(handle)
    sizes = [c for c in shown if c.kind in ('button', 'list item', 'link') and re.match(re.escape(thing) + r's? \(', c.name, re.I)]
    return named(shown, names_for(thing)) or next(iter(sizes), None) or named([c for c in shown if c.kind == 'button'], [thing])


def searched(handle, thing):
    """The same list, narrowed with its own search box."""
    try:
        box = next((e for _, name, e in ui.each(handle, ui.EDIT, ui.COMBO) if re.search(r'\bcreate\b', name, re.I) and ui.pattern(e, ui.VALUE)), None)
    except Exception:
        box = None
    if not box:
        return None
    box.SetFocus()
    ui.pattern(box, ui.VALUE).SetValue(thing)
    time.sleep(0.6)
    return wait_until(lambda: listed(handle, thing), 5, 0.5)


def article(thing):
    return f"a new {thing}"


def templates(handle, stop):
    computer.cancelled(stop)
    shown = usable(handle)
    # Only in the new design: its own panels have names such as Elements and Text next to it.
    if named(shown, ['elements']) or named(shown, ['text']):
        return next((c for c in shown if c.kind == 'tab' and plain(c.name) == 'templates'), None)
    return None


def template_box(handle):
    try:
        return next((element for _, name, element in ui.each(handle, ui.EDIT, ui.COMBO) if re.search(r'\bsearch\b.*\btemplates?\b', name, re.I) and ui.pattern(element, ui.VALUE)), None)
    except Exception:
        return None


def press_named(name, handle, step, said):
    """Click the control the step names: "Add a text box", or "click Elements"."""
    wanted = [step] + [re.sub(r'^(?:please )?(?:click(?: on)?|press|choose|select|pick|open|go to|show|use|add|insert|apply)(?: (?:the|a|an|my))? ', '', step, flags=re.I)]
    wanted = [re.sub(r' (?:button|link|tab|option|panel|menu|tool|icon)$', '', words, flags=re.I) for words in dict.fromkeys(wanted)]

    def look():
        shown = usable(handle)
        return named(shown, wanted) or next(filter(None, (ui.best(words, shown, 3) for words in wanted if len(words) > 2)), None)
    choice = wait_until(look, 5, 0.6) or next(filter(None, (ui.in_menus(handle, words) for words in wanted if len(words) > 2)), None)
    return ui.careful(handle, choice) if choice else None


def filled_in(desktop, made, thing, topic, stop, tell):
    """Let the AI on this laptop finish the design. If it can't, the designs on offer are still there to pick from."""
    import canva_design
    from core import ollama_api
    model = desktop.config.get('ollama_model') or ''
    if not model or 'cloud' in model.lower():
        return made[1]
    try:
        return canva_design.finish(made[0], thing, topic, ollama_api, model, stop, tell) or made[1]
    except (OSError, KeyError, json.JSONDecodeError):  # The AI isn't running, or its answer was cut short.
        return made[1]


def do_step(desktop, name, handle, step, stop, tell=lambda text: None):
    """Do one step. Gives (window, what was done, or an Ask or Write)."""
    from desktop import CONTROL, KEYS, SHORTCUTS, Command, fast_command
    import writer
    new = CREATE.fullmatch(step)
    if new and not re.match(r'(?:start|open) (?:the|my) ', step, re.I) and not (step.lower().startswith('open ') and not re.search(r'\b(?:new|blank)\b', step, re.I)):
        made = create(name, handle, new['thing'], new['topic'] or '', stop)
        if made and new['topic'] and computer.program_of(made[0]) == 'canva' and 'Here are designs' in str(made[1]):
            made = made[0], filled_in(desktop, made, new['thing'], new['topic'], stop, tell)
        if made:
            return made
    wanted = writer.writing_request(step)
    if wanted and wanted[0] == 'compose':
        if computer.program_of(handle) in WRITES and not writer.writing_box(handle):  # Its start page.
            handle, _ = create(name, handle, 'document', '', stop)
            wait_until(lambda: writer.writing_box(handle), 6, 0.4)
        return handle, Write(wanted[1], handle)
    search = re.fullmatch(r'(?:search|look|find)(?: up| for| about)*(?: (?:for|the|a|some))* (.+)', step, re.I)
    if search:
        return handle, ui.search(handle, name, search[1])
    try:
        command = fast_command(step)
    except ValueError:
        command = None
    if command and (command.name in SHORTCUTS or command.name in KEYS or command.name in ('type', 'minimize', 'maximize') or command.name.startswith('scroll_')):
        result = desktop.execute(command, handle, False, stop)
        return handle, f'Typed it in {name}.' if command.name == 'type' else result
    done = press_named(name, handle, step, step)
    if done:
        return handle, done
    raise NotThere(f'I couldn’t find “{step}” in {name}.', name, step)


def run(desktop, asked, steps, stop=None, handle=0, tell=lambda text: None):
    """Carry out the steps in the app, one after another. Gives a sentence, an Ask, or a Write for the end."""
    screens.start_thread()
    name = asked
    if not handle:
        name, handle = bring_up(asked, stop)
    result = f'{name} is open.'
    for number, step in enumerate(steps):
        computer.cancelled(stop)
        tell(f'{name}: {step}…')
        try:
            handle, result = do_step(desktop, name, handle, step, stop, tell)
        except NotThere as exc:
            exc.rest = ' and '.join(steps[number:])
            raise
        rest = steps[number+1:]
        if isinstance(result, Ask) and rest:  # The other steps wait for the yes as well.
            press, window = result.do, handle

            def go_on():
                press()
                time.sleep(1.0)
                return run(desktop, name, rest, stop, window, tell)
            return replace(result, do=go_on)
        if isinstance(result, (Ask, Write)):
            return result
        if rest:
            time.sleep(0.8)
    return result


def here(desktop, text, handle, stop=None):
    """The same without naming the app, right after opening it: "create a poster". None unless this window has a button for it."""
    new = CREATE.fullmatch(text.strip().rstrip('.!?'))
    if not new:
        return None
    screens.start_thread()
    try:
        name = computer.shown_name(ui.allowed(handle)[2])
    except ValueError:
        return None
    done = create(name, handle, new['thing'], new['topic'] or '', stop, sure=True)
    return done[1] if done else None
