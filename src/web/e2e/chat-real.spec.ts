import { expect, test } from "@playwright/test";

// Use a pre-seeded TEST account. These tests do not replace its transcript or plans.
test.describe("Chat với API thật", () => {
  test.skip(!process.env.CHAT_E2E_EMAIL || !process.env.CHAT_E2E_PASSWORD, "Cần tài khoản thử đã có hồ sơ/bảng điểm/kế hoạch.");
  test.beforeEach(async ({ page }) => {
    await page.goto("/dang-nhap?next=%2Fcua-toi%2Fhoi-dap");
    await page.getByLabel("Email", { exact: true }).fill(process.env.CHAT_E2E_EMAIL!);
    await page.getByLabel("Mật khẩu", { exact: true }).fill(process.env.CHAT_E2E_PASSWORD!);
    await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Hỏi đáp về học tập" })).toBeVisible();
  });
  test("đăng nhập, hỏi tín chỉ, hiện bằng chứng và lời gốc", async ({ page }, testInfo) => {
    const response = page.waitForResponse((r) => r.url().endsWith("/v2/me/chat/messages"));
    await page.getByRole("button", { name: "Kỳ này có bao nhiêu tín chỉ?" }).click();
    const res = await response; expect(res.status()).toBe(200);
    const body = await res.json(); expect(body.mode).toBe("fallback"); expect(body.evidence.length).toBeGreaterThan(0);
    await expect(page.getByRole("list", { name: "Bằng chứng học vụ" })).toContainText(body.evidence[0].text);
    await expect(page.getByRole("checkbox", { name: /Cho phép gửi/ })).not.toBeChecked();
    await page.screenshot({ path: testInfo.outputPath("chat-desktop.png"), fullPage: true });
  });
  test("điện thoại: hỏi môn thiếu tiên quyết theo mã đã chọn", async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByLabel("Môn học cần giải thích").selectOption("MAT3533");
    await page.getByLabel("Câu hỏi học tập").fill("Vì sao chưa học được môn này?");
    const response = page.waitForResponse((r) => r.url().endsWith("/v2/me/chat/messages"));
    await page.getByRole("button", { name: "Gửi câu hỏi" }).click();
    const res = await response; expect(res.status()).toBe(200);
    const body = await res.json(); expect(body.evidence.some((e: { course_code?: string }) => e.course_code === "MAT3533")).toBeTruthy();
    await expect(page.getByRole("list", { name: "Bằng chứng học vụ" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await page.screenshot({ path: testInfo.outputPath("chat-mobile.png"), fullPage: true });
  });
  test("đọc kế hoạch thật nhưng yêu cầu bỏ môn không gửi thao tác ghi", async ({ page }) => {
    const writes: string[] = [];
    page.on("request", (r) => { if (/\/plans\//.test(r.url()) && r.method() !== "GET") writes.push(r.url()); });
    await page.getByLabel("Nguồn để giải thích").selectOption("plan");
    await page.getByRole("button", { name: "Kế hoạch có vấn đề gì?" }).click();
    await expect(page.getByRole("list", { name: "Bằng chứng học vụ" })).toBeVisible();
    await page.getByLabel("Câu hỏi học tập").fill("Bỏ môn MAT2502 giúp mình");
    const response = page.waitForResponse((r) => r.url().endsWith("/v2/me/chat/messages"));
    await page.getByRole("button", { name: "Gửi câu hỏi" }).click();
    expect((await (await response).json()).mode).toBe("read_only");
    await expect(page.getByText(/Chat hiện chỉ giải thích/)).toBeVisible(); expect(writes).toEqual([]);
  });
});
