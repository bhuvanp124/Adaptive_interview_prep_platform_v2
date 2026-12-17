import logging
import os
from typing import Any, Dict, Optional

import jwt
import PyPDF2
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from supabase import Client, create_client
from werkzeug.utils import secure_filename

from agents.evaluation_agent import run_answer_evaluation
from agents.interview_agent import generate_interview_question
from agents.resume_agent import run_resume_analysis
from graph.workflow import InterviewWorkflowEngine
from services.session_store import SessionStore
from tools.question_bank import query_question_bank

load_dotenv()

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("interviewai.api")

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": "*"}})

app.config["UPLOAD_FOLDER"] = "uploads"
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

SUPABASE_URL = os.environ.get("SUPABASE_URL")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY")
supabase: Optional[Client] = None
if SUPABASE_URL and SUPABASE_KEY:
    supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

session_store = SessionStore(supabase_client=supabase)
workflow_engine = InterviewWorkflowEngine(session_store=session_store)


@app.route("/api/health", methods=["GET"])
def health_check():
    return (
        jsonify(
            {
                "status": "healthy",
                "message": "InterviewAI Backend is running",
                "supabase_connected": supabase is not None,
                "agentic_engine": True,
            }
        ),
        200,
    )


def get_user_id() -> Optional[str]:
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    token = auth_header.split("Bearer ")[1]
    try:
        decoded = jwt.decode(token, options={"verify_signature": False})
        return decoded.get("sub")
    except Exception:
        return None


@app.route("/api/parse-resume", methods=["POST"])
def parse_resume():
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized. Missing Clerk userId."}), 401

    if "resume" not in request.files:
        return jsonify({"error": "No file part"}), 400

    file = request.files["resume"]
    if file.filename == "":
        return jsonify({"error": "No selected file"}), 400

    target_role = request.form.get("target_role", "Software Engineer")

    if file and file.filename.lower().endswith(".pdf"):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
        file.save(filepath)

        try:
            text = ""
            with open(filepath, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                for page in reader.pages:
                    text += page.extract_text() or ""

            if os.path.exists(filepath):
                os.remove(filepath)

            if not text.strip():
                return jsonify({"error": "Could not extract text from the PDF."}), 400

            analysis = run_resume_analysis(resume_raw_text=text, target_role=target_role)
            data = analysis.model_dump()

            if supabase:
                try:
                    supabase.table("resumes").insert(
                        {
                            "user_id": user_id,
                            "skills": data.get("skills", []),
                            "education": data.get("education", []),
                            "experience": data.get("experience", []),
                            "projects": data.get("projects", []),
                            "certifications": data.get("certifications", []),
                        }
                    ).execute()
                except Exception as db_err:
                    logger.warning("Failed to save resume to Supabase: %s", db_err)

            return jsonify(data), 200

        except Exception as e:
            if os.path.exists(filepath):
                os.remove(filepath)
            logger.error("Failed to process resume: %s", str(e))
            return jsonify({"error": f"Failed to process resume: {str(e)}"}), 500

    return jsonify({"error": "Invalid file type. Please upload a PDF."}), 400


@app.route("/api/resumes", methods=["GET"])
def get_resumes():
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    if not supabase:
        return jsonify({"error": "Supabase not configured"}), 500

    try:
        response = (
            supabase.table("resumes")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
        return jsonify(response.data), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ------------------------------------------------------------------
# Agentic Interview Session Endpoints (LangGraph)
# ------------------------------------------------------------------
@app.route("/api/interview/start", methods=["POST"])
def start_interview():
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    target_role = data.get("target_role", "Software Engineer")
    interview_type = data.get("interview_type", "Technical")
    resume_raw_text = data.get("resume_raw_text")
    resume_data = data.get("resume_data")
    resume_id = data.get("resume_id")

    if not resume_data and not resume_raw_text and supabase:
        try:
            query = supabase.table("resumes").select("*").eq("user_id", user_id)
            if resume_id:
                query = query.eq("id", resume_id)
            else:
                query = query.order("created_at", desc=True).limit(1)
            resp = query.execute()
            if resp.data:
                row = resp.data[0]
                resume_data = {
                    "skills": row.get("skills", []),
                    "education": row.get("education", []),
                    "experience": row.get("experience", []),
                    "projects": row.get("projects", []),
                    "certifications": row.get("certifications", []),
                }
        except Exception as db_err:
            logger.warning("Could not load resume from Supabase: %s", db_err)

    try:
        state = workflow_engine.start_session(
            user_id=user_id,
            target_role=target_role,
            interview_type=interview_type,
            resume_raw_text=resume_raw_text,
            resume_data=resume_data,
        )
        return (
            jsonify(
                {
                    "session_id": state["session_id"],
                    "target_role": state["target_role"],
                    "interview_type": state["interview_type"],
                    "resume_analysis": state.get("resume_analysis"),
                    "interview_plan": state.get("interview_plan"),
                    "current_topic": state.get("current_topic"),
                    "current_language": state.get("current_language"),
                    "current_difficulty": state.get("current_difficulty"),
                    "current_question": state.get("current_question"),
                    "is_followup": state.get("is_followup", False),
                    "turn_count": state.get("turn_count", 0),
                    "max_questions": state.get("max_questions", 6),
                    "knowledge_gaps": state.get("knowledge_gaps", []),
                    "retrieved_questions": state.get("retrieved_questions", []),
                    "decision_log": state.get("decision_log", []),
                }
            ),
            200,
        )
    except Exception as e:
        logger.error("Failed to start agentic interview: %s", str(e))
        return jsonify({"error": f"Failed to start interview: {str(e)}"}), 500


@app.route("/api/interview/turn", methods=["POST"])
def submit_interview_turn():
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    session_id = data.get("session_id")
    answer = data.get("answer", "")
    speech_analytics = data.get("speech_analytics") or {}
    cv_analytics = data.get("cv_analytics") or {}

    if not session_id:
        return jsonify({"error": "session_id is required"}), 400

    try:
        state = workflow_engine.submit_turn(
            session_id=session_id,
            user_id=user_id,
            answer=answer,
            speech_analytics=speech_analytics,
            cv_analytics=cv_analytics,
        )

        if state.get("next_action") == "error":
            return (
                jsonify(
                    {
                        "session_id": session_id,
                        "evaluation_status": "failed",
                        "error": state.get("error", "Answer evaluation failed."),
                        "evaluation": None,
                        "decision_log": state.get("decision_log", []),
                    }
                ),
                502,
            )

        outcome = state.get("latest_evaluation_outcome") or {}
        saved_report = None
        if state.get("interview_completed"):
            saved_report = session_store.load_session(session_id, user_id=user_id).get("saved_report")

        return (
            jsonify(
                {
                    "session_id": state["session_id"],
                    "evaluation_status": outcome.get("status", "success"),
                    "evaluation": outcome.get("evaluation"),
                    "next_question": state.get("current_question"),
                    "current_topic": state.get("current_topic"),
                    "current_language": state.get("current_language"),
                    "current_difficulty": state.get("current_difficulty"),
                    "is_followup": state.get("is_followup", False),
                    "turn_count": state.get("turn_count", 0),
                    "max_questions": state.get("max_questions", 6),
                    "knowledge_gaps": state.get("knowledge_gaps", []),
                    "next_action": state.get("next_action"),
                    "interview_completed": state.get("interview_completed", False),
                    "final_report": state.get("final_report"),
                    "saved_report": saved_report,
                    "history": state.get("history", []),
                    "decision_log": state.get("decision_log", []),
                }
            ),
            200,
        )
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        logger.error("Failed to process interview turn: %s", str(e))
        return jsonify({"error": f"Failed to process interview turn: {str(e)}"}), 500


@app.route("/api/interview/complete", methods=["POST"])
def complete_interview():
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    session_id = data.get("session_id")
    if not session_id:
        return jsonify({"error": "session_id is required"}), 400

    try:
        state = workflow_engine.complete_session(session_id=session_id, user_id=user_id)
        return (
            jsonify(
                {
                    "session_id": state["session_id"],
                    "interview_completed": True,
                    "final_report": state.get("final_report"),
                    "history": state.get("history", []),
                    "knowledge_gaps": state.get("knowledge_gaps", []),
                    "decision_log": state.get("decision_log", []),
                }
            ),
            200,
        )
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        logger.error("Failed to complete interview: %s", str(e))
        return jsonify({"error": f"Failed to complete interview: {str(e)}"}), 500


@app.route("/api/interview/session/<session_id>", methods=["GET"])
def get_interview_session(session_id: str):
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    state = session_store.load_session(session_id, user_id=user_id)
    if state is None:
        return jsonify({"error": "Interview session not found"}), 404
    return jsonify(state), 200


# ------------------------------------------------------------------
# Backward-Compatible Evaluate-and-Generate Endpoint
# ------------------------------------------------------------------
@app.route("/api/interview/evaluate-and-generate", methods=["POST"])
def evaluate_and_generate():
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    data = request.json or {}
    interview_type = data.get("interview_type", "Technical")
    target_role = data.get("target_role", "Software Engineer")
    resume_summary = data.get("resume_summary", "No resume provided.")
    current_difficulty = int(data.get("current_difficulty", 5))
    history = data.get("history", [])
    current_topic = data.get("topic", "Core Software Engineering")
    current_language = data.get("language", "python")

    evaluation_dict: Optional[Dict[str, Any]] = None
    next_difficulty = current_difficulty
    is_followup = False
    routing_reason = "Standard progression"

    if history and history[-1].get("answer"):
        last_turn = history[-1]
        outcome = run_answer_evaluation(
            target_role=target_role,
            interview_type=interview_type,
            topic=current_topic,
            difficulty=current_difficulty,
            question=last_turn.get("question", ""),
            answer=last_turn.get("answer", ""),
            speech_analytics=last_turn.get("speech_analytics"),
            cv_analytics=last_turn.get("cv_analytics"),
        )
        if outcome.status == "failed" or outcome.evaluation is None:
            return jsonify({"error": outcome.error or "Evaluation failed"}), 502

        ev = outcome.evaluation
        evaluation_dict = ev.model_dump()
        if ev.overall_score >= 8:
            next_difficulty = min(10, current_difficulty + 1)
            routing_reason = "Strong answer; escalating difficulty."
        elif ev.overall_score <= 5 or ev.followup_needed:
            is_followup = True
            next_difficulty = max(1, current_difficulty - 1) if ev.overall_score <= 3 else current_difficulty
            routing_reason = ev.followup_reason or "Probing knowledge gaps."

    previous_questions = [h["question"] for h in history if h.get("question")]
    retrieved = query_question_bank(
        language_or_domain=current_language,
        topic=current_topic,
        min_difficulty=max(1, next_difficulty - 2),
        max_difficulty=min(10, next_difficulty + 2),
        limit=3,
    )

    try:
        next_q = generate_interview_question(
            target_role=target_role,
            interview_type=interview_type,
            resume_summary=resume_summary,
            topic=current_topic,
            language_or_domain=current_language,
            difficulty=next_difficulty,
            is_followup=is_followup,
            routing_reason=routing_reason,
            evaluation_context=evaluation_dict,
            retrieved_questions=retrieved,
            previous_questions=previous_questions,
        )
        return (
            jsonify(
                {
                    "evaluation": evaluation_dict,
                    "next_question": next_q.question,
                    "new_difficulty": next_q.expected_difficulty,
                    "topic": next_q.topic,
                    "is_followup": next_q.is_followup,
                }
            ),
            200,
        )
    except Exception as e:
        logger.error("Failed to generate next question: %s", str(e))
        return jsonify({"error": f"Failed to generate next question: {str(e)}"}), 500


@app.route("/api/reports", methods=["POST"])
def save_report():
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    if not supabase:
        return jsonify({"error": "Supabase not configured"}), 500

    data = request.json or {}
    try:
        payload = {
            "user_id": user_id,
            "mode": data.get("mode", "Technical"),
            "overall_score": data.get("overallScore", 0),
            "technical_score": data.get("technicalScore", 0),
            "communication_score": data.get("communicationScore", 0),
            "confidence_score": data.get("confidenceScore", 0),
            "body_language_score": data.get("bodyLanguageScore", 0),
            "strengths": data.get("strengths", []),
            "weaknesses": data.get("weaknesses", []),
            "improvement_suggestions": data.get("improvementSuggestions", []),
            "history": data.get("history", []),
        }
        response = supabase.table("interview_reports").insert(payload).execute()
        return jsonify(response.data[0]), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/reports", methods=["GET"])
def get_reports():
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    if not supabase:
        return jsonify({"error": "Supabase not configured"}), 500

    try:
        response = (
            supabase.table("interview_reports")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
        return jsonify(response.data), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/reports/<report_id>", methods=["GET"])
def get_report(report_id):
    user_id = get_user_id()
    if not user_id:
        return jsonify({"error": "Unauthorized"}), 401

    if not supabase:
        return jsonify({"error": "Supabase not configured"}), 500

    try:
        response = (
            supabase.table("interview_reports")
            .select("*")
            .eq("id", report_id)
            .eq("user_id", user_id)
            .execute()
        )
        if not response.data:
            return jsonify({"error": "Report not found"}), 404
        return jsonify(response.data[0]), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
