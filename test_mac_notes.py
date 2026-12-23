import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import mac_notes as n
from desktop import Command, Desktop, fast_command, NAMES, NOTE_ACTIONS

TEXT = 'My Day\n\nI got up. It was very sunny.\n\nThen I ate. The end.'


def deleted(text, part, cursor=0):
    start, end = n.locate(text, (cursor, cursor), part)
    start, end = n.with_gap(text, start, end, part.split('|')[0])
    return text[:start] + text[end:]


class PhraseTests(unittest.TestCase):
    def test_phrases(self):
        for said, value in {
                'Delete the last paragraph': 'delete|paragraph|last|1', 'delete para': 'delete|paragraph|this|1',
                'remove last two sentences': 'delete|sentence|last|2', 'delete the second line': 'delete|line|nth|2',
                'remove the word very': 'delete|text|very|', 'remove every very': 'delete|every|very|', 'remove text': 'delete|selection||',
                'replace cat with dog': 'replace|cat|dog', 'make the title bold': 'style|bold|title||', 'close notes': 'quit',
                'close this note': 'window|close', 'new note called shopping': 'new|shopping', 'open note shopping': 'open|shopping',
                'search notes for budget': 'search|budget', 'next note': 'step|next', 'read the essay': 'read|all||', 'read it to me': 'read|all||', 'read my note aloud': 'read|all||', 'read the last paragraph': 'read|paragraph|last|1', 'go to the end': 'cursor|end'}.items():
            self.assertEqual(n.parse(said), ('note_edit', value), said)

    def test_whole_notes_need_a_yes(self):
        for said, value in {'delete this note': 'note|', 'delete note shopping': 'note|shopping', 'clear the note': 'clear|', 'delete everything': 'clear|'}.items():
            self.assertEqual(n.parse(said), ('note_remove', value), said)
        with self.assertRaises(ValueError):
            Desktop({}).execute(Command('note_remove', 'note|'), 1)

    def test_other_commands_are_left_alone(self):
        for said in ['open notes', 'open Notepad', 'delete file essay', 'delete my old report', 'write an essay on AI', 'close Calculator', 'undo', 'volume up',
                     'make it louder', 'delete the last note', 'open notes and write an essay on AI', 'read my email']:
            self.assertIsNone(n.parse(said), said)

    def test_only_on_a_mac(self):
        with patch('desktop.sys', SimpleNamespace(platform='linux')):
            self.assertNotIn(getattr(fast_command('close notes'), 'name', ''), NOTE_ACTIONS)
        self.assertTrue(NOTE_ACTIONS <= NAMES)

    def test_the_ai_cannot_choose_them(self):
        from app import understood
        with patch('desktop.sys', SimpleNamespace(platform='darwin')):
            self.assertIsNone(understood('delete this note', 'delete this note'))


class TextTests(unittest.TestCase):
    def test_deleting_parts_leaves_no_gaps(self):
        self.assertEqual(deleted(TEXT, 'paragraph|last|1'), 'My Day\n\nI got up. It was very sunny.')
        self.assertEqual(deleted(TEXT, 'paragraph|first|1'), 'My Day\n\nThen I ate. The end.')
        self.assertEqual(deleted(TEXT, 'sentence|last|1'), TEXT[:-9])
        self.assertEqual(deleted(TEXT, 'text|very|'), TEXT.replace('very ', ''))
        self.assertEqual(deleted(TEXT, 'word|last|1'), TEXT[:-5])
        self.assertEqual(deleted(TEXT, 'paragraph|this|1', TEXT.index('sunny')), 'My Day\n\nThen I ate. The end.')

    def test_missing_parts_are_explained(self):
        for part in ['paragraph|nth|9', 'text|whale|', 'selection||']:
            with self.assertRaises(ValueError):
                n.locate(TEXT, (0, 0), part)

    def test_whole_words_only(self):
        self.assertEqual(n.locate('category cat', (0, 0), 'text|cat|'), (9, 12))


if __name__ == '__main__':
    unittest.main()
