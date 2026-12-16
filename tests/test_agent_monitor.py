from collections.abc import Iterator
import json
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from langchain.messages import AIMessage

import api
from assistant import AgentWithRecord
from tests.agent_fixtures import FakeToolModel, responses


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
        tool_save = patch("save_record.save_tool_call", return_value=201)
        self.save_tool_call = tool_save.start()
        self.addCleanup(tool_save.stop)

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
        self.assertEqual(len(actor.tool_record), 1)
        record = actor.tool_record[0]
        self.save_tool_call.assert_called_once_with(record)
        self.assertEqual(record.id, 201)
        self.assertEqual(record.session_id, actor.session_id)
        self.assertEqual(record.owner_id, owner)
        self.assertEqual(record.tool_name, "search")
        self.assertEqual(record.tool_call_id, "call1")
        self.assertEqual(record.tool_args, {"query": "密度"})
        self.assertEqual(record.result_ids, ["k1"])
        self.assertEqual(record.status, "success")
        self.assertIsNone(record.error_type)
        self.assertGreaterEqual(record.response_time, 0)

    def test_redaction_keeps_real_tool_inputs_and_user_answer_intact(self):
        phone = "13812345678"
        email = "student@example.com"
        messages = responses()
        messages[0].tool_calls[0]["args"]["query"] = phone
        messages[1].content = f"回复 {email}"
        self.store.search.return_value = [{"知识点id": "k1", "内容": phone}]
        actor = self.actor(iter(messages))
        with patch("assistant.persist_record", return_value=(101, None)) as save:
            answer = actor.rag(f"请解释概率密度 {phone}", history=[{"role": "user", "content": email}])

        self.assertEqual(answer, f"回复 {email}")
        self.store.search.assert_called_once_with(phone, course="概率论")
        self.assertEqual(messages[0].tool_calls[0]["args"]["query"], phone)
        self.assertEqual(actor.tool_record[0].tool_args, {"query": "138****5678"})
        self.assertEqual(actor.last_call.answer, "回复 s***@example.com")
        for saved in save.call_args_list:
            record, question, course = saved.args
            self.assertEqual(record.question, "请解释概率密度 138****5678")
            self.assertEqual(question, record.question)
            self.assertNotIn(phone, record.prompt)
            self.assertNotIn(email, record.prompt)
        snapshot = json.loads(actor.call_record[-1].prompt)
        tool = next(message for message in snapshot if message["type"] == "tool")
        self.assertEqual(json.loads(tool["content"])[0]["内容"], "138****5678")

    def test_search_preserves_result_order(self):
        self.store.search.return_value = [{"知识点id": "k2"}, {"知识点id": "k1"}]
        actor = self.actor(iter(responses()))
        with patch("assistant.persist_record", return_value=(101, None)):
            actor.rag("问题")
        self.assertEqual(actor.tool_record[0].result_ids, ["k2", "k1"])

    def test_empty_search_is_successful(self):
        self.store.search.return_value = []
        actor = self.actor(iter(responses()))
        with patch("assistant.persist_record", return_value=(101, None)):
            self.assertEqual(actor.rag("问题"), "答案")
        self.assertEqual(len(actor.tool_record), 1)
        record = actor.tool_record[0]
        self.assertEqual(record.status, "success")
        self.assertEqual(record.result_ids, [])
        self.assertIsNone(record.error_type)

    def test_direct_answer_clears_previous_tool_records(self):
        direct_answer = responses()[-1]
        actor = self.actor(iter(responses() + [direct_answer]))
        with patch("assistant.persist_record", return_value=(101, None)):
            actor.rag("第一题")
            self.assertEqual(len(actor.tool_record), 1)
            self.store.search.reset_mock()
            self.assertEqual(actor.rag("第二题"), "答案")
        self.store.search.assert_not_called()
        self.assertEqual(actor.tool_record, [])
        self.save_tool_call.assert_called_once()

    def test_saved_tool_record_is_not_inserted_twice(self):
        actor = self.actor(iter(responses()))
        with patch("save_record.save_conversation", side_effect=[101, 102]):
            actor.rag("问题")
            actor._persist_calls("问题", succeeded=True)
        self.save_tool_call.assert_called_once_with(actor.tool_record[0])
        self.assertEqual(actor.tool_record[0].id, 201)

    def test_tool_save_failure_preserves_answer_and_feedback_id(self):
        actor = self.actor(iter(responses()))
        self.save_tool_call.side_effect = RuntimeError("tool save failed")
        with patch("save_record.save_conversation", side_effect=[101, 102]):
            with self.assertWarnsRegex(RuntimeWarning, "tool save failed"):
                self.assertEqual(actor.rag("问题"), "答案")
        self.assertEqual(actor.last_conversation_id, 102)
        self.assertIn("tool save failed", actor.last_monitor_error)
        record = actor.tool_record[0]
        self.assertIsNone(record.id)
        self.assertEqual(record.status, "success")
        self.assertEqual(record.result_ids, ["k1"])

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
        self.assertEqual(len(actor.tool_record), 1)
        record = actor.tool_record[0]
        self.save_tool_call.assert_called_once_with(record)
        self.assertEqual(record.status, "error")
        self.assertEqual(record.error_type, "RuntimeError")
        self.assertIsNone(record.result_ids)
        self.assertGreaterEqual(record.response_time, 0)

    def test_tool_timeout_is_recorded_and_reraised(self):
        timeout = TimeoutError("search timed out")
        self.store.search.side_effect = timeout
        actor = self.actor(iter(responses()))
        with patch("assistant.persist_record", return_value=(101, None)):
            with self.assertRaises(TimeoutError) as raised:
                actor.rag("问题")
        self.assertIs(raised.exception, timeout)
        self.assertEqual(len(actor.tool_record), 1)
        record = actor.tool_record[0]
        self.save_tool_call.assert_called_once_with(record)
        self.assertEqual(record.session_id, actor.session_id)
        self.assertEqual(record.tool_call_id, "call1")
        self.assertEqual(record.status, "timeout")
        self.assertEqual(record.error_type, "TimeoutError")
        self.assertIsNone(record.result_ids)
        self.assertGreaterEqual(record.response_time, 0)
