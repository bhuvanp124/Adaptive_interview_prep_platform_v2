import json
import os
import sys
import tempfile
from unittest.mock import MagicMock, patch

import jwt
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import app as backend_app
from graph.workflow import InterviewWorkflowEngine
from services.session_store import SessionStore


def _auth_header(user_id: str = "clerk_user_1") -> dict:
    token = jwt.encode({"sub": user_id}, "test-secret", algorithm="HS256")
    return {"Authorization": f"Bearer {token}"}


def _fake_llm(responses):
    return GenericFakeChatModel(messages=iter([AIMessage(content=json.dumps(r)) for r in responses]))


def test_health_endpoint():
    client = backend_app.app.test_client()
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "healthy"
    assert data["agentic_engine"] is True


def test_auth_required_for_agentic_endpoints():
    client = backend_app.app.test_client()
    assert client.post("/api/interview/start", json={}).status_code == 401
    assert client.post("/api/interview/turn", json={}).status_code == 401
    assert client.post("/api/interview/complete", json={}).status_code == 401
    assert client.get("/api/interview/session/abc").status_code == 401


def test_agentic_interview_api_lifecycle_and_session_recovery():
    resume_json = {
        "skills": ["Python", "Flask", "PostgreSQL"],
        "education": ["B.Tech CSE"],
        "experience": ["Backend Intern"],
        "projects": ["API Gateway"],
        "certifications": [],
        "experience_level": "junior",
        "strengths": ["Python"],
        "knowledge_gaps": ["Database Transactions"],
        "summary": "Junior Python backend developer.",
    }
    plan_json = {
        "target_role": "Python Backend Engineer",
        "interview_type": "Technical",
        "initial_difficulty": 5,
        "max_questions": 5,
        "max_followups_per_topic": 2,
        "topics_queue": [
            {
                "topic": "Python Internals",
                "language_or_domain": "python",
                "target_difficulty": 5,
                "rationale": "Core Python check.",
            },
            {
                "topic": "Database Transactions",
                "language_or_domain": "sql",
                "target_difficulty": 6,
                "rationale": "Resume gap check.",
            },
        ],
        "strategy_summary": "Verify Python fundamentals then SQL transactions.",
    }
    q1_json = {
        "question": "How do Python generators work under the hood?",
        "topic": "Python Internals",
        "expected_difficulty": 5,
        "is_followup": False,
        "rationale": "Adapted from py_core_2.",
        "used_tool_question_ids": ["py_core_2"],
    }
    eval1_json = {
        "overall_score": 8,
        "grammar_score": 8,
        "clarity_score": 8,
        "relevance_score": 9,
        "star_format_score": 7,
        "technical_accuracy_score": 8,
        "communication_quality_score": 8,
        "confidence_score": 8,
        "feedback": "Solid explanation of lazy evaluation and yield.",
        "strengths": ["Clear explanation of memory efficiency"],
        "weaknesses": [],
        "missing_concepts": [],
        "incorrect_explanations": [],
        "identified_knowledge_gaps": [],
        "followup_needed": False,
        "followup_reason": "Strong answer.",
    }
    q2_json = {
        "question": "Explain Python GIL and how you choose between threading and asyncio.",
        "topic": "Python Internals",
        "expected_difficulty": 6,
        "is_followup": False,
        "rationale": "Escalated difficulty.",
        "used_tool_question_ids": ["py_conc_1"],
    }
    final_json = {
        "overall_score": 8,
        "technical_score": 8,
        "communication_score": 8,
        "confidence_score": 8,
        "body_language_score": 9,
        "strengths": ["Python generators"],
        "weaknesses": [],
        "improvement_suggestions": ["Continue practicing concurrency"],
        "knowledge_gaps": ["Database Transactions"],
        "topic_breakdown": [{"topic": "Python Internals", "avg_score": 8}],
        "learning_roadmap": [
            {
                "topic": "Database Transactions",
                "priority": "medium",
                "reason": "Not yet assessed before early completion.",
                "recommended_actions": ["Review ACID and MVCC"],
            }
        ],
        "executive_summary": "Strong Python fundamentals.",
    }

    fake = _fake_llm([resume_json, plan_json, q1_json, eval1_json, q2_json, final_json])

    with tempfile.TemporaryDirectory() as tmpdir:
        store = SessionStore(storage_dir=tmpdir)
        engine = InterviewWorkflowEngine(session_store=store, llm_factory=lambda: fake)

        with patch.object(backend_app, "session_store", store), patch.object(backend_app, "workflow_engine", engine):
            client = backend_app.app.test_client()
            headers = _auth_header("user_api_1")

            # 1. Start interview
            start_resp = client.post(
                "/api/interview/start",
                headers=headers,
                json={"target_role": "Python Backend Engineer", "interview_type": "Technical", "resume_raw_text": "Python, Flask"},
            )
            assert start_resp.status_code == 200
            start_data = start_resp.get_json()
            sid = start_data["session_id"]
            assert start_data["current_topic"] == "Python Internals"
            assert "generators" in start_data["current_question"]

            # 2. Submit turn
            turn_resp = client.post(
                "/api/interview/turn",
                headers=headers,
                json={
                    "session_id": sid,
                    "answer": "Generators use yield to produce values lazily one at a time.",
                    "speech_analytics": {"wpm": 130, "fillerWordsCount": 0},
                    "cv_analytics": {"attentionScore": 90},
                },
            )
            assert turn_resp.status_code == 200
            turn_data = turn_resp.get_json()
            assert turn_data["evaluation_status"] == "success"
            assert turn_data["evaluation"]["overall_score"] == 8
            assert turn_data["next_action"] == "escalate"
            assert turn_data["current_difficulty"] == 6

            # 3. Recover session via GET
            get_resp = client.get(f"/api/interview/session/{sid}", headers=headers)
            assert get_resp.status_code == 200
            assert len(get_resp.get_json()["history"]) == 1

            # 4. Complete interview
            comp_resp = client.post("/api/interview/complete", headers=headers, json={"session_id": sid})
            assert comp_resp.status_code == 200
            comp_data = comp_resp.get_json()
            assert comp_data["interview_completed"] is True
            assert comp_data["final_report"]["learning_roadmap"][0]["topic"] == "Database Transactions"


def test_backward_compatible_evaluate_and_generate():
    eval_json = {
        "overall_score": 7,
        "grammar_score": 8,
        "clarity_score": 7,
        "relevance_score": 8,
        "star_format_score": 6,
        "technical_accuracy_score": 7,
        "communication_quality_score": 7,
        "confidence_score": 7,
        "feedback": "Good overview.",
        "strengths": ["Clear"],
        "weaknesses": ["Add examples"],
        "missing_concepts": [],
        "incorrect_explanations": [],
        "identified_knowledge_gaps": [],
        "followup_needed": False,
        "followup_reason": "Adequate.",
    }
    q_json = {
        "question": "How do you handle error handling in Flask?",
        "topic": "Python Backend & Flask",
        "expected_difficulty": 5,
        "is_followup": False,
        "rationale": "Standard progression.",
        "used_tool_question_ids": ["py_api_1"],
    }
    fake = _fake_llm([eval_json, q_json])

    with patch("agents.evaluation_agent.get_groq_llm", return_value=fake), patch(
        "agents.interview_agent.get_groq_llm", return_value=fake
    ):
        client = backend_app.app.test_client()
        resp = client.post(
            "/api/interview/evaluate-and-generate",
            headers=_auth_header("compat_user"),
            json={
                "interview_type": "Technical",
                "resume_summary": "Python Flask developer",
                "current_difficulty": 5,
                "history": [{"question": "What is WSGI?", "answer": "A Python web server gateway interface."}],
            },
        )
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["evaluation"]["overall_score"] == 7
        assert "Flask" in data["next_question"]
        assert data["new_difficulty"] == 5


def test_turn_endpoint_returns_502_on_evaluation_failure():
    broken = MagicMock()
    broken.invoke.side_effect = RuntimeError("Groq unavailable")
    setup_llm = _fake_llm([
        {
            "skills": ["Java"],
            "education": [],
            "experience": [],
            "projects": [],
            "certifications": [],
            "experience_level": "junior",
            "strengths": [],
            "knowledge_gaps": [],
            "summary": "Java dev",
        },
        {
            "target_role": "Java Dev",
            "interview_type": "Technical",
            "initial_difficulty": 5,
            "max_questions": 4,
            "max_followups_per_topic": 2,
            "topics_queue": [{"topic": "Java Collections", "language_or_domain": "java", "target_difficulty": 5, "rationale": "Core"}],
            "strategy_summary": "Core Java",
        },
        {"question": "Q1", "topic": "Java Collections", "expected_difficulty": 5, "is_followup": False, "rationale": "Q1", "used_tool_question_ids": []},
    ])

    with tempfile.TemporaryDirectory() as tmpdir:
        store = SessionStore(storage_dir=tmpdir)
        engine = InterviewWorkflowEngine(session_store=store, llm_factory=lambda: setup_llm)
        with patch.object(backend_app, "session_store", store), patch.object(backend_app, "workflow_engine", engine):
            client = backend_app.app.test_client()
            headers = _auth_header("err_user")
            sid = client.post("/api/interview/start", headers=headers, json={"target_role": "Java Dev"}).get_json()["session_id"]

            engine.llm_factory = lambda: broken
            resp = client.post("/api/interview/turn", headers=headers, json={"session_id": sid, "answer": "Test"})
            assert resp.status_code == 502
            data = resp.get_json()
            assert data["evaluation_status"] == "failed"
            assert data["evaluation"] is None
            assert "Evaluation failed" in data["error"]
