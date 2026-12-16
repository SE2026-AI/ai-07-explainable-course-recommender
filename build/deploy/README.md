# Build và triển khai

| File | Dùng cho |
| --- | --- |
| `docker-compose.yml` | PostgreSQL trên máy cá nhân khi phát triển và chạy kiểm thử |
| `docker-compose.prod.yml` | Triển khai trên máy chủ: `db`, `api`, `caddy` |
| `Dockerfile` | Image `ai07-api` chạy API, build từ thư mục gốc của repo |
| `Dockerfile.web` | Image `ai07-web`: web bản production và Caddy (kèm module giới hạn tần suất) |
| `Caddyfile` | HTTPS, header bảo mật, giới hạn tần suất `/v1`, chuyển `/v1`, `/v2` về `api` |
| `.env.example` | Bản mẫu cấu hình triển khai; trên máy chủ sao chép thành `.env` |
| `backup.sh`, `restore.sh` | Sao lưu `pg_dump` hằng ngày (giữ 14 ngày, bản mã hóa ở nơi thứ hai) và khôi phục |
| `healthcheck.sh` | Kiểm `/v1/meta` mỗi 5 phút, gửi cảnh báo khi lỗi |

Quy trình triển khai, cập nhật, quay lại phiên bản trước, sao lưu và theo dõi: `docs/setup.md`.

Không commit file `.env` hay bất kỳ mật khẩu nào vào repo. Tài khoản trong `docker-compose.yml` là tài
khoản dùng trên máy cá nhân, cố ý để lộ trong repo và không được dùng cho máy chủ.
