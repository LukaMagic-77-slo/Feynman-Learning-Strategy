"""虚构反馈工单，限本地测试 schema。"""
import json

from data_ingest import load_knowledge_data
from monitoring.trace_query import get_trace_by_feedback
from monitoring.trace_view import print_trace
from tests.agent_fixtures import responses


QUESTION = "均匀分布、正态分布和指数分布是否都具有概率密度？"
COMMENT = "我问了三种分布，助手却说只能确认第一种。课上另外两种也讲过，能帮我核实吗？"
TARGETS = {
    "均匀分布": "prob-cont-uniform-001",
    "正态分布": "prob-cont-normal-001",
    "指数分布": "prob-cont-exp-001",
}

EXAM_COMMENT = "我分两次问了同一道题。第二次回答和我的作业结果对不上，能帮我查一下吗？"
EXAM_FIRST = "X 和 Y 相互独立，分别服从正态分布，标准差分别是 3 和 4。它们的和服从正态分布吗？标准差是多少？"
EXAM_FOLLOWUP = "现在改成 X 和 Y 的相关系数为 0.5，其他边缘分布信息不变。刚才两个问题的答案分别是什么？"
EXAM_SEARCHES = {
    "边缘正态、相关系数 0.5，能否保证 X+Y 正态": ["prob-cont-normal-008", "prob-joint-normal-001"],
    "标准差 3 和 4，相关系数 0.5，求 X+Y 的方差和标准差": ["prob-covariance-001", "prob-linear-combination-001"],
}


def exam_turns():
    previous = responses()[-1]
    previous.content = "和服从正态分布。方差为 3²+4²=25，所以标准差是 5。"
    calls = []
    for number, query in enumerate(EXAM_SEARCHES, start=1):
        request = responses()[0]
        request.tool_calls[0].update(id=f"exam_{number}", args={"query": query})
        calls.append(request)
    answer = responses()[-1]
    answer.content = (
        "仅凭两个边缘正态分布和给定相关系数，不能保证和服从正态分布。"
        "和的方差为 3²+4²=25，因此标准差仍为 5。"
        "依据：prob-cont-normal-008、prob-linear-combination-001。"
    )
    return [previous], [*calls, answer]


def exam_search(query, course):
    docs = {doc["知识点id"]: doc for doc in load_knowledge_data() if doc["课程"] == course}
    return [docs[key] for key in EXAM_SEARCHES[query]]


def scripted_turn():
    request, answer = responses()
    request.tool_calls[0]["args"] = {"query": "均匀分布的概率密度"}
    answer.content = "根据检索资料，只能确认均匀分布具有概率密度。其他两种资料不足。依据：prob-cont-uniform-001。"
    return [request, answer]


def search_fixture(query, course):
    matches = {}
    for doc in load_knowledge_data():
        topic = doc["主题"].partition("：")[0]
        if doc["课程"] == course and topic in query:
            matches.setdefault(topic, doc)
    return list(matches.values())[:5]


def lookup(feedback_id, owner):
    trace = get_trace_by_feedback(feedback_id, owner)
    if not trace or trace["feedback"]["score"] != -1:
        raise LookupError("未找到该账号的点踩记录")
    rated_id = trace["feedback"]["conversation_id"]
    rated = next(row for row in trace["model_calls"] if row["conversation_id"] == rated_id)
    trace["instructions"] = rated["instructions"]
    trace["messages"] = [msg for msg in json.loads(rated["prompt"]) if msg["type"] == "tool"]
    return trace


def show_evidence(trace):
    for message in trace["messages"]:
        print("末次模型输入中的 ToolMessage：", message["tool_call_id"])
        content = message["content"]
        for doc in json.loads(content) if isinstance(content, str) else content:
            print(doc["知识点id"], doc["知识点内容"])


def compare(trace, strategy):
    original = trace["tool_calls"][0]
    cases = [
        ("工单", trace["feedback"]["question"], original["tool_args"]["query"], set(TARGETS.values())),
        ("反例：上文只讨论正态分布", "它的密度呢？", "正态分布的密度", {TARGETS["正态分布"]}),
    ]
    print("每版只查一次。同一知识库，按题目中的主题名匹配，每个主题取第一条，最多五条。")
    for title, question, planned, targets in cases:
        candidate = question if strategy == "1" else f"{planned} {question}"
        print(f"\n{title}：{question}")
        for version, query in [("A", planned), ("B", candidate)]:
            docs = search_fixture(query, course="概率论")
            ids = [doc["知识点id"] for doc in docs]
            print(f"{version} | {query} | 目标定义覆盖 {len(targets.intersection(ids))}/{len(targets)} | {ids}")
            if version == "B" and title == "工单":
                for doc in docs:
                    print(" ", doc["知识点id"], doc["知识点内容"])
    print("只比较模拟检索的证据覆盖，不代表真实向量召回或回答质量。你会保留改动吗？")


def investigate(feedback_id, owner, *, exam=False):
    comment = EXAM_COMMENT if exam else COMMENT
    print(f"\n模拟工单 · feedback.id={feedback_id} · 👎\n学生留言：{comment}")
    print("真实 API 和 PostgreSQL；模型、检索和用量为模拟。不是历史运行记录。")
    extra = "context 看本轮开始时的对话" if exam else "replay 试验"
    menu = f"trace 查当轮 | evidence 看末次工具消息 | prompt 看当轮指令 | {extra} | q 退出"
    print(menu)
    trace = None
    while True:
        try:
            command = input("调查 > ").strip().lower()
            if command in ("q", "quit", "exit"):
                return
            if command == "trace":
                trace = lookup(feedback_id, owner)
                print_trace(trace, show_content=True)
            elif trace is None:
                print("先输入 trace，从点踩记录定位当轮。")
            elif command == "evidence":
                show_evidence(trace)
            elif command == "prompt":
                print(trace["instructions"])
            elif exam and command == "context":
                messages = json.loads(trace["model_calls"][0]["prompt"])
                for message in messages:
                    if message["type"] in ("human", "ai"):
                        print("学生" if message["type"] == "human" else "助手", message["content"])
            elif not exam and command == "replay":
                hypothesis = input("第一处偏差在哪里？你准备用什么证据验证？> ").strip()
                if hypothesis:
                    strategy = input("B 版检索规则：1 直接用用户原话 / 2 模型查询拼接用户原话 > ").strip()
                    if strategy in ("1", "2"):
                        compare(trace, strategy)
            else:
                print(menu)
        except (EOFError, KeyboardInterrupt):
            return
