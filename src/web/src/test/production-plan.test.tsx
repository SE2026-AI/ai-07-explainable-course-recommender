import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { createApiClient, createMockClient } from "../api/client";
import { createLiveAccountClient } from "../api/v2/client";
import { createMockAccountClient } from "../api/v2/mock";
import type { AccountClient } from "../api/v2/types";
import { CurriculumPicker } from "../components/CurriculumPicker";
import curricula from "../api/mocks/seed/curricula.json";

const CODE = "HUS-7480113QTD-2022";
const publicClient = createMockClient();
async function prepared() {
  const api = createMockAccountClient();
  await api.register({ email: "test@example.test", password: "fake-password-only" });
  await api.profile({ curriculum_code: CODE });
  await api.saveTranscript({ semesters_completed: 2, results: [] });
  return api;
}
function at(path: string, accountClient: AccountClient) {
  return render(<MemoryRouter initialEntries={[path]}><App client={publicClient} accountClient={accountClient} /></MemoryRouter>);
}
beforeEach(() => localStorage.clear());
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllEnvs(); vi.unstubAllGlobals(); vi.useRealTimers(); });

describe("WEB-14 production", () => {
  it("uses live transport in production even without an explicit mode", () => {
    expect(createApiClient({ PROD: true } as ImportMetaEnv).mode).toBe("live");
  });
  it.each(["/students", "/students/HUS/123/profile"])("hides sample pages and notices on %s", async (path) => {
    vi.stubEnv("PROD", true);
    at(path, createMockAccountClient());
    await screen.findByRole("heading", { name: "Không tìm thấy trang" });
    expect(screen.queryByRole("link", { name: "Sinh viên mẫu" })).not.toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/mock|giả lập/i);
    expect(screen.getByRole("link", { name: "Chính sách dữ liệu" })).toHaveAttribute("href", "/chinh-sach-du-lieu");
  });
  it("requires policy consent before registration", async () => {
    const api = createMockAccountClient(); const register = vi.spyOn(api, "register"); at("/dang-ky", api);
    await userEvent.type(await screen.findByLabelText("Email"), "test@example.test");
    await userEvent.type(screen.getByLabelText("Mật khẩu"), "fake-password-only");
    await userEvent.click(screen.getByRole("button", { name: "Đăng ký" }));
    expect(register).not.toHaveBeenCalled();
    expect(screen.getByRole("checkbox", { name: /Tôi đồng ý/ })).toBeRequired();
  });
  it("filters active curricula by faculty, major and accent-insensitive search", async () => {
    const onChange = vi.fn();
    render(<CurriculumPicker value="" onChange={onChange} curricula={curricula.map((c, i) => ({ ...c, faculty_code: `F${i}`, faculty_name: `Khoa ${i}` }))} />);
    await userEvent.selectOptions(screen.getByLabelText("Khoa"), "F1");
    expect(screen.queryByRole("option", { name: /Khoa học dữ liệu/ })).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Tìm theo tên ngành"), "may tinh");
    expect(screen.getByRole("option", { name: new RegExp(CODE) })).toBeInTheDocument();
    expect(onChange).toHaveBeenCalledWith("");
  });
});

describe("WEB-12 saved plans", () => {
  it("saves recommendations as a plan and displays server check", async () => {
    const api = await prepared(); const save = vi.spyOn(api, "savePlan"); at("/cua-toi/goi-y", api);
    await userEvent.click(await screen.findByRole("button", { name: /^Lưu làm kế hoạch kỳ/ }));
    await screen.findByRole("heading", { name: "Kế hoạch học kỳ 3" });
    expect(save).toHaveBeenCalledWith(3, expect.objectContaining({ course_codes: ["MAT2505", "MAT2407"], min_credits: 15, max_credits: 20 }));
    expect(await screen.findByText(/Kế hoạch có 17 tín chỉ/)).toBeInTheDocument();
  });
  it("removes a course and restores it using the server token", async () => {
    const api = await prepared(); await api.savePlan(3, { course_codes: ["MAT2505", "MAT2407"] });
    const undo = vi.spyOn(api, "undoPlan"); at("/cua-toi/ke-hoach", api);
    await userEvent.click(await screen.findByRole("button", { name: "Bỏ MAT2407" }));
    expect(await screen.findByText(/Đã bỏ môn/)).toBeInTheDocument();
    expect((await api.plan(3)).course_codes).toEqual(["MAT2505"]);
    await userEvent.click(screen.getByRole("button", { name: "Hoàn tác" }));
    await screen.findByText("Đã hoàn tác bỏ môn.");
    expect(undo).toHaveBeenCalledWith(3, expect.any(String));
    expect((await api.plan(3)).course_codes).toEqual(["MAT2505", "MAT2407"]);
  });
  it("reloads the latest plan on a two-tab version conflict", async () => {
    const api = await prepared(); await api.savePlan(3, { course_codes: ["MAT2505"] }); at("/cua-toi/ke-hoach", api);
    await screen.findByRole("button", { name: "Bỏ MAT2505" });
    await api.savePlan(3, { course_codes: ["MAT2407"], version: 1 });
    await userEvent.click(screen.getByRole("button", { name: "Lưu kế hoạch" }));
    await screen.findByText(/Đã tải bản mới nhất/);
    expect(screen.getByRole("button", { name: "Bỏ MAT2407" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Bỏ MAT2505" })).not.toBeInTheDocument();
  });
  it("asks before changing a curriculum that owns plans", async () => {
    const api = await prepared(); await api.savePlan(3, { course_codes: ["MAT2505"] }); const change = vi.spyOn(api, "profile");
    at("/tai-khoan", api);
    await userEvent.selectOptions(await screen.findByLabelText("Chương trình đào tạo"), "HUS-7460108-2022");
    await userEvent.click(screen.getByRole("button", { name: "Lưu khung chương trình" }));
    const dialog = await screen.findByRole("alertdialog", { name: "Đổi khung và xóa kế hoạch" });
    expect(change).not.toHaveBeenCalled();
    await userEvent.click(within(dialog).getByRole("button", { name: "Giữ khung hiện tại" }));
    expect((await api.plans()).plans).toHaveLength(1);
  });
  it("keeps a past-semester plan read-only", async () => {
    const api = await prepared(); await api.savePlan(3, { course_codes: ["MAT2505"] });
    await api.saveTranscript({ semesters_completed: 3, results: [] });
    const save = vi.spyOn(api, "savePlan"); at("/cua-toi/ke-hoach?ky=3", api);
    await screen.findByText("Kỳ đã qua, kế hoạch chỉ để xem.");
    expect(screen.queryByRole("button", { name: "Lưu kế hoạch" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Bỏ MAT2505" })).toBeDisabled(); expect(save).not.toHaveBeenCalled();
  });
  it("exports profile, transcript and plans without browser session storage", async () => {
    const api = await prepared(); await api.savePlan(3, { course_codes: ["MAT2505"] });
    const create = vi.fn<(blob: Blob) => string>(() => "blob:test");
    const createDescriptor = Object.getOwnPropertyDescriptor(URL, "createObjectURL");
    const revokeDescriptor = Object.getOwnPropertyDescriptor(URL, "revokeObjectURL");
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: create });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: vi.fn() });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    try {
      at("/tai-khoan", api);
      await userEvent.click(await screen.findByRole("button", { name: "Tải dữ liệu tài khoản" }));
      await screen.findByText("Đã tải dữ liệu tài khoản về máy.");
      const blob = create.mock.calls[0][0] as Blob;
      const text = await new Promise<string>((resolve) => { const r = new FileReader(); r.onload = () => resolve(String(r.result)); r.readAsText(blob); });
      const data = JSON.parse(text);
      expect(data.plans[0].course_codes).toEqual(["MAT2505"]); expect(data.transcript.semesters_completed).toBe(2);
      expect(text).not.toMatch(/password|cookie|undo_token/i);
    } finally {
      if (createDescriptor) Object.defineProperty(URL, "createObjectURL", createDescriptor); else Reflect.deleteProperty(URL, "createObjectURL");
      if (revokeDescriptor) Object.defineProperty(URL, "revokeObjectURL", revokeDescriptor); else Reflect.deleteProperty(URL, "revokeObjectURL");
    }
  });
  it("only offers an editor for the next semester when no plan is saved", async () => {
    const api = await prepared(); const save = vi.spyOn(api, "savePlan");
    const { unmount } = at("/cua-toi/ke-hoach?ky=9", api);
    await screen.findByText(/Kỳ 9 chưa tới\. Chỉ lập được kế hoạch cho kỳ kế tiếp \(kỳ 3\)\./);
    expect(screen.queryByRole("button", { name: "Lưu kế hoạch" })).not.toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Mở kế hoạch kỳ 3" })[0]).toHaveAttribute("href", "/cua-toi/ke-hoach?ky=3");
    unmount(); at("/cua-toi/ke-hoach?ky=1", api);
    await screen.findByText(/Kỳ 1 đã qua và không có kế hoạch đã lưu\./);
    expect(screen.queryByRole("button", { name: "Lưu kế hoạch" })).not.toBeInTheDocument(); expect(save).not.toHaveBeenCalled();
  });
  it("opens the next semester's editor and lists it among the semester links", async () => {
    at("/cua-toi/ke-hoach", await prepared());
    await screen.findByRole("heading", { name: "Kế hoạch học kỳ 3" });
    expect(screen.getByRole("button", { name: "Lưu kế hoạch" })).toBeEnabled();
    expect(await screen.findByRole("link", { name: "Kỳ 3 · kỳ tới" })).toHaveAttribute("aria-current", "page");
  });
  it("puts the save action above the explanations and sends skip and include", async () => {
    const api = await prepared(); const recommend = vi.spyOn(api, "recommendations"); at("/cua-toi/goi-y", api);
    const save = await screen.findByRole("button", { name: /^Lưu làm kế hoạch kỳ/ });
    const firstReason = screen.getByRole("heading", { name: "Gợi ý cho kỳ 3" });
    expect(save.compareDocumentPosition(firstReason) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText("2 môn được gợi ý")).toBeInTheDocument();
    expect(save).toHaveAccessibleName("Lưu làm kế hoạch kỳ 3");
    await userEvent.click(screen.getAllByRole("button", { name: "Chưa học kỳ này" })[0]);
    await vi.waitFor(() => expect(recommend).toHaveBeenLastCalledWith(expect.objectContaining({ skip: ["MAT2505"], include: [] }), expect.anything()));
  });
  it("asks to clear a non-empty transcript before switching curriculum", async () => {
    const api = await prepared();
    await api.saveTranscript({ semesters_completed: 2, results: [{ course_code: "MAT2505", semester: 1, score: 8 }] });
    await api.savePlan(3, { course_codes: ["MAT2407"] });
    const profile = vi.spyOn(api, "profile"); at("/tai-khoan", api);
    await userEvent.selectOptions(await screen.findByLabelText("Chương trình đào tạo"), "HUS-7460108-2022");
    await userEvent.click(screen.getByRole("button", { name: "Lưu khung chương trình" }));
    await screen.findByRole("alertdialog", { name: "Đổi khung và xóa bảng điểm" });
    expect(screen.queryByRole("alertdialog", { name: "Đổi khung và xóa kế hoạch" })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument(); expect(profile).not.toHaveBeenCalled();
  });
  it("rejects undo after 300 seconds or an intervening save", async () => {
    const api = await prepared(); await api.savePlan(3, { course_codes: ["MAT2505", "MAT2407"] });
    const first = await api.removeCourses(3, ["MAT2407"]);
    vi.spyOn(Date, "now").mockReturnValue(Date.parse(first.undo.expires_at) + 1);
    await expect(api.undoPlan(3, first.undo.undo_token)).rejects.toMatchObject({ code: "undo_unavailable", details: { reason: "expired" } });
    vi.restoreAllMocks();
    await api.savePlan(3, { course_codes: ["MAT2505", "MAT2407"] });
    const second = await api.removeCourses(3, ["MAT2407"]);
    await api.savePlan(3, { course_codes: [], version: second.plan.version });
    await expect(api.undoPlan(3, second.undo.undo_token)).rejects.toMatchObject({ code: "undo_unavailable", details: { reason: "plan_changed" } });
  });
  it("sends version, removal codes and undo token through live transport", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async () => new Response("{}", { status: 200 })); vi.stubGlobal("fetch", fetch);
    const api = createLiveAccountClient();
    await api.savePlan(3, { course_codes: ["X"], version: 7 }); await api.removeCourses(3, ["X"]); await api.undoPlan(3, "token");
    expect(fetch.mock.calls.map((c) => c[0])).toEqual(["/v2/me/plans/3", "/v2/me/plans/3/remove", "/v2/me/plans/3/undo"]);
    expect(fetch.mock.calls.map((c) => JSON.parse((c as unknown as [string, RequestInit])[1].body as string))).toEqual([{ course_codes: ["X"], version: 7 }, { course_codes: ["X"] }, { undo_token: "token" }]);
  });

});
