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
    """在概率论全课程知识库中查找与问题最相关的五条知识，覆盖各章节。"""
    return get_index().search(query, course="概率论")
