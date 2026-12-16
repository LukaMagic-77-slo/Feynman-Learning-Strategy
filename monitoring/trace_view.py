"""本地只读的问答执行时间线。"""
import argparse
from uuid import UUID

from psycopg import OperationalError
from psycopg.errors import UndefinedTable
from rich.console import Console, Group
from rich.panel import Panel
from rich.text import Text
from rich.tree import Tree

from monitoring.trace_query import (
    build_trace_events, calculate_trace_stats, get_trace_by_feedback, get_trace_by_session,
)


def _duration(seconds):
    if seconds < 0.001:
        return f"{seconds * 1_000_000:.0f} μs"
    if seconds < 1:
        return f"{seconds * 1000:.1f} ms"
    return f"{seconds:.2f} s"


def _summary(stats):
    tools = stats["tool_call_count"]
    successes = stats["tool_success_count"]
    calls = Text(f"模型 {stats['model_call_count']} 次   工具 {tools} 次", style="bold")
    if tools:
        calls.append(f"   成功 {successes}/{tools} ({successes / tools:.0%})", style="green")
        calls.append(f"   超时 {stats['tool_timeout_count']}   错误 {stats['tool_error_count']}",
                     style="yellow" if successes < tools else "dim")
    tokens = Text(
        f"Token {stats['total_tokens']:,}   输入 {stats['total_prompt_tokens']:,}"
        f"   输出 {stats['total_completion_tokens']:,}   估算费用 ¥{stats['total_cost']:.6f}"
    )
    elapsed = Text(
        f"累计耗时   模型 {_duration(stats['model_cumulative_duration'])}"
        f"   工具 {_duration(stats['tool_cumulative_duration'])}   · 非端到端耗时", style="dim"
    )
    return Group(calls, tokens, elapsed)


def _tool_details(row, show_content):
    lines = [Text(f"调用 ID  {row['tool_call_id']}", style="dim")]
    if show_content and isinstance(row["tool_args"], dict) and "query" in row["tool_args"]:
        lines.append(Text(f"查询  {row['tool_args']['query']}"))
    ids = row["result_ids"]
    if ids is None:
        lines.append(Text("未记录可用结果 (NULL)", style="yellow"))
    elif not ids:
        lines.append(Text("返回 0 条知识点 ([])"))
    else:
        lines.append(Text(f"返回 {len(ids)} 条  " + " → ".join(map(str, ids))))
    if row["error_type"]:
        lines.append(Text(f"异常  {row['error_type']}", style="bold red"))
    return lines


def _event_label(number, event, longest, show_content):
    row = event["data"]
    is_model = event["type"] == "model_call"
    kind = "LLM" if is_model else "TOOL"
    style = "cyan" if is_model else {"success": "green", "timeout": "yellow"}.get(row["status"], "red")
    stamp = event["timestamp"].astimezone().isoformat(timespec="milliseconds")
    heading = Text(f"{number:02d}  {kind}  {event['name']}", style=f"bold {style}")
    if is_model:
        heading.append(f"  #{row['conversation_id']}")
        details = [Text(
            f"Token {row['total_tokens']:,}  (入 {row['prompt_tokens']:,} / 出 {row['completion_tokens']:,})"
            f"   ¥{row['cost']:.6f}"
        )]
    else:
        heading.append(f"  {row['status']}")
        details = _tool_details(row, show_content)
    duration = event["duration"]
    filled = max(1, round(10 * duration / longest)) if duration > 0 else 0
    bar = Text("█" * filled, style=style)
    bar.append("░" * (10 - filled), style="dim")
    bar.append(f"  {_duration(duration)}", style="bold")
    bar.append(f"   {stamp}", style="dim")
    return Group(heading, bar, *details)


def print_trace(trace, *, show_content=False, console=None):
    console = console or Console()
    if not trace:
        console.print("未找到该账号可访问的问答记录。", style="yellow")
        return

    feedback = trace.get("feedback") or {}
    models = trace["model_calls"]
    events = build_trace_events(trace)
    session = trace.get("session_id") or feedback.get("session_id")
    console.print(Panel(
        Group(Text(f"session_id  {session}", style="dim"), _summary(calculate_trace_stats(trace))),
        title="Feynman  /  问答轨迹", title_align="left", border_style="cyan",
    ))
    if not events:
        console.print("本轮没有可展示的调用记录。")
        return

    tree = Tree(Text("调用时间线  ·  按记录时间排列，条长相对于最慢调用", style="bold"),
                guide_style="dim", expanded=True)
    if show_content:
        question = feedback.get("question") or (models[0]["question"] if models else None)
        if question:
            tree.add(Text(f"提问  {question}"))
    longest = max(event["duration"] for event in events)
    for number, event in enumerate(events, 1):
        tree.add(_event_label(number, event, longest, show_content))
    if show_content:
        if feedback:
            tree.add(Text(f"被评价的回答  {feedback['answer']}"))
        elif models and models[-1]["answer"]:
            tree.add(Text(f"末次模型输出  {models[-1]['answer']}"))
        else:
            tree.add(Text("未记录最终回答", style="yellow"))
    if feedback:
        score = feedback["score"]
        vote = {1: "点赞", -1: "点踩"}.get(score, "未评分")
        stamp = feedback["feedback_timestamp"].astimezone().isoformat(timespec="seconds")
        tree.add(Text(f"{vote}  反馈 #{feedback['feedback_id']} → 模型记录 #{feedback['conversation_id']}   {stamp}",
                      style="bold red" if score == -1 else "bold green"))
    console.print(tree)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-id", required=True, type=UUID, help="记录所属账号的 UUID")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--feedback-id", type=int)
    target.add_argument("--session-id", help="一轮问答的 session_id，不是 chat_id")
    parser.add_argument("--show-content", action="store_true", help="显示问题、检索词和回答原文")
    args = parser.parse_args()
    try:
        if args.feedback_id is not None:
            trace = get_trace_by_feedback(args.feedback_id, args.owner_id)
        else:
            trace = get_trace_by_session(args.session_id, args.owner_id)
    except UndefinedTable:
        parser.error("监控表尚未初始化，请先检查当前数据库及迁移状态。")
    except (OperationalError, KeyError):
        parser.error("无法连接数据库，请检查 DATABASE_URL 和 PostgreSQL 服务。")
    print_trace(trace, show_content=args.show_content)


if __name__ == "__main__":
    main()
