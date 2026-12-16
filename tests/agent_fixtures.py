from langchain.messages import AIMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel


class FakeToolModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


def responses():
    return [
        AIMessage(content="", tool_calls=[{"name":"search", "args":{"query":"密度"}, "id":"call1"}],
                  usage_metadata={"input_tokens":10,"output_tokens":5,"total_tokens":15}),
        AIMessage(content="答案", usage_metadata={"input_tokens":20,"output_tokens":5,"total_tokens":25}),
    ]
