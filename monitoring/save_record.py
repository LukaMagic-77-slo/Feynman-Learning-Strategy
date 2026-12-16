from datetime import datetime
from init_db import get_db_connection, DB_TIMEZONE
from psycopg.types.json import Jsonb
from monitoring.redaction import redact_data, redact_record

def save_conversation(record, question, course):
    record = redact_record(record)
    question = redact_data(question)
    timestamp = record.timestamp

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO conversations (
                    question, answer, course, model, instructions, prompt, 
                    prompt_tokens, completion_tokens, total_tokens, 
                    response_time, cost, timestamp,
                    purpose, session_id, user_answer, owner_id
                ) VALUES(
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s
                )
                RETURNING id
                """,
                (
                    question,
                    record.answer,
                    course,
                    record.model,
                    record.instructions,
                    record.prompt,
                    record.prompt_tokens,
                    record.completion_tokens,
                    record.total_tokens,
                    record.response_time,
                    record.cost,
                    timestamp,
                    record.purpose,
                    record.session_id,
                    record.user_answer,
                    record.owner_id,
                ),
            )
            conversation_id = cur.fetchone()[0]
        conn.commit()
    finally:
        conn.close()

    return conversation_id

def save_tool_call(record):
    record = redact_record(record)
    timestamp = record.timestamp

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO tool_calls (
                    tool_call_id, tool_name, tool_args, response_time, status,
                    timestamp, result_ids, error_type, chat_id, session_id, owner_id
                ) VALUES(
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s
                )
                RETURNING id
                """,
                (
                    record.tool_call_id,
                    record.tool_name,
                    Jsonb(record.tool_args) if record.tool_args is not None else None,
                    record.response_time,
                    record.status,
                    timestamp,
                    Jsonb(record.result_ids) if record.result_ids is not None else None,
                    record.error_type,
                    record.chat_id,
                    record.session_id,
                    record.owner_id,
                ),
            )
            record_id = cur.fetchone()[0]
        conn.commit()
    finally:
        conn.close()
    return record_id
