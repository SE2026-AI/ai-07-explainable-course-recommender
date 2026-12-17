import { expect, test } from "@playwright/test";

test("bản production ẩn trang sinh viên mẫu và hiện chính sách", async ({ page }, testInfo) => {
  // UI-only check; the separate account test must run against the real staging API.
  await page.route("**/v2/me", (route) => route.fulfill({ status: 401, json: { error: { code: "unauthenticated", message: "Chưa đăng nhập", details: {} } } }));
  await page.route("**/v1/meta", (route) => route.fulfill({ json: { api_version: "1", algorithm: "rules", algorithm_version: "1", default_term: "20261" } }));
  await page.goto("/students/HUS/123/profile");
  await expect(page.getByRole("heading", { name: "Không tìm thấy trang" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Sinh viên mẫu" })).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText(/mock|giả lập/i);
  await page.getByRole("link", { name: "Chính sách dữ liệu", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Chính sách dữ liệu", exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("heading", { name: "Chính sách dữ liệu", exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("policy-mobile.png"), fullPage: true });
});

test("admin tải gói JSON và đọc từng lỗi máy chủ", async ({ page }) => {
  await page.route("**/v2/me", (route) => route.fulfill({ json: {
    user: { user_id: "test-admin", email: "admin@example.test", role: "admin", created_at: "2026-12-09T00:00:00Z" }, profile: null,
  } }));
  await page.route("**/v1/meta", (route) => route.fulfill({ json: { api_version: "1", algorithm: "rules", algorithm_version: "1", default_term: "20261" } }));
  await page.route("**/v2/admin/curricula", (route) => route.request().method() === "POST" ? route.fulfill({ status: 422, json: {
    error: { code: "curriculum_invalid", message: "Gói sai", details: { errors: [
      { path: "blocks[3].required_credits", message: "Tổng tín chỉ không khớp" },
      { path: "courses[0].prerequisites", message: "Tiên quyết tạo vòng" },
    ] } },
  } }) : route.fulfill({ json: { curricula: [] } }));
  await page.goto("/quan-tri");
  await page.getByLabel("Gói chương trình JSON").setInputFiles({ name: "khung.json", mimeType: "application/json", buffer: Buffer.from('{"curriculum":{}}') });
  await page.getByRole("button", { name: "Tải gói lên", exact: true }).click();
  await expect(page.getByRole("list", { name: "Lỗi trong gói chương trình" })).toContainText("blocks[3].required_credits");
  await expect(page.getByRole("list", { name: "Lỗi trong gói chương trình" })).toContainText("Tiên quyết tạo vòng");
});
