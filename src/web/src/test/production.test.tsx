import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { createApiClient, createMockClient } from "../api/client";
import { createMockAccountClient } from "../api/v2/mock";
import type { AccountClient } from "../api/v2/types";
import { CurriculumPicker } from "../components/CurriculumPicker";
import curricula from "../api/mocks/seed/curricula.json";

const CODE = "HUS-7480113QTD-2022";
const publicClient = createMockClient();
function at(path: string, accountClient: AccountClient) {
  return render(<MemoryRouter initialEntries={[path]}><App client={publicClient} accountClient={accountClient} /></MemoryRouter>);
}
beforeEach(() => localStorage.clear());
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllEnvs(); });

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
  it("shows the data policy page", async () => {
    at("/chinh-sach-du-lieu", createMockAccountClient());
    await screen.findByRole("heading", { name: "Chính sách dữ liệu" });
    // Hợp đồng v2 §2.5 và DOC-1: nêu rõ bản ghi đăng nhập, cookie phiên, và không gửi dữ liệu cho dịch vụ AI.
    expect(screen.getByText(/địa chỉ IP đã băm/)).toBeInTheDocument();
    expect(screen.getByText(/cookie phiên/)).toBeInTheDocument();
    expect(screen.getByText(/không gửi dữ liệu của bạn tới bất kỳ dịch vụ AI/)).toBeInTheDocument();
  });
});
