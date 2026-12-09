// Auth types come from the committed OpenAPI. Academic/admin contracts stay local until API-7/API-8 export them.
import type { Transcript, TranscriptBody, TranscriptRecommendationBody, TranscriptRecommendations } from "../transcript";

import type { components } from "../types";
type Schemas = components["schemas"];
export type User = Schemas["UserOut"];
export type Profile = Schemas["MeProfileOut"];
export type Session = Schemas["MeOut"];
export type Credentials = Schemas["AuthCredentialsIn"];
export type ChatMessageIn = Schemas["ChatMessageIn"];
export type ChatMessage = Schemas["ChatMessageOut"];
export interface ProfileIn { curriculum_code: string; cohort_year?: number }
export interface SavedTranscript extends TranscriptBody { curriculum_code: string; updated_at?: string }
export interface GraduationCondition {
  block_code: string;
  block_name: string;
  met: boolean;
  missing_courses: string[];
  text: string;
}
export interface Progress extends Transcript { graduation_conditions: GraduationCondition[] }
// shortcut: API-7 schemas are not on main yet (#82); replace these contract types after its OpenAPI export merges.
export type RecommendationOptions = Omit<TranscriptRecommendationBody, "semesters_completed" | "results">;
export interface SavedPlan {
  semester: number; editable: boolean; version: number; course_codes: string[];
  min_credits: number | null; max_credits: number | null; updated_at: string;
  check: { total_credits: number; max_credits_per_term: number; valid: boolean;
    violations: { code: string; text: string; course_code?: string | null }[];
    warnings: { code: string; text: string }[] };
}
export interface PlanIn { course_codes: string[]; min_credits?: number; max_credits?: number; version?: number }
export interface UndoInfo { undo_token: string; removed_codes: string[]; expires_at: string }
export interface AdminCurriculum { curriculum_code: string; name: string; major_code: string; total_credits: number; status: string; student_count: number }
export interface AccountClient {
  readonly mode: "mock" | "live";
  register(body: Credentials): Promise<{ user: User }>;
  login(body: Credentials): Promise<{ user: User }>;
  logout(): Promise<void>;
  me(signal?: AbortSignal): Promise<Session>;
  password(body: { current_password: string; new_password: string }): Promise<void>;
  deleteAccount(body: { password: string }): Promise<void>;
  profile(body: ProfileIn): Promise<Profile>;
  transcript(signal?: AbortSignal): Promise<SavedTranscript>;
  saveTranscript(body: TranscriptBody): Promise<SavedTranscript>;
  progress(signal?: AbortSignal): Promise<Progress>;
  recommendations(body: RecommendationOptions, signal?: AbortSignal): Promise<TranscriptRecommendations>;
  plans(signal?: AbortSignal): Promise<{ plans: Omit<SavedPlan, "check">[] }>;
  plan(semester: number, signal?: AbortSignal): Promise<SavedPlan>;
  savePlan(semester: number, body: PlanIn): Promise<SavedPlan>;
  removeCourses(semester: number, codes: string[]): Promise<{ plan: SavedPlan; undo: UndoInfo }>;
  undoPlan(semester: number, token?: string): Promise<{ plan: SavedPlan; restored_codes: string[] }>;
  adminUsers(email: string): Promise<{ users: User[] }>;
  resetPassword(userId: string, newPassword: string): Promise<void>;
  adminCurricula(signal?: AbortSignal): Promise<{ curricula: AdminCurriculum[] }>;
  importCurriculum(body: Record<string, unknown>, replaceCode?: string): Promise<{ curriculum_code: string; status: string }>;
  curriculumStatus(code: string, action: "activate" | "retire"): Promise<{ curriculum_code: string; status: string }>;
  chat(body: ChatMessageIn, signal?: AbortSignal): Promise<ChatMessage>;
  onUnauthenticated(callback: () => void): () => void;
}
