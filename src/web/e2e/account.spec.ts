import { expect, test } from "@playwright/test";

test("đăng ký → bảng điểm → gợi ý → kế hoạch → đăng nhập lại", async ({ page }) => {
  test.setTimeout(120_000);
  test.skip(!process.env.E2E_BASE_URL, "Đặt E2E_BASE_URL tới staging có API-7; bài này không giả lập API.");
  const email = `web-e2e-${crypto.randomUUID()}@example.test`;
  const password = `E2e-${crypto.randomUUID()}`;
  let created = false;
  try {
    await page.goto("/dang-ky");
    await page.getByLabel("Email", { exact: true }).fill(email);
    await page.getByLabel("Mật khẩu", { exact: true }).fill(password);
    await page.getByRole("checkbox", { name: /Tôi đồng ý/ }).check();
    const registration = page.waitForResponse((r) => r.url().endsWith("/v2/auth/register") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Đăng ký", exact: true }).click();
    const response = await registration;
    created = response.status() === 201;
    expect(response.status()).toBe(201);
    await expect(page.getByRole("heading", { name: "Khung chương trình của tôi" })).toBeVisible();
    await expect(page.getByLabel("Chương trình đào tạo").locator("option")).not.toHaveCount(1);
    await page.getByLabel("Chương trình đào tạo").selectOption({ index: 1 });
    await page.getByRole("button", { name: "Lưu khung chương trình" }).click();
    await expect(page.getByText("Đã lưu khung chương trình.")).toBeVisible();
    await page.goto("/cua-toi");
    await page.getByLabel("Số kỳ đã hoàn thành trên tài khoản").fill("1");
    const row = page.locator(".course-row").first();
    await row.locator(".course-pick input").check();
    const code = (await row.locator(".course-meta .mono").innerText()).trim();
    await page.getByLabel(`Điểm ${code}`, { exact: true }).fill("8");
    await page.getByRole("button", { name: "Lưu bảng điểm", exact: true }).click();
    await expect(page.getByText("Đã lưu bảng điểm trên tài khoản.")).toBeVisible();
    await page.goto("/cua-toi/goi-y");
    await page.getByRole("button", { name: "Dùng danh sách gợi ý làm kế hoạch" }).click();
    await expect(page.getByRole("heading", { name: "Kế hoạch học kỳ 2", exact: true })).toBeVisible();
    const plan = await page.request.get("/v2/me/plans/2");
    expect(plan.ok()).toBeTruthy();
    const saved = await plan.json();
    expect(saved.course_codes.length).toBeGreaterThan(0);
    await page.getByRole("button", { name: "Đăng xuất", exact: true }).click();
    await page.getByLabel("Email", { exact: true }).fill(email);
    await page.getByLabel("Mật khẩu", { exact: true }).fill(password);
    // Chờ API trả lời trước khi đổi trang: goto ngay sau click sẽ hủy request đăng nhập đang gửi.
    const login = page.waitForResponse((r) => r.url().endsWith("/v2/auth/login") && r.request().method() === "POST");
    await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
    expect((await login).status()).toBe(200);
    await page.goto("/cua-toi");
    await expect(page.getByLabel(`Điểm ${code}`, { exact: true })).toHaveValue("8");
    await page.goto("/cua-toi/ke-hoach?ky=2");
    for (const course of saved.course_codes) await expect(page.getByRole("button", { name: `Bỏ ${course}`, exact: true })).toBeVisible();
  } finally {
    // Only remove this test's account, never pre-existing staging users.
    if (created) {
      await page.request.post("/v2/auth/login", { data: { email, password } });
      const result = await page.request.delete("/v2/me", { data: { password } });
      expect(result.status()).toBe(204);
    }
  }
});
