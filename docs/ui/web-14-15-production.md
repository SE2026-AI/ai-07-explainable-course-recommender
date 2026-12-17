# Website production: WEB-14 và WEB-15 (issue #81)

Phần tách từ PR #85, chỉ gồm hai hạng mục không phụ thuộc API chưa merge. WEB-12 (kế hoạch), WEB-13 (quản trị) và E2E-2 làm ở PR khác.

## WEB-14: bản production

- Production (`import.meta.env.PROD`) mặc định dùng API thật cho v1 và v2; khi phát triển vẫn chọn mock qua `VITE_API_MODE`.
- Production không hiện badge/banner mock, ẩn liên kết "Sinh viên mẫu" và toàn bộ route `/students/*` (rơi về trang "Không tìm thấy trang"). Luồng dùng thử `/`, `/bang-diem`, `/goi-y` giữ nguyên.
- `CurriculumPicker` dùng chung cho luồng dùng thử và hồ sơ tài khoản: khoa → ngành → khung/khóa, tìm tên ngành không phân biệt dấu, chỉ khung `active`. API chưa trả khoa thì ghi "Chưa có thông tin khoa", không suy đoán từ mã ngành.
- Footer ghi đây không phải hệ thống chính thức của trường và có liên kết tới chính sách dữ liệu.
- Bỏ `docs/prompts/WEB-9-11-v2.md` theo yêu cầu issue; liên kết cũ đã sửa.
- `vite dev` và `vite preview` chuyển `/v1`, `/v2` tới API với `changeOrigin: false`, giữ nguyên `Host` như reverse proxy production. Nếu đổi `Host`, API so `Origin` của trang với `127.0.0.1:8000` và trả `403` cho mọi request ghi `/v2`.

## WEB-15: chính sách dữ liệu

- Trang `/chinh-sach-du-lieu`, liên kết ở footer.
- Đăng ký có ô đồng ý bắt buộc, chỉ kiểm ở client, không gửi thêm trường ngoài hợp đồng.
- Nội dung theo hợp đồng v2 §2.5: dữ liệu lưu và mục đích, bản ghi đăng nhập với IP đã băm (xóa sau một ngày), cookie phiên 7 ngày, nhật ký che email, không gửi dữ liệu cho dịch vụ AI hay bên thứ ba, xuất và xóa dữ liệu.
- Thời gian lưu, sao lưu và kênh liên hệ đã chốt ở DOC-1 (PR #85): sao lưu giữ 14 ngày, xóa toàn bộ trong 30 ngày khi dự án dừng, liên hệ qua trang issue của dự án.

## Phụ thuộc chưa hoàn tất

- API-9 đã merge (#99): bộ lọc khoa dùng `faculty_code`, `faculty_name` của danh sách khung; khung chưa gán khoa (`null`) vào mục "Chưa có thông tin khoa".
- DOC-1 (#78): đã chốt trong PR #85 (thời gian lưu, sao lưu, liên hệ).
