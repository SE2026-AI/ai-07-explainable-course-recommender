# Website production: WEB-14 và WEB-15 (issue #81)

Phần tách từ PR #85, chỉ gồm hai hạng mục không phụ thuộc API chưa merge. WEB-12 (kế hoạch), WEB-13 (quản trị) và E2E-2 làm ở PR khác.

## WEB-14: bản production

- Production (`import.meta.env.PROD`) mặc định dùng API thật cho v1 và v2; khi phát triển vẫn chọn mock qua `VITE_API_MODE`.
- Production không hiện badge/banner mock, ẩn liên kết "Sinh viên mẫu" và toàn bộ route `/students/*` (rơi về trang "Không tìm thấy trang"). Luồng dùng thử `/`, `/bang-diem`, `/goi-y` giữ nguyên.
- `CurriculumPicker` dùng chung cho luồng dùng thử và hồ sơ tài khoản: khoa → ngành → khung/khóa, tìm tên ngành không phân biệt dấu, chỉ khung `active`. API chưa trả khoa thì ghi "Chưa có thông tin khoa", không suy đoán từ mã ngành.
- Footer ghi đây không phải hệ thống chính thức của trường và có liên kết tới chính sách dữ liệu.
- Bỏ `docs/prompts/WEB-9-11-v2.md` theo yêu cầu issue; liên kết cũ đã sửa.

## WEB-15: chính sách dữ liệu

- Trang `/chinh-sach-du-lieu`, liên kết ở footer.
- Đăng ký có ô đồng ý bắt buộc, chỉ kiểm ở client, không gửi thêm trường ngoài hợp đồng.
- Thời hạn lưu bản sao lưu và đầu mối liên hệ riêng còn chờ nhóm vận hành xác nhận; trang ghi rõ điều này, chưa phải nội dung pháp lý đã duyệt.

## Phụ thuộc chưa hoàn tất

API-9 (`faculty_code`, `faculty_name` trong danh sách khung) chưa có ở backend, nên bộ lọc khoa hiện chỉ có mục "Chưa có thông tin khoa".
