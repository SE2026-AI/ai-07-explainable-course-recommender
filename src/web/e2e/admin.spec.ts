import { expect, request, test } from "@playwright/test";

// E2E-2 với API-8 thật: cần tài khoản quản trị tạo bằng `python -m tools.create_admin` (docs/setup.md).
// Bài này chỉ tạo và xóa đúng một tài khoản sinh viên thử của chính nó, không đổi trạng thái khung nào.
const baseURL = process.env.E2E_BASE_URL;
const adminEmail = process.env.E2E_ADMIN_EMAIL;
const adminPassword = process.env.E2E_ADMIN_PASSWORD;

test("quản trị: xem khung, tra email, đặt lại mật khẩu, đọc lỗi gói JSON", async ({ page }) => {
  test.setTimeout(120_000);
  test.skip(!baseURL || !adminEmail || !adminPassword, "Đặt E2E_BASE_URL, E2E_ADMIN_EMAIL và E2E_ADMIN_PASSWORD; bài này không giả lập API.");
  const student = await request.newContext({ baseURL });
  const email = `web-e2e-admin-${crypto.randomUUID()}@example.test`;
  const firstPassword = `E2e-${crypto.randomUUID()}`;
  const resetPassword = `E2e-reset-${crypto.randomUUID()}`;
  let created = false;
  let password = firstPassword;
  try {
    const registered = await student.post("/v2/auth/register", { data: { email, password: firstPassword } });
    expect(registered.status()).toBe(201);
    created = true;

    await page.goto("/dang-nhap");
    await page.getByLabel("Email", { exact: true }).fill(adminEmail!);
    await page.getByLabel("Mật khẩu", { exact: true }).fill(adminPassword!);
    const login = page.waitForResponse((r) => r.url().endsWith("/v2/auth/login") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
    expect((await login).status()).toBe(200);
    const admin = await page.request.get("/v2/admin/curricula");
    test.skip(admin.status() === 404, "Backend này chưa có API-8 (/v2/admin).");
    expect(admin.status()).toBe(200);

    await page.getByRole("link", { name: "Quản trị", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Quản trị khung chương trình" })).toBeVisible();
    await expect(page.locator("table .status-tag").first()).toHaveText(/Đang dùng|Nháp|Ngừng dùng/);
    await expect(page.locator("table")).not.toContainText(/\b(active|draft|retired)\b/);

    await page.getByLabel("Email cần tìm").fill(email);
    await page.getByRole("button", { name: "Tìm tài khoản", exact: true }).click();
    await page.getByRole("button", { name: `Đặt lại mật khẩu cho ${email}`, exact: true }).click();
    await page.getByLabel("Mật khẩu tạm thời").fill(resetPassword);
    await page.getByRole("button", { name: "Xác nhận đặt lại mật khẩu", exact: true }).click();
    await expect(page.getByText("Đã đặt lại mật khẩu và đăng xuất mọi phiên của tài khoản.")).toBeVisible();
    password = resetPassword;
    // §7: đặt lại mật khẩu xóa mọi phiên của tài khoản đó.
    expect((await student.get("/v2/me")).status()).toBe(401);
    expect((await student.post("/v2/auth/login", { data: { email, password: firstPassword } })).status()).toBe(401);
    expect((await student.post("/v2/auth/login", { data: { email, password: resetPassword } })).status()).toBe(200);

    await page.getByLabel("Gói chương trình JSON").setInputFiles({ name: "goi-sai.json", mimeType: "application/json", buffer: Buffer.from('{"curriculum":{}}') });
    const upload = page.waitForResponse((r) => r.url().endsWith("/v2/admin/curricula") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Tải gói lên", exact: true }).click();
    expect((await upload).status()).toBe(422);
    await expect(page.getByRole("list", { name: "Lỗi trong gói chương trình" }).locator("li").first()).toBeVisible();
  } finally {
    if (created) {
      await student.post("/v2/auth/login", { data: { email, password } });
      expect((await student.delete("/v2/me", { data: { password } })).status()).toBe(204);
    }
    await student.dispose();
  }
});
