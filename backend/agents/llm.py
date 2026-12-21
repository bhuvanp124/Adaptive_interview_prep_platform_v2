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

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
FALLBACK_GROQ_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3-32b",
    "meta-llama/llama-4-scout-17b-16e-instruct",
]


def get_groq_llm(
    temperature: float = 0.3,
    model_name: Optional[str] = None,
    api_key: Optional[str] = None,
) -> ChatGroq:
    """Create a ChatGroq instance from environment configuration."""
    resolved_key = api_key or os.environ.get("GROQ_API_KEY")
    if not resolved_key:
        raise ValueError("Missing GROQ_API_KEY in environment configuration.")
    resolved_model = model_name or os.environ.get("GROQ_MODEL") or DEFAULT_GROQ_MODEL
    return ChatGroq(temperature=temperature, model_name=resolved_model, groq_api_key=resolved_key)


def _is_model_not_found_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "model_not_found" in msg or "does not exist" in msg or "error code: 404" in msg


def invoke_structured_with_retry(
    llm: Any,
    prompt: PromptTemplate,
    variables: Dict[str, Any],
    schema_cls: Type[T],
    max_retries: int = 2,
) -> T:
    """Invoke an LLM prompt and parse into a Pydantic model with explicit retry on failure.

    If a ChatGroq model returns 404 / model_not_found, automatically falls back across
    FALLBACK_GROQ_MODELS. Raises RuntimeError if all attempts fail so callers never
    fabricate silent fallback scores.
    """
    parser = PydanticOutputParser(pydantic_object=schema_cls)
    formatted_vars = dict(variables)
    formatted_vars["format_instructions"] = parser.get_format_instructions()

    active_llm = llm
    fallback_candidates = list(FALLBACK_GROQ_MODELS)
    current_model = getattr(active_llm, "model_name", None)
    if current_model in fallback_candidates:
        fallback_candidates.remove(current_model)

    last_error: Optional[Exception] = None
    for attempt in range(1, max_retries + 2):
        try:
            chain = prompt | active_llm | parser
            result = chain.invoke(formatted_vars)
            if isinstance(result, schema_cls):
                return result
            return schema_cls.model_validate(result)
        except Exception as exc:
            last_error = exc
            logger.warning(
                "Structured LLM invocation failed | schema=%s model=%s attempt=%d/%d error=%s",
                schema_cls.__name__,
                getattr(active_llm, "model_name", "custom"),
                attempt,
                max_retries + 1,
                str(exc),
            )
            if _is_model_not_found_error(exc) and isinstance(active_llm, ChatGroq) and fallback_candidates:
                next_model = fallback_candidates.pop(0)
                logger.info("Switching Groq model after model_not_found -> %s", next_model)
                active_llm = ChatGroq(
                    temperature=active_llm.temperature,
                    model_name=next_model,
                    groq_api_key=active_llm.groq_api_key,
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
