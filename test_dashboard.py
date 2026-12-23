"""Checks for the dashboard's wording and voice meter. No window, microphone or sound."""
import threading
import time
import unittest
from unittest.mock import patch
import sys
from dashboard import action_question, plain_error, pill_only, Dashboard
from desktop import Command, CONFIRM_ACTIONS
from theme import meter_height
from voice import Voice


class WordingTests(unittest.TestCase):
    def test_ollama_connection_error_says_what_to_do(self):
        text = plain_error('URLError: <urlopen error [WinError 10061] refused>')
        self.assertIn('Open Ollama', text)
        self.assertNotIn('WinError', text)

    def test_error_type_is_hidden_but_message_is_kept(self):
        self.assertEqual(plain_error('ValueError: Say show grid first.'), 'Say show grid first.')
        self.assertEqual(plain_error('Done: copy'), 'Done: copy')

    def test_every_risky_action_has_its_own_question(self):
        questions = {action_question(Command(name), 'Notepad')[0] for name in CONFIRM_ACTIONS}
        self.assertEqual(len(questions), len(CONFIRM_ACTIONS))
        self.assertEqual(action_question(Command('close_window'), 'Notepad'), ('Close this window?', 'Notepad'))
        self.assertIn('Save your work', action_question(Command('shutdown'), '')[1])

    def test_long_phrases_fold_without_losing_words(self):
        phrase = 'Play relaxing piano music on YouTube'
        self.assertEqual(Dashboard.fold(phrase).replace('\n', ' '), phrase)
        self.assertEqual(Dashboard.fold('Copy'), 'Copy')


class MeterTests(unittest.TestCase):
    def test_height_stays_in_range_and_rises_with_loudness(self):
        heights = [meter_height(level) for level in [0, 0.001, 0.012, 0.1, 1, 5]]
        self.assertEqual(heights, sorted(heights))
        self.assertEqual((heights[0], heights[-1]), (0.0, 1.0))

    def test_level_returns_to_zero_when_recording_fails(self):
        voice = Voice({}, threading.Lock())
        def fail(*args):
            voice.level = 0.5
            raise RuntimeError('Microphone unplugged')
        with patch.object(voice, '_record', side_effect=fail), self.assertRaises(RuntimeError):
            voice.record(threading.Event())
        self.assertEqual(voice.level, 0.0)


class PillTests(unittest.TestCase):
    def look(self, outcome=None, **state):
        from types import SimpleNamespace
        from dashboard import Dashboard
        board = Dashboard.__new__(Dashboard)
        values = dict(voice_stop=threading.Event(), pending_action=None, awake=False, writing=False, busy=False, speaking=threading.Event(),
                      voice=SimpleNamespace(model=1), config={}, offer='', offer_time=0) | state
        board.app, board.outcome = SimpleNamespace(**values), outcome
        board.last_heard, board.ask_title = SimpleNamespace(get=lambda: 'open notes'), SimpleNamespace(get=lambda: 'Delete the note?')
        return board.pill_state()

    def test_pill_says_what_is_happening(self):
        off = threading.Event()
        off.set()
        now = time.monotonic()
        for state, look in [({}, 'waiting'), ({'awake': True}, 'awake'), ({'busy': True}, 'working'), ({'writing': True, 'busy': True}, 'working'),
                            ({'pending_action': (1,)}, 'asking'), ({'voice_stop': off}, 'off'), ({'outcome': ('error', 'No', now)}, 'error'),
                            ({'outcome': ('done', 'Yes', now - 60)}, 'waiting')]:
            self.assertEqual(self.look(**state)[0], look, state)
        self.assertEqual(self.look(busy=True)[1], 'Open notes')

    def test_a_suggestion_waiting_for_yes_is_asking(self):
        self.assertEqual(self.look(offer='Open Notes?', offer_words='Shall I open Notes?', offer_time=time.monotonic())[:2], ('asking', 'Shall I open Notes?'))

    def test_opens_as_just_the_capsule(self):
        with patch('dashboard.CAPSULE', True):
            self.assertTrue(pill_only({}))
            self.assertFalse(pill_only({'pill_only': False}))
            self.assertFalse(pill_only({'show_pill': False}))  # Never hide the window with nothing else on screen.
        with patch('dashboard.CAPSULE', False):
            self.assertFalse(pill_only({}))


@unittest.skipUnless(sys.platform == 'darwin', 'The capsule is drawn with macOS libraries.')
class CapsuleTests(unittest.TestCase):
    def test_sizes(self):
        import mac_pill
        self.assertEqual(mac_pill.capsule_size('waiting', 300, False), (mac_pill.SMALL_W, mac_pill.SMALL_H))
        self.assertEqual(mac_pill.capsule_size('done', 10, False)[0], 220)  # Never too small to read.
        self.assertEqual(mac_pill.capsule_size('speaking', 2000, True)[0], mac_pill.WIDEST)  # Never wider than the panel.
        self.assertGreater(mac_pill.capsule_size('awake', 100, True)[1], mac_pill.capsule_size('working', 100, False)[1])

    def test_every_state_has_a_look_and_eyes(self):
        import mac_pill
        for mode in ['off', 'loading', 'waiting', 'awake', 'working', 'speaking', 'asking', 'done', 'error']:
            self.assertIn(mode, mac_pill.LOOKS)
            width, height, filled, _ = mac_pill.eye_shape(mode, 0)
            self.assertTrue(width > 0 and height > 0)
        self.assertFalse(mac_pill.eye_shape('done', 0)[2])  # Happy arches are lines, not filled.


if __name__ == '__main__':
    unittest.main()
