"""The Windows side of notes, windows, sound, voices and the capsule. Nothing here opens an app, makes a sound or changes a real note."""
import queue
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import mac_apps
from desktop import Command, Desktop, fast_command

WINDOWS = unittest.skipUnless(sys.platform == 'win32', 'Uses Windows libraries.')


class PhraseTests(unittest.TestCase):
    """The same sentences work on Windows as on a Mac."""
    def meaning(self, said, platform='win32'):
        with patch('desktop.sys', SimpleNamespace(platform=platform)):
            return fast_command(said)

    def test_the_same_note_commands(self):
        for said in ['delete last paragraph', 'remove the word very', 'replace cat with dog', 'change title to My Day', 'make the title bold', 'make a checklist',
                     'new note called shopping list', 'open note shopping list', 'search notes for budget', 'delete this note', 'clear the note', 'close notes', 'read my note']:
            self.assertEqual(self.meaning(said), self.meaning(said, 'darwin'), said)
            self.assertIsNotNone(self.meaning(said), said)

    def test_the_same_window_commands(self):
        for said in ['what’s on this window', 'click new message', 'search for whales here', 'read this page', 'hide music', 'what’s open']:
            self.assertEqual(self.meaning(said), self.meaning(said, 'darwin'), said)
            self.assertEqual(self.meaning(said).name, 'window_do', said)

    def test_notes_and_notepad_are_the_same_app(self):
        self.assertEqual(self.meaning('open notes'), Command('open_app', 'notepad'))
        self.assertEqual(self.meaning('delete the last paragraph in notepad'), Command('note_edit', 'delete|paragraph|last|1'))
        self.assertEqual(self.meaning('close notepad'), Command('close_app', 'notepad'))  # Asks first, as it always did.

    def test_shortcuts_stay_shortcuts(self):
        for said, name in [('click', 'click'), ('press enter', 'enter'), ('copy', 'copy'), ('close tab', 'close_tab'), ('undo', 'undo'), ('scroll down', 'scroll_down')]:
            self.assertEqual(self.meaning(said).name, name, said)

    def test_apple_names_become_notepad(self):
        import talk
        self.assertEqual(talk.for_windows('open TextEdit')[0], 'open Notepad')
        self.assertEqual(talk.for_windows('open notes'), ('open notes', ''))


class FakeBox:
    """Notepad's text box, kept in memory."""
    def __init__(self, text='', selection=(0, 0)):
        self.value, self.chosen, self.handle = text, selection, 5

    def text(self):
        return self.value

    def length(self):
        return len(self.value)

    def selection(self):
        return self.chosen[0], self.chosen[1] - self.chosen[0]

    def choose(self, start, length):
        self.chosen = (start, start + length)
        return True

    def replace(self, start, length, text):
        self.value = self.value[:start] + text + self.value[start+length:]
        self.chosen = (start + len(text),) * 2
        return True


@WINDOWS
class NoteTests(unittest.TestCase):
    TEXT = 'My Day\n\nThe cat sat. The dog ran away.\n\nLast paragraph here.'

    @contextmanager
    def notepad(self, text=None, selection=(0, 0), title='My Day.txt', tab=(1, 2)):
        import win_notes
        self.box, self.tab, self.styles = FakeBox(self.TEXT if text is None else text, selection), [title, tab], []
        with patch.object(win_notes.Notes, 'come_forward', lambda notes, target=None, must_run=False: setattr(notes, 'handle', 9)), \
                patch.object(win_notes.Notes, 'current', lambda notes: tuple(self.tab)), patch.object(win_notes.Notes, 'tabs', lambda notes: []), \
                patch.object(win_notes.Notes, 'box_handle', lambda notes: 5), patch.object(win_notes, 'TextBox', lambda handle: self.box), \
                patch.object(win_notes.Notes, 'style', lambda notes, title: self.styles.append((title, self.box.chosen))):
            yield win_notes

    def after(self, value, **kwargs):
        with self.notepad(**kwargs) as notes:
            self.said = notes.run(MagicMock(), value, 9)
        return self.box.value

    def test_edits(self):
        self.assertEqual(self.after('delete|paragraph|last|1').rstrip(), 'My Day\n\nThe cat sat. The dog ran away.')
        self.assertEqual(self.after('replace|cat|fox'), self.TEXT.replace('cat', 'fox'))
        self.assertEqual(self.after('delete|text|away|'), self.TEXT.replace(' away', ''))
        self.assertTrue(self.after('title|My Trip').startswith('My Trip\n\nThe cat'))
        self.assertTrue(self.after('style|uppercase|title||').startswith('MY DAY\n'))

    def test_styles_select_the_right_words(self):
        self.after('style|bold|title||')
        self.assertEqual(self.styles, [('Bold', (0, 6))])
        with self.assertRaisesRegex(ValueError, 'can’t do underline'):
            self.after('style|underline|title||')

    def test_checklists(self):
        self.assertEqual(self.after('style|checklist|all||', text='milk\neggs', selection=(0, 9)), '☐ milk\n☐ eggs')
        self.assertEqual(self.after('menu|check', text='☐ milk\n☐ eggs', selection=(8, 8)), '☐ milk\n☑ eggs')
        self.assertEqual(self.after('menu|check_all', text='☐ milk\n☐ eggs'), '☑ milk\n☑ eggs')
        self.assertEqual(self.after('menu|delete_checked', text='☑ milk\n☐ eggs'), '☐ eggs')
        with self.assertRaisesRegex(ValueError, 'isn’t part of a checklist'):
            self.after('menu|check', text='milk')

    def test_stops_when_another_tab_is_showing(self):
        with self.notepad() as notes:
            note = notes.Notes(MagicMock())
            note.come_forward()
            note.open_text()
            self.tab[1] = (9, 9)
            with self.assertRaisesRegex(ValueError, 'changed meanwhile'):
                note.change(0, 6, '')
        self.assertEqual(self.box.value, self.TEXT)

    def test_edits_need_notepad_in_front(self):
        import win_notes
        with patch('win_notes.screens.start_thread'), patch('win_notes.is_notepad', return_value=False), self.assertRaisesRegex(ValueError, 'Click in your note'):
            win_notes.run(MagicMock(), 'delete|paragraph|last|1', 4)

    def test_clearing_waits_for_a_yes_and_the_same_text(self):
        with self.notepad() as notes:
            change = notes.prepare(MagicMock(), 'clear|', 9)
            self.assertEqual(self.box.value, self.TEXT)  # Nothing happens before the yes.
            with patch('desktop.sys.platform', 'win32'), self.assertRaisesRegex(ValueError, 'confirmed first'):
                Desktop({}).execute(change)
            self.box.value += ' More.'
            with self.assertRaisesRegex(ValueError, 'left it alone'):
                notes.apply(MagicMock(), change)
            self.box.value = self.TEXT
            notes.apply(MagicMock(), change)
            self.assertEqual(self.box.value, '')

    def test_a_deleted_note_goes_to_the_recycle_bin_first(self):
        with tempfile.TemporaryDirectory() as folder, self.notepad(title='My Day') as notes, patch('win_notes.close_tab') as close:
            desktop, binned = MagicMock(), []
            desktop.known_folder.return_value = Path(folder)
            change = notes.prepare(desktop, 'note|', 9)
            with patch('file_changes.shell_change', return_value=False), self.assertRaisesRegex(ValueError, 'left the note alone'):
                notes.apply(desktop, change)
            self.assertEqual(self.box.value, self.TEXT)  # It couldn't be kept, so it isn't deleted.

            def bin_it(path):
                binned.append(Path(path).read_text(encoding='utf-8'))
                Path(path).unlink()
                return True
            with patch('file_changes.shell_change', side_effect=bin_it):
                notes.apply(desktop, change)
            self.assertEqual((binned, self.box.value), ([self.TEXT], ''))
            close.assert_called_once()

    def test_a_saved_note_is_only_deleted_when_the_file_is_certain(self):
        with self.notepad() as notes, patch('win_notes.file_of', return_value=''), self.assertRaisesRegex(ValueError, 'delete file My Day.txt'):
            notes.prepare(MagicMock(), 'note|', 9)
        with tempfile.TemporaryDirectory() as folder:
            import win_notes
            path = Path(folder) / 'a.txt'
            path.write_text('hello', encoding='utf-8')
            with patch('win_notes.computer.search', return_value=[(9, str(path), False)]):
                self.assertEqual(win_notes.file_of(None, 'a.txt', 'hello'), str(path))
                self.assertEqual(win_notes.file_of(None, 'a.txt', 'other'), '')
            with patch('win_notes.computer.search', return_value=[(9, str(path), False)] * 2):
                self.assertEqual(win_notes.file_of(None, 'a.txt', 'hello'), '')


@WINDOWS
class SearchTests(unittest.TestCase):
    def found(self, said, last_app=''):
        import time
        import online
        from test_app_flow import fake_app
        app = fake_app()
        app.last_app, app.last_time = last_app, time.monotonic()
        with patch('app.sys.platform', 'win32'), patch('desktop.sys.platform', 'win32'), patch('win_apps.running', return_value=[]), patch('win_apps.browser_of', return_value=''):
            command, _ = app.in_context(fast_command(said), 7)
        return command, online.BROWSER

    def test_a_named_browser_is_used(self):
        for said in ['search whales on chrome', 'search for whales in chrome', 'search chrome for whales', 'search about whales on google chrome']:
            self.assertEqual(self.found(said), (Command('web_search', 'whales'), 'Google Chrome'), said)
        self.assertEqual(self.found('search whales in edge')[1], 'Microsoft Edge')

    def test_open_and_search_is_one_search_without_screen_control(self):
        from test_app_flow import fake_app
        for can, kind in [(False, 'control'), (True, 'offer_control')]:
            app = fake_app()
            app.can_control, app.events = lambda: can, queue.Queue()
            app.interpret('open chrome and search for whales', 7)
            event = app.events.get_nowait()
            self.assertEqual(event[0], kind)
            if not can:
                self.assertEqual(event[1][0], Command('search_here', 'whales in chrome'))

    def test_without_a_name_it_uses_the_browser(self):
        for last_app in ['', 'notes', 'calculator', 'chrome']:
            self.assertEqual(self.found('search for whales', last_app)[0], Command('web_search', 'whales'), last_app)
        self.assertEqual(self.found('search whales', 'edge')[1], 'Microsoft Edge')  # The one opened last.
        self.assertEqual(self.found('search whales', 'youtube')[0], Command('youtube_search', 'whales'))
        self.assertEqual(self.found('search for whales here')[0], Command('window_do', 'search|whales'))

    def test_other_words_are_left_alone(self):
        self.assertEqual(self.found('search google for chrome extensions')[0], Command('web_search', 'chrome extensions'))
        self.assertEqual(self.found('search life in the ocean')[0], Command('web_search', 'life in the ocean'))


@WINDOWS
class InAppTests(unittest.TestCase):
    def setUp(self):
        import in_app
        self.tasks = in_app
        self.apps = patch.object(in_app.computer.APPS, 'match', side_effect=lambda n: (4, n.title(), n) if n in ('canva', 'word', 'powerpoint', 'photoshop') else (0, '', ''))
        self.apps.start()
        self.addCleanup(self.apps.stop)

    def control(self, name, kind='button'):
        import win_window
        return win_window.Control(name, kind, (name,), MagicMock())

    def test_the_app_and_steps_are_understood(self):
        for said, meant in {
                'open canva and create a poster': ('canva', ['create a poster']),
                'open canva and create a poster and add a text box': ('canva', ['create a poster', 'add a text box']),
                'in word, make a new document about whales': ('word', ['make a new document about whales']),
                'make a presentation in powerpoint': ('powerpoint', ['make a presentation']),
                'create a poster in canva for my birthday': ('canva', ['create a poster for my birthday']),
                'open photoshop and create a poster': ('photoshop', ['create a poster'])}.items():
            self.assertEqual(self.tasks.parse(said), meant, said)

    def test_other_requests_are_left_alone(self):
        for said in ['open canva', 'open notepad and write a poem about rain', 'open youtube and play yellow', 'open chrome and search for whales',
                     'remind me to open canva and make a poster', 'make a checklist', 'create a list in my head', 'play music on spotify']:
            self.assertIsNone(self.tasks.parse(said), said)

    def test_an_app_that_is_not_installed_is_said_plainly(self):
        with patch.object(self.tasks.computer.APPS, 'match', return_value=(0, 'HP', 'x')), self.assertRaisesRegex(ValueError, 'couldn’t find an app called “photoshop”'):
            self.tasks.bring_up('photoshop')

    def test_create_presses_the_button_for_that_thing(self):
        shown = [self.control('Create new Flyer'), self.control('Create new Poster')]
        with patch('in_app.usable', return_value=shown), patch('in_app.ui.press') as press, patch('in_app.computer.program_of', return_value='canva'), \
                patch('in_app.computer.open_windows', return_value=[]), patch('in_app.wait_until', side_effect=lambda look, *_: look()):
            self.assertIn('new poster in Canva', self.tasks.create('Canva', 9, 'poster', '', None)[1])
        press.assert_called_once_with(9, shown[1])

    def test_a_missing_button_is_never_guessed(self):
        with patch('in_app.usable', return_value=[self.control('Share')]), patch('in_app.ui.press') as press, patch('in_app.ui.in_menus', return_value=None), \
                patch('in_app.wait_until', side_effect=lambda look, *_: look()), self.assertRaises(self.tasks.NotThere):
            self.tasks.do_step(Desktop({}), 'Canva', 9, 'click zebra', None)
        press.assert_not_called()

    def test_risky_steps_wait_and_hold_back_the_rest(self):
        done = []
        ask = mac_apps.Ask('Click Send?', '', lambda: done.append('sent'))
        with patch('in_app.screens.start_thread'), patch('in_app.time.sleep'), patch('in_app.do_step', side_effect=[(9, ask), (9, 'Clicked “Close”.')]) as step:
            result = self.tasks.run(None, 'canva', ['click send', 'click elements'], handle=9)
            self.assertIsInstance(result, mac_apps.Ask)
            self.assertEqual((done, step.call_count), ([], 1))
            result.do()
            self.assertEqual((done, step.call_count), (['sent'], 2))

    def test_a_named_app_never_falls_back_to_notepad(self):
        import win_notes  # noqa: F401  Loaded before anything is replaced.
        import win_screen
        live = win_screen.Live.__new__(win_screen.Live)
        live.desktop, live.stop, live.error, live.box = MagicMock(), threading.Event(), None, None
        with patch('win_screen.screens.start_thread'), patch('win_screen.wait_until', return_value=None), patch('win_notes.new_page') as notepad:
            live.open(7, 'window')
        notepad.assert_not_called()
        self.assertIn('place to write', str(live.error))

    def test_pages_of_hidden_tabs_are_ignored(self):
        import win_window
        item = lambda page: MagicMock(GetCachedPropertyValue=lambda _: (42, page, 1))
        with patch('win_window.window_class', return_value='Chrome_RenderWidgetHostHWND'), patch('win_window.is_inside', side_effect=lambda page, _: page == 5):
            self.assertEqual([win_window.hidden_page(item(page), 9, {}) for page in (5, 6, 9)], [False, True, False])

    def test_the_app_passes_it_on(self):
        from test_app_flow import fake_app
        app = fake_app()
        app.events, app.can_control, app.say = queue.Queue(), lambda: False, MagicMock()
        with patch('app.sys.platform', 'win32'), patch('in_app.run', return_value=self.tasks.Write('an essay about whales', 12)):
            app.interpret('open word and write an essay about whales', 7)
        events = [app.events.get_nowait() for _ in range(app.events.qsize())]
        self.assertIn(('control', (Command('write', 'compose|window||an essay about whales'), 12)), events)


def answers(*replies):
    """An AI on this laptop that gives these answers, one after another."""
    import json
    left = list(replies)
    return lambda *_: {'message': {'content': json.dumps(left.pop(0))}}


@WINDOWS
class DesignTests(unittest.TestCase):
    TEXTS = ['Projects in Biology and more!', 'Register here', 'www.reallygreatsite.com', 'Science', 'Fair', '20 Sep 2030']

    def plan(self, topic, reply, texts=None, name='Playful Science Fair Poster'):
        import canva_design
        return canva_design.plan(texts or self.TEXTS, name, 'poster', topic, answers(reply), 'local')

    def test_words_that_fit_stay_and_facts_are_never_made_up(self):
        new = self.plan('a science fair on friday', {'title': 'Big Science Fair', 'lines': ['Come and discover']})
        self.assertEqual(new, {'Projects in Biology and more!': 'Come and discover', 'www.reallygreatsite.com': 'Add your website', '20 Sep 2030': 'On Friday'})

    def test_a_date_in_pieces(self):
        new = self.plan('my birthday party on saturday', {'title': 'x', 'lines': ['Cake and games']}, ['You are invited to', 'BIRTHDAY', 'Party', '15', 'June', 'saturday', '09:00 am'], '1st Birthday Poster')
        self.assertEqual(new, {'15': '00', 'June': 'Month', 'saturday': 'Saturday', '09:00 am': 'Time'})

    def test_a_split_title_that_partly_fits_stays_whole(self):
        new = self.plan('saving water', {'title': 'x', 'lines': ['Every drop counts']}, ['save water save earth', 'Water', 'World', 'Day'], 'World Water Day Flyer')
        self.assertEqual(new, {'save water save earth': 'Every drop counts'})

    def test_a_title_in_pieces_and_invented_numbers(self):
        new = self.plan('my birthday', {'title': 'Birthday Party Time', 'lines': ['Starts at 7pm in 2022']})
        self.assertEqual((new['Science'], new['Fair']), ('Birthday', 'Party Time'))
        self.assertEqual(new['Projects in Biology and more!'], 'My birthday')
        self.assertEqual(new['20 Sep 2030'], 'Add the date')

    def test_a_text_is_only_replaced_in_canvas_own_editor(self):
        import canva_design
        page = canva_design.Page(9)
        for kind, value in [(canva_design.EDIT, 'Something else'), (canva_design.BUTTON, 'Science')]:
            with patch.object(page, 'press') as press, patch('canva_design.screens.automation') as service, patch('canva_design.ui.pattern', return_value=MagicMock(CurrentValue=value)), \
                    patch('canva_design.screens.put_text') as put:
                service().GetFocusedElement.return_value = MagicMock(CurrentControlType=kind)
                self.assertFalse(page.replace('Science', 'Birthday'))
                put.assert_not_called()
                press.assert_called_with('esc')

    def test_a_paid_design_is_left_for_a_free_one(self):
        import canva_design
        page = MagicMock(handle=9)
        with patch('canva_design.steady', side_effect=lambda _, tried: [card for card in [('Paid', 1), ('Free', 2)] if card[0] not in tried]), patch('canva_design.ui.activate') as activate, \
                patch('canva_design.offer_showing', side_effect=[True, False, False]), patch('canva_design.computer.bring_forward'), patch('canva_design.time.sleep'):
            self.assertEqual(canva_design.use_design(page, 'flyer', 'water', answers({'number': 1}, {'number': 1}), 'local', None), 'Free')
        self.assertEqual([call.args for call in page.press.call_args_list], [('esc',)])
        self.assertEqual([call.args for call in activate.call_args_list], [(1,), (2,)])

    def test_no_key_is_pressed_in_another_window(self):
        import canva_design
        page = canva_design.Page(9)
        page.front = lambda: 10
        with patch('canva_design.screens.mouse') as mouse, self.assertRaisesRegex(ValueError, 'switched windows'):
            page.press('tab')
        mouse.assert_not_called()


class LocalStepTests(unittest.TestCase):
    ASK = 'Task: {}\n\nSteps done:\n{}\n\n<screen>\nWindow in front: canva\n[1] text "Hi"\n[2] button "Filters"\n[4] text box "Search templates"\n</screen>\n\nWhat is the next step?'

    def step(self, task, done, *replies):
        from local_brain import Local
        return Local('local', answers(*replies))('', self.ASK.format(task, done), None)

    def test_it_only_picks_controls_that_are_showing(self):
        step = self.step('search templates for birthday', 'none yet', {'number': 1}, {'text': 'birthday'})
        self.assertEqual((step['action'], step['id'], step['text']), ('type', 4, 'birthday'))
        self.assertEqual(self.step('narrow it down', 'none yet', {'number': 1})['id'], 2)

    def test_a_control_the_task_names_needs_no_ai(self):
        self.assertEqual(self.step('make the filters', 'none yet')['id'], 2)

    def test_open_enter_and_finish(self):
        self.assertEqual(self.step('open calculator', 'none yet')['text'], 'calculator')
        self.assertEqual(self.step('search for cats', '1. type “cats” in text box “Search templates”')['text'], 'enter')
        self.assertEqual(self.step('filter them', '1. click button “Filters”', {'number': 2})['action'], 'done')

    def test_cloud_models_are_refused(self):
        from local_brain import Local
        with self.assertRaises(ValueError):
            Local('big-cloud', None)


@WINDOWS
class WindowTests(unittest.TestCase):
    def setUp(self):
        import win_window
        self.ui = win_window
        self.save, self.send = win_window.Control('Save draft', 'button', (1,)), win_window.Control('Send', 'button', (2,))

    def careful(self, choice, **kwargs):
        with patch('win_window.press', return_value='Clicked.') as press, patch('win_window.computer.window_in_front', return_value=(9, 'Mail', 'mail')):
            result = self.ui.careful(9, choice, **kwargs)
            return result, press.called

    def test_risky_buttons_wait_for_a_yes(self):
        self.assertEqual(self.careful(self.save), ('Clicked.', True))
        for name in ['Send', 'Delete', 'Buy now', 'Close', 'Exit']:
            result, pressed = self.careful(self.ui.Control(name, 'button', (2,)))
            self.assertIsInstance(result, mac_apps.Ask, name)
            self.assertFalse(pressed, name)
        self.assertIsInstance(self.careful(self.save, ask=True)[0], mac_apps.Ask)

    def test_presses_only_the_same_control(self):
        element = MagicMock(CurrentIsEnabled=True)
        found = [self.ui.Control('Send', 'button', (3,), element)]  # Same name, but another control took its place.
        with patch('win_window.screens.start_thread'), patch('win_window.computer.bring_forward'), patch('win_window.controls', return_value=found), \
                patch('win_window.activate') as activate, self.assertRaisesRegex(ValueError, 'didn’t click anything'):
            self.ui.press(9, self.send)
        activate.assert_not_called()

    def test_private_apps_are_off_limits(self):
        for app in ['1password', 'keepass', 'windowsterminal']:
            with patch('win_window.computer.window_in_front', return_value=(9, 'x', app)), patch('win_window.computer.program_of', return_value=app), self.assertRaises(ValueError, msg=app):
                self.ui.allowed(9)

    def test_the_ai_only_picks_and_always_asks(self):
        reply = lambda number: lambda *_: {'message': {'content': '{"number": %d}' % number}}
        with patch('win_window.screens.start_thread'), patch('win_window.allowed', return_value=(9, 'Mail', 'mail')), patch('win_window.controls', return_value=[self.save, self.send]), \
                patch('win_window.press') as press, patch('win_window.computer.window_in_front', return_value=(9, 'Mail', 'mail')):
            self.assertIsInstance(self.ui.choose('keep this for later', 9, 'local', reply(1)), mac_apps.Ask)
            self.assertIsNone(self.ui.choose('keep this for later', 9, 'local', reply(0)))
            self.assertIsNone(self.ui.choose('keep this for later', 9, 'big-cloud', reply(1)))
            press.assert_not_called()


@WINDOWS
class SoundTests(unittest.TestCase):
    def test_pause_finds_the_right_player(self):
        import win_apps
        items = [{'app': 'Chrome', 'status': 'Playing', 'title': 'Whales', 'artist': '', 'kind': 'browser'}, {'app': 'Spotify.exe', 'status': 'Playing', 'title': 'Yellow', 'artist': '', 'kind': 'Spotify'}]
        self.assertEqual([i['app'] for i in win_apps.meant('YouTube', items)], ['Chrome'])
        self.assertEqual([i['app'] for i in win_apps.meant('Spotify', items)], ['Spotify.exe'])
        self.assertEqual(len(win_apps.meant('', items)), 2)

    def test_your_own_songs_come_before_youtube(self):
        import win_apps
        desktop = Desktop({'allow_youtube': True})
        with patch('desktop.run_online', return_value='Opened YouTube search results.') as online, patch('win_apps.play_music', return_value='Playing Yellow.') as play:
            self.assertEqual(desktop.execute(Command('play_song', 'yellow')), 'Playing Yellow.')
            online.assert_not_called()
            play.side_effect = win_apps.NotInLibrary('yellow')
            self.assertIn('YouTube', desktop.execute(Command('play_song', 'yellow')))
            online.assert_called_once()
            desktop.config['allow_spotify'] = True  # With the Spotify app, a song plays there.
            with patch('win_apps.has_spotify', return_value=True), patch('win_apps.spotify_play', return_value='Playing Yellow on Spotify.'):
                self.assertEqual(desktop.execute(Command('play_song', 'yellow')), 'Playing Yellow on Spotify.')
            online.assert_called_once()

    OLD = [("I'm Fine", 'Song • BTS', 1), ('SWIM', 'Song • BTS', 2)]
    NEW = [('Dynamite', 'Song • BTS', 3), ('Butter', 'Song • BTS', 4)]

    def test_old_spotify_results_are_never_played(self):
        import itertools
        import win_apps
        clock = itertools.count(0, 0.2)
        before = [result[:2] for result in self.OLD]
        pages = lambda *found: MagicMock(side_effect=itertools.chain(found, itertools.repeat(found[-1])))
        with patch('win_apps.time.sleep'), patch('win_apps.time.monotonic', side_effect=lambda: next(clock)):
            self.assertEqual(win_apps.settled(pages(self.OLD, self.OLD, self.OLD, [], self.NEW), 'dynamite by BTS', before), self.NEW)
            self.assertEqual(win_apps.settled(pages(self.OLD), 'yellow coldplay', before), [])  # Nothing new came.
            self.assertEqual(win_apps.settled(pages(self.OLD), 'swim by BTS', before), self.OLD)  # It was there already.

    def test_the_best_result_is_picked(self):
        import win_apps
        self.assertEqual(win_apps.pick('swim by BTS', self.OLD)[0], 'SWIM')
        self.assertEqual(win_apps.pick("I'm flying by BTS", self.OLD)[0], "I'm Fine")  # Misheard: Spotify's first choice.
        self.assertIsNone(win_apps.pick('yellow', []))

    def test_volume_takes_a_number(self):
        with patch('win_sound.volume', return_value='ok') as volume:
            Desktop({}).execute(Command('set_volume', '50'))
            volume.assert_called_once_with('set_volume', 50)


@WINDOWS
class VoiceTests(unittest.TestCase):
    def test_a_mac_or_unknown_voice_falls_back(self):
        import talk
        with patch('win_voice.start_saying') as saying, patch('talk.sarvam_voice.key', return_value=''):
            talk.start_saying('Hi', {'voice_name': 'sarvam:priya'})
            saying.assert_called_once()

    def test_labels(self):
        import talk
        self.assertIn('Zira', talk.label('Zira'))
        self.assertIn('Zira', talk.label('Samantha'))


@WINDOWS
class LiveTests(unittest.TestCase):
    def live(self, box):
        import win_screen
        live = win_screen.Live.__new__(win_screen.Live)
        live.box, live.start, live.selected, live.written, live.expected, live.interrupted = box, 0, 0, '', box.length(), False
        live.stop = threading.Event()
        return live

    def test_stops_when_the_words_are_no_longer_where_they_were_put(self):
        box = FakeBox('')
        live = self.live(box)
        live.written, live.expected = 'Hello', 5
        box.value = 'Other'  # The same length, but another tab.
        self.assertFalse(live.put('Hello', 'Hello there'))
        self.assertTrue(live.interrupted)
        self.assertEqual(box.value, 'Other')


@WINDOWS
class CapsuleTests(unittest.TestCase):
    def test_sizes_match_the_mac(self):
        import win_pill
        self.assertEqual(win_pill.capsule_size('waiting', 300, False), win_pill.SMALL)
        self.assertEqual(win_pill.capsule_size('done', 10, False)[0], 220)
        self.assertEqual(win_pill.capsule_size('speaking', 2000, True)[0], win_pill.WIDEST)

    def test_every_state_can_be_drawn(self):
        import time
        import win_pill
        pill = win_pill.Pill.__new__(win_pill.Pill)
        pill.root, pill.layer, pill.scale, pill.roam = MagicMock(), MagicMock(), 1.25, True
        pill.wide, pill.tall = round(win_pill.PANEL_W * 1.25), round(win_pill.PANEL_H * 1.25)
        pill.kept, pill.at, pill.nudge, pill.shown, pill.mode, pill.size = (None, None, None), None, 0, None, '', win_pill.SMALL
        pill.since = pill.flashed = 0.0
        pill.was, pill.bars, pill.still = (win_pill.SMALL, win_pill.LOOKS['loading']), [6.0] * 7, True
        pill.route = (500, 500, 0, 0)
        for mode in win_pill.LOOKS:
            pill.show(mode, 'A title', 'and more')
            picture = pill.picture(pill.moment(time.monotonic() + 1))
            self.assertEqual(picture.shape, (pill.tall, pill.wide, 4), mode)
            self.assertLess(float(picture[0].max()), 0.02, mode)  # Nothing is cut off at the edge.
            middle = round((win_pill.GLOW + pill.size[1] / 2) * 1.25)
            self.assertGreater(float(picture[middle, pill.wide // 2, 3]), 0.9, mode)

    def test_the_light_stays_soft_at_its_inner_edge(self):
        import win_wake
        with patch('win_wake.Layer'):
            screen = win_wake.Screen(None, (0, 0, 640, 400), ((300, 8), (96, 38)), 1.0)
        for now in (0.5, 1.8, 3.6):
            strips = screen.pictures(now, False)
            self.assertEqual([p.shape for p, _, _ in strips], [(400, 64, 4), (400, 64, 4), (64, 640, 4), (64, 640, 4)])
            self.assertLess(strips[0][0][:, -1].max(), 12)


if __name__ == '__main__':
    unittest.main()
