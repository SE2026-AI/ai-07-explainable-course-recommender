# Website production · issue #81

## Giao diện đã triển khai

- Production mặc định dùng API thật cho cả v1 và v2. Cookie phiên đi cùng yêu cầu, dùng chung tên miền với API. Khi phát triển vẫn chọn mock qua cấu hình Vite.
- Ẩn liên kết và toàn bộ route `/students/*` trong production. Luồng dùng thử `/`, `/bang-diem`, `/goi-y` vẫn hoạt động. Không hiện banner/badge mock trên bản production.
- Bộ chọn khung dùng chung cho dùng thử và hồ sơ: lọc khoa → ngành → khung/khóa, tìm tên ngành không phân biệt dấu. Chỉ hiển thị khung `active`. Khung chưa gán khoa (`faculty_code: null`) vào mục "Chưa có thông tin khoa", không suy đoán khoa từ mã ngành.
- Bốn trang học tập (`/cua-toi`, `/cua-toi/tien-trinh`, `/cua-toi/goi-y`, `/cua-toi/ke-hoach`) dùng chung một hàng tab, tab đang mở được tô màu; cạnh tab ghi mã khung và số kỳ đã học.
- `/cua-toi`: số kỳ đã học, nhập/xuất file và đổi khung nằm ở đầu trang. Chỉ các kỳ đã học (và kỳ có môn đã chọn) mở sẵn; kỳ khác thu gọn, ghi số môn đã chọn. Khi tìm hoặc lọc thì mở hết. Thanh tổng tín chỉ và nút lưu cố định ở đáy màn hình.
- `/cua-toi/tien-trinh`: vòng phần trăm tín chỉ, bốn ô số liệu (tín chỉ, GPA, môn đang nợ, điều kiện chưa đạt; ô có vấn đề tô cam), tiến độ từng khối có tên khối và thanh màu, điều kiện tốt nghiệp ghi Đã đạt/Chưa đạt.
- `/cua-toi/goi-y`: hai cột. Cột trái cố định khi cuộn: tổng tín chỉ, số môn, nút "Lưu làm kế hoạch kỳ N" và ô khoảng tín chỉ. Cột phải là cùng phần kết quả với luồng dùng thử: mỗi môn hiện thứ hạng, điểm và các lý do dạng nhãn kèm điểm đóng góp; thanh đóng góp và chữ giải thích đầy đủ nằm trong "Vì sao gợi ý môn này". Hai danh sách "Đủ điều kiện nhưng chưa xếp" và "Chưa đủ điều kiện hoặc đã đạt" thu gọn, ghi số môn (danh sách đầu tự mở khi có môn bạn để lại kỳ sau). "Chưa học kỳ này"/"Học kỳ này" gửi `skip`/`include` như §6.10. Ô tín chỉ để trống thì dùng mặc định của server (10–40). Có xác nhận trước khi thay kế hoạch đã tồn tại.
- `/cua-toi/ke-hoach`: hai cột, danh sách môn (tên, mã, tín chỉ) bên trái và ô tổng tín chỉ cùng kết quả kiểm tra bên phải. Chỉ kỳ kế tiếp (`semesters_completed + 1`) sửa được. Kỳ khác chưa có kế hoạch thì không hiện form, chỉ ghi lý do (đã qua, hoặc chưa tới) và dẫn về kỳ kế tiếp; học kỳ ngoài 1–12 báo không hợp lệ. Thanh chọn kỳ gồm các kỳ đã có kế hoạch và kỳ kế tiếp. Thêm môn, lưu phiên bản, hiện `check` của server; bỏ môn qua API và hoàn tác bằng token trong 300 giây, đếm theo đồng hồ trình duyệt từ lúc nhận phản hồi (không so `expires_at` với giờ máy có thể lệch). Không tự tính GPA, điều kiện tiên quyết hay kết quả kiểm kế hoạch ở client.
- `409 plan_version_conflict`: thông báo và tải lại kế hoạch mới nhất. Kế hoạch kỳ cũ chỉ đọc. Lưu tiếp sau một lần bỏ môn làm mất khả năng hoàn tác cũ; server vẫn là nơi quyết định token có hợp lệ hay không.
- Đổi khung: đọc bảng điểm trước. Bảng điểm còn kết quả thì hỏi xóa bảng điểm (ghi rõ kế hoạch cũng bị xóa), vì API sẽ trả `409 transcript_not_empty`; bảng điểm trống mà có kế hoạch thì hỏi riêng về kế hoạch.
- `/chinh-sach-du-lieu`: dữ liệu lưu và mục đích, bản ghi đăng nhập với IP đã băm, cookie phiên, nhật ký che email, không gửi dữ liệu cho dịch vụ AI hay bên thứ ba, quyền truy cập, xuất/xóa, liên hệ dự án. Ô đồng ý bắt buộc khi đăng ký; chỉ kiểm ở client, không gửi thêm trường ngoài hợp đồng. Footer ghi đây không phải hệ thống chính thức của trường.
- `/tai-khoan`: hai cột, khung chương trình bên trái; đổi mật khẩu, tải dữ liệu và xóa tài khoản bên phải. Nút tải dữ liệu xuất JSON gồm email, hồ sơ, bảng điểm và các kế hoạch; không xuất mật khẩu hay cookie.
- Phông chữ Be Vietnam Pro và JetBrains Mono đóng gói cùng trang (`@fontsource/*`), không tải từ Google Fonts.
- Câu chữ: bỏ các câu hiển nhiên, dùng "chọn"/"đánh dấu" thay cho "tick", thông báo lỗi kết nối và lỗi máy chủ viết cho người dùng thay vì cho lập trình viên.
- `/quan-tri`: chỉ mở giao diện cho admin. Tra email, đặt lại mật khẩu có xác nhận; danh sách khung kèm mã ngành, tổng tín chỉ, trạng thái tiếng Việt (Nháp/Đang dùng/Ngừng dùng) và `student_count`, tải gói mới/thay gói nháp, kích hoạt/ngừng có xác nhận. `curriculum_invalid` hiển thị mọi dòng `details.errors`. Backend vẫn phải kiểm quyền độc lập.
- Bỏ prompt `docs/prompts/WEB-9-11-v2.md` theo yêu cầu issue.
- Hai lỗi cũ của #46 (mất bản nháp khi đổi về 0 kỳ; /goi-y với môn đã tick nhưng chưa có điểm) không sửa ở PR này, đã chuyển sang PR 96.

## Phụ thuộc

1. **API-7b (#97), API-9 (#99):** đã merge vào `main`. Mọi kiểu `/v2/me/*` và danh sách khung (có `faculty_code`, `faculty_name`) sinh từ OpenAPI (`src/api/types.ts`).
2. **API-8 (#102):** chưa merge. Trang quản trị đã chạy thử với API-8 thật (bài `e2e/admin.spec.ts`). Kiểu quản trị vẫn viết tay trong `src/api/v2/types.ts` và khớp `AdminCurriculumSummaryOut`; sau khi #102 merge thì chuyển sang kiểu sinh từ `openapi.json`.
3. **DOC-1 / #78:** chính sách dựa trên §2.5 của hợp đồng. Thời hạn giữ bản sao lưu và đầu mối liên hệ riêng cần Hoàng xác nhận; trang ghi rõ phần đang chờ. Chưa coi đây là nội dung pháp lý đã duyệt.
4. **Thứ tự merge:** #102 → #101 (WEB-14, WEB-15) → #96 → PR này. PR này xây trên #101.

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

Hai bài sau không giả lập API, mỗi lượt tạo tài khoản sinh viên riêng và xóa đúng tài khoản đó khi dọn dẹp:

- `e2e/account.spec.ts`: đăng ký → chọn khung → nhập một điểm → lưu → gợi ý → lưu kế hoạch → đăng xuất/đăng nhập → đọc lại dữ liệu. Cần `E2E_BASE_URL`.
- `e2e/admin.spec.ts`: quản trị viên xem khung, tra email sinh viên thử, đặt lại mật khẩu (phiên cũ bị đăng xuất), tải gói sai và đọc từng lỗi. Cần thêm `E2E_ADMIN_EMAIL`, `E2E_ADMIN_PASSWORD` của tài khoản tạo bằng `python -m tools.create_admin`; backend chưa có `/v2/admin` thì bỏ qua.

Chạy trên máy với API ở `127.0.0.1:8000` (docs/setup.md) và bản build production:

```sh
npm run build
npm run preview -- --host 127.0.0.1 --port 4173 --strictPort   # cửa sổ khác
E2E_BASE_URL=http://127.0.0.1:4173 E2E_ADMIN_EMAIL=... E2E_ADMIN_PASSWORD=... npm run test:e2e
```

PowerShell:

```powershell
$env:E2E_BASE_URL = "http://127.0.0.1:4173"
$env:E2E_ADMIN_EMAIL = "..."; $env:E2E_ADMIN_PASSWORD = "..."
npm run test:e2e
```

`vite preview` chuyển `/v1`, `/v2` tới API và giữ nguyên `Host` như reverse proxy production, nên kiểm `Origin` của `/v2` chạy đúng như khi triển khai. Không đặt `E2E_BASE_URL` thì hai bài này được đánh dấu bỏ qua, không được tính là đã kiểm tra tích hợp. CI chạy cả bốn bài với API và PostgreSQL thật ở workflow `e2e` (`.github/workflows/e2e.yml`).

Trên máy Windows lưu repo trong OneDrive, Playwright có thể bỏ qua file placeholder khi dò test. Khi kiểm tra tại đây đã sao chép riêng các bài test ra thư mục tạm ngoài OneDrive và chạy trên cùng bản build; không đổi mã ứng dụng để khắc phục môi trường máy.

## Kết quả kiểm tra tại máy phát triển

Trên bản gộp `main` + #102 + #101 + #96 + PR này, API thật với dữ liệu `build_db --production`:

- `npm run lint`, `npx tsc -b`, `npm run check:api`, `npm run build`: qua.
- `npm test`: 173 kiểm thử qua trong 13 file.
- Chromium: 4/4 bài E2E qua, gồm `account.spec.ts` và `admin.spec.ts` với API thật.
- Màn hình 390 px: `/cua-toi/goi-y`, `/cua-toi/ke-hoach`, `/tai-khoan` không tràn ngang.
