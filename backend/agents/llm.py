import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Type, TypeVar

from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_groq import ChatGroq
from pydantic import BaseModel

logger = logging.getLogger("interviewai.agents.llm")

T = TypeVar("T", bound=BaseModel)


def get_groq_llm(
    temperature: float = 0.3,
    model_name: str = "llama-3.3-70b-versatile",
    api_key: Optional[str] = None,
) -> ChatGroq:
    """Create a ChatGroq instance from environment configuration."""
    resolved_key = api_key or os.environ.get("GROQ_API_KEY")
    if not resolved_key:
        raise ValueError("Missing GROQ_API_KEY in environment configuration.")
    return ChatGroq(temperature=temperature, model_name=model_name, groq_api_key=resolved_key)


def invoke_structured_with_retry(
    llm: Any,
    prompt: PromptTemplate,
    variables: Dict[str, Any],
    schema_cls: Type[T],
    max_retries: int = 2,
) -> T:
    """Invoke an LLM prompt and parse into a Pydantic model with explicit retry on failure.

    Raises RuntimeError if all attempts fail so callers never fabricate silent fallback scores.
    """
    parser = PydanticOutputParser(pydantic_object=schema_cls)
    formatted_vars = dict(variables)
    formatted_vars["format_instructions"] = parser.get_format_instructions()

    last_error: Optional[Exception] = None
    for attempt in range(1, max_retries + 2):
        try:
            chain = prompt | llm | parser
            result = chain.invoke(formatted_vars)
            if isinstance(result, schema_cls):
                return result
            return schema_cls.model_validate(result)
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Structured LLM invocation failed | schema=%s attempt=%d/%d error=%s",
                schema_cls.__name__,
                attempt,
                max_retries + 1,
                str(exc),
            )

    raise RuntimeError(
        f"LLM structured output failed for {schema_cls.__name__} after {max_retries + 1} attempts: {last_error}"
    )


def append_decision_log(
    decision_log: Optional[List[Dict[str, Any]]],
    node: str,
    decision: str,
    reason: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Append an explainable agent decision entry and emit a structured log line."""
    entries = list(decision_log or [])
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "node": node,
        "decision": decision,
        "reason": reason,
        "metadata": metadata or {},
    }
    entries.append(entry)
    logger.info("AGENT_DECISION | node=%s | decision=%s | reason=%s | meta=%s", node, decision, reason, metadata or {})
    return entries
