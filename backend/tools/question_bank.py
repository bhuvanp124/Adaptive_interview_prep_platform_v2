import logging
from typing import Any, Dict, List, Optional
from langchain_core.tools import tool

logger = logging.getLogger("interviewai.tools.question_bank")

QUESTION_BANK: List[Dict[str, Any]] = [
    # Java - Collections & Core
    {
        "id": "java_col_1",
        "language": "java",
        "topic": "Java Collections",
        "difficulty": 3,
        "question": "What is the difference between ArrayList and LinkedList in Java, and when would you choose one over the other?",
        "key_concepts": ["dynamic array", "doubly linked list", "O(1) random access", "O(1) insertion/deletion at ends", "memory overhead"],
        "followup_hint": "Probe time complexity for middle insertions and cache locality.",
    },
    {
        "id": "java_col_2",
        "language": "java",
        "topic": "Java Collections",
        "difficulty": 5,
        "question": "How does HashMap work internally in Java, and how are hash collisions handled in Java 8+?",
        "key_concepts": ["hashCode", "equals", "buckets", "linked list to balanced tree (Red-Black tree)", "TREEIFY_THRESHOLD", "load factor", "rehashing"],
        "followup_hint": "Ask what happens if equals() is overridden without hashCode() or if mutable keys are used.",
    },
    {
        "id": "java_col_3",
        "language": "java",
        "topic": "Java Collections",
        "difficulty": 7,
        "question": "Compare ConcurrentHashMap with Collections.synchronizedMap. How does ConcurrentHashMap achieve thread safety without locking the entire map?",
        "key_concepts": ["CAS (Compare-And-Swap)", "bucket-level synchronized blocks", "volatile reads", "fail-safe iterator", "null keys disallowed"],
        "followup_hint": "Explore weakly consistent iterators vs fail-fast iterators.",
    },
    {
        "id": "java_conc_1",
        "language": "java",
        "topic": "Java Concurrency",
        "difficulty": 8,
        "question": "Explain the Java Memory Model's happens-before guarantee and how volatile differs from synchronized.",
        "key_concepts": ["visibility", "instruction reordering", "atomicity", "mutual exclusion", "happens-before"],
        "followup_hint": "Ask why volatile++ is not thread-safe.",
    },
    # Python
    {
        "id": "py_core_1",
        "language": "python",
        "topic": "Python Internals",
        "difficulty": 4,
        "question": "Explain the difference between a list, tuple, and set in Python, including mutability and lookup complexity.",
        "key_concepts": ["mutable vs immutable", "hash table", "O(1) average lookup", "hashable elements"],
        "followup_hint": "Ask why a list cannot be a dictionary key.",
    },
    {
        "id": "py_core_2",
        "language": "python",
        "topic": "Python Internals",
        "difficulty": 6,
        "question": "How do Python generators and iterators work under the hood, and when should you use yield instead of returning a list?",
        "key_concepts": ["__iter__", "__next__", "lazy evaluation", "memory efficiency", "StopIteration"],
        "followup_hint": "Ask about generator expressions vs list comprehensions on large streams.",
    },
    {
        "id": "py_conc_1",
        "language": "python",
        "topic": "Python Concurrency",
        "difficulty": 7,
        "question": "What is the Python GIL, and how do you decide between threading, multiprocessing, and asyncio for a workload?",
        "key_concepts": ["Global Interpreter Lock", "CPU-bound vs I/O-bound", "event loop", "process memory isolation"],
        "followup_hint": "Probe how asyncio handles blocking I/O calls accidentally placed in coroutines.",
    },
    {
        "id": "py_api_1",
        "language": "python",
        "topic": "Python Backend & Flask",
        "difficulty": 5,
        "question": "How would you structure error handling, request validation, and database connection management in a production Flask API?",
        "key_concepts": ["blueprints", "Pydantic/marshmallow validation", "error handlers", "connection pooling", "WSGI/Gunicorn"],
        "followup_hint": "Ask about statelessness across multiple Gunicorn workers.",
    },
    # JavaScript / TypeScript / React
    {
        "id": "js_core_1",
        "language": "javascript",
        "topic": "JavaScript Event Loop",
        "difficulty": 5,
        "question": "Explain the JavaScript event loop, call stack, microtask queue, and macrotask queue with an example using Promise and setTimeout.",
        "key_concepts": ["call stack", "microtasks (Promises)", "macrotasks (setTimeout)", "execution order", "non-blocking I/O"],
        "followup_hint": "Ask what happens if a microtask recursively schedules another microtask.",
    },
    {
        "id": "react_1",
        "language": "react",
        "topic": "React Hooks & Rendering",
        "difficulty": 4,
        "question": "How do useEffect dependencies work in React, and what causes infinite re-render loops or stale closures?",
        "key_concepts": ["dependency array", "referential equality", "cleanup function", "stale closure", "useCallback/useMemo"],
        "followup_hint": "Ask when useMemo is actually harmful vs beneficial.",
    },
    {
        "id": "react_2",
        "language": "react",
        "topic": "React State & Performance",
        "difficulty": 7,
        "question": "How would you diagnose and fix unnecessary re-renders in a large React dashboard with frequent state updates?",
        "key_concepts": ["React DevTools Profiler", "state colocation", "selector memoization", "React.memo", "virtualization"],
        "followup_hint": "Compare Zustand selectors vs React Context propagation.",
    },
    # SQL & Databases
    {
        "id": "sql_1",
        "language": "sql",
        "topic": "SQL Indexing & Queries",
        "difficulty": 5,
        "question": "How does a B-Tree index speed up SQL queries, and what are the trade-offs of adding too many indexes to a write-heavy table?",
        "key_concepts": ["B-Tree", "O(log N) lookup", "write amplification", "storage overhead", "composite index column order"],
        "followup_hint": "Ask about leftmost prefix rule in composite indexes.",
    },
    {
        "id": "sql_2",
        "language": "sql",
        "topic": "Database Transactions",
        "difficulty": 7,
        "question": "Explain ACID properties and how isolation levels like Read Committed vs Serializable prevent anomalies such as dirty reads or phantom reads.",
        "key_concepts": ["atomicity", "consistency", "isolation", "durability", "dirty read", "non-repeatable read", "phantom read", "MVCC"],
        "followup_hint": "Ask how PostgreSQL MVCC handles concurrent readers and writers.",
    },
    # System Design
    {
        "id": "sys_1",
        "language": "system_design",
        "topic": "Caching & Scalability",
        "difficulty": 6,
        "question": "Design a caching strategy for a high-read, moderate-write API. How do you handle cache invalidation and cache stampedes?",
        "key_concepts": ["cache-aside", "write-through", "TTL", "invalidation", "cache stampede / thundering herd", "distributed lock / jitter"],
        "followup_hint": "Ask about Redis eviction policies (LRU/LFU).",
    },
    {
        "id": "sys_2",
        "language": "system_design",
        "topic": "API & Distributed Systems",
        "difficulty": 8,
        "question": "How do you design idempotent payment or job-submission APIs in a distributed system where network retries are common?",
        "key_concepts": ["idempotency key", "atomic DB constraint", "at-least-once delivery", "state machine", "outbox pattern"],
        "followup_hint": "Ask how to handle concurrent requests with the same idempotency key.",
    },
    # AI / LLM Engineering
    {
        "id": "ai_1",
        "language": "ai_llm",
        "topic": "RAG & LLM Evaluation",
        "difficulty": 6,
        "question": "In a Retrieval-Augmented Generation (RAG) pipeline, how do you diagnose whether poor answers are caused by retrieval failure or generation hallucination?",
        "key_concepts": ["context recall", "context precision", "faithfulness", "chunking strategy", "reranking", "grounding"],
        "followup_hint": "Ask how hybrid search (BM25 + dense embeddings) helps.",
    },
    {
        "id": "ai_2",
        "language": "ai_llm",
        "topic": "Agentic AI & Orchestration",
        "difficulty": 7,
        "question": "What distinguishes a genuine stateful agentic workflow (such as a LangGraph state machine) from a linear prompt chain, and how do you prevent infinite tool loops?",
        "key_concepts": ["shared typed state", "conditional routing", "tool execution", "cycle/retry caps", "checkpointing", "deterministic guards"],
        "followup_hint": "Ask how to handle structured output parsing failures without fabricating data.",
    },
    # Behavioral
    {
        "id": "beh_1",
        "language": "behavioral",
        "topic": "Ownership & Debugging",
        "difficulty": 4,
        "question": "Tell me about a challenging production bug or technical blocker you encountered. How did you diagnose it and what was the outcome?",
        "key_concepts": ["STAR format", "root cause analysis", "measurable outcome", "lessons learned"],
        "followup_hint": "Probe what they would do differently today to prevent recurrence.",
    },
    {
        "id": "beh_2",
        "language": "behavioral",
        "topic": "Technical Trade-offs",
        "difficulty": 6,
        "question": "Describe a time you had to make a difficult architectural trade-off under a tight deadline. How did you align with your team?",
        "key_concepts": ["trade-off analysis", "stakeholder communication", "technical debt management", "impact"],
        "followup_hint": "Ask how they tracked or paid down any resulting technical debt.",
    },
]


def query_question_bank(
    language_or_domain: Optional[str] = None,
    topic: Optional[str] = None,
    min_difficulty: int = 1,
    max_difficulty: int = 10,
    exclude_ids: Optional[List[str]] = None,
    limit: int = 3,
) -> List[Dict[str, Any]]:
    """Deterministic search over the curated question bank."""
    excluded = set(exclude_ids or [])
    lang_norm = (language_or_domain or "").strip().lower()
    topic_norm = (topic or "").strip().lower()

    scored_matches: List[tuple[int, Dict[str, Any]]] = []
    for item in QUESTION_BANK:
        if item["id"] in excluded:
            continue
        if not (min_difficulty <= item["difficulty"] <= max_difficulty):
            continue

        score = 0
        item_lang = item["language"].lower()
        item_topic = item["topic"].lower()

        if lang_norm:
            if lang_norm == item_lang:
                score += 4
            else:
                # Avoid matching 'java' against 'javascript'
                continue
        if topic_norm:
            if topic_norm == item_topic:
                score += 5
            elif topic_norm in item_topic or item_topic in topic_norm:
                score += 3
            elif any(word in item_topic for word in topic_norm.split() if len(word) > 2):
                score += 2
            elif any(word in item["question"].lower() for word in topic_norm.split() if len(word) > 3):
                score += 1

        if not lang_norm and not topic_norm:
            score = 1

        if score > 0:
            scored_matches.append((score, item))

    scored_matches.sort(key=lambda pair: (-pair[0], pair[1]["difficulty"]))
    results = [item for _, item in scored_matches[:limit]]

    logger.info(
        "QuestionBankTool query | lang=%s topic=%s diff=[%s,%s] matches=%d ids=%s",
        language_or_domain,
        topic,
        min_difficulty,
        max_difficulty,
        len(results),
        [r["id"] for r in results],
    )
    return results


@tool
def search_question_bank(
    language_or_domain: str,
    topic: str,
    min_difficulty: int = 1,
    max_difficulty: int = 10,
) -> List[Dict[str, Any]]:
    """Search the curated technical question bank by programming language/domain, topic, and difficulty range (1-10)."""
    return query_question_bank(
        language_or_domain=language_or_domain,
        topic=topic,
        min_difficulty=min_difficulty,
        max_difficulty=max_difficulty,
        limit=3,
    )
