import { ApiError } from "../errors";
import curricula from "../mocks/seed/curricula.json";
import recommendationExample from "../mocks/contract/transcript-recommendations.json";
import type { TranscriptRecommendations } from "../transcript";
import examples from "./examples.json";
import type { AccountClient, Profile, Progress, SavedTranscript, Session, User, SavedPlan, UndoInfo, PlanIn } from "./types";

// Mock transport only: no real credentials, cookies or transcripts are persisted in the browser.
// Login simulates a session; it deliberately does not implement password verification in JavaScript.
export function createMockAccountClient(): AccountClient {
  type Account = { user: User; profile: Profile | null; transcript: SavedTranscript | null; plans: Map<number, SavedPlan>; undo: Map<number, { info: UndoInfo; before: SavedPlan; version: number }> };
  const users = new Map<string, Account>();
  const listeners = new Set<() => void>();
  let current: Account | null = null;
  const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value));
  const now = () => new Date().toISOString();
  const fail = (status: number, code: string, fields?: Record<string, string>): never => {
    throw new ApiError(status, code, code, fields ? { fields } : {});
  };
  function account(): Account {
    if (!current) { listeners.forEach((notify) => notify()); fail(401, "unauthenticated"); }
    return current!;
  }
  function selected(): Account & { profile: Profile } {
    const a = account();
    if (!a.profile) fail(409, "profile_required");
    return a as Account & { profile: Profile };
  }
  function checkPassword(password: string, field = "password") {
    if (password.length < 8 || password.length > 128) fail(422, "validation_error", { [field]: "Mật khẩu dài 8–128 ký tự." });
  }
  function credentials(email: string, password: string): string {
    checkPassword(password);
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) fail(422, "validation_error", { email: "Email không hợp lệ." });
    return email.trim().toLowerCase();
  }
  function readPlan(semester: number) {
    const a = selected();
    const plan = a.plans.get(semester);
    if (!plan) fail(404, "plan_not_found");
    return { ...clone(plan!), editable: semester === a.profile.semesters_completed + 1 };
  }
  function editable(semester: number) {
    const next = selected().profile.semesters_completed + 1;
    if (semester < next) fail(409, "plan_read_only");
    if (semester > next) fail(422, "validation_error", { semester: "Chỉ sửa kế hoạch kỳ kế tiếp." });
  }
  function putPlan(semester: number, body: PlanIn) {
    editable(semester);
    const a = selected();
    const previous = a.plans.get(semester);
    if (body.version !== undefined && body.version !== previous?.version)
      throw new ApiError(409, "plan_version_conflict", "Kế hoạch đã thay đổi.", { version: previous?.version ?? null });
    if (new Set(body.course_codes).size !== body.course_codes.length || body.course_codes.length > 30)
      fail(422, "validation_error", { course_codes: "Chọn tối đa 30 môn, mỗi môn một lần." });
    // Fixed check from the contract, never a second academic-rules implementation in the browser.
    const check = clone(examples["6.11"][0].check!);
    const plan: SavedPlan = { semester, editable: true, version: (previous?.version ?? 0) + 1,
      course_codes: [...body.course_codes], min_credits: body.min_credits ?? null,
      max_credits: body.max_credits ?? null, updated_at: now(), check };
    a.plans.set(semester, plan);
    return clone(plan);
  }
  return {
    mode: "mock",
    async register(body) {
      const email = credentials(body.email, body.password);
      if (users.has(email)) fail(409, "email_taken");
      const sample = examples["6.1"][1].user as User;
      current = { user: { ...sample, user_id: crypto.randomUUID(), email, created_at: now() }, profile: null, transcript: null, plans: new Map(), undo: new Map() };
      users.set(email, current);
      return clone({ user: current.user });
    },
    async login(body) {
      const email = credentials(body.email, body.password);
      const found = users.get(email);
      if (!found) fail(401, "invalid_credentials");
      current = found!;
      return clone({ user: current.user });
    },
    async logout() { current = null; },
    async me(): Promise<Session> { const a = account(); return clone({ user: a.user, profile: a.profile }); },
    async password(body) { account(); checkPassword(body.current_password, "current_password"); checkPassword(body.new_password, "new_password"); },
    async deleteAccount(body) { const a = account(); checkPassword(body.password); users.delete(a.user.email); current = null; },
    async profile(body) {
      const a = account();
      const curriculum = curricula.find((c) => c.curriculum_code === body.curriculum_code && c.university_code === "HUS");
      if (!curriculum) fail(404, "curriculum_not_found");
      if (curriculum!.status !== "active") fail(409, "curriculum_not_active");
      if (body.cohort_year !== undefined && (!Number.isInteger(body.cohort_year) || body.cohort_year < 2000 || body.cohort_year > 2100)) {
        fail(422, "validation_error", { cohort_year: "Khóa học từ 2000 đến 2100." });
      }
      const changed = a.profile?.curriculum_code !== body.curriculum_code;
      if (changed && a.transcript?.results.length) throw new ApiError(409, "transcript_not_empty", "Bảng điểm còn kết quả.", { results: a.transcript.results.length });
      if (changed) { a.transcript = null; a.plans.clear(); a.undo.clear(); } // already empty (checked above); §6.7 keeps semesters_completed
      a.profile = { ...body, university_code: "HUS", semesters_completed: a.profile?.semesters_completed ?? 0, updated_at: now() };
      return clone(a.profile);
    },
    async transcript() {
      const a = selected();
      return clone(a.transcript ?? { curriculum_code: a.profile.curriculum_code, semesters_completed: a.profile.semesters_completed, results: [] });
    },
    async saveTranscript(body) {
      const a = selected();
      if (!Number.isInteger(body.semesters_completed) || body.semesters_completed < 0 || body.semesters_completed > 12) {
        fail(422, "validation_error", { semesters_completed: "Số kỳ từ 0 đến 12." });
      }
      const fields: Record<string, string> = {};
      const seen = new Set<string>();
      body.results.forEach((r, i) => {
        if (seen.has(r.course_code)) fields[`results[${i}].course_code`] = "Mã học phần bị trùng.";
        seen.add(r.course_code);
        if (!Number.isInteger(r.semester) || r.semester < 1 || r.semester > body.semesters_completed) fields[`results[${i}].semester`] = "Kỳ học không hợp lệ.";
        if (!("exempted" in r && r.exempted) && (typeof r.score !== "number" || !Number.isFinite(r.score) || r.score < 0 || r.score > 10)) fields[`results[${i}].score`] = "Điểm từ 0 đến 10.";
      });
      if (Object.keys(fields).length) fail(422, "validation_error", fields);
      a.transcript = clone({ ...body, curriculum_code: a.profile.curriculum_code, results: [...body.results].sort((x, y) => x.course_code.localeCompare(y.course_code)), updated_at: now() });
      a.profile.semesters_completed = body.semesters_completed;
      return clone(a.transcript!);
    },
    async progress() {
      selected();
      // Fixed contract example (§6.9), not a second implementation of GPA or academic rules in the client.
      return clone(examples["6.9"][0]) as Progress;
    },
    async recommendations() { selected(); return clone(recommendationExample) as TranscriptRecommendations; },
    async plans() {
      const a = selected();
      return { plans: [...a.plans.values()].sort((a, b) => a.semester - b.semester).map((p) => {
        const { check: _check, ...summary } = readPlan(p.semester); void _check; return summary;
      }) };
    },
    async plan(semester) { return readPlan(semester); },
    async savePlan(semester, body) { return putPlan(semester, body); },
    async removeCourses(semester, codes) {
      editable(semester);
      const before = readPlan(semester);
      if (!codes.length || codes.length > 10 || new Set(codes).size !== codes.length || codes.some((c) => !before.course_codes.includes(c)))
        fail(422, "validation_error", { course_codes: "Chọn 1–10 môn trong kế hoạch." });
      const plan = putPlan(semester, { course_codes: before.course_codes.filter((c) => !codes.includes(c)),
        ...(before.min_credits === null ? {} : { min_credits: before.min_credits }),
        ...(before.max_credits === null ? {} : { max_credits: before.max_credits }), version: before.version });
      const undo = { undo_token: crypto.randomUUID(), removed_codes: codes, expires_at: new Date(Date.now() + 300_000).toISOString() };
      selected().undo.set(semester, { info: undo, before, version: plan.version });
      return { plan, undo };
    },
    async undoPlan(semester, token) {
      editable(semester);
      const entry = selected().undo.get(semester);
      const reason = !entry || (token && token !== entry.info.undo_token) ? "none" :
        Date.now() >= Date.parse(entry.info.expires_at) ? "expired" : readPlan(semester).version !== entry.version ? "plan_changed" : null;
      if (reason) throw new ApiError(409, "undo_unavailable", "Không thể hoàn tác.", { reason });
      const before = entry!.before;
      const plan = putPlan(semester, { course_codes: before.course_codes,
        ...(before.min_credits === null ? {} : { min_credits: before.min_credits }),
        ...(before.max_credits === null ? {} : { max_credits: before.max_credits }), version: entry!.version });
      selected().undo.delete(semester);
      return { plan, restored_codes: entry!.info.removed_codes };
    },
    async adminUsers() { account(); return fail(403, "forbidden"); },
    async resetPassword() { account(); return fail(403, "forbidden"); },
    async adminCurricula() { account(); return fail(403, "forbidden"); },
    async importCurriculum() { account(); return fail(403, "forbidden"); },
    async curriculumStatus() { account(); return fail(403, "forbidden"); },
    async chat(body) {
      selected();
      const rec = recommendationExample;
      const item = rec.items.find((c) => c.course_code === body.course_code);
      const texts = item ? item.reasons.map((r) => r.text) : [rec.credit_window.text];
      return { answer: "Đây là lời giải thích từ dữ liệu mẫu.", mode: "fallback", data_at: now(), choices: [],
        notice: "Phản hồi mẫu; chưa lấy dữ liệu từ API thật và không gọi dịch vụ AI.",
        evidence: texts.map((text, i) => ({ id: `E${i + 1}`, source: "/v2/me/recommendations", path: item ? "items[].reasons[].text" : "credit_window.text", text })) };
    },
    onUnauthenticated: (notify) => { listeners.add(notify); return () => { listeners.delete(notify); }; },
  };
}
