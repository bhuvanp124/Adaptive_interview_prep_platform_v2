import { useState, useRef, useEffect, useCallback } from "react";
import Webcam from "react-webcam";
import {
  Mic,
  MicOff,
  Video as VideoIcon,
  VideoOff,
  Square,
  PlayCircle,
  Loader2,
  Target,
  Zap,
  AlertTriangle,
  CheckCircle2,
  User,
  Eye,
  GitBranch,
  Layers,
  Sparkles,
} from "lucide-react";
import { cn } from "../lib/utils";
import { motion, AnimatePresence } from "framer-motion";
import { FaceLandmarker, FilesetResolver } from "@mediapipe/tasks-vision";
import { useStore, InterviewReport } from "../store/useStore";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@clerk/clerk-react";

interface SpeechAnalytics {
  wpm: number;
  fillerWordsCount: number;
  durationSeconds: number;
  wordCount: number;
}

interface CVAnalytics {
  eyeContactScore: number;
  faceVisibilityScore: number;
  attentionScore: number;
}

interface HistoryTurn {
  question: string;
  answer: string;
  topic?: string;
  difficulty?: number;
  is_followup?: boolean;
  speech_analytics?: SpeechAnalytics;
  cv_analytics?: CVAnalytics;
  evaluation?: EvaluationResult | null;
}

interface EvaluationResult {
  overall_score: number;
  grammar_score: number;
  clarity_score: number;
  relevance_score: number;
  star_format_score: number;
  technical_accuracy_score: number;
  communication_quality_score: number;
  confidence_score: number;
  feedback: string;
  strengths: string[];
  weaknesses: string[];
  missing_concepts?: string[];
  incorrect_explanations?: string[];
  identified_knowledge_gaps?: string[];
  followup_needed?: boolean;
  followup_reason?: string;
}

interface DecisionLogEntry {
  timestamp: string;
  node: string;
  decision: string;
  reason: string;
}

const FILLER_WORDS = ["um", "uh", "like", "you know", "basically", "actually", "literally", "sort of", "kind of"];
const ROLE_PRESETS = [
  "Full Stack Software Engineer",
  "Backend Java Engineer",
  "Python Backend Engineer",
  "Frontend React Engineer",
  "AI / LLM Engineer",
];

export function InterviewRoom() {
  const navigate = useNavigate();
  const addReport = useStore((state) => state.addReport);
  const { resumes, fetchResumes } = useStore();
  const { getToken } = useAuth();

  const webcamRef = useRef<Webcam>(null);

  // Setup configuration
  const [targetRole, setTargetRole] = useState<string>(ROLE_PRESETS[0]);
  const [interviewType, setInterviewType] = useState<string>("Technical");

  // Controls
  const [isRecording, setIsRecording] = useState(false);
  const [isVideoOn, setIsVideoOn] = useState(true);
  const [isMicOn, setIsMicOn] = useState(true);

  // Agentic Interview State
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [currentQuestion, setCurrentQuestion] = useState<string>("Initializing agentic interview engine...");
  const [currentTopic, setCurrentTopic] = useState<string>("General");
  const [currentDifficulty, setCurrentDifficulty] = useState<number>(5);
  const [isFollowup, setIsFollowup] = useState<boolean>(false);
  const [turnCount, setTurnCount] = useState<number>(0);
  const [maxQuestions, setMaxQuestions] = useState<number>(6);
  const [knowledgeGaps, setKnowledgeGaps] = useState<string[]>([]);
  const [decisionLog, setDecisionLog] = useState<DecisionLogEntry[]>([]);
  const [history, setHistory] = useState<HistoryTurn[]>([]);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [lastEvaluation, setLastEvaluation] = useState<EvaluationResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [interviewStarted, setInterviewStarted] = useState(false);

  // Speech Recognition & Analytics
  const recognitionRef = useRef<any>(null);
  const [transcript, setTranscript] = useState("");
  const recordingStartTimeRef = useRef<number>(0);
  const [liveSpeechAnalytics, setLiveSpeechAnalytics] = useState<SpeechAnalytics>({
    wpm: 0,
    fillerWordsCount: 0,
    durationSeconds: 0,
    wordCount: 0,
  });

  // CV State & Refs
  const faceLandmarkerRef = useRef<FaceLandmarker | null>(null);
  const requestRef = useRef<number>();
  const [liveCVAnalytics, setLiveCVAnalytics] = useState<CVAnalytics>({
    eyeContactScore: 100,
    faceVisibilityScore: 100,
    attentionScore: 100,
  });
  const cvStatsRef = useRef({ frames: 0, visibleFrames: 0, attentiveFrames: 0, eyeContactFrames: 0 });

  useEffect(() => {
    const loadResumes = async () => {
      const token = await getToken();
      if (token && resumes.length === 0) {
        fetchResumes(token);
      }
    };
    loadResumes();
  }, [fetchResumes, getToken, resumes.length]);

  // Initialize MediaPipe
  useEffect(() => {
    const initMediaPipe = async () => {
      try {
        const filesetResolver = await FilesetResolver.forVisionTasks(
          "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.3/wasm"
        );
        faceLandmarkerRef.current = await FaceLandmarker.createFromOptions(filesetResolver, {
          baseOptions: {
            modelAssetPath: `https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task`,
            delegate: "GPU",
          },
          outputFaceBlendshapes: true,
          runningMode: "VIDEO",
          numFaces: 1,
        });
      } catch (err) {
        console.error("Failed to initialize MediaPipe", err);
      }
    };
    initMediaPipe();

    return () => {
      if (faceLandmarkerRef.current) {
        faceLandmarkerRef.current.close();
      }
      if (requestRef.current) cancelAnimationFrame(requestRef.current);
    };
  }, []);

  // Computer Vision Processing Loop
  const processVideoFrame = useCallback(async () => {
    if (!faceLandmarkerRef.current || !webcamRef.current?.video || !isRecording) {
      if (isRecording) requestRef.current = requestAnimationFrame(processVideoFrame);
      return;
    }

    const video = webcamRef.current.video;
    if (video.readyState >= 2) {
      const startTimeMs = performance.now();
      const results = faceLandmarkerRef.current.detectForVideo(video, startTimeMs);

      cvStatsRef.current.frames++;

      if (results.faceLandmarks.length > 0) {
        cvStatsRef.current.visibleFrames++;

        const nose = results.faceLandmarks[0][1];
        const leftEar = results.faceLandmarks[0][234];
        const rightEar = results.faceLandmarks[0][454];

        const earMidX = (leftEar.x + rightEar.x) / 2;
        const yawTolerance = 0.05;

        if (Math.abs(nose.x - earMidX) < yawTolerance) {
          cvStatsRef.current.attentiveFrames++;
          cvStatsRef.current.eyeContactFrames++;
        }
      }

      if (cvStatsRef.current.frames % 30 === 0) {
        setLiveCVAnalytics({
          faceVisibilityScore: Math.round((cvStatsRef.current.visibleFrames / cvStatsRef.current.frames) * 100),
          attentionScore: Math.round((cvStatsRef.current.attentiveFrames / cvStatsRef.current.frames) * 100),
          eyeContactScore: Math.round((cvStatsRef.current.eyeContactFrames / cvStatsRef.current.frames) * 100),
        });
      }
    }

    if (isRecording) {
      requestRef.current = requestAnimationFrame(processVideoFrame);
    }
  }, [isRecording]);

  useEffect(() => {
    if (isRecording) {
      requestRef.current = requestAnimationFrame(processVideoFrame);
    } else if (requestRef.current) {
      cancelAnimationFrame(requestRef.current);
    }
  }, [isRecording, processVideoFrame]);

  // Initialize Speech Recognition
  useEffect(() => {
    if ("webkitSpeechRecognition" in window || "SpeechRecognition" in window) {
      const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      recognitionRef.current = new SpeechRecognition();
      recognitionRef.current.continuous = true;
      recognitionRef.current.interimResults = true;

      recognitionRef.current.onresult = (event: any) => {
        let finalTranscript = "";
        for (let i = event.resultIndex; i < event.results.length; ++i) {
          if (event.results[i].isFinal) {
            finalTranscript += event.results[i][0].transcript;
          }
        }
        if (finalTranscript) {
          setTranscript((prev) => {
            const updatedTranscript = prev + " " + finalTranscript;
            updateLiveSpeechAnalytics(updatedTranscript);
            return updatedTranscript;
          });
        }
      };
    }
  }, []);

  const updateLiveSpeechAnalytics = (currentTranscript: string) => {
    const words = currentTranscript
      .trim()
      .split(/\s+/)
      .filter((w) => w.length > 0);
    const durationMinutes = (Date.now() - recordingStartTimeRef.current) / 60000;

    let fillers = 0;
    const lowerTranscript = currentTranscript.toLowerCase();
    FILLER_WORDS.forEach((fw) => {
      const regex = new RegExp(`\\b${fw}\\b`, "g");
      const matches = lowerTranscript.match(regex);
      if (matches) fillers += matches.length;
    });

    setLiveSpeechAnalytics({
      wpm: durationMinutes > 0 ? Math.round(words.length / durationMinutes) : 0,
      fillerWordsCount: fillers,
      durationSeconds: Math.round(durationMinutes * 60),
      wordCount: words.length,
    });
  };

  const persistAndNavigateToReport = async (
    finalReportData: any,
    fullHistory: any[],
    gaps: string[],
    decisions: DecisionLogEntry[],
    token: string | null
  ) => {
    const API_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";
    const reportPayload = {
      mode: interviewType,
      overallScore: finalReportData?.overall_score ?? 0,
      technicalScore: finalReportData?.technical_score ?? 0,
      communicationScore: finalReportData?.communication_score ?? 0,
      confidenceScore: finalReportData?.confidence_score ?? 0,
      bodyLanguageScore: finalReportData?.body_language_score ?? 0,
      strengths: finalReportData?.strengths || [],
      weaknesses: finalReportData?.weaknesses || [],
      improvementSuggestions: finalReportData?.improvement_suggestions || [],
      history: {
        turns: fullHistory,
        knowledge_gaps: gaps,
        topic_breakdown: finalReportData?.topic_breakdown || [],
        learning_roadmap: finalReportData?.learning_roadmap || [],
        executive_summary: finalReportData?.executive_summary || "",
        target_role: targetRole,
        decision_log: decisions,
      },
    };

    try {
      const response = await fetch(`${API_URL}/api/reports`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(reportPayload),
      });

      if (response.ok) {
        const savedReport = await response.json();
        const frontendReport: InterviewReport = {
          id: savedReport.id,
          date: savedReport.created_at,
          mode: savedReport.mode,
          overallScore: savedReport.overall_score,
          technicalScore: savedReport.technical_score,
          communicationScore: savedReport.communication_score,
          confidenceScore: savedReport.confidence_score,
          bodyLanguageScore: savedReport.body_language_score,
          strengths: savedReport.strengths || [],
          weaknesses: savedReport.weaknesses || [],
          improvementSuggestions: savedReport.improvement_suggestions || [],
          history: fullHistory,
          knowledgeGaps: gaps,
          topicBreakdown: finalReportData?.topic_breakdown || [],
          learningRoadmap: finalReportData?.learning_roadmap || [],
          executiveSummary: finalReportData?.executive_summary || "",
          targetRole,
          decisionLog: decisions,
        };
        addReport(frontendReport);
        navigate(`/dashboard/report/${savedReport.id}`);
        return;
      }
    } catch (err) {
      console.warn("Supabase report save failed, using local report state:", err);
    }

    const fallbackId = sessionId || `local-${Date.now()}`;
    addReport({
      id: fallbackId,
      date: new Date().toISOString(),
      mode: interviewType,
      overallScore: reportPayload.overallScore,
      technicalScore: reportPayload.technicalScore,
      communicationScore: reportPayload.communicationScore,
      confidenceScore: reportPayload.confidenceScore,
      bodyLanguageScore: reportPayload.bodyLanguageScore,
      strengths: reportPayload.strengths,
      weaknesses: reportPayload.weaknesses,
      improvementSuggestions: reportPayload.improvementSuggestions,
      history: fullHistory,
      knowledgeGaps: gaps,
      topicBreakdown: finalReportData?.topic_breakdown || [],
      learningRoadmap: finalReportData?.learning_roadmap || [],
      executiveSummary: finalReportData?.executive_summary || "",
      targetRole,
      decisionLog: decisions,
    });
    navigate(`/dashboard/report/${fallbackId}`);
  };

  const handleStartInterview = async () => {
    setInterviewStarted(true);
    setIsAnalyzing(true);
    setError(null);

    try {
      const token = await getToken();
      const API_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";
      const latestResume = resumes.length > 0 ? resumes[0] : undefined;

      const response = await fetch(`${API_URL}/api/interview/start`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          target_role: targetRole,
          interview_type: interviewType,
          resume_data: latestResume
            ? {
                skills: latestResume.skills || [],
                education: latestResume.education || [],
                experience: latestResume.experience || [],
                projects: latestResume.projects || [],
                certifications: latestResume.certifications || [],
              }
            : undefined,
        }),
      });

      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Failed to start agentic interview session.");
      }

      setSessionId(data.session_id);
      setCurrentQuestion(data.current_question);
      setCurrentTopic(data.current_topic || "General");
      setCurrentDifficulty(data.current_difficulty || 5);
      setIsFollowup(Boolean(data.is_followup));
      setTurnCount(data.turn_count || 0);
      setMaxQuestions(data.max_questions || 6);
      setKnowledgeGaps(data.knowledge_gaps || []);
      setDecisionLog(data.decision_log || []);
    } catch (err: any) {
      setError(err.message || "Failed to initialize interview.");
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleStartRecording = () => {
    if (!isMicOn) {
      alert("Please turn on your microphone.");
      return;
    }
    setTranscript("");
    setLiveSpeechAnalytics({ wpm: 0, fillerWordsCount: 0, durationSeconds: 0, wordCount: 0 });
    setLiveCVAnalytics({ eyeContactScore: 100, faceVisibilityScore: 100, attentionScore: 100 });
    cvStatsRef.current = { frames: 0, visibleFrames: 0, attentiveFrames: 0, eyeContactFrames: 0 };
    recordingStartTimeRef.current = Date.now();
    setIsRecording(true);
    if (recognitionRef.current) {
      try {
        recognitionRef.current.start();
      } catch (e) {}
    }
  };

  const handleStopRecording = async () => {
    setIsRecording(false);
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch (e) {}
    }

    updateLiveSpeechAnalytics(transcript);

    const finalCVScore: CVAnalytics = {
      faceVisibilityScore:
        cvStatsRef.current.frames > 0
          ? Math.round((cvStatsRef.current.visibleFrames / cvStatsRef.current.frames) * 100)
          : 0,
      attentionScore:
        cvStatsRef.current.frames > 0
          ? Math.round((cvStatsRef.current.attentiveFrames / cvStatsRef.current.frames) * 100)
          : 0,
      eyeContactScore:
        cvStatsRef.current.frames > 0
          ? Math.round((cvStatsRef.current.eyeContactFrames / cvStatsRef.current.frames) * 100)
          : 0,
    };

    const finalTranscript = transcript.trim() || "Candidate provided no verbal response.";

    if (!sessionId) {
      setError("No active interview session found. Please restart the interview.");
      return;
    }

    setIsAnalyzing(true);
    setError(null);

    try {
      const token = await getToken();
      const API_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";
      const response = await fetch(`${API_URL}/api/interview/turn`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          session_id: sessionId,
          answer: finalTranscript,
          speech_analytics: liveSpeechAnalytics,
          cv_analytics: finalCVScore,
        }),
      });

      const data = await response.json();
      if (!response.ok || data.evaluation_status === "failed") {
        throw new Error(data.error || "Answer evaluation failed.");
      }

      if (data.evaluation) setLastEvaluation(data.evaluation);
      setHistory(data.history || []);
      setKnowledgeGaps(data.knowledge_gaps || []);
      setDecisionLog(data.decision_log || []);
      setTurnCount(data.turn_count || 0);
      setMaxQuestions(data.max_questions || maxQuestions);

      if (data.interview_completed && data.final_report) {
        await persistAndNavigateToReport(
          data.final_report,
          data.history || [],
          data.knowledge_gaps || [],
          data.decision_log || [],
          token
        );
        return;
      }

      setCurrentQuestion(data.next_question);
      setCurrentTopic(data.current_topic || currentTopic);
      setCurrentDifficulty(data.current_difficulty || currentDifficulty);
      setIsFollowup(Boolean(data.is_followup));
    } catch (err: any) {
      setError(err.message || "Failed to process answer.");
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleEndInterview = async () => {
    if (!sessionId || history.length === 0) {
      navigate("/dashboard");
      return;
    }

    setIsAnalyzing(true);
    setError(null);

    try {
      const token = await getToken();
      const API_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";
      const response = await fetch(`${API_URL}/api/interview/complete`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ session_id: sessionId }),
      });

      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Failed to generate final report");

      await persistAndNavigateToReport(
        data.final_report,
        data.history || history,
        data.knowledge_gaps || knowledgeGaps,
        data.decision_log || decisionLog,
        token
      );
    } catch (err: any) {
      setError(err.message || "Failed to complete interview");
    } finally {
      setIsAnalyzing(false);
    }
  };

  if (!interviewStarted) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[calc(100vh-8rem)] text-center max-w-xl mx-auto px-4">
        <div className="w-20 h-20 bg-primary/10 rounded-full flex items-center justify-center mb-6">
          <Zap className="w-10 h-10 text-primary" />
        </div>
        <h1 className="text-3xl font-bold tracking-tight mb-3">Ready for your Agentic Interview?</h1>
        <p className="text-muted-foreground mb-8">
          LangGraph agents will analyze your resume, plan a tailored topic roadmap, adapt difficulty, probe knowledge gaps, and track eye contact & speech in real time.
        </p>

        <div className="w-full space-y-4 text-left bg-card border border-border rounded-xl p-6 mb-6 shadow-sm">
          <div>
            <label className="block text-sm font-medium mb-1.5">Target Role</label>
            <select
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
              className="w-full px-3 py-2 rounded-md border border-border bg-background text-sm"
            >
              {ROLE_PRESETS.map((role) => (
                <option key={role} value={role}>
                  {role}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-sm font-medium mb-1.5">Interview Mode</label>
            <div className="grid grid-cols-3 gap-2">
              {["Technical", "Behavioral", "Mixed"].map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setInterviewType(mode)}
                  className={cn(
                    "py-2 px-3 rounded-md text-sm font-medium border transition-colors",
                    interviewType === mode
                      ? "bg-primary text-primary-foreground border-primary"
                      : "bg-background border-border text-muted-foreground hover:text-foreground"
                  )}
                >
                  {mode}
                </button>
              ))}
            </div>
          </div>
          <p className="text-xs text-muted-foreground">
            {resumes.length > 0
              ? `Using your latest uploaded resume (${(resumes[0].skills || []).slice(0, 4).join(", ") || "parsed"}).`
              : "No uploaded resume found — the planner will run a general role-based assessment."}
          </p>
        </div>

        <button
          onClick={handleStartInterview}
          className="px-8 py-3 bg-primary text-primary-foreground rounded-md font-semibold hover:opacity-90 transition-opacity shadow-lg shadow-primary/30"
        >
          Start Agentic Interview
        </button>
      </div>
    );
  }

  const progressPct = Math.min(100, Math.round(((turnCount + 1) / Math.max(1, maxQuestions)) * 100));
  const latestDecision = decisionLog.length > 0 ? decisionLog[decisionLog.length - 1] : null;

  return (
    <div className="flex flex-col h-full bg-background max-w-7xl mx-auto space-y-4 pb-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 pb-3 border-b border-border">
        <div className="space-y-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h1 className="text-2xl font-bold tracking-tight">{targetRole} Interview</h1>
            {isFollowup && (
              <span className="px-2.5 py-0.5 text-xs font-semibold rounded-full bg-amber-500/15 text-amber-600 border border-amber-500/30">
                Targeted Follow-up
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-4 text-muted-foreground text-sm">
            <span className="flex items-center gap-1.5">
              <Layers className="w-4 h-4 text-primary" /> Topic: <strong className="text-foreground">{currentTopic}</strong>
            </span>
            <span className="flex items-center gap-1.5">
              <Target className="w-4 h-4 text-blue-500" /> Difficulty: <strong className="text-foreground">{currentDifficulty}/10</strong>
            </span>
          </div>
        </div>

        <div className="flex items-center gap-4">
          <div className="text-right">
            <span className="text-xs text-muted-foreground block">
              Progress: Question {Math.min(turnCount + 1, maxQuestions)} / {maxQuestions}
            </span>
            <div className="w-32 h-2 bg-muted rounded-full overflow-hidden mt-1">
              <div className="h-full bg-primary transition-all duration-300" style={{ width: `${progressPct}%` }} />
            </div>
          </div>
          <button
            onClick={handleEndInterview}
            disabled={isAnalyzing}
            className="px-4 py-2 bg-destructive text-destructive-foreground rounded-md text-sm font-semibold hover:opacity-90 transition-opacity disabled:opacity-50"
          >
            End & Generate Report
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 bg-destructive/10 text-destructive border border-destructive/20 rounded-md flex items-center gap-2">
          <AlertTriangle className="w-5 h-5 shrink-0" />
          <p className="text-sm font-medium">{error}</p>
        </div>
      )}

      {/* Main Content Area */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 flex-1 min-h-0">
        {/* Left Column: Webcam & Controls */}
        <div className="lg:col-span-2 flex flex-col space-y-4">
          <div className="relative flex-1 bg-black rounded-xl overflow-hidden shadow-sm border border-border flex items-center justify-center min-h-[400px]">
            {isVideoOn ? (
              <Webcam
                audio={false}
                ref={webcamRef}
                mirrored
                videoConstraints={{ facingMode: "user" }}
                className="absolute inset-0 w-full h-full object-cover"
              />
            ) : (
              <div className="flex flex-col items-center text-muted-foreground">
                <VideoOff className="w-16 h-16 mb-2 opacity-50" />
                <span>Camera is turned off</span>
              </div>
            )}

            {isRecording && isVideoOn && (
              <div className="absolute top-4 right-4 flex flex-col gap-2">
                <div className="px-3 py-1.5 bg-black/60 backdrop-blur text-white rounded-md flex items-center gap-2">
                  <User className={cn("w-4 h-4", liveCVAnalytics.faceVisibilityScore > 80 ? "text-green-500" : "text-red-500")} />
                  <span className="text-xs font-medium">Face: {liveCVAnalytics.faceVisibilityScore}%</span>
                </div>
                <div className="px-3 py-1.5 bg-black/60 backdrop-blur text-white rounded-md flex items-center gap-2">
                  <Eye className={cn("w-4 h-4", liveCVAnalytics.eyeContactScore > 80 ? "text-green-500" : "text-yellow-500")} />
                  <span className="text-xs font-medium">Eye Contact: {liveCVAnalytics.eyeContactScore}%</span>
                </div>
              </div>
            )}

            {isRecording && (
              <div className="absolute top-4 left-4 flex items-center gap-2 px-3 py-1.5 bg-black/60 backdrop-blur text-white rounded-md">
                <div className="w-3 h-3 rounded-full bg-red-500 animate-pulse" />
                <span className="text-sm font-medium">Recording</span>
              </div>
            )}

            {isRecording && transcript && (
              <div className="absolute bottom-6 left-6 right-6 p-4 bg-black/70 backdrop-blur rounded-lg text-white text-center">
                <p className="text-sm italic">"{transcript}"</p>
              </div>
            )}
          </div>

          {/* Controls */}
          <div className="flex items-center justify-center gap-4 py-4 bg-card rounded-xl border border-border shadow-sm">
            <button
              onClick={() => setIsMicOn(!isMicOn)}
              disabled={isRecording}
              className={cn("p-4 rounded-full transition-colors", isMicOn ? "bg-muted text-foreground" : "bg-destructive text-white")}
            >
              {isMicOn ? <Mic className="w-6 h-6" /> : <MicOff className="w-6 h-6" />}
            </button>
            <button
              onClick={() => setIsVideoOn(!isVideoOn)}
              className={cn("p-4 rounded-full transition-colors", isVideoOn ? "bg-muted text-foreground" : "bg-destructive text-white")}
            >
              {isVideoOn ? <VideoIcon className="w-6 h-6" /> : <VideoOff className="w-6 h-6" />}
            </button>

            {!isRecording ? (
              <button
                onClick={handleStartRecording}
                disabled={isAnalyzing}
                className={cn(
                  "px-8 py-4 rounded-full font-bold flex items-center gap-2 transition-opacity",
                  isAnalyzing
                    ? "bg-muted text-muted-foreground cursor-not-allowed"
                    : "bg-primary text-primary-foreground hover:opacity-90 shadow-lg shadow-primary/30"
                )}
              >
                {isAnalyzing ? <Loader2 className="w-6 h-6 animate-spin" /> : <PlayCircle className="w-6 h-6" />}
                {isAnalyzing ? "Agent Workflow Running..." : "Start Answering"}
              </button>
            ) : (
              <button
                onClick={handleStopRecording}
                className="px-8 py-4 rounded-full bg-red-500 text-white font-bold flex items-center gap-2 hover:opacity-90 shadow-lg shadow-red-500/30"
              >
                <Square className="w-6 h-6 fill-current" /> Finish Answer
              </button>
            )}
          </div>
        </div>

        {/* Right Column: Question, Evaluation Feedback, Gaps & Agent Decisions */}
        <div className="flex flex-col space-y-4 h-[calc(100vh-14rem)] overflow-y-auto pr-2 custom-scrollbar">
          <AnimatePresence mode="popLayout">
            {isAnalyzing && (
              <motion.div
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                className="p-6 bg-card border border-border rounded-xl shadow-sm text-center"
              >
                <Loader2 className="w-8 h-8 animate-spin text-primary mx-auto mb-3" />
                <p className="font-semibold text-sm">Evaluating answer & routing next step...</p>
              </motion.div>
            )}

            {!isAnalyzing && (
              <motion.div
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                className="p-5 bg-primary/5 border border-primary/20 rounded-xl shadow-sm"
              >
                <h3 className="text-xs font-bold text-primary uppercase tracking-wider mb-2 flex items-center gap-2">
                  <Zap className="w-4 h-4" /> AI Interviewer ({currentTopic})
                </h3>
                <p className="text-base font-medium leading-relaxed">{currentQuestion}</p>
              </motion.div>
            )}
          </AnimatePresence>

          {lastEvaluation && (
            <div className="p-4 bg-card border border-border rounded-xl shadow-sm space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                  <CheckCircle2 className="w-4 h-4 text-green-500" /> Previous Turn Evaluation
                </h4>
                <span className="text-xs font-bold px-2 py-0.5 rounded bg-primary/10 text-primary">
                  Overall: {lastEvaluation.overall_score}/10 | Tech: {lastEvaluation.technical_accuracy_score}/10
                </span>
              </div>
              <p className="text-xs text-muted-foreground leading-relaxed">{lastEvaluation.feedback}</p>
              {lastEvaluation.missing_concepts && lastEvaluation.missing_concepts.length > 0 && (
                <div>
                  <p className="text-[11px] font-semibold text-amber-600 mb-1">Missing Concepts:</p>
                  <div className="flex flex-wrap gap-1">
                    {lastEvaluation.missing_concepts.map((c, idx) => (
                      <span key={idx} className="px-2 py-0.5 text-[11px] rounded bg-amber-500/10 text-amber-700 border border-amber-500/20">
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {knowledgeGaps.length > 0 && (
            <div className="p-4 bg-card border border-border rounded-xl shadow-sm space-y-2">
              <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                <Sparkles className="w-4 h-4 text-amber-500" /> Identified Knowledge Gaps
              </h4>
              <div className="flex flex-wrap gap-1.5">
                {knowledgeGaps.map((gap, i) => (
                  <span key={i} className="px-2.5 py-1 text-xs rounded-full bg-destructive/10 text-destructive border border-destructive/20">
                    {gap}
                  </span>
                ))}
              </div>
            </div>
          )}

          {latestDecision && (
            <div className="p-4 bg-muted/50 border border-border rounded-xl space-y-1">
              <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
                <GitBranch className="w-3.5 h-3.5 text-primary" /> Agent Decision ({latestDecision.node})
              </h4>
              <p className="text-xs font-medium text-foreground">{latestDecision.decision}</p>
              <p className="text-[11px] text-muted-foreground">{latestDecision.reason}</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
