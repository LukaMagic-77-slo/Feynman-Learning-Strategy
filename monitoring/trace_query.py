from collections import Counter

from psycopg.rows import dict_row

from monitoring.init_db import get_db_connection


def get_feedback_context(feedback_id, owner_id):
    conn = get_db_connection()
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                    f.id AS feedback_id,
                    f.score,
                    f.conversation_id,
                    f.timestamp AS feedback_timestamp,
                    c.session_id,
                    c.owner_id,
                    c.question,
                    c.answer
                FROM feedback AS f
                JOIN conversations AS c
                    ON f.conversation_id = c.id
                WHERE f.id = %s
                    AND c.owner_id = %s
                    AND f.user_id = c.owner_id::text
                    AND f.source = 'user'
                    AND c.purpose = 'qa_answer'
                    AND c.session_id IS NOT NULL
                """,
                (feedback_id, owner_id),
            )
            trace = cur.fetchone()
    finally:
        conn.close()

    return trace

def get_model_calls_by_session(session_id, owner_id):
    conn = get_db_connection()
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                    c.id AS conversation_id,
                    c.session_id,
                    c.owner_id,
                    c.question,
                    c.answer,
                    c.model,
                    c.prompt,
                    c.instructions,
                    c.prompt_tokens,
                    c.completion_tokens,
                    c.total_tokens,
                    c.response_time,
                    c.cost,
                    c.timestamp
                FROM conversations AS c
                WHERE c.session_id = %s
                    AND c.owner_id = %s
                    AND c.purpose = 'qa_answer'
                ORDER BY c.timestamp ASC, c.id ASC
                """,
                (session_id, owner_id),
            )
            trace = cur.fetchall()
    finally:
        conn.close()

    return trace

def get_tool_calls_by_session(session_id, owner_id):
    conn = get_db_connection()
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT
                    t.id AS tool_record_id,
                    t.tool_call_id,
                    t.tool_name,
                    t.tool_args,
                    t.response_time,
                    t.status,
                    t.timestamp,
                    t.result_ids,
                    t.error_type,
                    t.chat_id,
                    t.session_id,
                    t.owner_id
                FROM tool_calls AS t
                WHERE t.session_id = %s
                    AND t.owner_id = %s
                ORDER BY t.timestamp ASC, t.id ASC
                """,
                (session_id, owner_id),
            )
            trace = cur.fetchall()
    finally:
        conn.close()

    return trace

def get_trace_by_feedback(feedback_id, owner_id):
    feedback_context = get_feedback_context(feedback_id, owner_id)
    if not feedback_context:
        return None

    trace = get_trace_by_session(feedback_context["session_id"], owner_id)
    if trace is not None:
        trace["feedback"] = feedback_context
    return trace


def get_trace_by_session(session_id, owner_id):
    model_calls = get_model_calls_by_session(session_id, owner_id)
    tool_calls = get_tool_calls_by_session(session_id, owner_id)
    if not model_calls and not tool_calls:
        return None

    return {
        "session_id": session_id,
        "feedback": None,
        "model_calls": model_calls,
        "tool_calls": tool_calls,
    }

def build_trace_events(trace):
    events = []

    for model_call in trace["model_calls"]:
        events.append({
            "type": "model_call",
            "timestamp": model_call["timestamp"],
            "duration": model_call["response_time"],
            "name": model_call["model"],
            "data": model_call
        })

    for tool_call in trace["tool_calls"]:
        events.append({
            "type": "tool_call",
            "timestamp": tool_call["timestamp"],
            "duration": tool_call["response_time"],
            "name": tool_call["tool_name"],
            "data": tool_call
        })

    events.sort(key=lambda event: event["timestamp"])
    return events

def calculate_trace_stats(trace):
    if trace is None:
        return None

    model_calls = trace["model_calls"]
    tool_calls = trace["tool_calls"]
    statuses = Counter(call["status"] for call in tool_calls)

    return {
        "model_call_count": len(model_calls),
        "tool_call_count": len(tool_calls),
        "tool_success_count": statuses["success"],
        "tool_error_count": statuses["error"],
        "tool_timeout_count": statuses["timeout"],
        "total_prompt_tokens": sum(call["prompt_tokens"] for call in model_calls),
        "total_completion_tokens": sum(call["completion_tokens"] for call in model_calls),
        "total_tokens": sum(call["total_tokens"] for call in model_calls),
        "total_cost": sum((call["cost"] for call in model_calls), 0.0),
        "model_cumulative_duration": sum((call["response_time"] for call in model_calls), 0.0),
        "tool_cumulative_duration": sum((call["response_time"] for call in tool_calls), 0.0),
    }
