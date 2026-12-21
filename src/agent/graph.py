"""LangGraph stateful agent orchestrating Ollama/OpenAI LLM + guardrailed MCP tools."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from src.agent.llm import SYSTEM_PROMPT, build_chat_model
from src.agent.mcp_adapter import load_mcp_tools
from src.agent.schemas import ChatResponse, ToolTraceItem
from src.core.config import Settings, get_settings
from src.core.logging import get_logger
from src.core.tracing import trace_span

logger = get_logger(__name__)


class AgentState(TypedDict):
    """Typed LangGraph state tracking message history and tool-loop steps."""

    messages: Annotated[list[BaseMessage], add_messages]
    step_count: int


def _normalize_tool_content(raw_content: Any) -> str:
    """Flatten ToolMessage or MCP tool output into a compact string."""
    if isinstance(raw_content, str):
        return raw_content
    if isinstance(raw_content, dict):
        return json.dumps(raw_content)
    if isinstance(raw_content, list):
        text_parts: list[str] = []
        for item in raw_content:
            if isinstance(item, dict) and "text" in item:
                text_parts.append(str(item["text"]))
            else:
                text_parts.append(str(item))
        return "\n".join(text_parts)
    return str(raw_content)


def _try_parse_json(raw: str) -> dict[str, Any] | None:
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except (ValueError, TypeError):
        return None
    return None


def _summarize_tool_payload(tool_name: str, parsed: dict[str, Any] | None, raw_str: str) -> str:
    if parsed is None:
        return raw_str[:180]
    if "error" in parsed:
        return f"Error: {parsed['error']}"[:180]
    if tool_name == "query_supply_chain_sql":
        return f"Returned {parsed.get('row_count', 0)} row(s)."
    if tool_name == "search_supply_chain_docs":
        cites = parsed.get("citations", [])
        return f"Retrieved {len(parsed.get('hits', []))} chunk(s) from {cites}."
    if tool_name == "predict_shipment_delay":
        prob = parsed.get("delay_probability")
        tier = parsed.get("risk_tier")
        return f"Predicted delay probability={prob} (tier={tier})."
    if tool_name == "simulate_scenario":
        cost_delta = parsed.get("cost_delta_usd")
        prob_delta = parsed.get("delay_probability_delta")
        approval = parsed.get("approval_level")
        return f"cost_delta={cost_delta}, prob_delta={prob_delta}, approval={approval}."
    if tool_name == "optimize_reroute_portfolio":
        return str(parsed.get("summary", raw_str))[:180]
    return raw_str[:180]


def build_copilot_graph(
    llm: Any,
    tools: list[BaseTool],
    *,
    system_prompt: str = SYSTEM_PROMPT,
    max_iterations: int = 6,
):
    """Compile a LangGraph StateGraph wiring the LLM node and guardrailed tool executor."""
    tool_map: dict[str, BaseTool] = {tool.name: tool for tool in tools}
    bound_llm = llm.bind_tools(tools) if hasattr(llm, "bind_tools") else llm

    async def call_model(state: AgentState) -> dict[str, Any]:
        prompt_messages: list[BaseMessage] = [SystemMessage(content=system_prompt)]
        prompt_messages.extend(state["messages"])
        with trace_span("langgraph.llm", step=state.get("step_count", 0)):
            try:
                response = await bound_llm.ainvoke(prompt_messages)
            except Exception as exc:
                logger.exception("LLM invocation failed: %s", exc)
                response = AIMessage(
                    content=(
                        "I could not reach the configured language model service right now. "
                        f"Details: {exc}"
                    )
                )
        return {"messages": [response], "step_count": state.get("step_count", 0) + 1}

    async def execute_tools(state: AgentState) -> dict[str, Any]:
        last_message = state["messages"][-1]
        tool_calls = getattr(last_message, "tool_calls", None) or []
        tool_messages: list[ToolMessage] = []

        for call in tool_calls:
            name = str(call.get("name", ""))
            args = call.get("args") or {}
            call_id = str(call.get("id", f"call_{name}"))

            tool = tool_map.get(name)
            if tool is None:
                payload = json.dumps({"error": f"Unknown tool '{name}'."})
                tool_messages.append(
                    ToolMessage(
                        content=payload,
                        name=name,
                        tool_call_id=call_id,
                        additional_kwargs={"tool_status": "error", "tool_args": args},
                    )
                )
                continue

            with trace_span(f"mcp.tool.{name}", tool_name=name) as span_attrs:
                try:
                    raw_output = await tool.ainvoke(args)
                    normalized = _normalize_tool_content(raw_output)
                    status = "error" if '"error":' in normalized else "ok"
                    span_attrs["tool_status"] = status
                    tool_messages.append(
                        ToolMessage(
                            content=normalized,
                            name=name,
                            tool_call_id=call_id,
                            additional_kwargs={"tool_status": status, "tool_args": args},
                        )
                    )
                except Exception as exc:
                    span_attrs["tool_status"] = "error"
                    logger.warning("Tool '%s' rejected or failed cleanly: %s", name, exc)
                    payload = json.dumps({"error": str(exc)})
                    tool_messages.append(
                        ToolMessage(
                            content=payload,
                            name=name,
                            tool_call_id=call_id,
                            additional_kwargs={"tool_status": "error", "tool_args": args},
                        )
                    )

        return {"messages": tool_messages}

    def should_continue(state: AgentState) -> str:
        last_message = state["messages"][-1]
        tool_calls = getattr(last_message, "tool_calls", None) or []
        if tool_calls and state.get("step_count", 0) < max_iterations:
            return "tools"
        return END

    graph = StateGraph(AgentState)
    graph.add_node("agent", call_model)
    graph.add_node("tools", execute_tools)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", should_continue, {"tools": "tools", END: END})
    graph.add_edge("tools", "agent")
    return graph.compile()


class SupplyChainCopilotAgent:
    """High-level async facade returning strictly structured ChatResponse objects."""

    def __init__(
        self,
        *,
        llm: Any | None = None,
        tools: list[BaseTool] | None = None,
        settings: Settings | None = None,
        max_iterations: int = 6,
    ) -> None:
        self.settings = settings or get_settings()
        self._llm = llm
        self._tools = tools
        self._max_iterations = max_iterations
        self._compiled = None

    async def _ensure_compiled(self):
        if self._compiled is None:
            llm = self._llm or build_chat_model(self.settings)
            tools = (
                self._tools
                if self._tools is not None
                else await load_mcp_tools(self.settings, allow_local_fallback=True)
            )
            self._compiled = build_copilot_graph(
                llm=llm,
                tools=tools,
                max_iterations=self._max_iterations,
            )
        return self._compiled

    async def ainvoke(self, message: str) -> ChatResponse:
        """Execute a single user query through the LangGraph agent and return ChatResponse."""
        t0 = time.perf_counter()
        compiled = await self._ensure_compiled()
        with trace_span("langgraph.agent.ainvoke"):
            final_state = await compiled.ainvoke(
                {"messages": [HumanMessage(content=message)], "step_count": 0}
            )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        messages: list[BaseMessage] = final_state.get("messages", [])
        tools_invoked: list[str] = []
        tool_trace: list[ToolTraceItem] = []
        sql_executed: str | None = None
        citations: list[str] = []

        for msg in messages:
            if isinstance(msg, ToolMessage):
                tool_name = str(msg.name or "unknown_tool")
                tools_invoked.append(tool_name)
                raw_str = _normalize_tool_content(msg.content)
                parsed = _try_parse_json(raw_str)
                status = msg.additional_kwargs.get("tool_status", "ok")
                if parsed and "error" in parsed:
                    status = "error"
                args = msg.additional_kwargs.get("tool_args", {})

                if parsed and tool_name == "query_supply_chain_sql" and "executed_sql" in parsed:
                    sql_executed = str(parsed["executed_sql"])

                if parsed and tool_name == "search_supply_chain_docs":
                    for cite in parsed.get("citations", []):
                        cite_str = str(cite)
                        if cite_str not in citations:
                            citations.append(cite_str)

                tool_trace.append(
                    ToolTraceItem(
                        tool_name=tool_name,
                        arguments=args if isinstance(args, dict) else {},
                        status="error" if status == "error" else "ok",
                        summary=_summarize_tool_payload(tool_name, parsed, raw_str),
                    )
                )

        answer = ""
        for msg in reversed(messages):
            if isinstance(msg, AIMessage) and msg.content:
                answer = _normalize_tool_content(msg.content).strip()
                break

        if not answer:
            answer = "Unable to generate an answer for this request."

        return ChatResponse(
            answer=answer,
            tools_invoked=tools_invoked,
            tool_trace=tool_trace,
            sql_executed=sql_executed,
            citations=citations,
            latency_ms=latency_ms,
        )

    async def astream_events(self, message: str) -> AsyncIterator[dict[str, Any]]:
        """Stream structured status, tool_result, token, and done events for SSE clients."""
        t0 = time.perf_counter()
        yield {
            "event": "status",
            "data": {"stage": "planning", "message": "Routing query to ontology tools..."},
        }

        compiled = await self._ensure_compiled()
        tools_invoked: list[str] = []
        tool_trace: list[ToolTraceItem] = []
        sql_executed: str | None = None
        citations: list[str] = []
        final_answer = ""

        async for update in compiled.astream(
            {"messages": [HumanMessage(content=message)], "step_count": 0},
            stream_mode="updates",
        ):
            if "agent" in update:
                for msg in update["agent"].get("messages", []):
                    if isinstance(msg, AIMessage):
                        pending_calls = getattr(msg, "tool_calls", None) or []
                        if pending_calls:
                            names = [str(c.get("name", "")) for c in pending_calls]
                            yield {
                                "event": "status",
                                "data": {
                                    "stage": "calling_tools",
                                    "tools": names,
                                    "message": f"Executing {', '.join(names)}...",
                                },
                            }
                        elif msg.content:
                            final_answer = _normalize_tool_content(msg.content).strip()

            if "tools" in update:
                for msg in update["tools"].get("messages", []):
                    if isinstance(msg, ToolMessage):
                        tool_name = str(msg.name or "unknown_tool")
                        tools_invoked.append(tool_name)
                        raw_str = _normalize_tool_content(msg.content)
                        parsed = _try_parse_json(raw_str)
                        status_val = msg.additional_kwargs.get("tool_status", "ok")
                        if parsed and "error" in parsed:
                            status_val = "error"
                        args = msg.additional_kwargs.get("tool_args", {})

                        if (
                            parsed
                            and tool_name == "query_supply_chain_sql"
                            and "executed_sql" in parsed
                        ):
                            sql_executed = str(parsed["executed_sql"])

                        if parsed and tool_name == "search_supply_chain_docs":
                            for cite in parsed.get("citations", []):
                                cite_str = str(cite)
                                if cite_str not in citations:
                                    citations.append(cite_str)

                        item = ToolTraceItem(
                            tool_name=tool_name,
                            arguments=args if isinstance(args, dict) else {},
                            status="error" if status_val == "error" else "ok",
                            summary=_summarize_tool_payload(tool_name, parsed, raw_str),
                        )
                        tool_trace.append(item)
                        yield {
                            "event": "tool_result",
                            "data": {
                                "tool": item.model_dump(),
                                "sql_executed": sql_executed,
                                "citations": list(citations),
                            },
                        }

        if not final_answer:
            final_answer = "Unable to generate an answer for this request."

        # Stream answer in clean word-aligned chunks so clients render progressive output
        chunk_size = 32
        for idx in range(0, len(final_answer), chunk_size):
            yield {"event": "token", "data": {"text": final_answer[idx : idx + chunk_size]}}

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        response = ChatResponse(
            answer=final_answer,
            tools_invoked=tools_invoked,
            tool_trace=tool_trace,
            sql_executed=sql_executed,
            citations=citations,
            latency_ms=latency_ms,
        )
        yield {"event": "done", "data": response.model_dump()}
