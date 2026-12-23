"""Fill in a Canva design with the AI on this laptop: pick a ready-made design, write its words, and put them in.

Canva describes everything on the page for screen readers, so the page is walked with Tab and each text is opened with Enter.
A text is only replaced after checking that the cursor is in Canva's own text editor and that it holds the text we expected.
"""
import ctypes
import json
import re
import time
import computer
import screen as screens
import win_window as ui
from win_screen import wait_until

GROUP, IMAGE, TEXT, EDIT, BUTTON, OPTION = 50026, 50006, 50020, 50004, 50000, 50013
CARD = 'Open template item page'
PICK = 'Pick the design whose name fits the subject best. Reply with its number.'
WORDS = ('You write the words for a poster, flyer or slide. title: 2 to 4 words naming the subject. lines: short inviting phrases about the subject, '
         'each under 8 words and all different. Never make up a date, time, price, name, phone number or place.')
# Texts that only the owner can know. They become a reminder, never something made up.
WEB = re.compile(r'@|www|\.(?:com|org|net|in)\b', re.I)
PHONE = re.compile(r'\+?\d[\d\s()-]{6,}\d')
PLACE = re.compile(r'\b(?:street|st|avenue|ave|drive|road|rd|hall|city|amphitheater|theater|park|anywhere)\b', re.I)
DATE = re.compile(r'\d|\b(?:january|february|march|april|may|june|july|august|september|october|november|december|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b|free admission|\btickets?\b', re.I)
# These fit any subject.
KEEP = re.compile(r'(?:please )?(?:join us|register|rsvp|sign up|learn more|book now|welcome to|you(?:.?re| are) invited|save the date|don.?t miss|see you there|everyone is welcome)\b.{0,14}', re.I)
WHEN = re.compile(r' ((?:on|at|this|next|tomorrow|tonight|today)\b.*)$', re.I)


def plain(text):
    return ' '.join(re.findall(r'\w+', text.lower()))


def cards(handle):
    """[(name, button)] of the designs on offer."""
    walk, found = screens.automation().RawViewWalker, []
    try:
        for _, name, button in ui.each(handle, BUTTON):
            if name == CARD:
                found.append((screens.clean(walk.GetParentElement(button).CurrentName), button))
    except Exception:  # The list is changing.
        return []
    return [card for card in found if card[0]]


def ask(ask_model, model, rules, question, form, most):
    reply = ask_model('chat', {'model': model, 'stream': False, 'keep_alive': '30m', 'format': {'type': 'object', 'required': list(form), 'properties': form},
                               'messages': [{'role': 'system', 'content': rules}, {'role': 'user', 'content': question}],
                               'options': {'temperature': 0, 'num_ctx': 4096, 'num_predict': most}})
    return json.loads(reply['message']['content'])


def write_words(thing, topic, count, ask_model, model):
    """(title, [lines]) for the design. Numbers the owner never said are thrown away."""
    said = ask(ask_model, model, WORDS, f'Write the words for a {thing} about: {topic}. Number of lines: {count}',
               {'title': {'type': 'string', 'maxLength': 40}, 'lines': {'type': 'array', 'items': {'type': 'string', 'maxLength': 60}, 'minItems': count, 'maxItems': count}}, 60 + 25 * count)
    honest = lambda text: all(number in topic for number in re.findall(r'\d+', text))
    title = said['title'].strip() if honest(said['title']) and said['title'].strip() else topic.title()
    return title, [line.strip() for line in dict.fromkeys(said['lines']) if line.strip() and honest(line)]


def reminder(text, when):
    """What to put where only the owner knows the fact, or an empty string for any other text."""
    if WEB.search(text):
        return 'Add your website'
    if PHONE.search(text):
        return 'Add your phone number'
    piece = plain(text)  # Some designs write a date in pieces, such as "15", "June" and "9:00 am".
    day = re.search(r'\b\w+day\b', when)
    if re.fullmatch(r'\w+day', piece) and DATE.search(text):
        return day[0] if day else 'Day'
    if re.fullmatch(r'\d{1,2}(?:st|nd|rd|th)?', piece):
        return '00'
    if re.fullmatch(r'\d{4}', piece):
        return 'Year'
    if DATE.fullmatch(piece) and not piece.isdigit():
        return 'Month'
    if re.fullmatch(r'\d{1,2}(?: \d\d)?(?: ?[ap]m)?(?: (?:to )?\d{1,2}(?: \d\d)?(?: ?[ap]m)?)?', piece):
        return 'Time'
    place = PLACE.search(text)
    date = DATE.search(re.sub(r'\d+', '', text) if place else text)  # A house number is no date.
    if not place and not date:
        return ''
    if when and date:
        return when + (', add the place' if place else '')
    return 'Add the date and place' if place and date else 'Add the place' if place else 'Add the date'


def plan(texts, name, thing, topic, ask_model, model):
    """{old text: new text} for the texts that have to change. The title is what the design is named after, sometimes in pieces."""
    found = WHEN.search(' ' + topic)
    when = re.sub(r'\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|^\w', lambda day: day[0].capitalize(), found[1]) if found else ''
    subject = (topic[:len(topic) - len(found[1])].strip() if found else topic) or topic
    named, about = set(plain(name).split()), set(plain(subject).split())
    new = {text: reminder(text, when) for text in texts if reminder(text, when)}
    others = [text for text in texts if text not in new and not KEEP.fullmatch(' '.join(text.split()))]
    title = [text for text in others if set(plain(text).split()) <= named]
    fits = any(set(plain(text).split()) <= about for text in title)
    if fits:  # "World", "Water" and "Day" belong together, so they all stay. So do other words that already fit.
        others = [text for text in others if text not in title and not set(plain(text).split()) <= about]
        title = []
    elif not title and others:
        title = [max(others, key=lambda text: (len(named & set(plain(text).split())), -len(text)))]
    lines = [text for text in others if text not in title]
    if others:
        head, written = write_words(thing, subject, max(1, min(6, len(lines))), ask_model, model)
        if not fits:
            new.update(zip(title, pieces(head, len(title))))
        for text in lines:
            new[text] = written.pop(0) if written else subject.capitalize()
    return {old: words.upper() if old.isupper() else words for old, words in new.items() if words}


def pieces(title, count):
    """Share the words of a title over the places it is written in."""
    words = title.split()
    if len(words) < count:
        return words + [' '.join(words)] * (count - len(words))
    size, more = divmod(len(words), count)
    cuts, at = [], 0
    for number in range(count):
        end = at + size + (number >= count - more)
        cuts.append(' '.join(words[at:end]))
        at = end
    return cuts


class Page:
    """The page of the open design, used with the keyboard. Every key first checks that Canva is still in front."""
    def __init__(self, handle, stop=None):
        self.handle, self.stop = handle, stop
        self.front = ctypes.windll.user32.GetForegroundWindow
        self.front.restype = ctypes.c_void_p

    def press(self, *keys):
        computer.cancelled(self.stop)
        if self.front() != self.handle:
            raise ValueError('You switched windows, so I stopped. What was filled in so far is still there.')
        screens.mouse().hotkey(*keys)
        time.sleep(0.3)

    def here(self):
        """(kind, name, [texts], key) of what is selected."""
        item = screens.automation().GetFocusedElement()
        inside = item.FindAll(4, screens.automation().CreateTrueCondition())
        kids = [(inside.GetElement(n).CurrentControlType, inside.GetElement(n).CurrentName or '') for n in range(min(inside.Length, 60))]
        return item.CurrentControlType, item.CurrentName or '', kids, ui.key_of(item)

    def walk(self, visit, most=70, finished=lambda: False):
        """Tab from item to item, calling visit(here) once for each, until a whole round brings nothing new.
        Leaving a group can start the round again, so one known item doesn't mean the end."""
        seen, known = set(), 0
        for _ in range(most):
            now = self.here()
            known = known + 1 if now[3] in seen else 0
            if known > len(seen):
                return
            if now[0] == GROUP and not known:
                visit(now)
            seen.add(now[3])
            if finished():
                return
            self.press('tab')

    def texts(self):
        """Every text on the page, as Canva names it. The page itself lists all of them, and Enter steps inside it."""
        now = self.here()
        if now[0] == GROUP and re.match(r'Page \d', now[1]):
            self.press('enter')
            if now[2]:
                return list(dict.fromkeys(name for kind, name in now[2] if kind == GROUP and name and name != 'Group'))
        found = []

        def visit(now):
            if now[1] == 'Group':
                found.extend(name for kind, name in now[2] if kind == GROUP and name and name != 'Group')
            elif any(kind == TEXT for kind, _ in now[2]) and now[1]:
                found.append(now[1])
        self.walk(visit)
        return list(dict.fromkeys(found))

    def fill(self, new):
        """Replace the texts. Returns how many were changed."""
        left, done = dict(new), []

        def visit(now):
            if now[1] == 'Group' and any(name in left for kind, name in now[2] if kind == GROUP):
                self.press('enter')
                inside = [name for kind, name in now[2] if kind == GROUP]
                self.walk(visit, 30, lambda: not any(name in left for name in inside))
                self.press('esc')
            elif now[1] in left and self.replace(now[1], left[now[1]]):
                left.pop(now[1])
                done.append(now[1])
        self.walk(visit, finished=lambda: not left)
        return len(done)

    def replace(self, old, text):
        self.press('enter')
        box = screens.automation().GetFocusedElement()
        value = ui.pattern(box, ui.VALUE)
        if box.CurrentControlType != EDIT or not value or plain(value.CurrentValue) != plain(old):
            self.press('esc')
            return False
        text = text.upper() if value.CurrentValue.isupper() else text
        self.press('ctrl', 'a')
        screens.put_text(text, lambda: self.front() == self.handle)
        arrived = wait_until(lambda: plain(value.CurrentValue) == plain(text), 2, 0.2)
        self.press('esc')
        return bool(arrived)


def offer_showing(handle):
    """Whether Canva is asking to subscribe, which it does for designs that need a paid plan."""
    try:
        return any(re.search(r'\bcanva (?:pro|business|teams)\b.*\d', name, re.I) for _, name, _ in ui.each(handle, OPTION))
    except Exception:
        return False


def use_design(page, thing, topic, ask_model, model, stop):
    """Put a fitting free design on the page and give its name. Never touches an offer to subscribe, except to close it with Esc."""
    tried = set()
    for _ in range(6):
        offered = wait_until(lambda: steady(page.handle, tried), 10, 0.4) or []
        if not offered:
            break
        listed = '\n'.join(f'{n}. {name}' for n, (name, _) in enumerate(offered, 1))
        number = ask(ask_model, model, PICK, f'Subject: {topic}\n{listed}', {'number': {'type': 'integer', 'enum': list(range(1, len(offered) + 1))}}, 20)['number']
        computer.cancelled(stop)
        name, button = offered[number - 1]
        computer.bring_forward(page.handle)
        ui.activate(button)
        time.sleep(3.0)
        if not offer_showing(page.handle):
            return name
        tried.add(name)
        page.press('esc')
        if not wait_until(lambda: not offer_showing(page.handle), 4, 0.3):
            raise ValueError('Canva is asking you to subscribe. Close that message, then ask me again.')
        back_to_list(page.handle)
    return ''


def back_to_list(handle):
    """From one design's own page to all the designs that were found."""
    try:
        back = next((button for _, name, button in ui.each(handle, BUTTON) if re.fullmatch(r'(?:go )?back(?: to .*)?', name, re.I)), None)
        if back:
            ui.activate(back)
            time.sleep(1.0)
    except Exception:
        pass  # The other designs shown there will do.


def steady(handle, without):
    """The first designs on offer, once the list has stopped changing."""
    names = lambda found: [name for name, _ in found]
    first = cards(handle)
    time.sleep(0.8)
    again = cards(handle)
    return [card for card in again if card[0] not in without][:8] if names(first) == names(again) else []


def finish(handle, thing, topic, ask_model, model, stop=None, tell=lambda text: None):
    """Pick a design about the topic and put new words in it. Returns a sentence."""
    time.sleep(1.5)  # The first designs shown are not about the topic yet.
    tell('Canva: choosing a design…')
    page = Page(handle, stop)
    name = use_design(page, thing, topic, ask_model, model, stop)
    if not name:
        return f'I’ve started a new {thing} in Canva, but the designs I tried need a paid plan. Pick a design without a crown.'
    texts = page.texts()
    if not texts:
        return f'I used the design “{name}”, but I can’t change its words. Click a text to change it yourself.'
    tell('Canva: writing the words…')
    new = plan(texts[:14], name, thing, topic, ask_model, model)
    tell('Canva: filling them in…')
    count = page.fill(new)
    if count < len(new):
        done = f'I changed {count} of the {len(new)} texts that needed it, so check the rest.'
    else:
        done = 'I put in the words.' if new else 'Its words already fit.'
    missing = [text for text in new.values() if re.search(r'\badd (?:the|your)\b|^(?:00|day|month|year|time)$', text, re.I)]
    return f'I made your {thing} from the design “{name}”. {done}' + (f' Put in your own details where it says “{missing[0]}”' + (' and so on.' if len(missing) > 1 else '.') if missing else '')
