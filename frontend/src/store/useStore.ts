import { create } from 'zustand';

export interface LearningRoadmapItem {
  topic: string;
  priority: 'high' | 'medium' | 'low' | string;
  reason: string;
  recommended_actions: string[];
}

export interface InterviewReport {
  id: string;
  date: string;
  mode: string;
  overallScore: number;
  technicalScore: number;
  communicationScore: number;
  confidenceScore: number;
  bodyLanguageScore: number;
  strengths: string[];
  weaknesses: string[];
  improvementSuggestions: string[];
  history: any[];
  knowledgeGaps?: string[];
  topicBreakdown?: any[];
  learningRoadmap?: LearningRoadmapItem[];
  executiveSummary?: string;
  targetRole?: string;
  decisionLog?: any[];
}

interface AppState {
  reports: InterviewReport[];
  resumes: any[];
  isLoadingReports: boolean;
  isLoadingResumes: boolean;
  error: string | null;

  fetchReports: (token: string) => Promise<void>;
  fetchResumes: (token: string) => Promise<void>;

  addReport: (report: InterviewReport) => void;
  addResume: (resume: any) => void;
}

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000';

export const useStore = create<AppState>()((set) => ({
  reports: [],
  resumes: [],
  isLoadingReports: false,
  isLoadingResumes: false,
  error: null,

  addReport: (report) => set((state) => ({ reports: [report, ...state.reports] })),
  addResume: (resume) => set((state) => ({ resumes: [resume, ...state.resumes] })),

  fetchReports: async (token: string) => {
    set({ isLoadingReports: true, error: null });
    try {
      const response = await fetch(`${API_URL}/api/reports`, {
        headers: {
          'Authorization': `Bearer ${token}`
        }
      });
      if (!response.ok) throw new Error('Failed to fetch reports');
      const data = await response.json();

      const mappedReports: InterviewReport[] = data.map((d: any) => {
        const rawHistory = d.history;
        const isStructuredHistory = rawHistory && !Array.isArray(rawHistory) && typeof rawHistory === 'object';
        return {
          id: d.id,
          date: d.created_at,
          mode: d.mode,
          overallScore: d.overall_score,
          technicalScore: d.technical_score,
          communicationScore: d.communication_score,
          confidenceScore: d.confidence_score,
          bodyLanguageScore: d.body_language_score,
          strengths: d.strengths || [],
          weaknesses: d.weaknesses || [],
          improvementSuggestions: d.improvement_suggestions || [],
          history: isStructuredHistory ? (rawHistory.turns || []) : (rawHistory || []),
          knowledgeGaps: isStructuredHistory ? (rawHistory.knowledge_gaps || []) : [],
          topicBreakdown: isStructuredHistory ? (rawHistory.topic_breakdown || []) : [],
          learningRoadmap: isStructuredHistory ? (rawHistory.learning_roadmap || []) : [],
          executiveSummary: isStructuredHistory ? (rawHistory.executive_summary || '') : '',
          targetRole: isStructuredHistory ? (rawHistory.target_role || '') : '',
          decisionLog: isStructuredHistory ? (rawHistory.decision_log || []) : [],
        };
      });

      set({ reports: mappedReports, isLoadingReports: false });
    } catch (err: any) {
      set({ error: err.message, isLoadingReports: false });
    }
  },

  fetchResumes: async (token: string) => {
    set({ isLoadingResumes: true, error: null });
    try {
      const response = await fetch(`${API_URL}/api/resumes`, {
        headers: {
          'Authorization': `Bearer ${token}`
        }
      });
      if (!response.ok) throw new Error('Failed to fetch resumes');
      const data = await response.json();
      set({ resumes: data, isLoadingResumes: false });
    } catch (err: any) {
      set({ error: err.message, isLoadingResumes: false });
    }
  }
}));
