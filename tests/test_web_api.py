import os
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
from monitoring.init_db import get_db_connection, init_db, init_feedback, init_history, init_web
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
