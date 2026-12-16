"""在本机开发库的隔离 schema 中运行问答异常排查练习。"""
import argparse
import os
from pathlib import Path
import unittest

from dotenv import dotenv_values
from psycopg.conninfo import conninfo_to_dict, make_conninfo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stack", action="store_true", help="显示 API 日志中的项目调用栈")
    mode.add_argument("--feedback", action="store_true", help="从模拟点踩开始，交互查询并重放检索")
    mode.add_argument("--exam", action="store_true", help="第一周独立排障工单")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    dsn = dotenv_values(root / ".env").get("DATABASE_URL")
    if not dsn:
        parser.error("请先在 feynman-web/.env 中配置本机 DATABASE_URL")
    config = conninfo_to_dict(dsn)
    if (config.get("host") not in ("localhost", "127.0.0.1") or config.get("port") != "5434"
            or config.get("dbname") != "feynman" or "hostaddr" in config or "service" in config):
        parser.error("不是预期的本机开发库，停止测试")
    config["host"] = "127.0.0.1"
    os.environ["FEYNMAN_TEST_DATABASE_URL"] = make_conninfo(**config)
    if args.exam:
        os.environ["FEYNMAN_TRACE_LAB"] = "exam"
        test = "test_week_one_investigation"
    elif args.feedback:
        os.environ["FEYNMAN_TRACE_LAB"] = "feedback"
        test = "test_feedback_investigation"
    else:
        os.environ["FEYNMAN_TRACE_LAB"] = "stack" if args.stack else "summary"
        test = "test_trace_distinguishes_empty_search_from_timeout"
    suite = unittest.defaultTestLoader.loadTestsFromName(f"tests.test_web_api.WebApiTests.{test}")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
