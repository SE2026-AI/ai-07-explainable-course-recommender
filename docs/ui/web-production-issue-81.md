# Website production · issue #81

## Giao diện đã triển khai

- Production mặc định dùng API thật cho cả v1 và v2. Cookie phiên đi cùng yêu cầu, dùng chung tên miền với API. Khi phát triển vẫn chọn mock qua cấu hình Vite.
- Ẩn liên kết và toàn bộ route `/students/*` trong production. Luồng dùng thử `/`, `/bang-diem`, `/goi-y` vẫn hoạt động. Không hiện banner/badge mock trên bản production.
- Bộ chọn khung dùng chung cho dùng thử và hồ sơ: lọc khoa → ngành → khung/khóa, tìm tên ngành không phân biệt dấu. Chỉ hiển thị khung `active`. API chưa có khoa thì ghi rõ chưa có thông tin, không suy đoán khoa từ mã ngành.
- `/cua-toi/goi-y`: lấy gợi ý từ bảng điểm đã lưu, điều chỉnh khoảng tín chỉ; dùng gợi ý làm kế hoạch. Có xác nhận trước khi thay kế hoạch đã tồn tại.
- `/cua-toi/ke-hoach`: thêm môn, lưu phiên bản, hiện `check` của server; bỏ môn qua API và hoàn tác bằng token, đếm ngược theo `expires_at`. Không tự tính GPA, điều kiện tiên quyết hay kết quả kiểm kế hoạch ở client.
- `409 plan_version_conflict`: thông báo và tải lại kế hoạch mới nhất. Kế hoạch kỳ cũ chỉ đọc. Lưu tiếp sau một lần bỏ môn làm mất khả năng hoàn tác cũ; server vẫn là nơi quyết định token có hợp lệ hay không.
- Đổi khung khi có kế hoạch: xác nhận trước. Trường hợp bảng điểm chưa rỗng giữ luồng xác nhận xóa bảng điểm hiện có, ghi rõ kế hoạch cũng bị xóa.
- `/chinh-sach-du-lieu`: thu thập/mục đích, quyền truy cập, xuất/xóa, liên hệ dự án. Ô đồng ý bắt buộc khi đăng ký; chỉ kiểm ở client, không gửi thêm trường ngoài hợp đồng. Footer ghi đây không phải hệ thống chính thức của trường.
- Tài khoản có nút xuất JSON gồm email, hồ sơ, bảng điểm và các kế hoạch; không xuất mật khẩu hay cookie.
- `/quan-tri`: chỉ mở giao diện cho admin. Tra email, đặt lại mật khẩu có xác nhận; danh sách khung kèm `student_count`, tải gói mới/thay gói nháp, kích hoạt/ngừng có xác nhận. `curriculum_invalid` hiển thị mọi dòng `details.errors`. Backend vẫn phải kiểm quyền độc lập.
- Bỏ prompt `docs/prompts/WEB-9-11-v2.md` theo yêu cầu issue.
- Bản nháp dùng thử không bị xóa khi giảm số kỳ về 0. Mở thẳng `/goi-y` với môn chưa có điểm sẽ yêu cầu sửa bảng điểm, không lặng lẽ bỏ môn.

## Những phụ thuộc chưa hoàn tất

Đây là phần web có thể review độc lập; chưa đủ điều kiện đóng issue #81 hoặc phát hành production:

1. **API-7 / #82:** OpenAPI cho `/v2/me/*` đã merge vào `main` (`docs/api/openapi.json`); phần web đã chuyển toàn bộ kiểu `/v2/me/*` sang schema sinh từ OpenAPI (`src/api/types.ts`), chỉ giữ lại kiểu tạm cho phần quản trị API-8 trong `src/api/v2/types.ts`. Ở backend (`src/api/routers/me.py`), ngoài `GET /v2/me/plans/{semester}`, `POST /v2/me/plans/{semester}/remove` và `POST /v2/me/plans/{semester}/undo`, các endpoint học tập/kế hoạch còn lại (`PUT /v2/me/profile`, `GET/PUT /v2/me/transcript`, `GET /v2/me/progress`, `POST /v2/me/recommendations`, `GET /v2/me/plans`, `PUT /v2/me/plans/{semester}`) vẫn đang trả `501 not_implemented` chờ API-7b.
2. **API-9:** hợp đồng CONTRACT-3 (#88) và dữ liệu gói CTĐT DATA-7 (#89) đã merge vào `main`, nhưng `GET /v1/universities/{uni}/curricula` trong `src/api/routers/catalog.py` (và `CurriculumSummaryOut` trong `src/api/schemas/catalog.py`) hiện chưa triển khai API-9 nên chưa trả `faculty_code`, `faculty_name`. Không tự tạo khoa giả trong dữ liệu production.
3. **API-8:** trang quản trị đã gọi đúng đường dẫn hợp đồng, chưa kiểm thử tích hợp với backend thật. Mock tài khoản sinh viên từ chối các thao tác admin; test giao diện admin cung cấp phản hồi riêng.
4. **DOC-1 / #78:** chính sách hiện dựa trên §2.5 của hợp đồng. Thời hạn giữ bản sao lưu và đầu mối liên hệ riêng cần Hoàng xác nhận; trang ghi rõ phần đang chờ. Chưa coi đây là nội dung pháp lý đã duyệt.
5. **Staging:** chưa có URL staging được cung cấp; bài E2E lưu dữ liệu qua đăng nhập lại chưa chạy trên API thật.

## Chạy kiểm tra

Trong `src/web`:

```sh
npm ci
npm run lint
npm test
npx tsc -b
npm run check:api
npm run build
npx playwright install chromium
npm run test:e2e
```

Hai bài `e2e/production.spec.ts` kiểm tra giao diện production bằng Chromium, dùng phản hồi HTTP được kiểm soát. Không thay thế bài kiểm tra tích hợp.

Bài `e2e/account.spec.ts` chạy đăng ký → chọn khung → nhập một điểm → lưu → gợi ý → lưu kế hoạch → đăng xuất/đăng nhập → đọc lại dữ liệu. Không giả lập API. Mỗi lượt tạo tài khoản riêng và xóa đúng tài khoản đó trong phần dọn dẹp.

Chạy trên staging đã có API-7, API-9:

```sh
E2E_BASE_URL=https://staging.example.test npm run test:e2e
```

PowerShell:

```powershell
$env:E2E_BASE_URL = "https://staging.example.test"
npm run test:e2e
```

URL trên chỉ minh họa. Không đặt `E2E_BASE_URL` thì bài tài khoản được đánh dấu bỏ qua, không được tính là đã kiểm tra tích hợp thành công. Hoàng nối bài này vào CI; PR không sửa `.github/` hoặc `build/deploy/`.

Trên máy Windows lưu repo trong OneDrive, Playwright có thể bỏ qua file placeholder khi dò test. Khi kiểm tra tại đây đã sao chép riêng các bài test ra thư mục tạm ngoài OneDrive và chạy trên cùng bản build; không đổi mã ứng dụng để khắc phục môi trường máy.

## Kết quả kiểm tra tại máy phát triển

- `npm run lint`, `npx tsc -b`, `npm run check:api`, `npm run build`: qua.
- `npm test`: 160 kiểm thử qua trong 12 file.
- Chromium: 2 bài giao diện production qua; bài tài khoản trên API thật chưa chạy (thiếu staging).

Các kết quả này kiểm tra phần web; không xác nhận API-7/API-8/API-9 hoặc staging đã sẵn sàng.
