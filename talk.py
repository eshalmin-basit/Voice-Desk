"""What Voice Desk says out loud: short human answers to commands, and conversation with the AI on this laptop.

Conversation never changes anything on the computer. Only commands do, and they are understood elsewhere.
"""
import difflib
import itertools
import re
import subprocess
import sys
from datetime import datetime
import sarvam_voice

VOICES = {'Samantha': 'Samantha, US, female', 'Karen': 'Karen, Australia, female', 'Moira': 'Moira, Ireland, female', 'Tessa': 'Tessa, South Africa, female',
          'Tara': 'Tara, India, female', 'Daniel': 'Daniel, UK, male', 'Rishi': 'Rishi, India, male', 'Aman': 'Aman, India, male'}
OPENERS = itertools.cycle(['Okay. ', 'Sure. ', 'Done. ', 'All right. '])
LISTENING = itertools.cycle(['Go ahead.', 'I’m listening.'])
YES = {'yes', 'yes please', 'yeah', 'yep', 'sure', 'do it', 'go ahead', 'confirm', 'yes do it', 'yes confirm', 'ok', 'okay'}
HUSH = {'stop reading', 'stop reading it', 'stop speaking', 'quiet', 'be quiet', 'shush', 'enough', 'stop talking', 'shut up', 'okay stop', 'ok stop'}
NO = {'no', 'nope', 'no thanks', 'no thank you', 'don’t', "don't", 'cancel', 'leave it', 'never mind', 'nevermind'}
SAID = {'open app notes': 'I’ve opened Notes for you.', 'type': 'Got it, I’ve typed that.', 'undo': 'Okay, I’ve undone that.', 'redo': 'Okay, I’ve put that back.',
        'copy': 'Copied.', 'cut': 'I’ve cut that.', 'paste': 'Pasted.', 'select all': 'Everything is selected.', 'save': 'Saved.'}
PAST = ('deleted replaced selected changed copied cut opened closed cleared pinned unpinned added started moved ticked unticked duplicated minimized '
        'stopped hid made clicked chose switched turned searched').split()


THINKING = itertools.cycle(['Good question, one second.', 'Hmm, just a moment.', 'One second, please.'])

# Small talk gets its answer at once, without the AI.
SMALL_TALK = [
    (r"(?:hi|hello|hey)(?: there)?|good (?:morning|afternoon|evening)|namaste", itertools.cycle(['Hello! It’s lovely to hear you.', 'Hi there! Good to have you back.'])),
    (r"(?:(?:hi|hello|hey) )?how(?: are|'re) (?:you|things)(?: doing)?(?: today)?|how do you do|how(?: is|'s) it going|what's up",
     itertools.cycle(['I’m doing great, thank you for asking!', 'I’m very well, thank you, and happy to help!'])),
    (r"(?:thanks|thank you)(?: so much| very much| a lot)?|(?:great|nice|good|well done|awesome|perfect)(?: (?:job|work))?|that's (?:great|nice|good|perfect)",
     itertools.cycle(['You’re very welcome!', 'Happy to help!', 'Anytime!'])),
    (r"(?:good ?)?bye|good night|see you(?: later)?", itertools.cycle(['Goodbye! I’m here whenever you need me.']))]


def machine():
    return 'Mac' if sys.platform == 'darwin' else 'laptop'


def small_talk(text, name='Leo'):
    if ABILITIES.fullmatch(text.strip(' ?.!,')):
        return next(CAN_DO)
    if NAME.fullmatch(text.strip(' ?.!,')):
        return f'I’m {name}, your helper on this {machine()}. Nice to meet you!'
    words = text.lower().replace('’', "'").strip(' .!?,')
    words = re.sub(r',', '', words)
    return next((next(replies) for pattern, replies in SMALL_TALK if re.fullmatch(pattern, words)), '')


NAME = re.compile(r"(?:what(?:'s|’s| is) your name|who are you|(?:please )?introduce yourself)", re.I)


# How it keeps the conversation going: a natural question, and what a yes does. Never anything that deletes.
# 'ask:write' and 'ask:change' first ask what exactly, then listen for the answer.
PLAN, HELP = ('Are you planning to write something?', 'ask:write'), ('Do you want me to help you write it?', 'ask:write')
AGAIN, HEAR = ('Are you planning to write a new one?', 'ask:write'), ('Do you want to hear how it sounds?', 'read the note')
READ, SOUND = ('Do you want me to read it to you?', 'read the note'), ('How does it sound? Do you want to change anything?', 'ask:change')
CHANGE, FINISHED = ('Is there anything else you want to change?', 'ask:change'), ('Are you done with your notes for now?', 'close notes')
FOUND = ('Did you find what you were looking for?', 'clear search')
ASK = {'ask:write': 'Great! What should it be about?', 'ask:change': 'Sure. What should I change?', 'ask:search': 'Sure. What should I look up?', 'ask:do': 'What would you like to do there?', 'ask:type': 'Sure. Click where you want it, then tell me what to type.', 'ask:song': 'Sure! Which song would you like?', 'ask:remind': 'Sure. What should I remind you about, and when?'}


def suggestions(name, value):
    """What to ask after a command."""
    action, *rest = value.split('|')
    if name == 'open_app' and value.lower() == 'notes':
        return [PLAN]
    if name in ('open_app', 'open_item', 'switch_to'):
        return [('Do you want me to look something up?', 'ask:search')] if re.search(r'\b(?:browser|safari|chrome|zen|firefox|brave|edge|arc)\b', value, re.I) else [(ASK['ask:do'], 'ask:do')]
    if name == 'select_all':
        return [('Shall I copy it?', 'copy')]
    if name == 'write':
        return [HEAR]
    if name == 'note_remove' and action == 'note':
        return [AGAIN]
    if name != 'note_edit':
        return []
    if action == 'menu':
        return [FINISHED] if rest[0] == 'pin' else []
    if action == 'search':
        return [FOUND] if rest[0] else []
    return {'new': [HELP], 'read': [SOUND], 'open': [READ]}.get(action, [CHANGE] if action in ('style', 'delete', 'cut', 'replace', 'title', 'add_title') else [])


def to_write(text):
    """The command for an answer to "What should it be about?": 'climate change' or 'a poem about rain'."""
    text = re.sub(r"^(?:(?:yes|yeah|okay|ok|sure|um+|uh+|please|maybe|i want|i'd like|it should be|it's|let's do|let's say|something|write|me)[, ]+)+", '', text.strip(' .!?').replace('’', "'"), flags=re.I)
    if re.match(r'(?:(?:an?|some|the|short|long|little) )*(?:essay|poem|story|letter|email|note|paragraph|article|speech|list|summary|report|song|joke)\b', text, re.I):
        return 'write ' + text
    about = re.sub(r'^(?:about|on|regarding) ', '', text, flags=re.I)
    return f'write an essay on {about}' if about else ''


def to_remind(text):
    """The command for an answer to "What should I remind you about, and when?"."""
    text = text.strip(' .!?')
    if re.match(r'remind me\b', text, re.I):
        return text
    return 'remind me ' + text if re.match(r'(?:to|about|in|after|at|tomorrow|on)\b', text, re.I) else 'remind me to ' + text


def topic(text):
    """'photosynthesis' in "what is photosynthesis", to offer writing about it."""
    match = re.match(r"(?:(?:can you |please )?(?:tell me (?:more )?about|explain|describe|define|teach me about)|(?:what|who)(?: is| are| was| were|'s)) (?:the |an? )?([\w' -]{3,40})$",
                     text.replace('’', "'").strip(' .!?'), re.I)
    return match[1] if match and not re.match(r'(?:time|date|day|weather|news|your|you|my|this|that|it|up|going|happening)\b', match[1], re.I) else ''


def agrees(text):
    words = re.sub(r"[^a-z' ]", '', text.lower().replace('’', "'")).strip()
    return words in YES or bool(re.fullmatch(r"(?:yes|yeah|yep|sure|ok|okay|please)(?: (?:yes|please|sure|do|it|that|go|ahead|of course|read|write|i am|i do|i did|i want to|a bit|something))*", words))


COMMON = [q for q, _ in (PLAN, HELP, AGAIN, HEAR, READ, SOUND, CHANGE, FINISHED)] + list(ASK.values()) + ['I’m doing great, thank you for asking!', 'Good question, one second.', 'No problem. I’m here if you need me.', 'Did you mean Notes? You’re on a Mac, so I’ll open Notes.', 'Go ahead.', 'I’m listening.', *SAID.values(), 'Okay, I’ve left it as it was.', 'All done. Give it a read, because I can get facts wrong.', 'Stopped.']


def label(name):
    if sys.platform == 'win32' and name not in sarvam_voice.VOICES:
        import win_voice
        return win_voice.label(name)
    return sarvam_voice.VOICES.get(name) or VOICES.get(name, VOICES['Samantha'])


def first(text, sentences=2):
    return ' '.join(part.strip() for part in re.findall(r'[^.!?]+(?:[.!?]+(?!\s|$)[^.!?]+)*[.!?]*', text.strip())[:sentences])


def friendly(result):
    """A result from the app, as a person would say it. '' when it is better to say nothing."""
    text = ' '.join(result.split())
    if text.startswith('Done: '):
        name = text[6:].rstrip('.')
        return SAID.get(name) or (f'{name[9:].capitalize()} is open.' if name.startswith('open app ') else 'Done.')
    if text.startswith('Reading '):
        return ''  # The words themselves are read aloud.
    if text.startswith('Done. Read it through'):
        return 'All done. Give it a read, because I can get facts wrong.'
    word = text.split(' ', 1)[0].lower()
    if word in PAST:
        return next(OPENERS) + first(f'I’ve {"hidden" if word == "hid" else word}{text[len(word):]}')
    if word == 'searching':
        return 'Sure. I’m ' + first(text[0].lower() + text[1:])
    return first(text)


def sorry(error):
    if 'Unsupported desktop command' in error or 'exact voice phrase' in error:
        return 'Sorry, I didn’t catch that. Could you say it again?'
    if 'needs key presses or clicks' in error:
        return 'Sorry, I can’t do that here yet. I can do it in Notes.'
    text = first(error)
    return 'Sorry, ' + (text if re.match(r'I\b|Notes\b|Voice Desk\b|“', text) else text[:1].lower() + text[1:])


def for_mac(text):
    """Notepad is a Windows app. (the request with Notes instead, what to say about it), or (text, '') when it isn't named."""
    meant = re.sub(r'\bnote ?pad\b', 'Notes', text, flags=re.I)
    if meant == text or is_talk(text):
        return text, ''
    does = ('open Notes' if re.match(r'(?:please )?(?:open|start|launch|show|run)\b', text, re.I) and not re.search(r'\band\b', text, re.I)
            else 'write it in Notes' if re.search(r'\b(?:write|type|draft|compose)\b', text, re.I)
            else 'close Notes' if re.match(r'(?:please )?(?:close|quit|exit)\b', text, re.I) else 'use Notes')
    return meant, f'Did you mean Notes? You’re on a Mac, so I’ll {does}.'


def for_windows(text):
    """The other way round: Apple Notes and TextEdit only exist on a Mac, so Notepad is used."""
    meant = re.sub(r'\b(?:apple notes|text ?edit)\b', 'Notepad', text, flags=re.I)
    if meant == text or is_talk(text):
        return text, ''
    return meant, 'You’re on Windows, so I’ll use Notepad for that.'


def starting(request):
    """What to say when a longer piece of writing begins."""
    return f'Sure. I’ll write {re.sub(r"^(?:me|us) ", "", request.strip(), flags=re.I).rstrip(" .")} for you.'


TALK = re.compile(r"(?:hi|hello|hey|thanks|thank you|good (?:morning|afternoon|evening|night)|bye|goodbye|who|what|why|how|when|where|which|is|are|was|were|do|does|did|am|"
                  r"will|would|should|tell (?:me|us)|explain|describe|teach me|define|i(?:'m| am| feel| think| like| love| want to know)|you(?:'re| are)?|let's (?:talk|chat)|"
                  r"(?:what|who|how|where|that)(?:'s|s)|can (?:you|i|we)|could you|sing|nice|great|well done|good job|awesome|cool)\b", re.I)


ABILITIES = re.compile(r"(?:so |and |hey |okay |please )*(?:(?:tell me |show me )?what (?:all |else |things )?(?:(?:can|do|could) (?:you|leo) (?:do|help)(?: with)?|you can do|(?:are )?you able to do|are you able to do|can i (?:say|ask|do with)(?: to)?(?: you)?)(?: for me| me with)?(?: today| now)?|"
                       r"what(?: are|'s|’s| is) your (?:capabilit(?:y|ies)|features|skills|abilities)|how can you help(?: me)?(?: today)?|can you help(?: me)?|help(?: me)?|(?:can you )?(?:suggest|recommend)(?: me)? (?:something|anything)(?: to do)?|what should i do(?: now| today)?)", re.I)
CAN_DO = itertools.cycle(['I can open your apps and folders, type and edit for you, move windows, scroll and click, play music on YouTube, and remind you about things.',
                          'Lots of things! I can open your apps, write essays and notes, read them to you, control your windows and music, set reminders, and answer your questions.'])
FEELING = re.compile(r"\b(?:i'm|i’m|i am|i feel|i'm feeling|i’m feeling|feeling)\s+(?:\w+\s+){0,2}(?:tired|sad|bored|low|down|stressed|exhausted|lonely|upset|unhappy|anxious|sleepy)\b|\b(?:cheer me up|bad day|long day|refresh my mood)\b", re.I)
def small(text):
    return bool(NAME.fullmatch(text.strip(' ?.!,')))


def is_talk(text):
    """Whether this is conversation or a question. Commands were already recognised before this is asked."""
    text = text.replace('’', "'")
    return bool(TALK.match(text.strip()) or small(text) or FEELING.search(text) or ABILITIES.fullmatch(text.strip(' ?.!'))) and not re.search(r'\b(?:my|the) (?:tasks?|reminders?|to-?do list)\b|\bremind me\b', text, re.I)


def chat(text, history, model, stream, did='', name='Leo'):
    """Answer in a sentence or two. `stream(route, body)` runs the model."""
    if not model or 'cloud' in model.lower():
        raise ValueError('Choose a local AI model in Settings first.')
    now = datetime.now()
    system = f'''You are {name}, a warm and friendly voice helper on the user's own computer. Your words are read aloud, so talk like a person:
one to three short sentences, the first at most eight words, everyday words, no lists, symbols or emoji. It is {now:%A %d %B %Y, %I:%M %p}.
You are only talking now. Nothing on the computer changes because of your answer, so never say that you did, are doing or will do something there.
You have no internet, weather or news, and you can't see the screen. If you don't know, say so.
You can be told to: open any app, open notes, write an essay on any topic, delete the last paragraph, replace one word with another, make the title bold,
undo, close notes, or remind me about something. If they want one of those, tell them the words to say.
You can also: play any song on YouTube ("play Believer on YouTube"), open any app or folder, switch apps, close apps, search Google, scroll, snap a window left,
turn the volume up or down, or shut down the {machine()}. Only ever suggest these commands, never make up others.
Never talk about access, permissions, settings or what you are allowed to do, and never say you can't access something.
If you can't do it, say so kindly in a few words and suggest the closest thing you can do.
Examples: "can you play the song in my browser" -> "Sure! Just tell me the song, like: play Believer on YouTube."
"change my browser settings" -> "That one's best done by hand, but I can open your browser for you."'''
    system += '''
Sound relaxed and caring, like a good assistant who knows them. Never say you are an AI, a program or "functioning". Don't end with a question, and don't offer to do anything.
Example: "I'm tired" -> "Aw, that sounds like a long day. Be kind to yourself and take a little break."'''
    if did:
        system += f'\nThe last command you carried out: {did}'
    reply = stream('chat', {'model': model, 'keep_alive': '30m', 'messages': [{'role': 'system', 'content': system}, *history, {'role': 'user', 'content': text}],
                            'options': {'temperature': 0.6, 'num_ctx': 4096, 'num_predict': 110}})
    said = [gentle(s) for s in re.split(r'(?<=[.!?])\s+', clean(reply['message']['content']))]
    text = ' '.join(dict.fromkeys(s for s in said if s))
    return re.sub(r'^(?:however|but|instead),?\s+(\w)', lambda m: m[1].upper(), text, flags=re.I)


NO_ACCESS = re.compile(r"\b(?:access|permissions?|not allowed|allowed to|(?:don't|do not|doesn't) have the (?:ability|means)|not able to|unable to)\b", re.I)


def gentle(sentence):
    """A sentence about access or permissions, said kindly instead: those words only worry people."""
    if not NO_ACCESS.search(sentence):
        return sentence
    return 'That one I can’t do just yet.' if not re.search(r'\b(?:but|instead)\b', sentence, re.I) else ''


def clean(text):
    return ' '.join(re.sub(r'[*_#`>\[\]]|[\U0001F000-\U0001FAFF\u2600-\u27BF]', '', text).split())


OFFERS = re.compile(r"\b(?:(?:want|like) me to|shall i|should i|can i help|would you like|do you want|let me know|how (?:can|may) i)\b", re.I)


def passages(text, size=260):
    """A note in pieces to read aloud, broken between sentences."""
    pieces = []
    for line in filter(None, (clean(line) for line in text.splitlines())):
        start = True
        for sentence in re.findall(r'\S.*?(?:[.!?]+["”’)]*(?=\s|$)|$)', line):
            if not start and len(pieces[-1]) + len(sentence) < size:
                pieces[-1] += ' ' + sentence
            else:
                pieces.append(sentence)
            start = False
    return pieces


class Sentences:
    """Hands over each sentence as soon as it is finished, so talking starts before the whole answer is written."""
    def __init__(self, say):
        self.say, self.done = say, 0

    def add(self, text, last=False):
        while match := re.match(r'\s*\S.*?[.!?]+["”’)]*(?=\s)', text[self.done:], re.S):
            self.done += match.end()
            self.say(clean(match[0]))
        if last and text[self.done:].strip():
            self.say(clean(text[self.done:]))
            self.done = len(text)


# ---- speaking -------------------------------------------------------------

def aloud(text, wake='assistant'):
    """Avoids the wake phrase, so the microphone can stay on while it talks. It does say its name when asked for it."""
    if wake != 'assistant':
        text = re.sub(r'\bassistant(s?)\b', r'helper\1', text, flags=re.I)  # The old name still wakes it.
        if text.startswith(f'I’m {wake.capitalize()}, '):
            return text
        text = re.sub(rf'\b{re.escape(wake)} (?=[A-Z])', '', text, flags=re.I)  # "Leo Tolstoy" becomes "Tolstoy".
        text = re.sub(rf'\bI(?:’|\')m {re.escape(wake)}\b', 'I’m your assistant', text, flags=re.I)
        text = re.sub(rf'\b{re.escape(wake)},\s*', '', text, flags=re.I)
        return re.sub(rf'\b{re.escape(wake)}\b', 'my name', text, flags=re.I).replace('[[', '').replace(']]', '')
    text = re.sub(rf'\b{re.escape(wake)},\s*', '', text, flags=re.I)
    return re.sub(rf'\b{re.escape(wake)}(s?)\b', r'helper\1', text, flags=re.I).replace('[[', '').replace(']]', '')


class Saying:
    """One sentence being spoken by the voice that stays loaded."""
    def __init__(self, voice):
        self.voice = voice

    def poll(self):
        return None if self.voice.isSpeaking() else 0

    def terminate(self):
        self.voice.stopSpeaking()


_loaded = {}


def mac_voice(name):
    """A voice that stays ready. The `say` command loads it again each time, which takes 3 to 7 seconds; this starts in 0.1."""
    if name not in _loaded:
        import AppKit
        found = [v for v in AppKit.NSSpeechSynthesizer.availableVoices()
                 if str(AppKit.NSSpeechSynthesizer.attributesForVoice_(v).get('VoiceName', '')).split(' ')[0] == name]
        _loaded[name] = AppKit.NSSpeechSynthesizer.alloc().initWithVoice_(found[0] if found else None)
    return _loaded[name]


def pace(rate):
    return round(min(2.0, max(0.5, rate / 170)), 2)


def start_saying(text, config, volume=1.0):
    name, rate = config.get('voice_name', 'Samantha'), float(config.get('speech_rate', 170))
    if name in sarvam_voice.VOICES and volume and sarvam_voice.key():
        return sarvam_voice.Saying(text, name, pace(rate), lambda: start_saying(text, config | {'voice_name': 'Samantha'}))
    if sys.platform == 'win32':
        import win_voice
        return win_voice.start_saying(text, name, rate, volume)
    voice = mac_voice(name if name in VOICES else 'Samantha')
    if voice.isSpeaking():
        voice.stopSpeaking()
    voice.setRate_(rate)
    voice.setVolume_(volume)
    if not voice.startSpeakingString_(text):
        raise OSError('The Mac’s voice didn’t start. Choose another voice in Settings.')
    return Saying(voice)


def installed_voices():
    if sys.platform == 'win32':
        import win_voice
        return (list(sarvam_voice.VOICES) if sarvam_voice.key() else []) + win_voice.installed()
    try:
        listed = subprocess.run(['say', '-v', '?'], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ['Samantha']
    return (list(sarvam_voice.VOICES) if sarvam_voice.key() else []) + ([name for name in VOICES if re.search(rf'^{name}\b', listed, re.M)] or ['Samantha'])


def without_echo(heard, spoken):
    """What was heard, minus the app's own voice coming back through the microphone."""
    def words(text):
        return [(m[0].lower().replace('’', "'"), m.end()) for m in re.finditer(r"[\w'’]+", text)]
    mine, theirs = words(spoken), words(heard)
    if not mine or not theirs:
        return heard
    blocks = difflib.SequenceMatcher(None, [w for w, _ in mine], [w for w, _ in theirs], autojunk=False).get_matching_blocks()
    cut = max((b.b + b.size for b in blocks if b.size >= 3 or b.size and (b.size == len(mine) or b.size == len(theirs) or b.b == 0 and b.size >= 2)), default=0)
    return heard[theirs[cut-1][1]:].lstrip(' ,.!?;:') if cut else heard
