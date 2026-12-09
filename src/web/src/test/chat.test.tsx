import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { createMockClient } from "../api/client";
import { ApiError } from "../api/errors";
import { createLiveAccountClient } from "../api/v2/client";
import { createMockAccountClient } from "../api/v2/mock";
import type { ChatMessage } from "../api/v2/types";
import { ChatPanel } from "../components/ChatPanel";
import { AccountProvider } from "../lib/account";

const credentials = { email: "chat@example.test", password: "test-only-password" };
const CODE = "HUS-7480113QTD-2022";
const reply: ChatMessage = { answer: "Môn này được gợi ý từ dữ liệu học vụ.", mode: "fallback", data_at: "2026-12-09T03:00:00Z",
  choices: [], evidence: [{ id: "E1", source: "/v2/me/recommendations", path: "items[0].reasons[0].text", text: "Lập trình cơ bản (MAT2505) cần học lại." }] };
async function prepared() { const api = createMockAccountClient(); await api.register(credentials); await api.profile({ curriculum_code: CODE }); return api; }
async function panel() {
  const api = await prepared(); const chat = vi.spyOn(api, "chat").mockResolvedValue(reply);
  const view = render(<MemoryRouter><AccountProvider api={api}><ChatPanel context="recommendations" minCredits={15} maxCredits={20}
    courses={[{ course_code: "MAT2505", course_name: "Lập trình cơ bản" }]} /></AccountProvider></MemoryRouter>);
  return { ...view, api, chat };
}
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe("CHAT web", () => {
  it("sends selected course and current credit window; AI consent defaults off", async () => {
    const { chat } = await panel();
    await userEvent.selectOptions(screen.getByLabelText("Môn học cần giải thích"), "MAT2505");
    await userEvent.click(screen.getByRole("button", { name: "Vì sao gợi ý môn này?" }));
    expect(await screen.findByRole("list", { name: "Bằng chứng học vụ" })).toHaveTextContent("Lập trình cơ bản (MAT2505) cần học lại.");
    expect(chat).toHaveBeenCalledWith({ question: "Vì sao gợi ý môn này?", context: "recommendations", course_code: "MAT2505",
      min_credits: 15, max_credits: 20, allow_model: false }, expect.any(AbortSignal));
  });
  it("only requests AI after explicit consent and renders evidence next to it", async () => {
    const { chat } = await panel();
    await userEvent.click(screen.getByRole("checkbox", { name: /Cho phép gửi/ }));
    await userEvent.type(screen.getByRole("textbox", { name: "Câu hỏi học tập" }), "Vì sao MAT2505?");
    await userEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    await screen.findByRole("list", { name: "Bằng chứng học vụ" });
    expect(chat.mock.calls[0][0].allow_model).toBe(true);
  });
  it("keeps question when API is rate limited; does not invoke plan writes", async () => {
    const { chat, api } = await panel(); const write = vi.spyOn(api, "savePlan");
    chat.mockRejectedValue(new ApiError(429, "chat_rate_limited", "Chờ"));
    await userEvent.type(screen.getByLabelText("Câu hỏi học tập"), "Kế hoạch thế nào?");
    await userEvent.click(screen.getByRole("button", { name: "Gửi câu hỏi" }));
    await screen.findByRole("alert"); expect(screen.getByLabelText("Câu hỏi học tập")).toHaveValue("Kế hoạch thế nào?");
    expect(write).not.toHaveBeenCalled();
  });
  it("renders model output as text, never HTML or remote images", async () => {
    const { chat } = await panel();
    chat.mockResolvedValue({ ...reply, answer: '<img src="https://outside.test/leak"> ![](https://outside.test/leak)' });
    await userEvent.click(screen.getByRole("button", { name: "Kỳ này có bao nhiêu tín chỉ?" }));
    await screen.findByText(/<img src=/); expect(document.querySelector(".chat-panel img")).toBeNull();
    expect(document.querySelector('.chat-panel a[href^="https:"]')).toBeNull();
  });
  it("aborts pending request on unmount", async () => {
    const { chat, unmount } = await panel(); chat.mockImplementation(() => new Promise(() => {}));
    await userEvent.click(screen.getByRole("button", { name: "Kỳ này có bao nhiêu tín chỉ?" }));
    const signal = chat.mock.calls[0][1]; expect(signal?.aborted).toBe(false); unmount(); expect(signal?.aborted).toBe(true);
  });
  it("does not store chat when logging out and opening it after logging in again", async () => {
    const api = await prepared(); vi.spyOn(api, "chat").mockResolvedValue(reply);
    render(<MemoryRouter initialEntries={["/cua-toi/hoi-dap"]}><App client={createMockClient()} accountClient={api} /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "Kỳ này có bao nhiêu tín chỉ?" }));
    await screen.findByText(reply.answer);
    await userEvent.click(screen.getByRole("button", { name: "Đăng xuất" }));
    await userEvent.type(await screen.findByLabelText("Email"), credentials.email);
    await userEvent.type(screen.getByLabelText("Mật khẩu"), credentials.password);
    await userEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));
    await userEvent.click(await screen.findByRole("link", { name: "Hỏi đáp học tập" }));
    await screen.findByRole("region", { name: "Hỏi đáp học tập" }); expect(screen.queryByText(reply.answer)).not.toBeInTheDocument();
  });
  it("live chat uses authenticated JSON and notifies on session expiry", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>().mockResolvedValue(new Response(JSON.stringify({ error: { code: "unauthenticated", message: "Hết phiên", details: {} } }), { status: 401 }));
    vi.stubGlobal("fetch", fetch); const api = createLiveAccountClient(); const expired = vi.fn(); api.onUnauthenticated(expired);
    await expect(api.chat({ question: "GPA?", context: "progress", min_credits: 10, allow_model: false })).rejects.toMatchObject({ code: "unauthenticated" });
    expect(fetch.mock.calls[0][0]).toBe("/v2/me/chat/messages");
    expect(fetch.mock.calls[0][1]).toMatchObject({ credentials: "include", method: "POST" });
    await waitFor(() => expect(expired).toHaveBeenCalledOnce());
  });
});
