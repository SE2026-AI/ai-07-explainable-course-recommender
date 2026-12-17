import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { createMockClient } from "../api/client";
import { ApiError } from "../api/errors";
import { createMockAccountClient } from "../api/v2/mock";
import type { AccountClient } from "../api/v2/types";

async function account(admin = false) {
  const api = createMockAccountClient(); await api.register({ email: "admin@example.test", password: "fake-only-password" });
  const session = await api.me();
  if (admin) session.user.role = "admin";
  return { ...api, me: async () => session, adminCurricula: vi.fn(async () => ({ curricula: [
    { curriculum_code: "DRAFT", name: "Khung nháp", major_code: "X", total_credits: 129, status: "draft" as const, student_count: 0 },
    { curriculum_code: "ACTIVE", name: "Khung đang mở", major_code: "X", total_credits: 129, status: "active" as const, student_count: 42 },
  ] })) };
}
function at(api: AccountClient) {
  return render(<MemoryRouter initialEntries={["/quan-tri"]}><App client={createMockClient()} accountClient={api} /></MemoryRouter>);
}
afterEach(() => vi.restoreAllMocks());
describe("WEB-13 admin", () => {
  it("does not request admin data for a student", async () => {
    const api = await account(); at(api); await screen.findByText("Bạn không có quyền quản trị."); expect(api.adminCurricula).not.toHaveBeenCalled();
  });
  it("labels curriculum status in Vietnamese", async () => {
    at(await account(true));
    expect(await screen.findByText("Nháp")).toHaveClass("status-tag", "status-draft");
    expect(screen.getByText("Đang dùng")).toHaveClass("status-active");
    expect(screen.queryByText("draft")).not.toBeInTheDocument(); expect(screen.queryByText("active")).not.toBeInTheDocument();
  });
  it("asks for confirmation with student count before retiring", async () => {
    const api = await account(true); const change = vi.fn(async () => ({ curriculum_code: "ACTIVE", status: "retired" as const })); api.curriculumStatus = change; at(api);
    await userEvent.click(await screen.findByRole("button", { name: "Ngừng ACTIVE" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("42 sinh viên"); expect(change).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Xác nhận đổi trạng thái" }));
    await screen.findByText("Đã cập nhật trạng thái khung."); expect(change).toHaveBeenCalledWith("ACTIVE", "retire");
  });
  it("shows every curriculum_invalid path and message", async () => {
    const api = await account(true); api.importCurriculum = vi.fn(async () => { throw new ApiError(422, "curriculum_invalid", "invalid", { errors: [
      { path: "blocks[3].required_credits", message: "Tổng tín chỉ không khớp" },
      { path: "courses[0].prerequisites", message: "Tiên quyết tạo vòng" },
    ] }); }); at(api);
    const file = new File(['{"curriculum":{}}'], "ctdt.json", { type: "application/json" });
    Object.defineProperty(file, "text", { value: async () => '{"curriculum":{}}' });
    await userEvent.upload(await screen.findByLabelText("Gói chương trình JSON"), file);
    fireEvent.submit(screen.getByRole("form", { name: "Tải gói chương trình" }));
    const errors = await screen.findByRole("list", { name: "Lỗi trong gói chương trình" });
    expect(errors).toHaveTextContent("blocks[3].required_credits"); expect(errors).toHaveTextContent("Tiên quyết tạo vòng");
  });
  it("searches an email and resets only the explicitly selected user", async () => {
    const api = await account(true); const user = (await api.me()).user;
    api.adminUsers = vi.fn(async () => ({ users: [user] })); api.resetPassword = vi.fn(async () => {}); at(api);
    await userEvent.type(await screen.findByLabelText("Email cần tìm"), user.email);
    await userEvent.click(screen.getByRole("button", { name: "Tìm tài khoản" }));
    await userEvent.click(await screen.findByRole("button", { name: `Đặt lại mật khẩu cho ${user.email}` }));
    expect(api.resetPassword).not.toHaveBeenCalled();
    await userEvent.type(screen.getByLabelText("Mật khẩu tạm thời"), "new-fake-password");
    await userEvent.click(screen.getByRole("button", { name: "Xác nhận đặt lại mật khẩu" }));
    await screen.findByText(/Đã đặt lại mật khẩu và đăng xuất/);
    expect(api.resetPassword).toHaveBeenCalledWith(user.user_id, "new-fake-password");
  });
});
