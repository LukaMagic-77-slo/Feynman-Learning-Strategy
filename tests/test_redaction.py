import json
import unittest
from unittest.mock import patch

import api
from monitoring.call_record import LLMCallRecord, ToolCallRecord, persist_tool_call
from monitoring.redaction import redact_data, redact_text
from save_record import save_conversation, save_tool_call


class RedactionTests(unittest.TestCase):
    def test_text_is_idempotent_and_preserves_math(self):
        text = "电话+8613812345678，邮箱student@example.com，证件11010119900101001X，密钥sk-test_123456"
        masked = "电话138****5678，邮箱s***@example.com，证件[ID_CARD]，密钥[API_KEY]"
        self.assertEqual(redact_text(text), masked)
        self.assertEqual(redact_text(masked), masked)
        formula = "P(X ≤ 1) = 0.13812345678，参考 prob-cont-pdf-001"
        self.assertEqual(redact_text(formula), formula)

    def test_nested_data_is_copied_and_serialized_content_stays_valid(self):
        nested = {"contact": 13812345678, "api_key": "fixture-secret", "ids": [], "error": None}
        original = [{"content": json.dumps(nested), "args": {"query": "student@example.com"}}]
        result = redact_data(original)
        self.assertEqual(json.loads(result[0]["content"]), {
            "contact": "138****5678", "api_key": "[REDACTED]", "ids": [], "error": None,
        })
        self.assertEqual(result[0]["args"]["query"], "s***@example.com")
        self.assertEqual(original[0]["args"]["query"], "student@example.com")
        self.assertEqual(redact_data(result), result)

    @patch("save_record.get_db_connection")
    def test_sql_boundary_masks_unfiltered_records_without_mutation(self, connect):
        cursor = connect.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = (101,)
        phone = "13812345678"
        model = LLMCallRecord("test", phone, phone, phone, 10, 5, 15, 0.1, 0, user_answer=phone)
        save_conversation(model, phone, "概率论")
        params = cursor.execute.call_args.args[1]
        self.assertNotIn(phone, str(params))
        self.assertEqual(params[0], "138****5678")
        self.assertEqual(model.answer, phone)

        tool = ToolCallRecord("call1", "search", {"query": phone}, 0.2, "success", result_ids=[])
        save_tool_call(tool)
        params = cursor.execute.call_args.args[1]
        self.assertEqual(params[2].obj, {"query": "138****5678"})
        self.assertEqual(params[6].obj, [])
        self.assertEqual(tool.tool_args["query"], phone)

    def test_save_warning_does_not_repeat_secret(self):
        tool = ToolCallRecord("call1", "search", {}, 0.1, "timeout")
        with patch("save_record.save_tool_call", side_effect=RuntimeError("failed sk-test_123456")):
            with self.assertWarns(RuntimeWarning) as warning:
                record_id, error = persist_tool_call(tool)
        self.assertIsNone(record_id)
        self.assertIn("[API_KEY]", error)
        self.assertNotIn("sk-test_123456", str(warning.warning))
