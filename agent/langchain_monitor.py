import time
from langchain.agents.middleware import wrap_model_call, wrap_tool_call
from langchain.messages import AIMessage
from types import SimpleNamespace
from monitoring.call_record import LLMCallRecord, calculate_cost, ToolCallRecord
from monitoring.redaction import redact_data
import os
import json

def create_monitor(call_records):
    @wrap_model_call
    def monitor_model_call(request, handler):

        messages = list(request.messages)

        if request.system_message is not None:
            messages.insert(0, request.system_message)

        prompt_snapshot = json.dumps(
            [redact_data(message.model_dump(mode="json")) for message in messages],
            ensure_ascii=False,
        )

        start = time.perf_counter()
        response = handler(request)
        elapsed = time.perf_counter() - start

        for message in response.result:
            if not isinstance(message, AIMessage):
                continue
            usage = message.usage_metadata
            model = os.getenv("DASHSCOPE_MODEL")

            record = LLMCallRecord(
                model=model,
                prompt=prompt_snapshot,
                instructions=redact_data(request.system_message.text) if request.system_message else "",
                answer=redact_data(message.text),
                prompt_tokens=usage["input_tokens"],
                completion_tokens=usage["output_tokens"],
                total_tokens=usage["total_tokens"],
                response_time=elapsed,
                cost=calculate_cost(model, SimpleNamespace(**usage)),
            )

            call_records.append(record)
        return response
    return monitor_model_call

def create_tool_monitor(tool_records):
    @wrap_tool_call
    def monitor_tool_call(request, handler):
        status = "success"
        error_type = None
        result_ids = None

        start = time.perf_counter()
        try:
            response = handler(request)

        except TimeoutError:
            status = "timeout"
            error_type = "TimeoutError"
            raise

        except Exception as e:
            status = "error"
            error_type = type(e).__name__
            raise

        else:
            if isinstance(response.content, str):
                documents = json.loads(response.content) if response.content else []
            else:
                documents = response.content
            result_ids = [doc["知识点id"] for doc in documents if "知识点id" in doc]

        finally:
            elapsed = time.perf_counter() - start
            record = ToolCallRecord(
                tool_call_id=request.tool_call["id"],
                tool_name=request.tool_call["name"],
                tool_args=redact_data(request.tool_call["args"]),
                response_time=elapsed,
                result_ids=result_ids,
                status=status,
                error_type=error_type
            )
            tool_records.append(record)

        return response

    return monitor_tool_call
