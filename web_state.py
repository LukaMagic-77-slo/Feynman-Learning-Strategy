"""Shared Web operation and exercise state. Models remain outside this module."""
import hashlib
import json
import os
from threading import BoundedSemaphore

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from monitoring.init_db import get_db_connection


MODEL_SLOTS = BoundedSemaphore(max(1, int(os.getenv("FEYNMAN_MODEL_CONCURRENCY", "4"))))


def once(user_id, operation, body, action):
    """Commit the claim before calling a provider whose side effects cannot be rolled back."""
    fingerprint = hashlib.sha256(
        json.dumps([operation, body.model_dump(mode="json")], sort_keys=True).encode()
    ).hexdigest()
    params = (user_id, body.request_id)
    with get_db_connection(autocommit=True) as conn:
        # The session lock goes away even when the worker or the connection dies.
        locked, = conn.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", (str(user_id),)
        ).fetchone()
        if not locked:
            raise HTTPException(429, "当前账号有学习请求正在处理", headers={"Retry-After": "2"})
        existing = conn.execute(
            "SELECT fingerprint, result FROM web_operations WHERE user_id = %s AND request_id = %s",
            params,
        ).fetchone()
        if existing:
            if existing[0] != fingerprint:
                raise HTTPException(409, "请求标识已用于其他内容")
            if existing[1] is None:
                raise HTTPException(409, "上次请求的结果无法确认，请检查学习记录后重新提交")
            return existing[1]
        if not MODEL_SLOTS.acquire(blocking=False):
            raise HTTPException(429, "学习请求较多，请稍后再试", headers={"Retry-After": "2"})
        try:
            conn.execute(
                "INSERT INTO web_operations (user_id, request_id, fingerprint) VALUES (%s, %s, %s)",
                (*params, fingerprint),
            )
            with conn.transaction():
                result = action(conn)
                conn.execute(
                    "UPDATE web_operations SET result = %s WHERE user_id = %s AND request_id = %s",
                    (Jsonb(result), *params),
                )
            return result
        finally:
            MODEL_SLOTS.release()


def get_exercise(conn, user_id):
    return conn.execute(
        """SELECT exercise_id, snapshot, question_result, judge_result
           FROM web_exercises WHERE user_id = %s""", (user_id,),
    ).fetchone()


def save_exercise(conn, user_id, exercise_id, snapshot, result):
    conn.execute(
        """INSERT INTO web_exercises (user_id, exercise_id, snapshot, question_result)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (user_id) DO UPDATE SET exercise_id = EXCLUDED.exercise_id,
               snapshot = EXCLUDED.snapshot, question_result = EXCLUDED.question_result,
               judge_result = NULL""",
        (user_id, exercise_id, Jsonb(snapshot), Jsonb(result)),
    )


def save_judgment(conn, user_id, result):
    conn.execute("UPDATE web_exercises SET judge_result = %s WHERE user_id = %s", (Jsonb(result), user_id))
