from datetime import datetime, timedelta, timezone
from io import StringIO
import unittest

from rich.console import Console

from monitoring.trace_view import print_trace


def render(trace, show_content=False):
    stream = StringIO()
    console = Console(file=stream, width=110, color_system=None)
    print_trace(trace, show_content=show_content, console=console)
    return stream.getvalue()


class TraceViewTests(unittest.TestCase):
    def setUp(self):
        stamp = datetime(2026, 12, 14, tzinfo=timezone.utc)
        model = dict(conversation_id=101, timestamp=stamp, model="test-model", response_time=0.1,
                     prompt_tokens=10, completion_tokens=5, total_tokens=15, cost=0.001,
                     question="模拟问题", prompt="不展示的提示词", answer="")
        tool = dict(tool_call_id="call1", timestamp=stamp + timedelta(seconds=1), tool_name="search",
                    response_time=0.2, status="success", tool_args={"query": "模拟查询"},
                    result_ids=["k2", "k1"], error_type=None)
        final = dict(model, conversation_id=102, timestamp=stamp + timedelta(seconds=2), answer="模拟答案")
        feedback = dict(feedback_id=12, conversation_id=102, score=-1, question=model["question"],
                        answer=final["answer"], feedback_timestamp=stamp + timedelta(seconds=3))
        self.trace = dict(session_id="demo", model_calls=[model, final], tool_calls=[tool], feedback=feedback)

    def test_timeline_shows_order_totals_and_feedback(self):
        output = render(self.trace, show_content=True)
        self.assertLess(output.index("#101"), output.index("TOOL"))
        self.assertLess(output.index("TOOL"), output.index("#102"))
        for value in ("Token 30", "¥0.002000", "k2 → k1", "模拟查询", "模拟答案", "点踩", "反馈 #12"):
            self.assertIn(value, output)
        self.assertNotIn("不展示的提示词", output)

    def test_default_hides_text_and_query(self):
        output = render(self.trace)
        for value in ("模拟问题", "模拟答案", "模拟查询", "不展示的提示词"):
            self.assertNotIn(value, output)

    def test_timeout_is_not_an_empty_search(self):
        tool = self.trace["tool_calls"][0]
        tool["result_ids"] = []
        self.assertIn("返回 0 条", render(self.trace))
        tool.update(status="timeout", error_type="TimeoutError", result_ids=None)
        self.trace["feedback"] = None
        self.trace["model_calls"].pop()
        output = render(self.trace, show_content=True)
        for value in ("TimeoutError", "NULL", "未记录最终回答", "超时 1"):
            self.assertIn(value, output)
        self.assertNotIn("返回 0 条", output)

    def test_no_tools_or_missing_trace(self):
        self.trace["tool_calls"] = []
        self.trace["model_calls"] = [dict(self.trace["model_calls"][-1], response_time=0)]
        self.assertIn("工具 0 次", render(self.trace))
        self.assertIn("未找到", render(None))
