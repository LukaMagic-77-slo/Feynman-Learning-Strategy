from collections.abc import Iterator
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from langchain.messages import AIMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel

import api
from assistant import AgentWithRecord


class FakeToolModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def responses():
    return [
        AIMessage(content="", tool_calls=[{"name":"search", "args":{"query":"密度"}, "id":"call1"}],
                  usage_metadata={"input_tokens":10,"output_tokens":5,"total_tokens":15}),
        AIMessage(content="答案", usage_metadata={"input_tokens":20,"output_tokens":5,"total_tokens":25}),
    ]


class AgentMonitorTests(unittest.TestCase):
    def actor(self, messages: Iterator[AIMessage], **kwargs):
        model = FakeToolModel(messages=messages)
        with patch("agent.langchain_framework.init_chat_model", return_value=model):
            return AgentWithRecord(**kwargs)

    def setUp(self):
        env = patch.dict(os.environ, {"DASHSCOPE_MODEL":"test-model"})
        env.start()
        self.addCleanup(env.stop)
        self.store = Mock()
        self.store.search.return_value = [{"知识点id":"k1","主题":"密度"}]
        index = patch("agent.langchain_tools.get_index", return_value=self.store)
        index.start()
        self.addCleanup(index.stop)

    def test_each_response_saved_and_usage_not_duplicated(self):
        owner = uuid4()
        actor = self.actor(iter(responses()), owner_id=owner)
        saved = []
        def persist(record, question, course):
            saved.append(record)
            record.id = 100 + len(saved)
            return record.id, None

        with patch("assistant.persist_record", side_effect=persist):
            self.assertEqual(actor.rag("为什么"), "答案")
        self.assertEqual([record.total_tokens for record in saved], [15, 25])
        self.assertEqual(actor.last_call.total_tokens, 40)
        self.assertEqual(actor.last_conversation_id, 102)
        self.assertTrue(all(record.session_id == actor.session_id for record in saved))
        self.assertTrue(all(record.owner_id == owner for record in saved))
        self.assertIn("k1", saved[1].prompt)
        self.assertNotIn("k1", saved[0].prompt)
        self.store.search.assert_called_once_with("密度", course="概率论")

    def test_next_query_does_not_resave_old_records(self):
        actor = self.actor(iter(responses() + responses()))
        runs = []
        def persist(record, question, course):
            runs.append(record.session_id)
            record.id = len(runs)
            return record.id, None

        with patch("assistant.persist_record", side_effect=persist):
            actor.rag("第一题")
            actor.rag("第二题")
        self.assertEqual(len(runs), 4)
        self.assertEqual(len(actor.call_record), 2)
        self.assertNotEqual(runs[0], runs[2])

    def test_save_failure_preserves_answer_and_other_records(self):
        actor = self.actor(iter(responses()))
        def persist(record, question, course):
            if not record.answer:
                record.id = 101
                return 101, None
            return None, "simulated database failure"

        with patch("assistant.persist_record", side_effect=persist) as save:
            self.assertEqual(actor.rag("问题"), "答案")
        self.assertEqual(save.call_count, 2)
        self.assertIsNone(actor.last_conversation_id)
        self.assertIsNotNone(actor.last_monitor_error)

    def test_tool_failure_still_saves_completed_model_call(self):
        self.store.search.side_effect = RuntimeError("search failed")
        actor = self.actor(iter(responses()))
        with patch("assistant.persist_record", return_value=(101, None)) as save:
            with self.assertRaisesRegex(RuntimeError, "search failed"):
                actor.rag("问题")
        self.assertEqual(save.call_count, 1)
        self.assertIsNone(actor.last_conversation_id)
