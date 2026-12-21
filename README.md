# InterviewAI — Agentic AI Interview Platform

InterviewAI is an Agentic AI-powered technical and behavioral interview platform built with **LangGraph**, **LangChain + Groq Llama 3**, **Flask**, **PostgreSQL (Supabase)**, and **React + TypeScript**. It combines stateful multi-agent orchestration with real-time **MediaPipe** computer vision analytics and **Web Speech API** transcription.

**Live demo:** [ai-interview-silk-nu.vercel.app](https://ai-interview-silk-nu.vercel.app/)

## Versions

| Version | Stack | Where |
|---|---|---|
| **v2 (current, this repo)** | LangGraph multi-agent orchestration, Groq LLMs, Flask + PostgreSQL (Supabase), React + TypeScript, MediaPipe CV | [release v2.0.0](https://github.com/bhuvanp124/Adaptive_interview_prep_platform_v2/releases/tag/v2.0.0) |
| **v1** | Flask + OpenAI: resume parsing, generator/critic question loop, Web Speech transcription | [Adaptive_interview_prep_platform_v1](https://github.com/bhuvanp124/Adaptive_interview_prep_platform_v1) |

v2 rebuilds the v1 idea as an agentic system. The linear prompt flow became a LangGraph `StateGraph`
with dedicated agents for resume analysis, planning, evaluation and feedback; tool calling against a
question bank; conditional follow-up and difficulty routing; a React + TypeScript frontend; and real
MediaPipe computer-vision analytics in place of v1's mock confidence scoring.

---

## Why This Qualifies as Agentic AI

Unlike a linear prompt chain (`prompt | llm | parser`), InterviewAI uses **LangGraph `StateGraph`** orchestration with:
1. **Shared Typed State (`InterviewState`)**: Maintains resume analysis, ordered topic queue, difficulty level, turn-by-turn history, identified knowledge gaps, tool outputs, and an explainable `decision_log`.
2. **Dynamic Planning & Personalization**: `ResumeAnalysisAgent` and `InterviewPlannerAgent` calibrate topics and initial difficulty to the candidate's resume and target role.
3. **Conditional Workflow Routing**: After every answer, `EvaluationAgent` scores the response and detects missing concepts/knowledge gaps. Conditional edges (`_route_after_evaluation`) dynamically choose between:
   - **Targeted Follow-up** (`prepare_followup` -> `QuestionBankTool` -> `InterviewAgent`) when gaps or low scores (`<= 5`) are detected.
   - **Difficulty Escalation** (`escalate_difficulty` -> `QuestionBankTool` -> `InterviewAgent`) on strong answers (`>= 8`).
   - **Topic Transition** (`advance_topic`) or **Completion** (`FinalFeedbackAgent`).
4. **Genuine Tool Calling (`QuestionBankTool`)**: Executes `search_question_bank` to retrieve curated questions filtered by language/domain, topic, and difficulty range, directly grounding subsequent questions.
5. **Loop & Error Guards**: Enforces `max_followups_per_topic`, `max_questions`, and `max_tool_calls_per_turn`, and never fabricates evaluation scores when an LLM call fails.

---

## Architecture & LangGraph Workflow

```mermaid
flowchart TD
    START([Start Session]) --> RA[ResumeAnalysisAgent]
    RA --> IP[InterviewPlannerAgent]
    IP --> TB1[QuestionBankTool]
    TB1 --> IG1[InterviewAgent: Opening Question]
    IG1 --> WAIT([Candidate Answers via Mic + CV])

    WAIT --> EV[EvaluationAgent]
    EV -->|LLM Failure| ERR[Handle Eval Failure: Explicit Error]
    EV -->|turn_count >= max_questions| FF[FinalFeedbackAgent]
    EV -->|score <= 5 or gaps & followups < cap| PF[Prepare Follow-up]
    EV -->|score >= 8| ESC[Escalate Difficulty]
    EV -->|score 6-7 or followup cap reached| ADV[Advance Topic]

    PF --> TB2[QuestionBankTool]
    ESC -->|topics remain| TB2
    ADV -->|topics remain| TB2
    ESC -->|all topics done| FF
    ADV -->|all topics done| FF

    TB2 --> IG2[InterviewAgent: Next / Follow-up Question]
    IG2 --> WAIT
    FF --> END([Final Performance Report + Learning Roadmap])
```

### Tech Stack
- **Orchestration**: LangGraph (`StateGraph`, `MemorySaver`), LangChain Core, Pydantic v2
- **LLM**: Groq (`openai/gpt-oss-120b` with `GROQ_MODEL` override & automatic model fallback via `langchain-groq`)
- **Backend**: Python, Flask, PyPDF2, PyJWT, Supabase (`supabase-py`)
- **Frontend**: React 19, TypeScript, Vite, Tailwind CSS v4, Zustand, Framer Motion, MediaPipe (`@mediapipe/tasks-vision`), Recharts, `html2pdf.js`
- **Auth & DB**: Clerk + PostgreSQL (Supabase)

---

## Agent Responsibilities & Tools

| Component | Module | Responsibility |
| --- | --- | --- |
| **Resume Analysis Agent** | `backend/agents/resume_agent.py` | Extracts skills, experience, projects, education, seniority level, strengths, and initial knowledge gaps. |
| **Interview Planning Agent** | `backend/agents/planner_agent.py` | Generates an ordered `topics_queue`, calibrated `initial_difficulty`, and question/follow-up budgets. |
| **Evaluation Agent** | `backend/agents/evaluation_agent.py` | Evaluates answers against technical concepts + speech/CV analytics; detects `missing_concepts` and `identified_knowledge_gaps`. Never fabricates scores on failure. |
| **Interview Agent** | `backend/agents/interview_agent.py` | Generates contextual questions and targeted follow-ups grounded in `QuestionBankTool` results and prior gaps. |
| **Final Feedback Agent** | `backend/agents/feedback_agent.py` | Synthesizes full interview history into grounded scores, `topic_breakdown`, and a prioritized `learning_roadmap`. |
| **QuestionBankTool** | `backend/tools/question_bank.py` | `@tool` (`search_question_bank`) querying curated questions across `java`, `python`, `javascript`, `react`, `sql`, `system_design`, `ai_llm`, and `behavioral` by topic and difficulty range. |
| **SessionStore** | `backend/services/session_store.py` | Persists full session state, history, evaluations, difficulty changes, and `decision_log` locally (`backend/sessions/`) and syncs completed reports to Supabase. |

---

## Example Interview Workflow

1. Candidate uploads a resume and selects **Backend Java Engineer**.
2. `ResumeAnalysisAgent` identifies Java/SQL experience and flags `Java Collections internals` as a potential gap.
3. `InterviewPlannerAgent` plans `["Java Collections", "SQL Indexing & Queries"]` starting at difficulty `5`.
4. `QuestionBankTool` retrieves `java_col_2` (HashMap internals, difficulty 5); `InterviewAgent` asks it.
5. Candidate gives a partial answer omitting hash collisions (`overall_score = 4`, `missing_concepts = ["hashCode", "Red-Black tree"]`).
6. Conditional router selects **`followup`**, calls `QuestionBankTool` for Java Collections, and `InterviewAgent` asks a targeted follow-up on hash collisions.
7. On a strong answer (`overall_score = 9`), conditional router selects **`escalate`**, raises difficulty to `6`, and explores `ConcurrentHashMap`.
8. Upon completion, `FinalFeedbackAgent` produces a performance report with a prioritized `learning_roadmap`.

---

## Local Setup & Environment Variables

### Backend (`backend/.env`)
```env
GROQ_API_KEY=gsk_...
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-supabase-anon-key
LOG_LEVEL=INFO
```

```bash
cd backend
python -m venv venv
# Windows: .\venv\Scripts\activate | Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
python app.py
```

### Frontend (`frontend/.env`)
```env
VITE_CLERK_PUBLISHABLE_KEY=pk_test_...
VITE_API_URL=http://localhost:5000
```

```bash
cd frontend
npm install
npm run dev
```

---

## API Documentation

All protected endpoints require `Authorization: Bearer <Clerk_JWT>`.

- `GET /api/health` — Backend health, Supabase status, and `agentic_engine: true`.
- `POST /api/parse-resume` — Parses PDF resume via `ResumeAnalysisAgent` (returns extracted fields + `experience_level`, `strengths`, `knowledge_gaps`, `summary`).
- `POST /api/interview/start` — Starts a persistent LangGraph session (`target_role`, `interview_type`, optional `resume_data`/`resume_id`).
- `POST /api/interview/turn` — Evaluates candidate answer (`session_id`, `answer`, `speech_analytics`, `cv_analytics`), routes via LangGraph, and returns evaluation, next question, topic, difficulty, gaps, and `decision_log`. Returns `502` if evaluation fails (no fabricated scores).
- `POST /api/interview/complete` — Runs `FinalFeedbackAgent` for early/manual completion.
- `GET /api/interview/session/<session_id>` — Recovers persisted session state.
- `POST /api/interview/evaluate-and-generate` — Backward-compatible stateless endpoint upgraded to use `EvaluationAgent`, `QuestionBankTool`, and `InterviewAgent`.
- `POST /api/reports`, `GET /api/reports`, `GET /api/reports/<id>` — Save and fetch interview reports.

---

## Testing

Backend tests use `pytest` with mocked LLM responses (`GenericFakeChatModel`) to deterministically verify resume analysis, planning, tool execution, conditional routing, difficulty adaptation, loop prevention, session recovery, error handling, and Flask APIs:

```bash
cd backend
pytest tests -v
```

Frontend build verification:
```bash
cd frontend
npm run build
```

## License
MIT License.
