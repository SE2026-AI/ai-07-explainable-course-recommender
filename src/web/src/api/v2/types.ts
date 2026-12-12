// Auth and /v2/me/* types come from the committed OpenAPI (generated from docs/api/openapi.json).
// Admin contracts stay local until API-8 exports them into OpenAPI.
import type { TranscriptBody } from "../transcript";
import type { components } from "../types";

type Schemas = components["schemas"];

export type User = Schemas["UserOut"];
export type Profile = Schemas["MeProfileOut"];
export type Session = Schemas["MeOut"];
export type Credentials = Schemas["AuthCredentialsIn"];
export type AuthSession = Schemas["AuthSessionOut"];
export type ChangePasswordIn = Schemas["ChangePasswordIn"];
export type DeleteAccountIn = Schemas["DeleteAccountIn"];
export type ProfileIn = Schemas["MeProfileUpdateIn"];
export type SavedTranscript = Schemas["SavedTranscriptOut"];
export type GraduationCondition = Schemas["GraduationConditionOut"];
export type Progress = Schemas["MeProgressOut"];
// openapi-typescript marks fields with JSON Schema `default` (`min_credits = 10`) as required,
// while POST /v2/me/recommendations accepts an omitted `min_credits` and applies the server default.
export type RecommendationOptions = Omit<Schemas["MeRecommendationsIn"], "min_credits"> & {
  min_credits?: Schemas["MeRecommendationsIn"]["min_credits"];
};
export type MyRecommendations = Schemas["TranscriptRecommendationsOut"];
export type PlanSummary = Schemas["PlanSummaryV2Out"];
export type PlanList = Schemas["PlanListV2Out"];
export type SavedPlan = Schemas["PlanDetailV2Out"];
export type PlanIn = Schemas["PlanUpsertV2In"];
export type PlanRemoveResult = Schemas["PlanRemoveV2Out"];
export type PlanUndoResult = Schemas["PlanUndoV2Out"];
export type UndoInfo = Schemas["UndoSnapshotV2Out"];

// Admin API-8 contracts are not in OpenAPI yet; replace after API-8 exports them.
export interface AdminCurriculum {
  curriculum_code: string;
  name: string;
  major_code: string;
  total_credits: number;
  status: string;
  student_count: number;
}

export interface AccountClient {
  readonly mode: "mock" | "live";
  register(body: Credentials): Promise<AuthSession>;
  login(body: Credentials): Promise<AuthSession>;
  logout(): Promise<void>;
  me(signal?: AbortSignal): Promise<Session>;
  password(body: ChangePasswordIn): Promise<void>;
  deleteAccount(body: DeleteAccountIn): Promise<void>;
  profile(body: ProfileIn): Promise<Profile>;
  transcript(signal?: AbortSignal): Promise<SavedTranscript>;
  saveTranscript(body: TranscriptBody): Promise<SavedTranscript>;
  progress(signal?: AbortSignal): Promise<Progress>;
  recommendations(body: RecommendationOptions, signal?: AbortSignal): Promise<MyRecommendations>;
  plans(signal?: AbortSignal): Promise<PlanList>;
  plan(semester: number, signal?: AbortSignal): Promise<SavedPlan>;
  savePlan(semester: number, body: PlanIn): Promise<SavedPlan>;
  removeCourses(semester: number, codes: string[]): Promise<PlanRemoveResult>;
  undoPlan(semester: number, token?: string): Promise<PlanUndoResult>;
  // Admin API-8 endpoints (pending OpenAPI export).
  adminUsers(email: string): Promise<{ users: User[] }>;
  resetPassword(userId: string, newPassword: string): Promise<void>;
  adminCurricula(signal?: AbortSignal): Promise<{ curricula: AdminCurriculum[] }>;
  importCurriculum(body: Record<string, unknown>, replaceCode?: string): Promise<{ curriculum_code: string; status: string }>;
  curriculumStatus(code: string, action: "activate" | "retire"): Promise<{ curriculum_code: string; status: string }>;
  onUnauthenticated(callback: () => void): () => void;
}
