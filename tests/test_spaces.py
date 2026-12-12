"""No GitHub calls, chats or real brains in these checks."""
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cairn import bridge, chat, spaces


class SpacesTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name) / 'ai-memory'
        self.memory = spaces.Memory(self.folder)
        self.room = 'alex/cairn-circle-studio'

    def test_cross_assistant_recall_keeps_notes_separate(self):
        self.memory.remember('Prefer diagrams.', 'Claude')
        other = spaces.Memory(self.folder)
        other.remember('Prefer   diagrams.', 'ChatGPT')
        (self.folder / 'journal.md').write_text('Not shared')
        self.assertEqual(len(other.recall()), 1)
        self.assertIn('Claude', other.recall('diagram')[0])
        self.assertEqual(other.recall('journal'), [])

    def test_opt_in_reply_saves_only_the_explicit_fact(self):
        chat.record_fact(self.memory, 'A chat without a lasting decision.')
        self.assertEqual(self.memory.recall(), [])
        reply = chat.record_fact(self.memory, 'Draft text\nCAIRN_FACT: Choose green.')
        self.assertIn('Saved to AI memory', reply)
        self.assertNotIn('Draft', self.memory.recall()[0])
        with self.assertRaises(ValueError):
            self.memory.remember('password=not-a-real-value', 'Assistant')

    def test_private_circle_required(self):
        with self.assertRaises(ValueError):
            spaces.Circle('alex/personal-brain')
        with patch.object(spaces, 'github', return_value={'private': False}) as api:
            with self.assertRaises(ValueError):
                spaces.Circle(self.room).post('Idea', 'Idea')
            api.assert_called_once_with('repos/' + self.room)

    def test_contribution_is_attributed_after_checking_the_room(self):
        replies = [{'private': True, 'full_name': self.room},
                   {'title': spaces.MARKER + 'Topic', 'state': 'open'}, {'html_url': 'posted'}]
        with patch.object(spaces, 'github', side_effect=replies) as api:
            self.assertEqual(spaces.Circle(self.room).post('Sketch it', 'Result', 'Claude'), 'posted')
            self.assertEqual(api.call_args.args[1]['body'], 'Result · AI: Claude\n\nSketch it')

    def test_numeric_owner_required(self):
        claims = {'github_user_data': {'id': 123}}
        self.assertTrue(bridge.allowed(claims, 123))
        self.assertFalse(bridge.allowed(claims, 456))
        self.assertFalse(bridge.allowed({}, 123))


@unittest.skipUnless(importlib.util.find_spec('fastmcp'), 'optional connector extra')
class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_provider_and_scopes(self):
        from fastmcp import Client
        from fastmcp.server.auth.providers.github import GitHubProvider
        provider = GitHubProvider(client_id='example', client_secret='not-real-just-a-fixture',
                                  base_url='https://example.org', require_authorization_consent=True)
        with tempfile.TemporaryDirectory() as tmp:
            memory = spaces.Memory(Path(tmp))
            bridge.build(memory, provider, 123)
            async with Client(bridge.build(memory)) as client:
                self.assertEqual({t.name for t in await client.list_tools()}, {'remember', 'recall'})
                await client.call_tool('remember', {'fact': 'Prefer diagrams.', 'assistant': 'Claude'})
                result = await client.call_tool('recall', {'query': 'diagrams'})
                self.assertIn('Prefer diagrams.', str(result.content))
            async with Client(bridge.build(spaces.Circle('alex/cairn-circle-studio'))) as client:
                self.assertEqual({t.name for t in await client.list_tools()}, {'discussion', 'contribute'})
