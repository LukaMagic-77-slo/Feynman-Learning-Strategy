import json
import os
from pathlib import Path
import traceback
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

import api
from monitoring.init_db import get_db_connection, init_db, init_feedback, init_history, init_tool_calls, init_web
from monitoring.trace_query import get_trace_by_session
from monitoring.trace_view import print_trace
from tests.agent_fixtures import FakeToolModel, responses
from tests import feedback_lab
from web_auth import COOKIE, hash_password

PASSWORD = "local-fixture-password"


def record():
    return SimpleNamespace(
        prompt_tokens=10, completion_tokens=5, total_tokens=15,
        response_time=0.1, cost=0.001, model="test",
    )


@unittest.skipUnless(os.getenv("FEYNMAN_TEST_DATABASE_URL"), "需配置独立的 PostgreSQL 测试库")
class WebApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dsn = os.environ["FEYNMAN_TEST_DATABASE_URL"]
        schema = "web_test_" + uuid4().hex
        cls.schema_dsn = make_conninfo(dsn, options=f"-c search_path={schema}")
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def drop_fixture_schema():
            with psycopg.connect(dsn) as conn:
                conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        cls.addClassCleanup(drop_fixture_schema)
        config = patch.dict(os.environ, {"DATABASE_URL": cls.schema_dsn, "FEYNMAN_COOKIE_SECURE": "true"})
        config.start()
        cls.addClassCleanup(config.stop)
        init_db()
        init_feedback()
        init_history()
        init_web()
        init_web()
        init_tool_calls()
        cls.password_hash = hash_password(PASSWORD)

    def browser(self, admin=False):
        username = "fixture-" + uuid4().hex
        owner = uuid4()
        with get_db_connection() as conn:
            conn.execute(
                "INSERT INTO web_users VALUES (%s,%s,%s,%s)",
                (owner, username, self.password_hash, admin),
            )
        client = TestClient(api.app, base_url="https://testserver", raise_server_exceptions=False)
        response = client.post("/api/login", json={"username": username, "password": PASSWORD})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("Secure", response.headers["set-cookie"])
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        return client, owner

    def test_session_survives_new_app_lifespan_and_logout_revokes_it(self):
        client, owner = self.browser()
        token = client.cookies.get(COOKIE)
        with TestClient(api.app, base_url="https://testserver", cookies={COOKIE: token}) as restarted:
            self.assertEqual(restarted.get("/api/session").json()["id"], str(owner))
            self.assertEqual(restarted.post("/api/logout").status_code, 200)
        self.assertEqual(client.get("/api/session").status_code, 401)

    def test_anonymous_and_cross_site_requests_are_rejected(self):
        client = TestClient(api.app)
        for path in ("/api/session", "/api/dashboard", "/api/chats", "/api/practice/current"):
            self.assertEqual(client.get(path).status_code, 401)
        self.assertEqual(client.post("/api/logout", headers={"sec-fetch-site":"cross-site"}).status_code, 403)
        malformed = client.post("/api/login", json={"username":"student", "password":"x"*257})
        self.assertEqual(malformed.status_code, 422)
        self.assertNotIn("x"*257, malformed.text)

    def test_self_registration_creates_normal_account_and_starts_session(self):
        client = TestClient(api.app, base_url="https://testserver")
        name = "new-" + uuid4().hex
        credentials = {"username": name, "password": PASSWORD, "password_confirmation": PASSWORD}
        with patch.dict(os.environ, {"FEYNMAN_ALLOW_REGISTRATION":"true"}):
            self.assertTrue(client.get("/api/registration").json()["open"])
            invalid = client.post("/api/register", json={**credentials, "password_confirmation":"wrong"})
            self.assertEqual(invalid.status_code, 422)
            registered = client.post("/api/register", json={**credentials, "is_admin":True})
            self.assertEqual(registered.status_code, 201, registered.text)
            self.assertFalse(registered.json()["is_admin"])
            self.assertEqual(client.get("/api/session").json()["username"], name)
            self.assertEqual(client.post("/api/register", json=credentials).status_code, 409)
        with patch.dict(os.environ, {"FEYNMAN_ALLOW_REGISTRATION":"false"}):
            self.assertFalse(client.get("/api/registration").json()["open"])
            self.assertEqual(client.post("/api/register", json=credentials).status_code, 403)

    def test_qa_once_and_history_isolation(self):
        client, owner = self.browser()
        other, _ = self.browser()
        chat = str(uuid4())
        actor = Mock(last_call=record(), last_conversation_id=None, last_monitor_error=None,
                     session_id=str(uuid4()))
        actor.last_call.timestamp = datetime.now(timezone.utc)
        actor.last_call.purpose = "qa_answer"
        actor.last_call.user_answer = None
        actor.rag.return_value = "模型回答"
        payload = {"question":"测试问题", "chat_id":chat, "request_id":str(uuid4())}
        with patch.object(api, "create_assistant", return_value=actor) as factory:
            first = client.post("/api/qa", json=payload)
            self.assertEqual(first.status_code, 200, first.text)
            second = client.post("/api/qa", json=payload)
            self.assertEqual(first.json(), second.json())
            actor.rag.assert_called_once_with("测试问题", history=[])
            factory.assert_called_once_with(owner_id=owner)
            self.assertEqual(client.post("/api/qa", json={**payload,"question":"changed"}).status_code, 409)
        self.assertEqual(client.get("/api/chats").json()[0]["chat_id"], chat)
        self.assertEqual(client.get(f"/api/chats/{chat}/history").json()[0]["answer"], "模型回答")
        self.assertEqual(other.get("/api/chats").json(), [])
        self.assertEqual(other.get(f"/api/chats/{chat}/history").json(), [])
        self.assertEqual(client.post("/api/qa", json={**payload,"question":"  "}).status_code, 422)

    def simulate_agent(self, *turns):
        models = [FakeToolModel(messages=iter(messages)) for messages in turns]
        self.enterContext(patch.dict(os.environ, {"DASHSCOPE_MODEL": "test-model"}))
        self.enterContext(patch("agent.langchain_framework.init_chat_model", side_effect=models))
        index = self.enterContext(patch("agent.langchain_tools.get_index"))
        return index.return_value.search

    def test_trace_downvote_recovers_only_the_rated_turn(self):
        client, owner = self.browser()
        chat = str(uuid4())
        first = {"question": "什么是概率密度？", "chat_id": chat, "request_id": str(uuid4())}
        second = {"question": "再解释一下", "chat_id": chat, "request_id": str(uuid4())}
        search = self.simulate_agent(responses(), [responses()[-1]])
        search.return_value = [{"知识点id": "k2"}, {"知识点id": "k1"}]
        answer = client.post("/api/qa", json=first)
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertIsNone(answer.json()["save_warning"])
        self.assertEqual(client.post("/api/qa", json=first).json(), answer.json())
        followup = client.post("/api/qa", json=second)
        self.assertEqual(followup.status_code, 200, followup.text)
        self.assertIsNone(followup.json()["save_warning"])
        search.assert_called_once_with("密度", course="概率论")

        rated_id = answer.json()["record_id"]
        vote = client.post("/api/feedback", json={"record_id": rated_id, "score": -1})
        self.assertEqual(vote.status_code, 200, vote.text)
        history = client.get(f"/api/chats/{chat}/history").json()
        self.assertEqual([row["record_id"] for row in history], [rated_id, followup.json()["record_id"]])
        with get_db_connection() as conn:
            turn = conn.execute(
                """SELECT c.session_id FROM feedback f JOIN conversations c ON c.id = f.conversation_id
                   WHERE f.id = %s AND f.score = -1 AND f.source = 'user'
                     AND f.user_id = %s AND c.owner_id = %s""",
                (vote.json()["id"], str(owner), owner),
            ).fetchone()
            self.assertIsNotNone(turn)
            session_id, = turn
            self.assertEqual(session_id, history[0]["session_id"])
            self.assertNotEqual(session_id, history[1]["session_id"])
            calls = conn.execute(
                """SELECT id, total_tokens, prompt FROM conversations
                   WHERE owner_id = %s AND session_id = %s ORDER BY id""", (owner, session_id),
            ).fetchall()
            self.assertEqual([row[1] for row in calls], [15, 25])
            self.assertEqual(calls[-1][0], rated_id)
            self.assertIn("k2", calls[-1][2])
            tools = conn.execute(
                """SELECT tool_call_id, tool_name, tool_args, status, result_ids
                   FROM tool_calls WHERE owner_id = %s AND session_id = %s""", (owner, session_id),
            ).fetchall()
            self.assertEqual(tools, [("call1", "search", {"query": "密度"}, "success", ["k2", "k1"])])
            other_tools = conn.execute(
                "SELECT COUNT(*) FROM tool_calls WHERE owner_id = %s AND session_id = %s",
                (owner, history[1]["session_id"]),
            ).fetchone()
            self.assertEqual(other_tools, (0,))

    def test_feedback_investigation(self):
        client, owner = self.browser()
        search = self.simulate_agent(feedback_lab.scripted_turn(), [responses()[-1]])
        search.side_effect = feedback_lab.search_fixture
        chat = str(uuid4())
        answer = client.post("/api/qa", json={
            "question": feedback_lab.QUESTION, "chat_id": chat, "request_id": str(uuid4()),
        })
        self.assertEqual(answer.status_code, 200, answer.text)
        self.assertIsNone(answer.json()["save_warning"])
        followup = client.post("/api/qa", json={
            "question": "先到这里。", "chat_id": chat, "request_id": str(uuid4()),
        })
        self.assertEqual(followup.status_code, 200, followup.text)
        rated_id = answer.json()["record_id"]
        vote = client.post("/api/feedback", json={"record_id": rated_id, "score": -1})
        self.assertEqual(vote.status_code, 200, vote.text)
        feedback_id = vote.json()["id"]
        if os.getenv("FEYNMAN_TRACE_LAB") == "feedback":
            feedback_lab.investigate(feedback_id, owner)

        with self.assertRaises(LookupError):
            feedback_lab.lookup(feedback_id, uuid4())
        trace = feedback_lab.lookup(feedback_id, owner)
        self.assertEqual(trace["feedback"]["conversation_id"], rated_id)
        self.assertEqual(len(trace["model_calls"]), 2)
        self.assertEqual(len(trace["tool_calls"]), 1)
        self.assertIsNone(get_trace_by_session(trace["session_id"], uuid4()))
        self.assertEqual(len(trace["messages"]), 1)
        message = trace["messages"][0]
        self.assertEqual(message["tool_call_id"], trace["tool_calls"][0]["tool_call_id"])
        received = [doc["知识点id"] for doc in json.loads(message["content"])]
        self.assertEqual(received, trace["tool_calls"][0]["result_ids"])
        self.assertEqual(received, ["prob-cont-uniform-001"])

    def test_week_one_investigation(self):
        client, owner = self.browser()
        search = self.simulate_agent(*feedback_lab.exam_turns())
        search.side_effect = feedback_lab.exam_search
        chat = str(uuid4())
        replies = []
        for question in (feedback_lab.EXAM_FIRST, feedback_lab.EXAM_FOLLOWUP):
            response = client.post("/api/qa", json={
                "question": question, "chat_id": chat, "request_id": str(uuid4()),
            })
            self.assertEqual(response.status_code, 200, response.text)
            reply = response.json()
            self.assertIsNone(reply["save_warning"])
            self.assertIsNone(reply["history_warning"])
            replies.append(reply)

        rated_id = replies[-1]["record_id"]
        vote = client.post("/api/feedback", json={"record_id": rated_id, "score": -1})
        self.assertEqual(vote.status_code, 200, vote.text)
        feedback_id = vote.json()["id"]
        trace = feedback_lab.lookup(feedback_id, owner)
        self.assertEqual(trace["feedback"]["conversation_id"], rated_id)
        self.assertEqual(len(trace["model_calls"]), 3)
        self.assertTrue(all(row["question"] == feedback_lab.EXAM_FOLLOWUP for row in trace["model_calls"]))
        context = json.loads(trace["model_calls"][0]["prompt"])
        self.assertEqual([msg["content"] for msg in context if msg["type"] in ("human", "ai")],
                         [feedback_lab.EXAM_FIRST, replies[0]["answer"], feedback_lab.EXAM_FOLLOWUP])
        self.assertEqual(len(trace["tool_calls"]), len(feedback_lab.EXAM_SEARCHES))
        for tool, message in zip(trace["tool_calls"], trace["messages"], strict=True):
            self.assertEqual(tool["status"], "success")
            self.assertEqual(tool["tool_call_id"], message["tool_call_id"])
            self.assertEqual(tool["result_ids"], feedback_lab.EXAM_SEARCHES[tool["tool_args"]["query"]])
            self.assertEqual(tool["result_ids"], [doc["知识点id"] for doc in json.loads(message["content"])])
        if os.getenv("FEYNMAN_TRACE_LAB") == "exam":
            feedback_lab.investigate(feedback_id, owner, exam=True)

    def test_trace_distinguishes_empty_search_from_timeout(self):
        client, owner = self.browser()
        search = self.simulate_agent(responses(), responses())
        search.side_effect = [[], TimeoutError("fixture timeout")]
        empty = client.post("/api/qa", json={"question": "空检索", "request_id": str(uuid4())})
        self.assertEqual(empty.status_code, 200, empty.text)
        with self.assertLogs(api.log, level="ERROR") as captured:
            timeout = client.post("/api/qa", json={"question": "超时", "request_id": str(uuid4())})
        self.assertEqual(timeout.status_code, 503, timeout.text)

        with get_db_connection() as conn:
            rows = conn.execute(
                """SELECT t.status, t.result_ids, t.result_ids IS NULL, t.error_type, COUNT(c.id),
                          t.session_id
                   FROM tool_calls t LEFT JOIN conversations c
                     ON c.owner_id = t.owner_id AND c.session_id = t.session_id
                   WHERE t.owner_id = %s GROUP BY t.id ORDER BY t.id""", (owner,),
            ).fetchall()
        if os.getenv("FEYNMAN_TRACE_LAB"):
            self.show_trace((empty, timeout), owner, rows, captured.records)
        self.assertEqual([row[:5] for row in rows], [
            ("success", [], False, None, 2),
            ("timeout", None, True, "TimeoutError", 1),
        ])

    def show_trace(self, replies, owner, rows, logs):
        print("\nPOST /api/qa · 真实 PostgreSQL，模拟模型与检索", flush=True)
        for number, reply in enumerate(replies, 1):
            print(f"请求 {number} | HTTP {reply.status_code} | record_id={reply.json().get('record_id')}")
        for session in dict.fromkeys(row[5] for row in rows):
            print_trace(get_trace_by_session(session, owner), show_content=True)
        for log in logs:
            print(f"\n{log.levelname} {log.name} | {log.getMessage()}", flush=True)
            if os.getenv("FEYNMAN_TRACE_LAB") == "stack" and log.exc_info:
                error_type, error, stack = log.exc_info
                for frame in traceback.extract_tb(stack):
                    path = Path(frame.filename)
                    if path.is_relative_to(api.ROOT) and ".venv" not in path.parts:
                        print(f"  {path.relative_to(api.ROOT)}:{frame.lineno} in {frame.name} | {frame.line}")
                print(f"{error_type.__name__}: {error}", flush=True)

    def test_practice_is_restored_with_same_private_knowledge(self):
        client, _ = self.browser()
        other, _ = self.browser()
        exercise_id = str(uuid4())
        snapshot = {"question":"学生问题", "knowledge":[{"主题":"贝叶斯公式"}]}
        ask = Mock(session_id=exercise_id, last_call=record(),
                   last_conversation_id=None, last_monitor_error=None)
        judge = Mock(session_id=exercise_id, last_call=record(),
                     last_conversation_id=None, last_monitor_error=None)
        ask.ask.return_value = (snapshot["question"], None)
        ask.snapshot.return_value = snapshot
        result = {"reasoning":"测试", "score":"good", "missing_points":[], "errors":[], "suggestion":"举例"}
        judge.judge.return_value = (SimpleNamespace(model_dump=lambda: result), None)
        with patch.object(api, "model_client", return_value=Mock()), \
             patch.object(api, "PracticeWithRecord", side_effect=[ask, judge]):
            response = client.post("/api/practice/questions", json={
                "section":"随机事件与概率", "topic":"全概率与贝叶斯公式", "request_id":str(uuid4())})
            self.assertEqual(response.status_code, 200, response.text)
            ask.ask.assert_called_once_with("随机事件与概率", "全概率与贝叶斯公式")
            self.assertNotIn("knowledge", response.json())
            self.assertIsNone(other.get("/api/practice/current").json())
            payload = {"user_answer":"我的解释", "request_id":str(uuid4())}
            self.assertEqual(other.post(f"/api/practice/{exercise_id}/judge", json=payload).status_code, 409)
            resumed = TestClient(api.app, base_url="https://testserver", cookies=client.cookies)
            self.assertEqual(resumed.get("/api/practice/current").json()["question"], response.json())
            judged = resumed.post(f"/api/practice/{exercise_id}/judge", json=payload)
            self.assertEqual(judged.status_code, 200, judged.text)
            self.assertEqual(judged.json()["evaluation"], result)
            self.assertEqual(resumed.post(f"/api/practice/{exercise_id}/judge", json=payload).json(), judged.json())
            self.assertEqual(resumed.get("/api/practice/current").json()["result"], judged.json())
            judge.restore.assert_called_once_with(snapshot)
            judge.judge.assert_called_once_with("我的解释")

    def test_feedback_and_dashboard_scope(self):
        client, owner = self.browser()
        other, _ = self.browser()
        admin, _ = self.browser(admin=True)
        with get_db_connection() as conn:
            rec, = conn.execute(
                """INSERT INTO conversations
                   (question,answer,course,model,instructions,prompt,prompt_tokens,completion_tokens,
                    total_tokens,response_time,cost,timestamp,owner_id)
                   VALUES ('q','a','概率论','test','internal','private',1,1,2,0.1,0,NOW(),%s)
                   RETURNING id""",
                (owner,),
            ).fetchone()
        self.assertEqual(other.post("/api/feedback", json={"record_id":rec,"score":1}).status_code, 403)
        self.assertEqual(client.post("/api/feedback", json={"record_id":rec,"score":0}).status_code, 422)
        vote = client.post("/api/feedback", json={"record_id":rec,"score":1}).json()
        revised = client.post("/api/feedback", json={"record_id":rec,"score":-1}).json()
        self.assertEqual(vote["id"], revised["id"])
        self.assertEqual(other.get("/api/dashboard").json()["records"], [])
        personal = client.get("/api/dashboard").json()
        self.assertEqual(personal["feedback"], {"up":0,"down":1})
        self.assertIsNone(personal["records"][0]["prompt"])
        self.assertIn("private", [row["prompt"] for row in admin.get("/api/dashboard").json()["records"]])

    def test_conflicting_in_flight_request_and_uncertain_retry(self):
        client, _ = self.browser()
        started, unblock = Event(), Event()
        payload = {"question":"并发测试", "request_id":str(uuid4())}
        def run_model(question):
            started.set()
            if not unblock.wait(10):
                raise TimeoutError("fixture did not release model")
            raise RuntimeError("simulated uncertain provider response")

        actor = Mock()
        actor.rag.side_effect = run_model
        with patch.object(api, "create_assistant", return_value=actor), ThreadPoolExecutor() as pool:
            in_flight = pool.submit(client.post, "/api/qa", json=payload)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(client.post("/api/qa", json=payload).status_code, 429)
            finally:
                unblock.set()
            self.assertEqual(in_flight.result(10).status_code, 503)
            self.assertEqual(client.post("/api/qa", json=payload).status_code, 409)
            actor.rag.assert_called_once()
