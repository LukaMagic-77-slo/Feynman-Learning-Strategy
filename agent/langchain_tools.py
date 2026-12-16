from langchain.tools import tool
from functools import lru_cache
from threading import Lock
from vector import create_vector_store

_index_lock = Lock()


@lru_cache(maxsize=1)
def _load_index():
    return create_vector_store()


def get_index():
    with _index_lock:
        return _load_index()


@tool
def search(query: str) -> list[dict]:
    """在概率论知识库中检索最相关的五条知识。

    query 应为语义完整、可独立理解的检索问题。

    - 保留用户问题中的全部核心数学概念。
    - 多对象比较或共同性质判断时，必须包含所有待分析对象。
    - 遇到指代词时，结合对话历史补全具体对象。
    - 不要在改写查询时丢失原问题的关键条件。
    """
    return get_index().search(query, course="概率论")
