"""Headless event-flow checks; no GUI window, microphone, or OS input is created."""
import queue
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
from app import Assistant
from desktop import Command


def fake_app():
    app = Assistant.__new__(Assistant)
    app.action_cancel = threading.Event()
    app.pending = None
    app.pending_action = None
    app.agent = None
    app.draft = ''
    app.writing = False
    app.offer, app.offer_time, app.offered, app.last_value = '', 0, [], ''
    app.expecting, app.expected_at, app.chatting, app.awake_since = '', 0, None, 0
    app.saying, app.saying_process, app.spoken, app.spoke_at, app.history, app.last_result = '', None, '', -99, [], ''
    app.last_app, app.last_command, app.last_said, app.last_time = '', '', '', 0
    app.dashboard = MagicMock()
    app.preview = MagicMock()
    app.confirm = MagicMock()
    app.say = MagicMock()
    app.report = MagicMock()
    app.finish = MagicMock()
    app.desktop = MagicMock()
    app.desktop.title.return_value = 'Notepad'
    app.hide_grid = MagicMock()
    app.execute_control = MagicMock()
    app.grid_window = None
    app.config, app.invited = {}, []
    app.summoned, app.awake = False, False
    return app


class SearchHereTests(unittest.TestCase):
    def test_a_plain_search_is_not_sent_anywhere_yet(self):
        from desktop import fast_command
        self.assertEqual(fast_command('search AI Ready school'), Command('search_here', 'AI Ready school'))
        self.assertEqual(fast_command('look up the weather in Pune.'), Command('search_here', 'the weather in Pune'))
        self.assertEqual(fast_command('search Google for whales'), Command('web_search', 'whales'))

    def test_browser_names(self):
        from app import browser_named
        for said, browser in [('chrome', 'Google Chrome'), ('google chrome', 'Google Chrome'), ('chrome browser', 'Google Chrome'),
                              ('edge', 'Microsoft Edge'), ('brave', 'Brave Browser'), ('zen', 'Zen'), ('notes', ''), ('', '')]:
            self.assertEqual(browser_named(said), browser, said)

    def where(self, last_app, platform='darwin'):
        import online
        app = fake_app()
        app.last_app, app.last_time = last_app, time.monotonic()
        online.BROWSER = 'Zen'  # The default browser, which the search must not fall back to.
        with patch('app.sys.platform', platform), patch('app.mac_apps.running', return_value=[]), \
             patch('app.mac_window.mac.app_name', return_value='Preview'):
            command, target = app.in_context(Command('search_here', 'AI Ready school'), 7)
        return command, target, online.BROWSER

    def test_searches_in_the_app_opened_last(self):
        self.assertEqual(self.where('chrome'), (Command('web_search', 'AI Ready school'), 7, 'Google Chrome'))
        self.assertEqual(self.where('youtube')[0], Command('youtube_search', 'AI Ready school'))
        self.assertEqual(self.where('spotify')[0], Command('spotify_search', 'AI Ready school'))
        self.assertEqual(self.where('notes')[0], Command('note_edit', 'search|AI Ready school'))
        self.assertEqual(self.where('preview')[:2], (Command('window_do', 'search|AI Ready school'), 7))  # Its own search box.
        self.assertEqual(self.where('chrome', 'win32')[0], Command('web_search', 'AI Ready school'))
        self.assertEqual(self.where('notepad', 'win32')[0], Command('web_search', 'AI Ready school'))

    def test_ai_guess_of_where_to_search_is_not_trusted(self):
        from app import understood
        self.assertEqual(understood('search youtube for AI Ready school', 'search AI Ready school'), Command('search_here', 'AI Ready school'))
        self.assertEqual(understood('search youtube for AI Ready school', 'find AI Ready school on youtube'), Command('youtube_search', 'AI Ready school'))


class PowerTests(unittest.TestCase):
    def test_shut_down_asks_first_and_offers_lock(self):
        app = fake_app()
        with patch('app.sys.platform', 'darwin'):
            app.handle_control(Command('shutdown'), 0)
        self.assertEqual(app.pending_action[0], Command('shutdown'))
        app.execute_control.assert_not_called()
        self.assertIn('say lock to just lock it', app.say.call_args[0][0])

    def test_lock_as_the_answer_locks_at_once(self):
        app = fake_app()
        app.pending_action = (Command('shutdown'), 0, time.monotonic() + 45)
        app.handle_control(Command('lock'), 0)
        self.assertIsNone(app.pending_action)
        app.execute_control.assert_called_once_with(Command('lock'), 0, confirmed=True)

    def test_lock_on_its_own_still_asks(self):
        app = fake_app()
        app.handle_control(Command('lock'), 0)
        self.assertEqual(app.pending_action[0], Command('lock'))
        app.execute_control.assert_not_called()


class FlowTests(unittest.TestCase):
    def test_click_on_capsule_listens_only_while_hands_free(self):
        app = fake_app()
        app.voice_stop, app.hush = threading.Event(), MagicMock()
        app.voice_stop.set()
        app.summon()
        self.assertFalse(app.awake)
        app.voice_stop.clear()
        app.summon()
        self.assertTrue(app.awake and app.summoned)

    def test_close_is_staged_and_confirmation_consumed_once(self):
        app = fake_app()
        app.handle_control(Command('close_window'), 123)
        app.execute_control.assert_not_called()
        self.assertEqual(app.pending_action[:2], (Command('close_window'), 123))
        app.handle_control(Command('confirm_action'), 123)
        app.execute_control.assert_called_once_with(Command('close_window'), 123, confirmed=True)
        self.assertIsNone(app.pending_action)
        app.handle_control(Command('confirm_action'), 123)
        self.assertEqual(app.execute_control.call_count, 1)

    def test_expired_confirmation_does_not_execute(self):
        app = fake_app()
        app.pending_action = (Command('shutdown'), 123, time.monotonic() - 1)
        app.handle_control(Command('confirm_action'), 123)
        app.execute_control.assert_not_called()

    def test_cancel_discards_pending_task_and_action(self):
        app = fake_app()
        app.pending = ('task', object())
        app.pending_action = (Command('close_window'), 123, time.monotonic() + 45)
        app.handle_control(Command('cancel_action'), 123)
        self.assertIsNone(app.pending)
        self.assertIsNone(app.pending_action)

    def test_voice_save_uses_existing_pending_reminder(self):
        app = fake_app()
        app.pending = ('task', object())
        app.save_task = MagicMock()
        app.handle_control(Command('save_reminder'), 123)
        app.save_task.assert_called_once()
        app.finish.assert_called_once()

    def test_stopped_request_does_not_execute_delayed_model_output(self):
        app = fake_app()
        app.action_cancel.set()
        app.handle_control(Command('enter'), 123)
        app.execute_control.assert_not_called()
        app.finish.assert_called_once()


    def test_stop_listening_does_not_stop_a_text_being_written(self):
        app = fake_app()
        app.voice_stop, app.cycle_done, app.busy = threading.Event(), threading.Event(), True
        app.handsfree, app.set_busy, app.status, app.writing = MagicMock(), MagicMock(), MagicMock(), True
        app.stop_microphone()
        self.assertTrue(app.voice_stop.is_set())
        self.assertFalse(app.action_cancel.is_set())
        app.writing = False
        app.stop_microphone()
        self.assertTrue(app.action_cancel.is_set())

    def run_handsfree(self, utterances):
        """Run the real loop on made-up recordings: (seconds of audio or None, words heard)."""
        app = fake_app()
        app.stop, app.voice_stop, app.cycle_done = threading.Event(), threading.Event(), MagicMock()
        app.speaking, app.speech, app.events = threading.Event(), queue.Queue(), queue.Queue()
        app.busy, app.awake, app.config = False, False, {}
        app.target = lambda: 123
        app.voice = MagicMock()
        steps, checked = list(utterances) + [(1, None)], []  # The last one ends the loop.
        waiting = iter(enumerate(steps))
        def record(stop_event, **options):
            number, step = next(waiting, (None, None))
            if step is None:
                stop_event.wait(5)
                return None
            return None if step[0] is None else [float(number)] * int(step[0] * 16000)
        def transcribe(audio):
            words = steps[int(audio[0])][1]
            if words is None:
                app.voice_stop.set()
                return ''
            checked.append(len(audio) / 16000)
            return words
        app.voice.record.side_effect, app.voice.transcribe.side_effect = record, transcribe
        app.handsfree_loop(app.voice_stop)
        events = [app.events.get_nowait() for _ in range(app.events.qsize())]
        return [(kind, value[0] if kind == 'heard' else None) for kind, value in events
                if kind in ['heard', 'awake', 'asleep', 'voice_error']], checked

    def test_other_speech_is_dropped(self):
        events, checked = self.run_handsfree([(9, 'and then we went to the shop'), (4, 'open Notepad')])
        self.assertEqual(events, [])

    def test_wake_phrase_and_command_in_one_breath(self):
        events, checked = self.run_handsfree([(4, 'Assistant, open Notepad')])
        self.assertEqual(events, [('heard', 'open Notepad')])
        self.assertEqual(checked, [4])

    def test_wake_phrase_then_pause_takes_only_the_next_words(self):
        events, _ = self.run_handsfree([(1, 'Assistant.'), (1, 'copy'), (1, 'paste')])
        self.assertEqual(events, [('awake', None), ('heard', 'copy')])

    def test_goes_back_to_waiting_when_no_command_follows(self):
        events, _ = self.run_handsfree([(1, 'Assistant.'), (None, ''), (1, 'open Notepad')])
        self.assertEqual(events, [('awake', None), ('asleep', None)])

    def test_wake_phrase_after_other_talk(self):
        events, _ = self.run_handsfree([(9, 'so I told him yes assistant open notes'), (4, 'she said my assistant opened it'), (3, 'the assistant, open notes')])
        self.assertEqual(events, [('heard', 'open notes')])

    def test_an_essay_after_open_notes_goes_into_notes(self):
        app = fake_app()
        with patch('app.sys.platform', 'darwin'), patch('mac_screen.running', return_value=7):
            app.in_context(Command('open_app', 'notes'), 1)
            self.assertEqual(app.in_context(Command('write', 'compose|||an essay on AI'), 1), (Command('write', 'compose|notes||an essay on AI'), 1))
            self.assertEqual(app.in_context(Command('note_edit', 'delete|paragraph|last|1'), 1)[1], 7)
            app.in_context(Command('note_edit', 'quit'), 1)
            self.assertEqual(app.in_context(Command('write', 'compose|||a poem'), 1)[1], 1)

    def test_misheard_words(self):
        from app import corrected
        for said, meant in {'Right an essay on AI': 'write an essay on AI', 'Write essay on A.I.': 'write an essay on AI', 'write an essay on I.': 'write an essay on AI',
                            'Open nodes.': 'Open notes', 'open note': 'open notes', 'turn right': 'turn right', 'open Chrome': 'open Chrome'}.items():
            self.assertEqual(corrected(said), meant)
        self.assertEqual(corrected('close it', 'notes'), 'close notes')

    def test_a_yes_that_may_be_its_own_voice_is_not_taken(self):
        with patch('app.sys.platform', 'darwin'):
            app = fake_app()
            app.config, app.speech, app.speaking, app.events, app.busy = {}, queue.Queue(), threading.Event(), queue.Queue(), False
            app.stop, app.cycle_done, app.awake, stop = threading.Event(), threading.Event(), False, threading.Event()
            app.cycle_done.set()
            app.target, app.voice, app.spoken = lambda: 1, MagicMock(), 'Delete the note? Say my name, then yes or no.'
            said = iter(['Assistant.', 'yes', None])
            app.spoke_at = time.monotonic() + 60
            app.voice.record.side_effect = lambda s, **options: [0.0] * 16000
            def words(audio, examples=True):
                word = next(said)
                if word is None:
                    stop.set()
                return word or ''
            app.voice.transcribe.side_effect = words
            app.handsfree_loop(stop)
            kinds = [app.events.get_nowait()[0] for _ in range(app.events.qsize())]
            self.assertIn('awake', kinds)
            self.assertNotIn('heard', kinds)

    def test_after_a_question_a_plain_yes_answers_it(self):
        with patch('app.sys.platform', 'darwin'), patch('app.talk.start_saying') as saying:
            saying.return_value.poll.return_value = 0
            app = fake_app()
            app.config, app.stop, app.voice_stop, app.speaking, app.awake = {}, threading.Event(), threading.Event(), threading.Event(), False
            app.pending_action = (Command('shutdown'), 0, time.monotonic() + 45)
            question = app.asking('Your apps can still ask you to save. Shall I shut down your Mac?')
            self.assertNotIn('my name', question)
            app.speak_here(question)
            self.assertTrue(app.awake)  # So “yes” needs no name.
            self.assertEqual(app.asking('Close Notes.'), 'Close Notes. Should I go ahead?')
            app.pending_action, app.awake = None, False
            app.speak_here('Notes is open.')
            self.assertFalse(app.awake)

    def test_a_song_goes_to_the_app_opened_last(self):
        app = fake_app()
        for opened, song in [(Command('open_youtube'), 'youtube_play'), (Command('open_item', 'Apple Music'), 'play_song'), (Command('open_spotify'), 'spotify_play'),
                             (Command('open_item', 'Zen'), 'youtube_play'), (Command('open_item', 'Calculator'), 'play_song')]:
            app.in_context(opened, 0)
            self.assertEqual(app.in_context(Command('play_song', 'Believer'), 0)[0].name, song, opened)

    def test_play_a_song_asks_which(self):
        from desktop import fast_command
        self.assertEqual(fast_command('play Believer by Imagine Dragons'), Command('play_song', 'Believer by Imagine Dragons'))
        for said in ['play pause', 'play it', 'play music']:
            self.assertNotEqual(getattr(fast_command(said), 'name', ''), 'youtube_play', said)
        app = fake_app()
        app.config, app.events, app.interpret, app.begin = {}, queue.Queue(), MagicMock(), MagicMock()
        app.desktop.title.return_value = 'Zen'
        app.process_text('play a song', 0)
        self.assertEqual(app.expecting, 'ask:song')
        app.expected_at = time.monotonic()
        app.process_text('Believer', 0)
        app.interpret.assert_called_once_with('play Believer', 0)

    def test_yes_and_no_answer_the_question(self):
        app = fake_app()
        app.config, app.pending_action, app.handle_control = {}, ('x', 1, 0), MagicMock()
        app.process_text('Yes, please.', 1)
        self.assertEqual(app.handle_control.call_args[0][0].name, 'confirm_action')
        app.process_text('No.', 1)
        self.assertEqual(app.handle_control.call_args[0][0].name, 'cancel_action')

    def test_yes_does_what_was_suggested(self):
        with patch('app.sys.platform', 'darwin'):
            app = fake_app()
            app.config, app.events, app.interpret, app.begin = {}, queue.Queue(), MagicMock(), MagicMock()
            app.suggest([('Would you like me to read it to you?', 'read the note')])
            app.say.assert_called_with('Would you like me to read it to you?')
            app.process_text('Yes, please.', 1)
            time.sleep(0.1)
            self.assertEqual(app.interpret.call_args[0][0], 'read the note')
            app.suggest([('Shall I close Notes?', 'close notes')])
            app.interpret.reset_mock()
            app.process_text('No.', 1)
            app.process_text('copy', 1)
            time.sleep(0.1)
            self.assertEqual(app.interpret.call_args[0][0], 'copy')
            self.assertEqual(app.offer, '')

    def test_it_asks_what_to_write_and_uses_the_answer(self):
        with patch('app.sys.platform', 'darwin'):
            app = fake_app()
            app.config, app.events, app.interpret, app.begin = {}, queue.Queue(), MagicMock(), MagicMock()
            for answer, command in [('Climate change.', 'write an essay on Climate change'), ('a poem about rain', 'write a poem about rain'), ('open Chrome', 'open Chrome')]:
                app.offered = []
                app.suggest([('Are you planning to write something?', 'ask:write')])
                app.process_text('Yes.', 1)
                app.say.assert_called_with('Great! What should it be about?')
                app.interpret.assert_not_called()
                app.expected_at = time.monotonic()
                app.process_text(answer, 1)
                time.sleep(0.1)
                self.assertEqual(app.interpret.call_args[0][0], command)
                app.interpret.reset_mock()
            app.offered = []
            app.suggest([('Are you planning to write something?', 'ask:write')])
            app.process_text('Yes, about climate change.', 1)
            time.sleep(0.1)
            self.assertEqual(app.interpret.call_args[0][0], 'write an essay on climate change')

    def test_a_cough_does_not_end_the_wait_for_a_command(self):
        events, _ = self.run_handsfree([(1, 'Assistant.'), (1, ''), (1, 'copy')])
        self.assertEqual(events, [('awake', None), ('heard', 'copy')])

    def test_only_stop_gets_through_while_writing(self):
        app = fake_app()
        app.events, app.cycle_done, app.agent, app.busy, app.writing = queue.Queue(), threading.Event(), None, True, True
        app.config = {}
        app.take_command('open Chrome', 1, threading.Event())
        self.assertEqual(app.events.get_nowait()[0], 'status')
        app.take_command('Stop.', 1, threading.Event())
        self.assertEqual(app.events.get_nowait(), ('stop_work', None))
        app.take_command('stop listening', 1, threading.Event())
        self.assertEqual(app.events.get_nowait()[0], 'stop_listening')

    def test_a_command_waits_for_the_one_before(self):
        app = fake_app()
        app.events, app.cycle_done, app.agent, app.busy, app.writing = queue.Queue(), threading.Event(), None, True, False
        stop = threading.Event()
        thread = threading.Thread(target=app.take_command, args=('copy', 1, stop))
        thread.start()
        thread.join(0.3)
        self.assertTrue(thread.is_alive() and app.events.empty())
        app.busy = False
        app.cycle_done.set()
        thread.join(2)
        self.assertEqual(app.events.get_nowait()[0], 'heard')


if __name__ == '__main__':
    unittest.main()
