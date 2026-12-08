"""React Web API with PostgreSQL-backed user and learning state."""
import logging
import os
import sys
from copy import copy
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'monitoring'), str(ROOT / 'evaluation'), str(ROOT)]
from dotenv import load_dotenv
load_dotenv(ROOT / '.env')

from fastapi import Depends, FastAPI, HTTPException, Request, Response, Query
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAI, APIConnectionError, APITimeoutError
from pydantic import BaseModel, Field, field_validator
from typing import Literal

from assistant import create_assistant
from monitoring.init_db import get_db_connection
from practice_record import PracticeWithRecord
from practice.get_knowledge import get_sections, get_topics
from save_feedback import save_feedback
from save_history import save_history
from record_query import get_chat_list, get_history
from web_auth import User, current_user, login, logout, register, registration_open
from web_state import get_exercise, once, save_exercise, save_judgment

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def model_client():
    for name in ['DASHSCOPE_API_KEY', 'DASHSCOPE_BASE_URL', 'DASHSCOPE_MODEL']:
        if not os.getenv(name):
            raise HTTPException(503, f'后端缺少配置：{name}')
    return OpenAI(api_key=os.environ['DASHSCOPE_API_KEY'],
                  base_url=os.environ['DASHSCOPE_BASE_URL'], timeout=60.0, max_retries=0)


@asynccontextmanager
async def lifespan(app):
    yield
    if model_client.cache_info().currsize:
        model_client().close()
    model_client.cache_clear()


app = FastAPI(title='费曼学习 API', lifespan=lifespan)


@app.middleware('http')
async def browser_api(request, call_next):
    is_api = request.url.path.startswith('/api/')
    if is_api and request.method == 'POST' and request.headers.get('sec-fetch-site') in {'cross-site', 'same-site'}:
        return JSONResponse(status_code=403, content={'detail': '请在本网站提交请求'})
    response = await call_next(request)
    if is_api:
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.exception_handler(Exception)
async def unexpected(request, exc):
    log.error('Request failed: %s', request.url.path, exc_info=exc)
    if isinstance(exc, (APIConnectionError, APITimeoutError)):
        message = '模型连接暂时不稳定，请稍后重试。已保存的数据不受影响。'
    else:
        message = '本次操作未完成，请检查数据库、模型配置或后端终端日志。'
    return JSONResponse(status_code=503, content={'detail': message})


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    if request.url.path in {'/api/login', '/api/register'}:
        return JSONResponse(status_code=422, content={'detail': '请检查账号和密码格式'})
    return await request_validation_exception_handler(request, exc)


class Operation(BaseModel):
    request_id: UUID


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class Registration(Credentials):
    password_confirmation: str = Field(min_length=1, max_length=256)


class Question(Operation):
    question: str = Field(min_length=1, max_length=6000)
    chat_id: UUID | None = None

    @field_validator('question')
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError('问题不能为空')
        return value.strip()


class PracticeQuestion(Operation):
    section: str = Field(min_length=1, max_length=300)
    topic: str = Field(min_length=1, max_length=300)


class Explanation(Operation):
    user_answer: str = Field(min_length=1, max_length=12000)

    @field_validator('user_answer')
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError('解释不能为空')
        return value.strip()


class Feedback(BaseModel):
    record_id: int = Field(gt=0)
    score: Literal[-1, 1]


def monitor_result(actor):
    record = actor.last_call
    rid = actor.last_conversation_id
    return {
        'record_id': rid,
        'save_warning': '结果已生成，但监控记录保存失败，暂不能提交反馈。'
                        if actor.last_monitor_error else None,
        'usage': {'input_tokens': record.prompt_tokens, 'output_tokens': record.completion_tokens,
                  'total_tokens': record.total_tokens, 'seconds': record.response_time,
                  'estimated_cost': record.cost, 'currency': 'CNY', 'model': record.model}
                 if record else None,
    }


def session_info(user):
    return {'id': user.id, 'username': user.username, 'is_admin': user.is_admin,
            'model': os.getenv('DASHSCOPE_MODEL', '')}


@app.post('/api/login')
def login_user(body: Credentials, request: Request, response: Response):
    address = request.client.host if request.client else 'unknown'
    return session_info(login(body.username, body.password, address, response))


@app.get('/api/registration')
def registration_status():
    return {'open': registration_open()}


@app.post('/api/register', status_code=201)
def register_user(body: Registration, request: Request, response: Response):
    if body.password != body.password_confirmation:
        raise HTTPException(422, '两次密码输入不一致')
    address = request.client.host if request.client else 'unknown'
    return session_info(register(body.username, body.password, address, response))


@app.post('/api/logout')
def logout_user(request: Request, response: Response):
    logout(request, response)
    return {'signed_out': True}


@app.get('/api/session')
def get_session(user: User = Depends(current_user)):
    return session_info(user)


@app.get('/api/health')
def health():
    try:
        with get_db_connection() as conn:
            conn.execute('SELECT 1')
        return {'database': True}
    except Exception:
        return {'database': False}


@app.get('/readyz', include_in_schema=False)
def readiness():
    try:
        with get_db_connection() as conn:
            schema_ready, = conn.execute(
                """SELECT to_regclass('web_sessions') IS NOT NULL
                   AND to_regclass('web_exercises') IS NOT NULL
                   AND to_regclass('web_operations') IS NOT NULL"""
            ).fetchone()
            knowledge_ready = conn.execute('SELECT 1 FROM feynman_knowledge LIMIT 1').fetchone()
        ready = schema_ready and bool(knowledge_ready) and (DIST / 'index.html').is_file()
    except Exception:
        ready = False
    return JSONResponse(status_code=200 if ready else 503, content={'ready': ready})


@app.get('/api/sections')
def sections(user: User = Depends(current_user)):
    return get_sections('概率论')


@app.get('/api/topics')
def topics(section: str = Query(min_length=1, max_length=300), user: User = Depends(current_user)):
    return get_topics('概率论', section)


@app.get('/api/chats')
def chats(user: User = Depends(current_user)):
    return get_chat_list(owner_id=user.id)


@app.get('/api/chats/{chat_id}/history')
def chat_history(chat_id: UUID, user: User = Depends(current_user)):
    return get_history(limit=None, chat_id=str(chat_id), owner_id=user.id)


@app.post('/api/qa')
def qa(body: Question, user: User = Depends(current_user)):
    def action(conn):
        # 在保存本轮之前读取同一聊天的旧问答，当前问题由Agent自己追加。
        history = []
        if body.chat_id is not None:
            rows = get_history(limit=None, chat_id=str(body.chat_id), owner_id=user.id)
            for row in rows:
                history.append({'role': 'user', 'content': row['question']})
                history.append({'role': 'assistant', 'content': row['answer']})
        actor = create_assistant(owner_id=user.id)
        answer = (actor.rag(body.question, history=history)
                  if body.chat_id is not None else actor.rag(body.question))
        result = monitor_result(actor)
        history_id = None
        history_warning = None
        if body.chat_id is not None:
            try:
                # 只存整次任务的最终问答，不在模型调用记录循环中重复保存。
                record = copy(actor.last_call)
                if record is None:
                    raise ValueError('没有可保存的最终调用记录')
                record.chat_id = str(body.chat_id)
                record.owner_id = user.id
                record.session_id = actor.session_id
                record.answer = answer
                history_id = save_history(
                    record, body.question, '概率论',
                    conversation_id=actor.last_conversation_id,
                    usage=result['usage'],
                )
            except Exception:
                log.exception('Chat history save failed')
                history_warning = '答案已生成，但聊天历史保存失败；当前答案仍可查看。'
        return {'question': body.question, 'answer': answer,
                # 当前Agent未单独返回引用列表；不额外搜索或替换工具。
                'sources': [],
                'chat_id': str(body.chat_id) if body.chat_id else None,
                'history_id': history_id, 'history_warning': history_warning,
                **result}
    return once(user.id, 'qa', body, action)


@app.get('/api/practice/current')
def current_practice(user: User = Depends(current_user)):
    with get_db_connection() as conn:
        exercise = get_exercise(conn, user.id)
    return {'question': exercise[2], 'result': exercise[3]} if exercise else None


@app.post('/api/practice/questions')
def practice_question(body: PracticeQuestion, user: User = Depends(current_user)):
    def action(conn):
        actor = PracticeWithRecord(model_client(), owner_id=user.id)
        try:
            question, _ = actor.ask(body.section, body.topic)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        result = {'exercise_id': actor.session_id, 'question': question,
                  'section': body.section, 'topic': body.topic, **monitor_result(actor)}
        save_exercise(conn, user.id, UUID(actor.session_id), actor.snapshot(), result)
        return result
    return once(user.id, 'practice-question', body, action)


@app.post('/api/practice/{exercise_id}/judge')
def practice_judge(exercise_id: UUID, body: Explanation, user: User = Depends(current_user)):
    def action(conn):
        exercise = get_exercise(conn, user.id)
        if exercise is None or exercise[0] != exercise_id:
            raise HTTPException(409, '练习已过期或已换题，请重新出题')
        actor = PracticeWithRecord(model_client(), session_id=str(exercise_id), owner_id=user.id)
        actor.restore(exercise[1])
        result, _ = actor.judge(body.user_answer)
        response = {'exercise_id': actor.session_id, 'user_answer': body.user_answer,
                    'evaluation': result.model_dump(), **monitor_result(actor)}
        save_judgment(conn, user.id, response)
        return response
    return once(user.id, 'practice-judge:' + str(exercise_id), body, action)


@app.post('/api/feedback')
def feedback(body: Feedback, user: User = Depends(current_user)):
    with get_db_connection() as conn:
        owned = conn.execute(
            'SELECT 1 FROM conversations WHERE id = %s AND owner_id = %s',
            (body.record_id, user.id),
        ).fetchone()
    if not owned:
        raise HTTPException(403, '此记录不属于当前账号')
    fid = save_feedback(body.record_id, 'user', score=body.score, user_id=str(user.id))
    return {'id': fid, 'score': body.score}


@app.get('/api/dashboard')
def dashboard(limit: int = Query(default=50, ge=1, le=200), user: User = Depends(current_user)):
    owner = None if user.is_admin else user.id
    scope = (owner, owner)
    with get_db_connection() as conn:
        stats = conn.execute('''SELECT COUNT(*), COALESCE(SUM(total_tokens),0),
            COALESCE(SUM(cost),0), COALESCE(AVG(response_time),0) FROM conversations
            WHERE %s::uuid IS NULL OR owner_id = %s''', scope).fetchone()
        daily = conn.execute('''SELECT (timestamp AT TIME ZONE 'Asia/Shanghai')::date AS day,
            COUNT(*), SUM(total_tokens), SUM(cost) FROM conversations
            WHERE %s::uuid IS NULL OR owner_id = %s
            GROUP BY day ORDER BY day DESC LIMIT 14''', scope).fetchall()
        votes = conn.execute('''SELECT COUNT(*) FILTER (WHERE score=1),
            COUNT(*) FILTER (WHERE score=-1) FROM feedback f
            JOIN conversations c ON c.id = f.conversation_id
            WHERE source='user' AND (%s::uuid IS NULL OR c.owner_id = %s)''', scope).fetchone()
        records = conn.execute('''SELECT id, question, answer, purpose, model, total_tokens,
            response_time, cost, timestamp, session_id, user_answer,
            CASE WHEN %s THEN prompt END, CASE WHEN %s THEN instructions END
            FROM conversations WHERE %s::uuid IS NULL OR owner_id = %s
            ORDER BY timestamp DESC, id DESC LIMIT %s''',
            (user.is_admin, user.is_admin, *scope, limit)).fetchall()
    return {'scope':'database' if user.is_admin else 'account',
            'stats':dict(zip(['calls','tokens','cost','seconds'],stats)),
            'daily':[dict(zip(['date','calls','tokens','cost'],r)) for r in reversed(daily)],
            'feedback':{'up':votes[0], 'down':votes[1]},
            'records':[dict(zip(['id','question','answer','purpose','model','tokens','seconds',
                'cost','timestamp','session_id','user_answer','prompt','instructions'],r)) for r in records]}


DIST = ROOT / 'frontend' / 'dist'
if DIST.exists():
    app.mount('/assets', StaticFiles(directory=DIST / 'assets'), name='assets')


@app.get('/', include_in_schema=False)
def frontend():
    if not (DIST / 'index.html').exists():
        raise HTTPException(503, '前端尚未构建，请在frontend执行npm run build')
    return FileResponse(DIST / 'index.html')
