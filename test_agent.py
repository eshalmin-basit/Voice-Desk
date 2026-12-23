"""Screen control checks. Nothing here moves the mouse, types, or contacts Claude."""
import json
import queue
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
import agent
import claude_online
from agent import Agent, Refused, Step, check, needs_yes, unexpected_site
from app import StepQuestion
from desktop import CONTROL, Command, fast_command
from screen import Element, Screen
from test_app_flow import fake_app


def page(app='chrome', *elements):
    return Screen(7, 'A page', app, list(elements))


def item(number, kind, name, **more):
    return Element(number, kind, name, (100, 100 * number, 200, 100 * number + 20), **more)


def choose(action, number=0, text=''):
    return {'note': '', 'action': action, 'id': number, 'text': text}


class CheckTests(unittest.TestCase):
    def test_only_listed_controls_and_known_keys(self):
        view = page('chrome', item(1, 'button', 'Next'))
        self.assertEqual(check(choose('click', 1), view).element.name, 'Next')
        for bad in [choose('click', 9), choose('press', 0, 'win+r'), choose('press', 0, 'alt+f4'), choose('run', 0, 'cmd'), choose('type', 1, 'hello')]:
            with self.subTest(bad=bad), self.assertRaises(Refused):
                check(bad, view)

    def test_passwords_are_never_typed(self):
        view = page('chrome', item(1, 'text box', 'Password', password=True, editable=True, focused=True))
        for number in (0, 1):
            with self.assertRaises(Refused):
                check(choose('type', number, 'secret'), view)
        self.assertNotIn('secret', item(1, 'text box', 'Password', value='secret', password=True).line())

    def test_risky_steps_wait_for_a_yes(self):
        box = item(2, 'text box', 'Message', editable=True, focused=True)
        for name in ['Send', 'Buy now', 'Delete', 'Sign in', 'Accept all', 'Close tab']:
            self.assertTrue(needs_yes(Step('click', item(1, 'button', name)), page()), name)
        self.assertTrue(needs_yes(Step('press', text='enter'), page('whatsapp', box)))
        self.assertFalse(needs_yes(Step('click', item(1, 'button', 'Next page')), page()))
        search = item(1, 'text box', 'Search', editable=True, focused=True)
        self.assertFalse(needs_yes(Step('press', text='enter'), page('chrome', search)))
        self.assertFalse(needs_yes(Step('press', text='enter'), page('notepad', box)))

    def test_enter_where_programs_can_start_waits_for_a_yes(self):
        bar = item(1, 'text box', 'Address', editable=True, focused=True)
        self.assertTrue(needs_yes(Step('press', text='enter'), page('file explorer', bar)))

    def test_sites_the_owner_never_mentioned_wait_for_a_yes(self):
        for site in ['evil.com', 'google.evil.com', 'evil.co.uk', 'x.com', '10.0.0.1']:
            self.assertTrue(unexpected_site(site, 'compose an email to Sam'), site)
        self.assertFalse(unexpected_site('www.wikipedia.org', 'look up whales'))
        self.assertFalse(unexpected_site('bbc.co.uk/news', 'open the BBC news'))
        self.assertFalse(unexpected_site('stackoverflow.com', 'go to stack overflow'))
        bar = item(1, 'text box', 'Address and search bar', editable=True, focused=True)
        self.assertTrue(needs_yes(Step('type', None, 'evil.com'), page('chrome', bar), 'look up whales'))

    def test_sensitive_apps_ask_every_time(self):
        for name in ['Windows PowerShell', 'cmd', 'WindowsTerminal terminal', 'regedit', 'Task Manager', '1password']:
            self.assertTrue(needs_yes(Step('open', text=name), None), name)
        self.assertFalse(needs_yes(Step('open', text='notepad'), None))
        view = page('terminal', item(1, 'button', 'Next'))
        view.sensitive = True
        for step in [Step('click', view.elements[0]), Step('type', None, 'dir'), Step('press', text='enter')]:
            self.assertTrue(needs_yes(step, view))


class LoopTests(unittest.TestCase):
    """The loop with a scripted chooser, and hands that only write down what they were told."""
    def run_steps(self, answers, views, confirm=lambda *_: True, task='search for whales'):
        answers, views, done, told = iter(answers), iter(views), [], []
        worker = Agent(task, MagicMock(), lambda *_: next(answers), told.append, confirm)
        worker.hands = MagicMock()
        worker.hands.look.side_effect = lambda: next(views)
        worker.hands.do.side_effect = lambda step, view: done.append(step.said())
        worker.stop.wait = lambda seconds=None: worker.stop.is_set()
        with patch('agent.computer.program_of', return_value=''), patch('agent.computer.bring_forward'):
            return worker.loop(), done, worker

    def test_runs_to_the_end(self):
        view = page('chrome', item(1, 'text box', 'Search', editable=True))
        result, done, _ = self.run_steps([choose('type', 1, 'whales'), choose('press', 0, 'scroll'), choose('done', 0, 'Found whales.')], [view] * 3)
        self.assertEqual(result, 'Found whales.')
        self.assertEqual(done, ['type “whales” in text box “Search”'])

    def test_no_means_nothing_is_clicked(self):
        view = page('mail', item(1, 'button', 'Send'))
        result, done, _ = self.run_steps([choose('click', 1)], [view], lambda *_: False)
        self.assertIn('didn’t approve', result)
        self.assertEqual(done, [])

    def test_yes_does_not_click_where_a_closed_menu_was(self):
        menu, closed = page('mail', item(1, 'menu item', 'Delete')), page('mail', item(1, 'list item', 'Letter'))
        asked = []
        result, done, _ = self.run_steps([choose('click', 1), choose('click', 1), choose('click', 1), choose('done', 0, 'Deleted.')],
                                         [menu, closed, closed, menu, menu], lambda q, d: asked.append(q) or True)
        self.assertEqual(done, ['click list item “Letter”', 'click menu item “Delete”'])
        self.assertEqual(len(asked), 1)  # One yes covers the one click it was given for.
        self.assertEqual(result, 'Deleted.')

    def test_stops_when_stuck_or_off_limits(self):
        view = page('chrome', item(1, 'button', 'Next'))
        result, done, _ = self.run_steps([choose('click', 1)] * 5, [view] * 5)
        self.assertIn('stuck', result)
        self.assertEqual(len(done), 2)

    def look_at(self, app, hands=None):
        hands = hands or agent.Hands(MagicMock(is_ours=lambda handle: False), threading.Event())
        with patch('agent.computer.window_in_front', return_value=(7, 'my secrets', app)), patch('agent.computer.popups', return_value=[]), \
                patch('agent.computer.program_of', return_value=app), patch('agent.screens.read', side_effect=lambda *window: Screen(*window)) as read:
            return hands.look(), read

    def test_a_sensitive_app_is_unread_until_the_owner_says_yes(self):
        view, read = self.look_at('powershell')
        read.assert_not_called()
        self.assertNotIn('secrets', view.title)
        with self.assertRaises(Refused):
            check(choose('press', 0, 'enter'), view)
        self.assertEqual(check(choose('open', 0, 'calculator'), view).text, 'calculator')
        hands = agent.Hands(MagicMock(is_ours=lambda handle: False), threading.Event())
        hands.expected = True  # Set when an approved "open" ran.
        view, read = self.look_at('powershell', hands)
        read.assert_called_once()
        self.assertTrue(view.sensitive)
        view, read = self.look_at('regedit', hands)  # The yes was for PowerShell only.
        read.assert_not_called()

    def test_claude_and_voice_desk_stay_out_of_reach(self):
        hands = agent.Hands(MagicMock(is_ours=lambda handle: False), threading.Event())
        hands.expected = True
        view, read = self.look_at('claude', hands)
        read.assert_not_called()
        with self.assertRaises(Refused):
            hands.launch(Step('open', text='Claude'))

    def test_long_text_is_shown_in_full_before_a_yes(self):
        view = page('terminal', item(1, 'text box', 'Input', editable=True, focused=True))
        view.sensitive = True
        asked = []
        words = 'echo ' + 'a' * 70 + ' && del important'
        self.run_steps([choose('type', 1, words)], [view], lambda q, d: asked.append(d) or False)
        self.assertIn(words, asked[0])

    def test_stop_while_thinking_prevents_the_step(self):
        view = page('chrome', item(1, 'button', 'Next'))
        worker = Agent('x', MagicMock(), None, MagicMock(), MagicMock())
        worker.hands = MagicMock()
        worker.hands.look.return_value = view
        worker.ask_claude = lambda *_: worker.halt('Stopped, because you pressed Esc.') or choose('click', 1)
        with patch('agent.computer.program_of', return_value=''):
            self.assertEqual(worker.loop(), 'Stopped, because you pressed Esc.')
        worker.hands.do.assert_not_called()


class CommandTests(unittest.TestCase):
    def test_taking_control_is_always_explicit(self):
        for said, task in [('Take control and search Google for whales', 'search Google for whales'),
                           ('please take control of the screen and open settings', 'open settings'),
                           ('use my computer to write a note', 'write a note')]:
            self.assertEqual(fast_command(said), Command(CONTROL, task), said)
        for said in ['open Notepad', 'close it', 'copy', 'take a screenshot', 'use the pen tool']:
            command = fast_command(said)
            self.assertFalse(command and command.name == CONTROL, said)

    def test_the_local_ai_cannot_start_it(self):
        import core
        self.assertNotIn(CONTROL, json.dumps(core.SCHEMA) if hasattr(core, 'SCHEMA') else '')


class AppTests(unittest.TestCase):
    def test_needs_a_key_and_the_setting(self):
        app = fake_app()
        app.config = {'allow_screen_control': False}
        with self.assertRaisesRegex(ValueError, 'turned off'):
            app.start_control('search for whales', 1)
        app.config = {}
        app.config['ollama_model'] = ''
        with patch('app.claude_online.ready', return_value=False), self.assertRaisesRegex(ValueError, 'Claude key'):
            app.start_control('search for whales', 1)

    def test_two_requests_are_offered_not_started(self):
        app = fake_app()
        app.config, app.events = {}, queue.Queue()
        with patch('app.claude_online.ready', return_value=True):
            app.interpret('open Chrome and search for cats', 1)
        self.assertEqual(app.events.get_nowait()[0], 'offer_control')

    def test_answering_a_step_question(self):
        for word, yes in [('confirm_action', True), ('cancel_action', False)]:
            app, asked = fake_app(), StepQuestion('Click Send?', '')
            app.pending_action = (asked, 0, time.monotonic() + 45)
            app.handle_control(Command(word), 0)
            self.assertTrue(asked.answered.is_set())
            self.assertEqual(asked.answer, yes)
            app.finish.assert_not_called()

    def test_no_answer_means_no(self):
        app = fake_app()
        app.events, app.agent = queue.Queue(), MagicMock()
        app.agent.stop = threading.Event()
        app.agent.stop.set()
        self.assertFalse(app.ask_step('Click Send?', ''))

    def test_confirming_a_change_without_a_name_still_works(self):
        app, change = fake_app(), MagicMock(spec=['question', 'detail'])
        app.pending_action = (change, 5, time.monotonic() + 45)
        app.handle_control(Command('confirm_action'), 0)
        app.execute_control.assert_called_once_with(change, 5, confirmed=True)


class ClaudeTests(unittest.TestCase):
    """The real Anthropic library, answered by a stand-in server."""
    def client(self, status, body):
        import anthropic
        import httpx2
        self.sent = []

        def answer(request):
            self.sent.append(json.loads(request.content or b'{}'))
            return httpx2.Response(status, json=body)
        with patch('claude_online.saved_key', return_value='sk-ant-test-key-for-checks-only'):
            made = claude_online.Claude(http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(answer)))
        made.client = made.client.with_options(max_retries=0)
        return made

    def reply(self, **more):
        return {'id': 'msg_1', 'type': 'message', 'role': 'assistant', 'model': claude_online.MODEL, 'stop_reason': 'end_turn', 'stop_sequence': None,
                'content': [{'type': 'text', 'text': json.dumps(choose('done', 0, 'Finished.'))}], 'usage': {'input_tokens': 1000, 'output_tokens': 100}} | more

    def test_request_and_cost(self):
        claude = self.client(200, self.reply())
        self.assertEqual(claude('rules', 'question', agent.SCHEMA)['text'], 'Finished.')
        self.assertAlmostEqual(claude.spent, 0.006)
        sent = self.sent[0]
        self.assertEqual(sent['output_config']['format']['schema'], agent.SCHEMA)
        self.assertEqual(sent['fallbacks'], 'default')
        self.assertNotIn('thinking', sent)

    def test_problems_are_explained_without_the_key(self):
        error = lambda kind: {'type': 'error', 'error': {'type': kind, 'message': 'sk-ant-test'}}
        for status, kind, words in [(401, 'authentication_error', 'didn’t accept the key'), (402, 'billing_error', 'no credit'),
                                    (429, 'rate_limit_error', 'limiting'), (529, 'overloaded_error', 'Try again')]:
            with self.subTest(status=status), self.assertRaises(ConnectionError) as caught:
                self.client(status, error(kind))('rules', 'question', agent.SCHEMA)
            self.assertIn(words, str(caught.exception))
            self.assertNotIn('sk-ant', str(caught.exception))
        with self.assertRaisesRegex(ConnectionError, 'declined'):
            self.client(200, self.reply(stop_reason='refusal', content=[]))('rules', 'question', agent.SCHEMA)

    def test_removing_a_key_that_is_not_there(self):
        with patch('claude_online.STORE', 'Voice Desk/test, never saved'):
            claude_online.remove_key()

    def test_only_a_claude_key_is_saved(self):
        for bad in ['', 'hello', 'sk-proj-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa']:
            with self.assertRaises(ValueError):
                claude_online.save_key(bad)


if __name__ == '__main__':
    unittest.main()
