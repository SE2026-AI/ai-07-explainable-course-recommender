# Hợp đồng API AI-07 — v2

| | |
| --- | --- |
| Phiên bản hợp đồng | 2.1.0 |
| Cập nhật | 2026-12-11 |
| Lược đồ dữ liệu áp dụng | `schema_version = 4.1.0` |
| Issue | #61 (`CONTRACT-2`), #78 (`CONTRACT-3`) |

v2 thêm tài khoản sinh viên: bảng điểm, tiến trình học tập và kế hoạch học kỳ được lưu trên server theo
từng sinh viên, và admin bổ sung được chương trình đào tạo. Logic gợi ý, kiểm tra kế hoạch và câu giải
thích **giữ nguyên** như v1; v2 chỉ đổi chỗ lấy dữ liệu, từ body của request sang dữ liệu đã lưu.

Tài liệu này chỉ ghi những gì **khác** v1. Mọi điều không nhắc tới ở đây theo `api-contract.md` (v1):
hình dạng phản hồi §6.10–6.12, mã lỗi §5, từ vựng §4, quy ước §3.

---

## 1. Nguyên tắc

Nguyên tắc 1–5 và 8 của v1 giữ nguyên. Hai nguyên tắc đổi:

| v1 | v2 |
| --- | --- |
| 6. Chỉ đọc. Không endpoint nào ghi dữ liệu | Endpoint `/v2/me/*` ghi dữ liệu **của chính người đang đăng nhập**. Endpoint `/v2/admin/*` ghi dữ liệu tham chiếu. Không endpoint nào ghi dữ liệu của người khác |
| 7. Tất định byte-for-byte | Vẫn tất định, trừ ba loại trường: thời điểm (`created_at`, `updated_at`, `expires_at`), mã ngẫu nhiên (`user_id`, `undo_token`) và `version` |

Thêm hai nguyên tắc:

9. **`/v1` không đổi.** Đối tác đang dùng `/v1` không phải sửa gì. Danh mục khung, học phần, sơ đồ tiên quyết
   vẫn đọc qua `/v1` và không cần đăng nhập.
Ngoại lệ bổ sung từ 2.1.0: chỉ trường `answer` ở §6.16 khi `mode = paraphrase` có thể khác giữa các lần gọi.
Bằng chứng và kết quả học vụ vẫn lấy từ dữ liệu/tầng luật; endpoint cũ không đổi hành vi. `data_at` của chat
là thời điểm đọc dữ liệu, thuộc nhóm trường thời điểm không tất định.

10. **Chỉ một trường.** Production chỉ có trường `HUS` (ĐHKHTN – ĐHQGHN), nên đường dẫn `/v2` không có mã trường.
    Mọi `curriculum_code` trong v2 phải là khung của `HUS`.

## 2. Xác thực, phân quyền, quyền riêng tư

### 2.1 Tài khoản

- Sinh viên tự đăng ký bằng email và mật khẩu.
- Email được chuẩn hóa: bỏ khoảng trắng hai đầu, đổi về chữ thường. `SV@HUS.edu.vn` và `sv@hus.edu.vn` là một
  tài khoản. Bản này chưa xác minh email.
- Mật khẩu dài 8–128 ký tự, băm bằng argon2id, không bao giờ trả về hay ghi ra log.
- Hai vai trò: `student` (mặc định khi đăng ký) và `admin`. Không endpoint nào tự cấp quyền admin; admin đầu
  tiên tạo bằng lệnh `python -m tools.create_admin`.
- Quên mật khẩu: admin đặt lại (mục 6.13). Bản này chưa gửi email.

### 2.2 Phiên đăng nhập

- Đăng ký hoặc đăng nhập thành công thì server đặt cookie `ai07_session`: `HttpOnly`, `Secure`,
  `SameSite=Lax`, `Path=/`, sống 7 ngày kể từ lúc đăng nhập.
- Giá trị cookie là chuỗi ngẫu nhiên 32 byte. Database chỉ lưu SHA-256 của chuỗi đó (`sessions.token_hash`), nên
  lộ database không lộ phiên đăng nhập.
- Đăng xuất, đổi mật khẩu hay admin đặt lại mật khẩu đều xóa phiên tương ứng (mục 6.3, 6.6, 6.13).
- Chống CSRF: mọi request ghi dữ liệu (`POST`, `PUT`, `DELETE`) phải có `Content-Type: application/json`, và nếu có
  header `Origin` thì phải trùng nguồn của web. Sai thì `403 forbidden`.

### 2.3 Giới hạn đăng nhập sai

Sau **5 lần sai trong 15 phút** cho cùng một email, hoặc từ cùng một địa chỉ IP, mọi lần gọi `POST
/v2/auth/login` tiếp theo trả `429 too_many_attempts`, kể cả khi gõ đúng, cho tới khi 15 phút gần nhất còn ít hơn
5 lần sai. `details.retry_after_seconds` cho biết còn bao lâu.

Từ 2.1.0, `DELETE /v2/me` (mục 6.5) và `POST /v2/me/password` (mục 6.6) cũng hỏi mật khẩu, nên dùng chung giới
hạn này, nhưng **chỉ tính theo email** của tài khoản đang đăng nhập, không tính theo IP, để người dùng chung một
mạng không khóa lẫn nhau:

- Mỗi lần nhập sai mật khẩu ở hai endpoint này được ghi như một lần đăng nhập sai của email đó.
- Bộ đếm gộp cả ba endpoint: 5 lần sai trong 15 phút, ở đăng nhập, xóa tài khoản hay đổi mật khẩu, thì cả ba
  trả `429 too_many_attempts` với cùng `details.retry_after_seconds`.
- Giới hạn được kiểm **trước** mật khẩu, nên khi đang bị chặn thì gõ đúng mật khẩu vẫn nhận `429`. Lần thành
  công không xóa các lần sai đã ghi.

Địa chỉ IP không lưu dạng gốc mà lưu HMAC-SHA-256 của nó với một khóa bí mật của server
(`login_attempts.ip_hash`). Không dùng SHA-256 trơn: IPv4 chỉ có khoảng 4 tỷ giá trị, nên băm trơn dò ngược được
trong vài giây. Các lần thử cũ hơn một ngày bị xóa.

### 2.4 Phân quyền

| Đường dẫn | Ai gọi được |
| --- | --- |
| `/v1/*` | Mọi người, không cần đăng nhập |
| `POST /v2/auth/register`, `POST /v2/auth/login` | Mọi người |
| `POST /v2/auth/logout` | Mọi người; chưa đăng nhập hay cookie đã hết hạn vẫn trả `204` (mục 6.3) |
| Mọi đường dẫn khác dưới `/v2` | Người đã đăng nhập; thiếu hoặc hết hạn cookie → `401 unauthenticated` |
| `/v2/admin/*` | Chỉ `admin`; sinh viên gọi → `403 forbidden` |

`/v2/me/*` luôn là dữ liệu của người đang đăng nhập; không có tham số nào để đọc dữ liệu người khác.

### 2.5 Quyền riêng tư

v2 chạy trên **dữ liệu thật**: sinh viên thật nhập bảng điểm thật. Mục 2 của hợp đồng v1 ("KHÔNG ĐƯỢC triển
khai trên dữ liệu sinh viên thật", "server KHÔNG ĐƯỢC lưu bảng điểm") chỉ áp cho `/v1`. Với `/v2`:

1. Server lưu đúng những gì sinh viên nhập: email, mật khẩu đã băm, khung chương trình, khóa, bảng điểm, kế
   hoạch học kỳ. Không lưu họ tên hay mã sinh viên.
2. Bảng điểm và kế hoạch chỉ dùng để tính phản hồi cho chính sinh viên đó.
3. Log của server không chứa mật khẩu, cookie, bảng điểm hay kế hoạch. Email trong log được che bớt
   (`s***@hus.edu.vn`).
4. `DELETE /v2/me` xóa tài khoản cùng **mọi** dữ liệu của nó trong cùng một transaction, kể cả các dòng
   `login_attempts` của email đó (bảng này ghi theo email, không có khóa ngoại tới `users`).
5. Dữ liệu giả lập (`data/synthetic`, `test/fixtures`) không bao giờ được nạp vào database production.

## 3. Quy ước chung

Như mục 3 của v1, cộng:

- Thời điểm theo ISO 8601, có múi giờ: `"2026-11-30T08:00:00+07:00"`.
- `user_id` là UUID dạng chuỗi. Đây là mã duy nhất của một tài khoản được phép xuất hiện trong API; khóa số
  `users.id` không bao giờ xuất hiện (nguyên tắc 2).
- `semester` là kỳ thứ mấy của sinh viên, từ 1 đến 12, như `results[].semester` của §6.10 v1. Kế hoạch học kỳ
  gắn với `semester`, không gắn với mã học kỳ `term_code`.
- Kỳ kế tiếp là `semesters_completed + 1`. Chỉ kế hoạch của kỳ kế tiếp sửa được; kế hoạch của các kỳ trước
  chỉ đọc.

## 4. Lỗi

Định dạng lỗi như mục 5 của v1. Mã lỗi mới:

| HTTP | `code` | Khi nào | `details` |
| --- | --- | --- | --- |
| 401 | `unauthenticated` | Thiếu cookie, cookie sai hoặc hết hạn | `{}` |
| 401 | `invalid_credentials` | Sai email hoặc mật khẩu. Một câu cho cả hai trường hợp, để không dò được email nào đã đăng ký | `{}` |
| 403 | `forbidden` | Sinh viên gọi `/v2/admin/*`; request ghi dữ liệu không qua được kiểm tra CSRF (mục 2.2) | `{}` |
| 404 | `plan_not_found` | Chưa có kế hoạch cho `semester` đó | `semester` |
| 404 | `user_not_found` | Admin gọi tới `user_id` không có | `user_id` |
| 409 | `email_taken` | Email đã có tài khoản | `{}` |
| 409 | `last_admin` | Admin cuối cùng tự xóa tài khoản của mình (mục 6.5) | `{}` |
| 409 | `profile_required` | Gọi bảng điểm, tiến trình, gợi ý hay kế hoạch khi chưa chọn khung (mục 6.7) | `{}` |
| 409 | `curriculum_not_active` | Chọn khung đang `draft` hoặc `retired` (mục 6.7); admin ngừng một khung không ở `active` (mục 6.15) | `curriculum_code`, `status` |
| 409 | `transcript_not_empty` | Đổi khung khi bảng điểm còn kết quả | `results` (số dòng) |
| 409 | `plan_read_only` | Sửa kế hoạch của kỳ đã qua | `semester`, `next_semester` |
| 409 | `plan_version_conflict` | Gửi `version` khác phiên bản hiện tại của kế hoạch (mục 6.10) | `version` (hiện tại) |
| 409 | `undo_unavailable` | Không có thao tác bỏ môn nào hoàn tác được (mục 6.12) | `reason` |
| 409 | `curriculum_exists` | Admin tạo khung trùng mã một khung đã có | `curriculum_code` |
| 409 | `curriculum_not_draft` | Admin sửa hoặc kích hoạt một khung không còn ở `draft` | `curriculum_code`, `status` |
| 422 | `curriculum_invalid` | Gói CTĐT sai luật (mục 6.14) | `errors`: danh sách `{path, message}` |
| 429 | `chat_rate_limited` | Vượt số lượt chat theo phút/ngày (§6.16) | `retry_after_seconds` |
| 429 | `too_many_attempts` | Nhập sai mật khẩu quá nhiều lần khi đăng nhập, xóa tài khoản hoặc đổi mật khẩu (mục 2.3) | `retry_after_seconds` |

Lỗi đầu vào vẫn là `422 validation_error` với `details.fields` như v1, kể cả lỗi bảng điểm ở mục 6.8 (cùng
đường dẫn trường như §6.10 v1, ví dụ `results[3].score`).

## 5. Danh sách endpoint

| Mục | Phương thức | Đường dẫn | Mô tả |
| --- | --- | --- | --- |
| 6.1 | POST | `/v2/auth/register` | Đăng ký, đăng nhập luôn |
| 6.2 | POST | `/v2/auth/login` | Đăng nhập |
| 6.3 | POST | `/v2/auth/logout` | Đăng xuất |
| 6.4 | GET | `/v2/me` | Tài khoản và hồ sơ của người đang đăng nhập |
| 6.5 | DELETE | `/v2/me` | Xóa tài khoản cùng mọi dữ liệu |
| 6.6 | POST | `/v2/me/password` | Đổi mật khẩu |
| 6.7 | PUT | `/v2/me/profile` | Chọn khung chương trình và khóa |
| 6.8 | GET, PUT | `/v2/me/transcript` | Đọc, lưu bảng điểm |
| 6.9 | GET | `/v2/me/progress` | Tiến trình học tập, kèm điều kiện tốt nghiệp |
| 6.10 | POST | `/v2/me/recommendations` | Gợi ý kỳ kế tiếp từ bảng điểm đã lưu |
| 6.11 | GET, PUT | `/v2/me/plans`, `/v2/me/plans/{semester}` | Kế hoạch học kỳ đã lưu |
| 6.12 | POST | `/v2/me/plans/{semester}/remove`, `.../undo` | Bỏ môn khỏi kế hoạch và hoàn tác |
| 6.13 | GET, POST | `/v2/admin/users`, `/v2/admin/users/{user_id}/reset-password` | Admin tra tài khoản, đặt lại mật khẩu |
| 6.14 | GET, POST, PUT | `/v2/admin/curricula`, `/v2/admin/curricula/{curriculum_code}` | Admin thêm, sửa khung chương trình |
| 6.15 | POST | `/v2/admin/curricula/{curriculum_code}/activate`, `.../retire` | Admin kích hoạt, ngừng một khung |
| 6.16 | POST | `/v2/me/chat/messages` | Hỏi đáp chỉ đọc từ dữ liệu học vụ của tài khoản |

---

## 6. Endpoint

### 6.1 `POST /v2/auth/register`

```json
{"email": "sv.nguyen@hus.edu.vn", "password": "mat-khau-du-dai"}
```

`201`, đặt cookie `ai07_session` (mục 2.2):

```json
{
  "user": {"user_id": "8f14e45f-ceea-467a-9a45-6d2f3b0e8c11", "email": "sv.nguyen@hus.edu.vn",
           "role": "student", "created_at": "2026-11-30T08:00:00+07:00"}
}
```

Email đã có → `409 email_taken`. Email sai định dạng, mật khẩu ngắn hơn 8 hay dài hơn 128 ký tự →
`422 validation_error` ở `email` hoặc `password`.

### 6.2 `POST /v2/auth/login`

Body như mục 6.1. `200`, đặt cookie, phản hồi như mục 6.1. Sai email hoặc mật khẩu → `401
invalid_credentials`; quá số lần sai → `429 too_many_attempts` (mục 2.3).

### 6.3 `POST /v2/auth/logout`

Body `{}`. `204`, xóa phiên hiện tại và xóa cookie. Gọi khi đã đăng xuất vẫn `204`.

### 6.4 `GET /v2/me`

```json
{
  "user": {"user_id": "8f14e45f-ceea-467a-9a45-6d2f3b0e8c11", "email": "sv.nguyen@hus.edu.vn",
           "role": "student", "created_at": "2026-11-30T08:00:00+07:00"},
  "profile": {"university_code": "HUS", "curriculum_code": "HUS-7480113QTD-2022", "cohort_year": 2024,
              "semesters_completed": 2, "updated_at": "2026-11-30T08:05:00+07:00"}
}
```

`profile` là `null` khi chưa chọn khung. `cohort_year` vắng mặt khi sinh viên không khai (mục 3.2 v1).

### 6.5 `DELETE /v2/me`

```json
{"password": "mat-khau-du-dai"}
```

`204`. Xóa tài khoản, mọi phiên, hồ sơ, bảng điểm, kế hoạch, lịch sử kế hoạch và các lần đăng nhập của email
đó trong một transaction, rồi xóa cookie. Sai mật khẩu → `401 invalid_credentials`. Admin cuối cùng không tự
xóa được tài khoản của mình → `409 last_admin`. Nhập sai quá nhiều lần (mục 2.3) → `429 too_many_attempts`.

### 6.6 `POST /v2/me/password`

```json
{"current_password": "mat-khau-du-dai", "new_password": "mat-khau-moi-du-dai"}
```

`204`. Xóa mọi phiên khác của tài khoản, giữ phiên hiện tại. Sai mật khẩu hiện tại → `401
invalid_credentials`. Nhập sai quá nhiều lần (mục 2.3) → `429 too_many_attempts`.

### 6.7 `PUT /v2/me/profile`

```json
{"curriculum_code": "HUS-7480113QTD-2022", "cohort_year": 2024}
```

`200`, phản hồi là `profile` như mục 6.4.

| Trường | Quy định |
| --- | --- |
| `curriculum_code` | Khung của `HUS`. Không có → `404 curriculum_not_found` (§5 v1). Đang `draft` hoặc `retired` → `409 curriculum_not_active` |
| `cohort_year` | Tùy chọn, số nguyên 2000–2100 |

Quy định:

1. Đổi sang khung khác khi bảng điểm còn kết quả → `409 transcript_not_empty`: mã học phần của khung cũ không
   chắc có trong khung mới, nên sinh viên phải xóa bảng điểm trước (mục 6.8 với `results` rỗng).
2. Đổi khung thành công thì:
   - `semesters_completed` **giữ nguyên**: số kỳ đã học không phụ thuộc khung;
   - mọi kế hoạch học kỳ (mục 6.11), cùng lịch sử và ảnh chụp hoàn tác của chúng, **bị xóa** trong cùng
     transaction, vì chúng chứa mã học phần của khung cũ.

   Web nên báo trước cho sinh viên khi họ có kế hoạch đã lưu.
3. Gửi lại đúng khung đang dùng thì không xóa gì, chỉ ghi `cohort_year`.
4. `PUT` thay cả hồ sơ: không gửi `cohort_year` thì `cohort_year` bị bỏ trống.

### 6.8 `GET` và `PUT /v2/me/transcript`

`PUT` nhận đúng body của §6.10 v1:

```json
{
  "semesters_completed": 2,
  "results": [
    {"course_code": "MAT2400", "semester": 1, "score": 7.5},
    {"course_code": "FLF1107", "semester": 1, "exempted": true},
    {"course_code": "MAT2505", "semester": 2, "score": 3.0}
  ]
}
```

`GET` và `PUT` cùng trả về:

```json
{
  "curriculum_code": "HUS-7480113QTD-2022",
  "semesters_completed": 2,
  "results": [
    {"course_code": "FLF1107", "semester": 1, "exempted": true},
    {"course_code": "MAT2400", "semester": 1, "score": 7.5},
    {"course_code": "MAT2505", "semester": 2, "score": 3.0}
  ],
  "updated_at": "2026-11-30T08:10:00+07:00"
}
```

Quy định:

1. `PUT` thay **toàn bộ** bảng điểm, không cộng dồn. Kiểm tra đúng như §6.10 v1, cùng lỗi và cùng đường dẫn
   trường; sai thì không lưu gì.
2. `results` trả về sắp theo `course_code`.
3. `semesters_completed` lưu trong hồ sơ, nên mục 6.4 trả cùng giá trị.
4. Chưa chọn khung → `409 profile_required`. Chưa lưu bảng điểm lần nào thì `GET` trả `semesters_completed = 0`
   và `results` rỗng, không có `updated_at`.

### 6.9 `GET /v2/me/progress`

Phản hồi của §6.10 v1, tính từ bảng điểm đã lưu, cộng thêm `graduation_conditions`. Ví dụ dưới đây là khi bảng
điểm đã lưu đúng bằng body ví dụ của §6.10 v1 (sinh viên test `T03`); `courses` rút gọn còn hai học phần như
§6.10 v1:

```json
{
  "university_code": "HUS",
  "curriculum_code": "HUS-7480113QTD-2022",
  "semesters_completed": 2,
  "target_semester": 3,
  "credits_earned": 34,
  "credits_outstanding": 3,
  "total_credits": 129,
  "gpa": 2.76,
  "max_credits_per_term": 40,
  "outstanding_courses": ["MAT2505"],
  "blocks": [
    {"block_code": "I.1", "required_credits": 16, "earned_credits": 8, "counts_toward_total": true},
    {"block_code": "I.2", "required_credits": 5, "earned_credits": 5, "counts_toward_total": true},
    {"block_code": "II", "required_credits": 5, "earned_credits": 2, "counts_toward_total": true},
    {"block_code": "IV", "required_credits": 28, "earned_credits": 13, "counts_toward_total": true},
    {"block_code": "V.1", "required_credits": 49, "earned_credits": 6, "counts_toward_total": true}
  ],
  "summary": {"passed": 10, "retake": 1, "eligible": 15, "missing_prerequisite": 33, "block_complete": 6},
  "courses": [
    {
      "course_code": "MAT2505", "course_name": "Lập trình cơ bản", "credits": 3,
      "block_code": "III", "status": "retake",
      "last_attempt": {"semester": 2, "score": 3.0, "letter_grade": "F"},
      "text": "Cần học lại Lập trình cơ bản: bạn chưa đạt môn này ở kỳ 2 (điểm 3,0)."
    },
    {
      "course_code": "PHI1006", "course_name": "Triết học Mác - Lênin", "credits": 3,
      "block_code": "I.1", "status": "passed",
      "last_attempt": {"semester": 1, "score": 7.5, "letter_grade": "B"},
      "text": "Đã đạt Triết học Mác - Lênin (điểm 7,5)."
    }
  ],
  "warnings": [],
  "graduation_conditions": [
    {
      "block_code": "I.3", "block_name": "Kỹ năng bổ trợ", "met": false, "missing_courses": ["HUS1012"],
      "text": "Chưa hoàn thành điều kiện tốt nghiệp Kỹ năng bổ trợ: cần đạt Kỹ năng bổ trợ (HUS1012). Khối này không tính vào 129 tín chỉ tốt nghiệp."
    }
  ]
}
```

| Trường | Quy định |
| --- | --- |
| `graduation_conditions` | Mỗi khối có `counts_toward_total = false` và `selection_rule = all` là một điều kiện tốt nghiệp: phải đạt mọi môn của khối, dù khối không tính vào tổng tín chỉ. Sắp theo `block_code` |
| `met` | `true` khi mọi môn của khối đã đạt hoặc được miễn |
| `missing_courses` | Mã các môn của khối chưa đạt, sắp theo mã; rỗng khi `met = true` |

Bất biến: với cùng `semesters_completed` và `results`, mọi trường chung với §6.10 v1 phải giống hệt phản hồi
của §6.10 v1.

### 6.10 `POST /v2/me/recommendations`

Body là body của §6.11 v1 **bỏ** `semesters_completed` và `results`:

```json
{"min_credits": 15, "max_credits": 20, "skip": ["MAT2503"], "include": ["MAT2407"], "weights": {"unlocks": 2.0}}
```

Phản hồi đúng như §6.11 v1, tính từ bảng điểm đã lưu. Gửi body `{}` thì dùng mọi giá trị mặc định. Server
không lưu lượt gợi ý nào.

### 6.11 Kế hoạch học kỳ: `GET /v2/me/plans`, `GET` và `PUT /v2/me/plans/{semester}`

Một kế hoạch. Ví dụ dùng đúng kế hoạch của ví dụ §6.12 v1, với bảng điểm đã lưu như ví dụ mục 6.9, nên `check`
trùng phản hồi §6.12 v1 trừ các trường nhận dạng:

```json
{
  "semester": 3,
  "editable": true,
  "version": 2,
  "course_codes": ["MAT2505", "MAT2323", "MAT2503", "PHI1002", "HIS1056", "MAT3533"],
  "min_credits": 20,
  "max_credits": 24,
  "updated_at": "2026-11-30T09:00:00+07:00",
  "check": {
    "total_credits": 17, "max_credits_per_term": 40, "valid": false,
    "violations": [
      {
        "code": "missing_prerequisite", "course_code": "MAT3533",
        "text": "Học máy chưa học được: cần hoàn thành Xác suất - Thống kê (MAT2323) trước.",
        "data": {"missing_prerequisites": [["MAT2323"]]}
      },
      {
        "code": "credit_below_minimum",
        "text": "Kế hoạch có 17 tín chỉ, chưa đủ mức tối thiểu 20 tín chỉ bạn đặt: cần thêm ít nhất 3 tín chỉ.",
        "data": {"min_credits": 20, "total_credits": 17}
      }
    ],
    "warnings": []
  }
}
```

`GET /v2/me/plans` trả `{"plans": [...]}`, mỗi phần tử như trên nhưng **không** có `check`, sắp theo
`semester` tăng dần. `GET /v2/me/plans/{semester}` trả đúng một kế hoạch kèm `check`; chưa có →
`404 plan_not_found`.

`PUT /v2/me/plans/{semester}` tạo hoặc thay kế hoạch:

```json
{"course_codes": ["MAT2505", "MAT2323"], "min_credits": 15, "max_credits": 20, "version": 2}
```

| Trường | Quy định |
| --- | --- |
| `semester` (đường dẫn) | Phải bằng kỳ kế tiếp. Kỳ đã qua → `409 plan_read_only`. Kỳ sau kỳ kế tiếp → `422 validation_error` ở `semester` |
| `course_codes` | 0–30 mã, mỗi mã một lần, thuộc khung của sinh viên. Mã lặp hoặc không thuộc khung → `422 validation_error` ở `course_codes[i]`. Thứ tự được giữ nguyên |
| `min_credits`, `max_credits` | Tùy chọn, như §6.12 v1. Không gửi thì kế hoạch lưu và trả về `null`, còn `check` dùng mặc định của §6.12 v1 |
| `version` | Tùy chọn. Gửi thì phải bằng `version` hiện tại, khác → `409 plan_version_conflict`. Kế hoạch chưa có mà gửi `version` → `409 plan_version_conflict` với `details.version = null`. Dùng để hai tab không ghi đè nhau |

`200` cho cả tạo mới lẫn thay, phản hồi là kế hoạch sau khi lưu, kèm `check`, như `GET /v2/me/plans/{semester}`.

Quy định:

1. Mỗi lần lưu tăng `version` thêm 1, kể cả khi danh sách môn không đổi. Kế hoạch mới tạo có `version = 1`.
   Mọi phiên bản cũ được giữ lại để hoàn tác (mục 6.12).
2. Kế hoạch có vi phạm vẫn được lưu: đó là bản nháp của sinh viên. `check` là phản hồi §6.12 v1 bỏ các trường
   nhận dạng (`university_code`, `curriculum_code`, `target_semester`, `min_credits`, `max_credits`), tính lại
   mỗi lần đọc từ bảng điểm đã lưu.
3. `editable` là `true` chỉ khi `semester` là kỳ kế tiếp. Sau khi sinh viên lưu bảng điểm với
   `semesters_completed` lớn hơn, kế hoạch của các kỳ đã qua chỉ còn đọc.

### 6.12 Bỏ môn và hoàn tác: `POST /v2/me/plans/{semester}/remove`, `POST /v2/me/plans/{semester}/undo`

Chuyển từ VT-097 của v1 (`/v1/universities/{uni}/students/{student_code}/plan/remove`, `.../undo`), giữ nguyên
luật và các ca kiểm thử, thay chỗ lưu và cách xác định người dùng.

`remove`:

```json
{"course_codes": ["MAT2503", "PHI1002"]}
```

`200`, tiếp ví dụ của mục 6.11:

```json
{
  "plan": {
    "semester": 3,
    "editable": true,
    "version": 3,
    "course_codes": ["MAT2505", "MAT2323", "HIS1056", "MAT3533"],
    "min_credits": 20,
    "max_credits": 24,
    "updated_at": "2026-11-30T09:01:00+07:00",
    "check": {
      "total_credits": 13, "max_credits_per_term": 40, "valid": false,
      "violations": [
        {
          "code": "missing_prerequisite", "course_code": "MAT3533",
          "text": "Học máy chưa học được: cần hoàn thành Xác suất - Thống kê (MAT2323) trước.",
          "data": {"missing_prerequisites": [["MAT2323"]]}
        },
        {
          "code": "credit_below_minimum",
          "text": "Kế hoạch có 13 tín chỉ, chưa đủ mức tối thiểu 20 tín chỉ bạn đặt: cần thêm ít nhất 7 tín chỉ.",
          "data": {"min_credits": 20, "total_credits": 13}
        }
      ],
      "warnings": []
    }
  },
  "undo": {"undo_token": "u-3c9b0f7e2a41d8c6", "removed_codes": ["MAT2503", "PHI1002"],
           "expires_at": "2026-11-30T09:06:00+07:00"}
}
```

| Trường | Quy định |
| --- | --- |
| `course_codes` | 1–10 mã, mỗi mã một lần, đều đang có trong kế hoạch. Sai → `422 validation_error` ở `course_codes` hoặc `course_codes[i]` |

`undo`:

```json
{"undo_token": "u-3c9b0f7e2a41d8c6"}
```

`200` với hai trường: `plan` là kế hoạch sau khi hoàn tác, như mục 6.11 kèm `check` (trong ví dụ: `version = 4`,
lại đủ sáu môn, `check` như ví dụ mục 6.11); `restored_codes` là các mã vừa khôi phục, ở đây `["MAT2503",
"PHI1002"]`. Không gửi `undo_token` (body `{}`) thì hoàn tác lần bỏ môn gần nhất của kế hoạch đó.

Quy định:

1. Mỗi lần `remove` lưu một phiên bản mới của kế hoạch (mục 6.11, quy định 1) và một ảnh chụp hoàn tác. Database
   chỉ lưu SHA-256 của `undo_token`.
2. `undo` khôi phục đúng danh sách môn của phiên bản **trước** lần bỏ môn đó, thành một phiên bản mới, rồi đánh
   dấu ảnh chụp đã dùng.
3. `409 undo_unavailable`, với `details.reason` là một trong:
   - `none`: kế hoạch chưa có lần bỏ môn nào, hoặc `undo_token` không có;
   - `consumed`: ảnh chụp đã hoàn tác rồi; mỗi lần bỏ chỉ hoàn tác được một lần;
   - `expired`: đã quá **300 giây** từ lúc bỏ môn;
   - `plan_changed`: kế hoạch đã được lưu thêm sau lần bỏ môn (`version` hiện tại khác phiên bản ngay sau lần
     bỏ), hoàn tác sẽ xóa mất thay đổi mới.
4. `undo_token` của tài khoản khác được trả `undo_unavailable` với `reason = none`, giống token không tồn tại,
   để không dò được token của người khác. Đây là chỗ đổi so với VT-097 v1 (trả `403`); ca kiểm thử TC-12 đổi
   kết quả mong đợi theo.
5. Không còn trần 24 tín chỉ viết cứng của VT-097: kế hoạch sau khi hoàn tác được kiểm tra bằng `check` như mọi
   kế hoạch (mục 6.11), với trần của khung.
6. Kế hoạch không sửa được (`editable = false`) → `409 plan_read_only` cho cả `remove` và `undo`.

### 6.13 `GET /v2/admin/users`, `POST /v2/admin/users/{user_id}/reset-password`

`GET /v2/admin/users?email=sv.nguyen@hus.edu.vn` trả `{"users": [...]}`, mỗi phần tử là `user` như mục 6.4.
`email` là tham số bắt buộc và phải khớp nguyên văn sau khi chuẩn hóa; không có endpoint liệt kê mọi tài khoản.

`POST .../reset-password`:

```json
{"new_password": "mat-khau-tam-thoi"}
```

`204`. Xóa mọi phiên của tài khoản đó. `user_id` không có → `404 user_not_found`.

### 6.14 Khung chương trình: `GET`, `POST /v2/admin/curricula`, `PUT /v2/admin/curricula/{curriculum_code}`

`GET` trả `{"curricula": [...]}`, mỗi phần tử:

```json
{"curriculum_code": "HUS-7480113QTD-2022", "name": "Chương trình chuẩn", "major_code": "7480113QTD",
 "total_credits": 129, "status": "active", "student_count": 42}
```

`student_count` là số tài khoản đang chọn khung đó, để admin biết trước khi ngừng một khung.

`POST` nhận một **gói CTĐT**: cùng nội dung với các file `curricula.csv`, `curriculum_blocks.csv`, `courses.csv`,
`curriculum_courses.csv`, `prerequisites.csv` của `data/seed`, gom theo một khung:

```json
{
  "curriculum": {
    "curriculum_code": "HUS-7460108-2026", "major_code": "7460108", "major_name": "Khoa học dữ liệu",
    "name": "Chương trình chuẩn", "name_en": "Standard Program", "program_type": "standard",
    "effective_from_cohort": 2026, "total_credits": 127, "standard_semesters": 8,
    "max_credits_per_term": 40, "grading_scheme_code": "HUS_10",
    "source": {"code": "QD1234_2026", "title": "Quyết định ban hành CTĐT ...", "document_number": "1234/QĐ-KHTN",
               "issued_date": "2026-06-30"}
  },
  "blocks": [
    {"block_code": "I", "block_name": "Khối kiến thức chung", "selection_rule": "container",
     "required_credits": 21, "counts_toward_total": true, "sort_order": 1},
    {"block_code": "I.1", "parent_block_code": "I", "block_name": "Học phần bắt buộc khối chung",
     "selection_rule": "all", "required_credits": 16, "counts_toward_total": true, "sort_order": 2}
  ],
  "courses": [
    {"course_code": "PHI1006", "course_name": "Triết học Mác - Lênin", "credits": 3, "block_code": "I.1",
     "sort_no": 1, "recommended_semester": 1, "prerequisites": []},
    {"course_code": "PEC1008", "course_name": "Kinh tế chính trị Mác - Lênin", "credits": 2, "block_code": "I.1",
     "sort_no": 2, "recommended_semester": 2, "prerequisites": [["PHI1006"]]}
  ]
}
```

Từ 2.1.0, gói có thêm hai trường. Ví dụ trên viết trước 2.1.0 nên chưa có `faculty_code`; gói thật phải có,
ví dụ `"faculty_code": "MIM"`.

| Trường | Quy định |
| --- | --- |
| `curriculum.faculty_code` | Bắt buộc. Khoa quản lý ngành `major_code`, phải có trong danh mục khoa của `HUS`; sai → lỗi ở `curriculum.faculty_code`. Ngành đã có thì phải trùng khoa của ngành đó. Ngành mới được tạo dưới khoa này |
| `courses[i].topic_code` | Tùy chọn. Chủ đề chính của học phần, phải có trong danh mục chủ đề; sai → lỗi ở `courses[i].topic_code`. Thiếu thì học phần không có chủ đề, nên không bao giờ nhận lý do `strong_topic` (§4.4 v1) |

Gói còn mang được các trường tùy chọn dưới đây, ứng với các cột cùng nghĩa của `data/seed`. Thiếu thì để trống,
hoặc lấy giá trị mặc định ghi trong bảng:

| Chỗ | Trường tùy chọn |
| --- | --- |
| `curriculum` | `effective_to_cohort` (mặc định `null`: còn áp dụng), `major_name_en`, `degree_level` (mặc định `bachelor`), `is_pilot` (mặc định `false`) |
| `curriculum.source` | `issuer`, `file_name`, `note` |
| `blocks[i]` | `note` |
| `courses[i]` | `course_name_en`, `lecture_hours`, `practice_hours`, `self_study_hours`, `teaching_language` (mặc định `vi`), `skills` (danh sách mã kỹ năng), `recommended_semester_source` (mã một văn bản nguồn đã có), `note` |

Trong repo, mỗi khung là một file gói `data/curricula/HUS/<curriculum_code>.json` cùng định dạng, thêm trường
`status` (`draft`, `active` hoặc `retired`) chỉ dùng trong repo; `python -m tools.build_seed` sinh `data/seed` từ
các file này. Gói gửi qua API không có `status`: khung nhập qua API luôn vào `draft` (quy định 1).

Quy định:

1. Khung mới luôn ở trạng thái `draft`. Sinh viên không chọn được khung `draft` (mục 6.7).
2. `prerequisites` là các nhóm tiên quyết như §4.2 v1: các nhóm nối bằng VÀ, các mã trong một nhóm nối bằng HOẶC.
3. Học phần dùng chung giữa các khung của trường. Mã đã có thì tên và số tín chỉ phải trùng học phần đã có;
   khác → lỗi ở `courses[i]`. Mã mới thì được tạo.
4. Gói được kiểm tra bằng đúng các luật mà `test/test_reference_data.py` áp cho `data/seed`: tổng tín chỉ bắt
   buộc cộng tín chỉ các khối tự chọn bằng `total_credits`; khối cha bằng tổng khối con tính vào tổng; khối
   `all` bằng tổng tín chỉ môn của nó; học phần chỉ nằm ở khối lá; khối `choose_credits` ghép được đúng
   `required_credits`; tiên quyết không tạo vòng. Sai → `422 curriculum_invalid`, `details.errors` liệt kê mọi
   lỗi, mỗi lỗi một `{"path": "blocks[3].required_credits", "message": "..."}`. Có lỗi thì không lưu gì.

   Luật tiên quyết, viết rõ từ 2.1.0 theo đúng `test/test_reference_data.py`:
   - Mỗi nhóm tiên quyết phải có **ít nhất một mã thuộc gói**; sai hoặc nhóm rỗng → lỗi ở
     `courses[i].prerequisites[j]`. Mã ngoài gói, có hay không có trong danh mục học phần, được phép đứng ở vế
     HOẶC và được giữ nguyên văn (§4.3 v1), nhưng không tính là thỏa nhóm: sinh viên của khung không nhập được
     môn ngoài khung.
   - Với mỗi nhóm, `recommended_semester` nhỏ nhất của các mã thuộc gói phải nhỏ hơn `recommended_semester` của
     môn đó; sai → lỗi ở `courses[i].prerequisites[j]`.
   - Tiên quyết không tạo vòng, xét mọi cạnh tới mã thuộc gói ở mọi vế HOẶC.

   Mã trùng cũng là lỗi: một `course_code` xuất hiện hai lần trong gói → lỗi ở `courses[i].course_code`; một mã
   lặp trong cùng nhóm tiên quyết → lỗi ở `courses[i].prerequisites[j][k]`; `block_code` trùng → lỗi ở
   `blocks[i].block_code`.
5. Mã khung đã có → `409 curriculum_exists`. Thang điểm phải đã có (`HUS_10`).
6. `PUT /v2/admin/curricula/{curriculum_code}` thay toàn bộ một khung `draft` bằng gói mới, cùng luật. Khung
   không còn `draft` → `409 curriculum_not_draft`: muốn sửa khung đang dùng thì tạo một khung mới với mã mới.

Phản hồi của `POST` và `PUT`: `201` (`200` với `PUT`) với `{"curriculum_code": "...", "status": "draft"}`.

### 6.15 `POST /v2/admin/curricula/{curriculum_code}/activate`, `.../retire`

Body `{}`. `200` với `{"curriculum_code": "...", "status": "active"}` hoặc `"retired"`.

| Thao tác | Từ | Sang | Ghi chú |
| --- | --- | --- | --- |
| `activate` | `draft` | `active` | Kiểm tra lại gói theo mục 6.14, quy định 4 |
| `retire` | `active` | `retired` | Sinh viên đang dùng khung vẫn đọc và lưu được; sinh viên mới không chọn được |

`activate` một khung không ở `draft` → `409 curriculum_not_draft`. `retire` một khung không ở `active` →
`409 curriculum_not_active`.

---

### 6.16 `POST /v2/me/chat/messages` — chat giải thích chỉ đọc

Bổ sung từ hợp đồng 2.1.0. Cần phiên và kiểm CSRF như §2.2. Không ghi bảng điểm, kế hoạch hoặc hội thoại.
Client gửi câu hỏi và lựa chọn, không gửi định danh tài khoản hay bảng điểm để thay nguồn server.

```json
{"question": "GPA hiện tại của tôi?", "context": "progress", "allow_model": false}
```

| Trường | Quy định |
| --- | --- |
| `question` | Chuỗi sau bỏ khoảng trắng hai đầu, dài 1–1.000 ký tự |
| `context` | `recommendations` (mặc định), `progress`, `plan` |
| `course_code` | Tùy chọn, 1–32 ký tự, phải thuộc khung của tài khoản; mã chọn sai trả 422 ở `course_code` |
| `semester` | Tùy chọn, số nguyên 1–12; với nguồn kế hoạch, thiếu thì đọc kỳ kế tiếp |
| `min_credits`, `max_credits` | Như khoảng tín chỉ gợi ý v1; tối thiểu mặc định 10, tối đa mặc định của tầng xếp hạng. Giới hạn phải phù hợp khung. Dùng để giải thích đúng khoảng tín chỉ đang xem |
| `allow_model` | Boolean thật, mặc định `false`. Chỉ khi người dùng chọn cho phép và server đã bật/cấu hình mô hình mới được gửi bằng chứng tới nhà cung cấp |

Khóa lạ (kể cả `user_id`, `results`, `history`) trả `422 validation_error`. Không nhận yêu cầu giả vai trò
system hoặc đường dẫn nguồn do client tự tạo. Giữ các mã `unauthenticated`, `forbidden`, `profile_required`,
`plan_not_found` theo nghĩa cũ.

`200`, ví dụ minh họa, số liệu thực tế phụ thuộc bảng điểm:

```json
{
  "answer": "Dưới đây là dữ liệu gốc dùng để trả lời câu hỏi của bạn.",
  "mode": "fallback",
  "evidence": [{"id": "E1", "source": "/v2/me/progress", "path": "gpa", "text": "GPA hiện tại: 1.84."}],
  "choices": [],
  "data_at": "2026-12-09T03:00:00Z"
}
```

| Trường | Ý nghĩa |
| --- | --- |
| `answer` | Văn bản thuần; client không thực thi HTML hay tải ảnh/link từ nội dung này |
| `mode` | `fallback`: lời gốc; `paraphrase`: mô hình diễn đạt; `clarification`: cần làm rõ; `out_of_scope`: ngoài phạm vi; `read_only`: hướng dẫn dùng thao tác giao diện thay vì ghi qua chat |
| `evidence` | Tối đa 8 bằng chứng do server dựng: mã trong lượt hỏi, nguồn, đường dẫn trường, `text`; `course_code` có khi liên quan đến một môn |
| `choices` | Các mã môn cần người dùng phân biệt khi câu hỏi mơ hồ |
| `data_at` | Thời điểm server bắt đầu lấy dữ liệu cho lượt hỏi, ISO 8601 có múi giờ |
| `notice` | Tùy chọn; giải thích vì sao dùng dự phòng, không chứa lỗi nội bộ hoặc khóa dịch vụ |

Quy định:

1. Server lấy bảng điểm/kế hoạch từ chủ phiên, trong snapshot đọc nhất quán. Câu trả lời dùng chung hàm
   nghiệp vụ với v1/v2; không để mô hình tính GPA, tín chỉ, tiên quyết, thứ hạng hoặc `check`.
2. Hỏi một môn: đối chiếu mã/tên trong khung, không phân biệt dấu. Tên trùng/nhiều môn thì hỏi lại. Mã lạ
   trong câu hỏi thì yêu cầu chọn lại; không đoán mã môn. Chỉ nguồn và bằng chứng server xác định được đưa
   vào phản hồi. Trường nguồn là nhãn truy vết theo hợp đồng, không khẳng định mọi route nguồn đã có trên
   môi trường chưa hoàn tất API-7.
3. Yêu cầu ghi như bỏ/thêm môn, đổi điểm/khung được hướng dẫn sang giao diện; endpoint này không có đường
   thực hiện ghi. Không trả lời nghề nghiệp, dự đoán điểm hoặc khả năng qua môn.
4. `allow_model = false`: không gọi dịch vụ mô hình. Khi bật, chỉ gửi bằng chứng đã chọn; không gửi nguyên
   câu hỏi, email, cookie, mật khẩu hoặc toàn bộ bảng điểm. Nhà cung cấp thử nghiệm là OpenAI, khóa ở server;
   mặc định cấu hình AI tắt. `store=false` không phải cam kết nhà cung cấp không lưu bất kỳ dữ liệu vận hành.
5. Một lần gọi mô hình mỗi lượt, không retry/agent loop, tối đa 800 token đầu ra, 6.000 ký tự bằng chứng,
   timeout đọc 15 giây/kết nối 5 giây, tối đa 64.000 byte phản hồi. Sai schema/nguồn, URL/HTML, mã môn hay
   số liệu mới, thiếu cấu hình, hết ngân sách hoặc lỗi dịch vụ thì dùng lời gốc. Kiểm cấu trúc không bảo đảm
   mọi câu diễn đạt đúng ngữ nghĩa; vẫn cần bộ đánh giá với mô hình thật trước phát hành.
6. Prototype giới hạn 6 yêu cầu/phút và 100 yêu cầu/ngày mỗi tài khoản; tối đa 1.000 lượt được dành ngân sách
   AI/ngày cho cả tiến trình. Hạn mức AI bị hết thì vẫn dùng lời gốc, không chi thêm. Các bộ đếm chỉ ở một
   tiến trình và đặt lại khi restart; không được coi là quota production dùng chung nhiều worker. Phải bổ
   sung quota chia sẻ/bền vững và giới hạn ngân sách nhà cung cấp trước khi bật AI production.
7. Không lưu hội thoại vào database; web chỉ giữ tối đa 12 lượt trong bộ nhớ trang. Log không ghi nội dung
   câu hỏi/bằng chứng/câu trả lời. Chính sách dữ liệu và nhà cung cấp cần được duyệt trước khi bật AI thật.

Xem kiến trúc, phần triển khai thử và các cổng nghiệm thu ở [chatbot.md](chatbot.md).

## 7. Bất biến

Bất biến của v1 vẫn áp cho `/v1`. Thêm cho `/v2`:

| Bất biến | Cách kiểm |
| --- | --- |
| Bảng điểm đã lưu tính như §6.10 v1 | Với 4 bảng điểm mẫu của `test/fixtures/transcripts/`: lưu qua mục 6.8, đọc mục 6.9, so mọi trường chung với phản hồi §6.10 v1 cùng body |
| Gợi ý từ bảng điểm đã lưu như §6.11 v1 | Cùng cách, so mục 6.10 với §6.11 v1 |
| Không đọc được dữ liệu người khác | Hai tài khoản A, B: mọi endpoint `/v2/me/*` của A không bao giờ trả dữ liệu của B; `undo_token` của B gửi từ A nhận `undo_unavailable` |
| Xóa tài khoản xóa sạch | Sau `DELETE /v2/me`, mọi bảng người dùng (data-model.md mục 3) không còn dòng nào của tài khoản đó, kể cả `login_attempts` của email đó |
| Đổi khung xóa kế hoạch | Sau khi `PUT /v2/me/profile` đổi sang khung khác, `GET /v2/me/plans` trả `{"plans": []}`; `semesters_completed` không đổi |
| Mật khẩu không lộ | Không phản hồi và không dòng log nào chứa mật khẩu, cookie hay bảng điểm |
| Phiên bản kế hoạch tăng dần | Mỗi lần lưu, `remove`, `undo` tăng `version` đúng 1 |
| Mỗi lần bỏ môn hoàn tác một lần | `undo` lần hai cùng token → `undo_unavailable`, `reason = consumed` |
| Chỉ admin ghi dữ liệu tham chiếu | Mọi `/v2/admin/*` gọi bằng tài khoản `student` → `403 forbidden` |
| Lỗi đúng định dạng | Như v1: mọi phản hồi từ 400 trở lên khớp định dạng mục 5 v1 |

## 8. Dữ liệu

Bảng mới ở `schema_version = 4.0.0`, mô tả đầy đủ ở `data-model.md` mục 3, "Tài khoản và dữ liệu người dùng":
`users`, `sessions`, `login_attempts`, `student_profiles`, `transcript_results`, `study_plans`,
`study_plan_versions`, `plan_undo_snapshots`.

`schema_version = 4.1.0` (migration 0003): `transcript_results.score` đổi từ `numeric(4,2)` sang `double precision`
để giữ đúng điểm mà §6.10 v1 nhận, không làm tròn. Hình dạng JSON không đổi.

Các bảng này tham chiếu khung và học phần bằng **mã tự nhiên** (`curriculum_code`, `course_code`), không bằng khóa
số, vì khóa số đổi mỗi lần nạp lại dữ liệu tham chiếu. Nạp lại dữ liệu tham chiếu không bao giờ xóa hay đổi bảng
người dùng; lược đồ đổi qua migration (Alembic).

## 9. Ngoài phạm vi v2

- Xác minh email, quên mật khẩu qua email, đăng nhập bằng tài khoản của trường.
- Trường khác ngoài `HUS`.
- Đăng ký học phần thật, xếp lịch học.
- Lưu lịch sử gợi ý; các bảng `recommendation_*` vẫn chưa ghi.
- Sở thích tự khai cho tài khoản (tiêu chí `interest` vẫn vắng mặt như §6.11 v1, quy định 10).

## 10. Quản lý thay đổi

Như mục 9 của v1: `docs/api/openapi.json` sinh từ code, chứa cả `/v1` lẫn `/v2`, CI so với bản đã commit. Sau khi
tài liệu này merge, hình dạng JSON không đổi nữa; thay đổi thêm vào ghi ở đây và tăng phiên bản phụ.

| Phiên bản | Issue | Thêm |
| --- | --- | --- |
| 2.0.0 | #61 | Bản đầu |
| 2.1.0 | #78 (`CONTRACT-3`) | `429 too_many_attempts` cho mục 6.5–6.6 (mục 2.3); gói CTĐT có `faculty_code`, `topic_code`, các trường tùy chọn, và luật tiên quyết, mã trùng viết rõ (mục 6.14); lược đồ 4.1.0 (mục 8). Cùng lúc, hợp đồng v1 lên 1.2.0 |
