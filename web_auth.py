"""Web accounts and opaque, revocable PostgreSQL-backed sessions."""
import argparse
import hashlib
import hmac
import os
import re
import secrets
from dataclasses import dataclass
from getpass import getpass
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, Response

from monitoring.init_db import get_db_connection


COOKIE = "feynman_login"
SESSION_HOURS = 24
USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,63}")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


@dataclass(frozen=True)
class User:
    id: UUID
    username: str
    is_admin: bool


def password_digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024**2)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{password_digest(password, salt).hex()}"


def verify_password(password, stored):
    salt, expected = stored.split(":") if stored else ("00" * 16, "00" * 64)
    digest_matches = hmac.compare_digest(password_digest(password, bytes.fromhex(salt)).hex(), expected)
    return digest_matches and stored is not None


def session_digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def check_attempts(key, maximum):
    with get_db_connection() as conn:
        attempts, = conn.execute(
            """INSERT INTO web_login_limits (client_address, window_start, attempts)
               VALUES (%s, date_trunc('minute', now()), 1)
               ON CONFLICT (client_address) DO UPDATE SET
                   attempts = CASE WHEN web_login_limits.window_start = EXCLUDED.window_start
                       THEN web_login_limits.attempts + 1 ELSE 1 END,
                   window_start = EXCLUDED.window_start
               RETURNING attempts""",
            (key,),
        ).fetchone()
    if attempts > maximum:
        raise HTTPException(429, "请求过多，请稍后再试", headers={"Retry-After": "60"})


def create_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    conn.execute(
        """INSERT INTO web_sessions (token_hash, user_id, expires_at)
           VALUES (%s, %s, now() + %s * interval '1 hour')""",
        (session_digest(token), user_id, SESSION_HOURS),
    )
    return token


def set_session_cookie(response, token):
    response.set_cookie(
        COOKIE, token, max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict",
        secure=os.getenv("FEYNMAN_COOKIE_SECURE", "true").lower() != "false",
    )


def login(username, password, client_address, response):
    check_attempts(client_address, 15)
    with get_db_connection() as conn:
        row = conn.execute(
            "SELECT id, username, is_admin, password_hash FROM web_users WHERE username = %s FOR SHARE",
            (username.strip().lower(),),
        ).fetchone()
        if not verify_password(password, row[3] if row else None):
            raise HTTPException(401, "账号或密码错误")
        token = create_session(conn, row[0])
    set_session_cookie(response, token)
    return User(*row[:3])


def registration_open():
    return os.getenv("FEYNMAN_ALLOW_REGISTRATION", "true").lower() == "true"


def register(username, password, client_address, response):
    if not registration_open():
        raise HTTPException(403, "自助注册暂未开放")
    username = username.strip().lower()
    if not USERNAME.fullmatch(username) or len(password) < 12:
        raise HTTPException(422, "账号须为 3–64 位字母、数字、点、下划线或连字符，密码至少 12 个字符")
    check_attempts("register:" + client_address, 5)
    password_hash = hash_password(password)
    user = User(uuid4(), username, False)
    with get_db_connection() as conn:
        added = conn.execute(
            """INSERT INTO web_users (id, username, password_hash)
               VALUES (%s, %s, %s) ON CONFLICT (username) DO NOTHING RETURNING id""",
            (user.id, user.username, password_hash),
        ).fetchone()
        if added is None:
            raise HTTPException(409, "该账号名已被使用")
        token = create_session(conn, user.id)
    set_session_cookie(response, token)
    return user


def current_user(request: Request):
    token = request.cookies.get(COOKIE, "")
    if TOKEN.fullmatch(token):
        with get_db_connection() as conn:
            row = conn.execute(
                """SELECT u.id, u.username, u.is_admin FROM web_sessions s
                   JOIN web_users u ON u.id = s.user_id
                   WHERE s.token_hash = %s AND s.expires_at > now()""",
                (session_digest(token),),
            ).fetchone()
        if row:
            return User(*row)
    raise HTTPException(401, "请先登录")


def logout(request, response):
    token = request.cookies.get(COOKIE, "")
    if TOKEN.fullmatch(token):
        with get_db_connection() as conn:
            conn.execute("DELETE FROM web_sessions WHERE token_hash = %s", (session_digest(token),))
    response.delete_cookie(COOKIE)


def main():
    parser = argparse.ArgumentParser(description="创建受邀账号或重设密码")
    parser.add_argument("username")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--admin", action="store_true")
    mode.add_argument("--reset-password", action="store_true")
    args = parser.parse_args()
    username = args.username.strip().lower()
    if not USERNAME.fullmatch(username):
        parser.error("账号须为 3–64 位字母、数字、点、下划线或连字符")
    password = getpass("密码（至少 12 个字符）: ")
    if not 12 <= len(password) <= 256 or password != getpass("确认密码: "):
        parser.error("密码长度须为 12–256 个字符，两次输入须一致")
    password_hash = hash_password(password)
    with get_db_connection() as conn:
        if args.reset_password:
            row = conn.execute(
                "UPDATE web_users SET password_hash = %s WHERE username = %s RETURNING id",
                (password_hash, username),
            ).fetchone()
            if row is None:
                parser.error("账号不存在")
            conn.execute("DELETE FROM web_sessions WHERE user_id = %s", (row[0],))
        else:
            row = conn.execute(
                """INSERT INTO web_users (id, username, password_hash, is_admin)
                   VALUES (%s, %s, %s, %s) ON CONFLICT (username) DO NOTHING RETURNING id""",
                (uuid4(), username, password_hash, args.admin),
            ).fetchone()
            if row is None:
                parser.error("账号已存在")
    print("账号已更新")


if __name__ == "__main__":
    main()
