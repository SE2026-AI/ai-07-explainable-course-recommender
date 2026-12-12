# Hợp đồng API AI-07 — v1

| | |
| --- | --- |
| Phiên bản hợp đồng | 1.2.0 |
| Cập nhật | 2026-12-11 |
| Lược đồ dữ liệu áp dụng | `schema_version = 4.1.0` |

Tài liệu đặc tả giao diện HTTP mà backend cung cấp và các ứng dụng web, di động sử dụng. Backend và
client triển khai độc lập theo tài liệu này.

Các ví dụ dùng dữ liệu của sinh viên `HUS/T03` trong `test/fixtures/students/`.

---

## 1. Nguyên tắc

1. **Phiên bản nằm trong đường dẫn.** Mọi endpoint dưới `/v1`. Trong v1 chỉ được thêm endpoint, thêm
   trường tùy chọn, thêm giá trị enum. Đổi tên, đổi kiểu, bỏ trường hoặc đổi ý nghĩa một trường là thay
   đổi phá vỡ và PHẢI mở `/v2`.
2. **Chỉ dùng mã tự nhiên.** Địa chỉ và JSON dùng `university_code`, `curriculum_code`, `course_code`,
   `student_code`, `term_code`, `block_code`. Khóa chính kiểu số của các bảng là chi tiết nội bộ, thay đổi
   mỗi lần nạp lại dữ liệu, nên KHÔNG ĐƯỢC xuất hiện trong phản hồi.
3. **Mọi tài nguyên của một trường nằm dưới mã trường đó.** Sinh viên, khung chương trình đào tạo,
   học phần và lịch học kỳ đều thuộc về một trường, nên đường dẫn PHẢI có dạng
   `/v1/universities/{university_code}/…`. Riêng với sinh viên, mã sinh viên chỉ duy nhất trong phạm vi
   một trường, nên cặp mã trường + mã sinh viên là bắt buộc để định danh. Mã khung hiện duy nhất toàn hệ
   thống, nhưng vẫn nằm dưới mã trường để các tài nguyên của cùng một trường gom về một nhánh; truy cập
   một mã khung không thuộc trường trong đường dẫn trả về `curriculum_not_found`.
4. **Tên trường JSON là `snake_case` tiếng Anh**, trùng tên cột trong lược đồ PostgreSQL. Tiếng Việt chỉ
   nằm trong các trường dành cho người đọc: `*_name`, `text`, `message`, `note`, `description`.
5. **Không phân trang.** Mỗi endpoint trả về trọn tập kết quả của phạm vi nó mô tả: một khung, một
   sinh viên, hoặc một trường. Client không cần xử lý con trỏ phân trang. Nếu về sau có khung lớn tới mức
   cần chia trang, `limit` và `offset` sẽ được thêm dưới dạng tham số tùy chọn.
6. **v1 chỉ đọc.** Không endpoint nào thay đổi dữ liệu sinh viên. Các endpoint nhận giả định trong body
   tính toán trên bản sao trong bộ nhớ của tiến trình xử lý request. Bảng điểm sinh viên tự nhập (mục 6.10,
   6.11) cũng vậy: chỉ tồn tại trong request, không được ghi vào cơ sở dữ liệu.
7. **Tất định.** Cùng tham số PHẢI cho cùng phản hồi, byte-for-byte. Không dùng thời gian hệ thống, không
   dùng số ngẫu nhiên; thứ tự sắp xếp của mọi danh sách được quy định rõ.
8. **Một câu tiếng Việt luôn đi kèm dữ liệu sinh ra nó.** Mỗi trường `text` đều có `code` và `data` cạnh
   nó, đủ để client dựng câu theo cách riêng.

---

## 2. Xác thực và điều kiện sử dụng

v1 không có xác thực, phân quyền hay giới hạn tần suất.

Dữ liệu trong hệ thống là dữ liệu giả lập (`students.is_synthetic = true`). API này KHÔNG ĐƯỢC triển khai
trên dữ liệu sinh viên thật. Việc bổ sung xác thực là thay đổi phá vỡ vì client phải gửi thêm thông tin,
nên sẽ đi cùng `/v2`.

Từ 1.2.0, `/v1` chạy cùng `/v2` trên máy chủ production, nhưng production chỉ nạp dữ liệu tham chiếu
(`data/seed`), không nạp sinh viên giả lập hay trường demo (`is_demo = true`). Vì vậy trên production, mọi
endpoint có `{student_code}` (mục 6.4–6.7) trả `404 student_not_found` với bất kỳ mã sinh viên nào. Client
dùng production phải dùng mục 6.10–6.12 (bảng điểm tự nhập) hoặc `/v2`. Môi trường phát triển và kiểm thử vẫn
nạp sinh viên giả lập như trước.

Mục 6.10 và 6.11 nhận bảng điểm do chính sinh viên nhập trong body, không cần mã sinh viên. Bảng điểm đó
chỉ dùng để tính phản hồi của chính request: server KHÔNG ĐƯỢC lưu nó, ghi nó ra log, hay đưa nó vào bất kỳ
bảng nào của cơ sở dữ liệu.

---

## 3. Quy ước chung

### 3.1 Học kỳ

Học kỳ là đơn vị của sản phẩm: câu hỏi hệ thống trả lời là "học kỳ tới nên học gì", và trần tín chỉ cũng
là trần của một học kỳ. Mọi endpoint phụ thuộc vào kết quả học tập đều nhận tham số `term`; client không
gửi thì hệ thống dùng `app_settings.target_term_code`.

`term` quyết định bốn thứ:

1. **Mốc thời gian để xét "đã đạt".** Điều kiện tiên quyết, môn đang nợ và lần học gần nhất của một học
   phần đều tính trên các học kỳ **trước** `term`. Không có mốc này thì không có khái niệm trước – sau,
   nên không xét được tiên quyết.
2. **Vị trí của sinh viên trong lộ trình của khung.** `target_semester` suy ra từ `term` và `cohort_year`;
   đối chiếu nó với `recommended_semester` mới biết một học phần đang đúng kỳ hay đã trễ, là một trong các
   tiêu chí xếp hạng ở mục 4.4.
3. **Xem lại quá khứ và dự tính tương lai.** Cố vấn học tập cần xem tình hình của sinh viên ở một học kỳ
   đã qua; sinh viên cần thử gợi ý cho học kỳ sau nữa. Cùng một sinh viên, hai giá trị `term` cho hai câu
   trả lời khác nhau và cả hai đều đúng.
4. **Tính tất định và khả năng đo.** Nếu hệ thống tự suy "học kỳ hiện tại" theo đồng hồ máy chủ, cùng một
   request sẽ đổi kết quả khi lịch sang kỳ mới, và không đối chiếu được với dữ liệu đăng ký thực tế của
   một học kỳ cụ thể. Tham số tường minh, mặc định lấy từ dữ liệu, giữ cho phản hồi lặp lại được và đo được.

Mỗi trường có lịch học kỳ riêng, nên mã học kỳ PHẢI được tra trong lịch của trường mà tài nguyên thuộc về;
một mã hợp lệ với trường này có thể không tồn tại ở trường khác.

v1 chưa mô hình hóa việc học phần nào được mở ở học kỳ nào, nên `term` không lọc theo khả năng mở lớp.

Hai endpoint của bảng điểm tự nhập (mục 6.10, 6.11) không nhận `term`: sinh viên khai số kỳ đã học
(`semesters_completed`), mỗi lần học ghi kỳ thứ mấy (`semester`, đếm từ 1), và `target_semester` là
`semesters_completed + 1`. Mọi kết quả trong bảng điểm đều được xem là thuộc các kỳ trước kỳ cần gợi ý.

### 3.2 Kiểu và độ chính xác

| Dữ liệu | Kiểu JSON | Ghi chú |
| --- | --- | --- |
| Tín chỉ | integer | |
| Điểm môn (`score`) | number | Thang điểm của khung, xem `max_score` |
| Điểm trung bình (`gpa`) | number hoặc null | Thang 4, làm tròn 2 chữ số; `null` khi chưa có điểm nào |
| Điểm xếp hạng (`score`, `contribution`) | number | Làm tròn 4 chữ số |
| Mã học kỳ | string | Không phải số, giữ nguyên dạng `"20261"` |
| Trường không áp dụng | vắng mặt | KHÔNG ĐƯỢC trả về `null` cho trường vô nghĩa với ngữ cảnh |

### 3.3 Sắp xếp

| Danh sách | Thứ tự |
| --- | --- |
| Học phần của khung | `sort_no` tăng dần |
| Khối kiến thức | `sort_order` tăng dần |
| Trạng thái học phần | `course_code` tăng dần |
| Học phần không gợi ý được (`not_eligible`) | `course_code` tăng dần, như trạng thái học phần |
| Gợi ý (`items`) | `score` giảm dần, rồi `recommended_semester` tăng, rồi `course_code` tăng |
| Học phần học được mà không được xếp (`not_selected`) | Như `items`: thứ tự xếp hạng |
| Cảnh báo (`warnings`) | Cảnh báo của bảng điểm theo thứ tự `results`, rồi `below_min_credits` |
| Vi phạm kế hoạch (`violations`) | Vị trí của học phần trong `course_codes`, rồi `code` tăng; `credit_below_minimum` đứng cuối |
| Lý do (`reasons`) | `contribution` giảm dần, rồi `code` tăng |
| Học kỳ | `code` tăng dần |
| Nút của sơ đồ tiên quyết (`nodes`) | `sort_no` tăng dần, như học phần của khung |
| Cạnh của sơ đồ tiên quyết (`edges`) | `course_code` tăng, rồi `group_no` tăng, rồi `required_course_code` tăng |

---

## 4. Từ vựng

### 4.1 Trạng thái một học phần đối với một sinh viên

| `status` | Nghĩa | Có thể được gợi ý |
| --- | --- | --- |
| `passed` | Đã đạt, gồm cả trường hợp được miễn; luôn giữ trạng thái này dù quy tắc khác cũng áp dụng | Không |
| `block_complete` | Môn tự chọn chưa đạt thuộc khối đã tích lũy đủ tín chỉ yêu cầu từ các môn đã đạt trong chính khối đó | Không |
| `missing_prerequisite` | Chưa thỏa ít nhất một nhóm điều kiện tiên quyết | Không |
| `retake` | Đã học, chưa đạt, chưa học lại thành công; chỉ áp dụng khi không có trạng thái ưu tiên cao hơn | Có |
| `eligible` | Chưa học, thỏa mọi nhóm điều kiện tiên quyết và khối tự chọn (nếu có) chưa đủ tín chỉ yêu cầu | Có |

Mỗi học phần của khung có đúng một trạng thái. Tập giá trị này trùng cột `expected_status` trong
`test/fixtures/students/expected_course_status.csv`.

Nếu nhiều quy tắc cùng áp dụng, chọn đúng một trạng thái theo thứ tự ưu tiên:
`passed` > `block_complete` > `missing_prerequisite` > `retake` > `eligible`.
Tín chỉ hoàn thành khối tự chọn chỉ tính tín chỉ của học phần trong khối đó mà sinh viên đã đạt
(bao gồm học phần được miễn). Môn trượt, đang nợ hoặc chỉ đủ điều kiện không được tính. Khi đã đủ
`required_credits`, các học phần còn lại trong khối được gán `block_complete`; học phần đã đạt vẫn là
`passed`. Quy tắc này không áp dụng cho môn ngoài khối tự chọn.

Lược đồ dữ liệu còn hai trạng thái kết quả là `withdrawn` và `in_progress`. Khi dữ liệu có kết quả ở
hai trạng thái này, tập giá trị trên được mở rộng thêm, dưới dạng giá trị enum mới.

### 4.2 Điều kiện tiên quyết

`prerequisite_groups` có kiểu `list[list[string]]`. **Các nhóm nối với nhau bằng VÀ; các mã trong cùng một
nhóm nối với nhau bằng HOẶC.**

```
[["MAT2400"], ["MAT3533"]]      cần MAT2400  VÀ  MAT3533
[["CS101", "MAT2505"]]          cần CS101  HOẶC  MAT2505
```

Một nhóm chỉ có một thành viên là điều kiện bắt buộc. Một học phần có thể có nhiều nhóm, và danh sách
rỗng nghĩa là học phần không có điều kiện tiên quyết.

Client KHÔNG ĐƯỢC làm phẳng cấu trúc hai tầng này thành một danh sách mã, vì làm vậy biến HOẶC thành VÀ.
Một nhóm được thỏa khi ít nhất một mã trong nhóm nằm trong tập môn đã đạt; mọi nhóm đều phải được thỏa.
Danh sách nhóm rỗng luôn được xem là đủ điều kiện.

Điều kiện tiên quyết được xét trên **môn đã đạt ở các học kỳ trước**. Môn đang học hoặc đang nằm trong
cùng một kế hoạch học kỳ không tính là đã đạt. Lược đồ có `requirement_type = corequisite` cho trường hợp
học song hành; v1 chưa xử lý giá trị này.

### 4.3 Mã học phần tiên quyết không thuộc chương trình đào tạo

Văn bản CTĐT có thể dẫn điều kiện tiên quyết bằng mã học phần không nằm trong danh mục học phần của
trường, chẳng hạn mã thuộc một chương trình đào tạo trước đó. Tầng dữ liệu lưu nguyên văn các mã này và
lọc chúng khỏi kết quả truy vấn.

API không trả về các mã này ở bất kỳ endpoint nào. Thông tin về chúng nằm ở `GET /v1/data-issues`.

### 4.4 Mã lý do xếp hạng

| `code` | Nghĩa | Trường trong `data` |
| --- | --- | --- |
| `outstanding_retake` | Môn đang nợ | `term_code`, `score`, `attempt_no`; với bảng điểm tự nhập là `semester`, `score` |
| `overdue` | Trễ so với kỳ dự kiến của khung | `recommended_semester`, `target_semester`, `semesters_late` |
| `on_time` | Đúng kỳ dự kiến của khung | `recommended_semester`, `target_semester` |
| `unlocks` | Đạt môn này mở khóa các môn khác | `count`, `course_codes` |
| `strong_topic` | Thuộc chủ đề sinh viên đang học tốt | `topic_code`, `topic_name`, `average_score`, `course_codes` |
| `interest` | Thuộc chủ đề sinh viên tự khai | `topic_code`, `topic_name`, `weight` |

`on_time` và `overdue` loại trừ nhau: một học phần nhận nhiều nhất một trong hai.

Một lý do chỉ xuất hiện khi nó thực sự góp điểm. Tiêu chí không áp dụng thì vắng mặt khỏi `reasons`,
KHÔNG ĐƯỢC trả về với `contribution = 0`.

`strong_topic` tính từ điểm các môn sinh viên đã học, `interest` lấy từ `student_interests`. Kết quả học
tập là tín hiệu chính, khai báo sở thích là tín hiệu phụ; trọng số mặc định phản ánh thứ tự này.

Công thức tính `contribution` của từng tiêu chí thuộc tầng xếp hạng, hợp đồng này không quy định; đặc tả
nằm ở `docs/architecture/ranking.md`. Đổi công thức thì tăng `algorithm_version` (mục 6.1).

### 4.5 Mã vi phạm kế hoạch học kỳ

| `code` | Nghĩa |
| --- | --- |
| `credit_limit_exceeded` | Tổng tín chỉ vượt `max_credits_per_term` của khung; ở mục 6.12 là vượt `max_credits` sinh viên đặt |
| `credit_below_minimum` | Tổng tín chỉ thấp hơn mức sàn của mục 6.12. Chỉ có ở mục 6.12 |
| `missing_prerequisite` | Môn chưa đủ điều kiện tiên quyết |
| `already_passed` | Môn sinh viên đã đạt |
| `block_limit_exceeded` | Vượt số tín chỉ cần chọn của một khối tự chọn |
| `duplicate_course` | Một mã môn xuất hiện nhiều lần |
| `not_in_curriculum` | Mã môn không thuộc khung của sinh viên |

### 4.6 Lý do một học phần học được mà không được xếp

Chỉ có ở mục 6.11. Mỗi học phần `retake` hoặc `eligible` không vào `items` có đúng một lý do, xét theo thứ
tự trong bảng.

| `reason` | Nghĩa | Trường trong `data` |
| --- | --- | --- |
| `skipped` | Sinh viên chọn chưa học ở kỳ này (`skip`) | rỗng |
| `block_full` | Thêm môn này thì khối tự chọn không còn hoàn thành đúng `required_credits`, tính cả môn đã đạt và môn xếp trên | `block_code`, `block_name`, `required_credits`, `taken_credits`, `credits` |
| `credit_budget` | Thêm môn này thì tổng tín chỉ vượt `max_credits` | `credits`, `total_credits`, `max_credits` |

`taken_credits` và `total_credits` là số sau khi đã xếp xong. Tín chỉ chỉ tăng dần trong lúc xếp, nên môn
không vừa lúc được xét thì cũng không vừa với danh sách cuối cùng.

### 4.7 Mã cảnh báo

Cảnh báo không chặn phản hồi; nó báo điều sinh viên nên kiểm lại. Mỗi cảnh báo có `code`, `text`, `data`,
và `course_code` khi gắn với một môn.

| `code` | Nghĩa | Trường trong `data` |
| --- | --- | --- |
| `below_min_credits` | Tổng tín chỉ đã xếp thấp hơn mức sàn: `min_credits`, hoặc số tín chỉ còn thiếu để tốt nghiệp khi số đó nhỏ hơn (mục 6.11, quy định 4). `cause` cho biết vì sao: `skipped` (sinh viên đã chọn chưa học một số môn), `limits` (không môn còn lại nào vừa với `max_credits` và luật khối tự chọn), `no_more_courses` (kỳ này không còn môn nào học được) | `min_credits`, `total_credits`, `cause`; `credits_to_graduate` khi nhỏ hơn `min_credits`; `skipped_courses`, `skipped_credits` khi `cause = skipped` |
| `prerequisite_not_in_transcript` | Bảng điểm ghi đã đạt một môn nhưng chưa đạt môn nào của một nhóm tiên quyết của nó | `missing_prerequisites` |
| `studied_before_prerequisite` | Một môn ghi học ở kỳ sớm hơn hoặc cùng kỳ với môn tiên quyết đã đạt của nó | `semester`, `prerequisite_code`, `prerequisite_semester` |

Hai mã sau chỉ do bảng điểm tự nhập sinh ra (mục 6.10, 6.11, 6.12); `below_min_credits` chỉ có ở mục 6.11.
Mục 6.12 báo thiếu tín chỉ bằng vi phạm `credit_below_minimum` của mục 4.5, không phải cảnh báo.

---

## 5. Lỗi

Mọi phản hồi mã trạng thái từ 400 trở lên PHẢI có dạng:

```json
{
  "error": {
    "code": "student_not_found",
    "message": "Không tìm thấy sinh viên T99 của trường HUS.",
    "details": {"university_code": "HUS", "student_code": "T99"}
  }
}
```

`code` dành cho máy, `message` dành cho người đọc, `details` là object chứa dữ liệu của lỗi, có thể rỗng.
Yêu cầu này áp dụng cả cho lỗi do tầng validate của web framework sinh ra.

| HTTP | `code` | Trường hợp |
| --- | --- | --- |
| 404 | `university_not_found` | Mã trường không tồn tại |
| 404 | `student_not_found` | Mã sinh viên không tồn tại trong trường đó |
| 404 | `curriculum_not_found` | Mã khung không tồn tại |
| 404 | `course_not_found` | Mã học phần không tồn tại |
| 404 | `term_not_found` | Mã học kỳ không có trong lịch của trường đó |
| 404 | `route_not_found` | Đường dẫn không tồn tại; `details.path` là đường dẫn đã gọi |
| 405 | `method_not_allowed` | Đường dẫn có thật nhưng không nhận phương thức đó; `details` có `method` và `path` |
| 409 | `no_primary_program` | Sinh viên không có CTĐT chính đang hoạt động |
| 422 | `validation_error` | Tham số hoặc body sai kiểu, ngoài khoảng, chứa khóa lạ; `details.fields` liệt kê từng lỗi |
| 500 | `internal_error` | Lỗi không lường trước; `message` không chứa thông tin nội bộ |
| 503 | `service_unavailable` | Chỉ `GET /v1/health`: cơ sở dữ liệu không kết nối được; `details.database` là `"down"` |
| khác | `http_error` | Lỗi HTTP khác do web framework sinh ra, khi không khớp dòng nào ở trên |

`route_not_found`, `method_not_allowed` và `http_error` phát sinh ở tầng định tuyến, không phải lỗi dữ liệu:
client nhận chúng là do gọi sai đường dẫn hoặc sai phương thức, không phải do dữ liệu của sinh viên.

Với `validation_error`, mỗi khóa của `details.fields` là đường dẫn tới trường sai trong request, viết như
trong JavaScript: `min_credits`, `results[3].score`, `include[0]`, `weights.unlocks`. Client dùng đường dẫn
này để đánh dấu đúng ô nhập. Ở mục 6.10, 6.11 và 6.12, lỗi về kiểu, khóa lạ và khoảng cố định (`semesters_completed`
ngoài `[0, 12]`, `min_credits` dưới 10, `min_credits > max_credits`) do tầng validate của API bắt; lỗi cần tra
khung (mã môn không thuộc khung hoặc lặp, `semester` vượt `semesters_completed`, `score` vượt `max_score`,
`min_credits` hoặc `max_credits` vượt `max_credits_per_term`, `skip`/`include` sai trạng thái) do tầng luật và tầng xếp hạng bắt,
cùng một định dạng.

---

## 6. Endpoint

| Phương thức | Đường dẫn | Mục đích |
| --- | --- | --- |
| GET | `/v1/health` | Kiểm tra dịch vụ còn sống |
| GET | `/v1/meta` | Phiên bản API, lược đồ, thuật toán; học kỳ mặc định |
| GET | `/v1/universities` | Danh sách trường |
| GET | `/v1/universities/{uni}/terms` | Lịch học kỳ của một trường |
| GET | `/v1/universities/{uni}/curricula` | Danh sách khung CTĐT của một trường |
| GET | `/v1/universities/{uni}/curricula/{curriculum_code}` | Thông tin khung và cây khối kiến thức |
| GET | `/v1/universities/{uni}/curricula/{curriculum_code}/courses` | Học phần của khung |
| GET | `/v1/universities/{uni}/curricula/{curriculum_code}/prerequisite-graph` | Sơ đồ tiên quyết |
| GET | `/v1/universities/{uni}/students/{student_code}/profile` | Tiến độ học tập |
| GET | `/v1/universities/{uni}/students/{student_code}/course-status` | Trạng thái mọi học phần của khung |
| GET | `/v1/universities/{uni}/students/{student_code}/recommendations` | Gợi ý, trọng số mặc định |
| POST | `/v1/universities/{uni}/students/{student_code}/recommendations` | Gợi ý, trọng số tùy chọn và giả định what-if |
| POST | `/v1/universities/{uni}/students/{student_code}/plan-check` | Kiểm tra kế hoạch học kỳ do người dùng chọn |
| POST | `/v1/universities/{uni}/curricula/{curriculum_code}/transcript` | Tiến độ và trạng thái học phần từ bảng điểm tự nhập |
| POST | `/v1/universities/{uni}/curricula/{curriculum_code}/recommendations` | Gợi ý theo khoảng tín chỉ từ bảng điểm tự nhập |
| POST | `/v1/universities/{uni}/curricula/{curriculum_code}/plan-check` | Kiểm tra kế hoạch học kỳ từ bảng điểm tự nhập |
| GET | `/v1/data-issues` | Các chỗ văn bản gốc mâu thuẫn hoặc thiếu |

**Trạng thái khung** (từ 1.2.0). Một khung có một trong ba trạng thái `draft`, `active`, `retired` (hợp đồng
v2 mục 6.14–6.15):

- Khung `draft` là khung admin đang nhập, chưa dò xong. Nó **không xuất hiện ở bất kỳ endpoint v1 nào**: không
  có trong danh sách khung (mục 6.13) hay `curriculum_codes` của `/v1/meta` (mục 6.1). Mọi đường dẫn chứa mã
  một khung `draft` trả `404 curriculum_not_found`, đúng như mã khung không tồn tại, để client không phân biệt
  được hai trường hợp.
- Khung `active` và `retired` đọc được như nhau; `status` cho biết khung nào đã ngừng tuyển sinh mới.

### 6.1 `GET /v1/meta`

```json
{
  "api_version": "1.0.0",
  "schema_version": "4.0.0",
  "algorithm": "rule_based_weighted",
  "algorithm_version": "1.1.1",
  "default_term": "20261",
  "curriculum_codes": ["HUS-7460108-2022", "HUS-7480113QTD-2022"]
}
```

`algorithm_version` tăng mỗi khi cách tính điểm hoặc cách dựng lời giải thích thay đổi. Client NÊN hiển
thị giá trị này ở đâu đó trong giao diện để truy được nguyên nhân khi kết quả gợi ý thay đổi.

`curriculum_codes` chỉ gồm khung `active` và `retired`, sắp theo mã; không bao giờ có khung `draft` (mục 6).
`schema_version` là phiên bản lược đồ của database đang chạy (bảng đầu tài liệu); ví dụ trên giữ giá trị lúc
viết.

### 6.2 `GET /v1/universities/{uni}/curricula/{curriculum_code}`

```json
{
  "curriculum_code": "HUS-7480113QTD-2022",
  "university_code": "HUS",
  "major_code": "7480113QTD",
  "major_name": "Khoa học máy tính và thông tin",
  "name": "Chương trình chuẩn",
  "program_type": "standard",
  "effective_from_cohort": 2022,
  "effective_to_cohort": null,
  "total_credits": 129,
  "standard_semesters": 8,
  "max_credits_per_term": 40,
  "pass_score": 4.0,
  "max_score": 10.0,
  "status": "active",
  "blocks": [
    {
      "block_code": "I", "block_name": "Khối kiến thức chung", "parent_block_code": null,
      "selection_rule": "container", "required_credits": 21, "counts_toward_total": true,
      "note": "Chưa tính GDTC, GDQP-AN và Kỹ năng bổ trợ"
    },
    {
      "block_code": "I.2", "block_name": "Ngoại ngữ B1", "parent_block_code": "I",
      "selection_rule": "choose_credits", "required_credits": 5, "counts_toward_total": true,
      "note": "Chọn 1 trong 7 ngoại ngữ"
    }
  ]
}
```

`blocks` là một cây, trả về dạng phẳng kèm `parent_block_code`.

`selection_rule` nhận ba giá trị: `all` (học hết các môn trong khối), `choose_credits` (chọn **đúng**
`required_credits`, không thiếu và không vượt), `container` (khối cha, chỉ dùng để nhóm, không chứa học
phần trực tiếp).

Với `choose_credits`, `required_credits` là số tín chỉ phải chọn, không phải mức tối thiểu: văn bản ghi
"Chọn 5 trong 13 tín chỉ", và dữ liệu bảo đảm mỗi khối luôn có tổ hợp học phần cộng **đúng bằng** số này.
Vì vậy một lựa chọn chưa vượt nhưng không còn đường hoàn thành đúng số tín chỉ cũng là lựa chọn sai: khối
cần 5 tín chỉ gồm môn 2 và 3 tín chỉ, chọn hai môn 2 tín chỉ thì còn thiếu 1 mà không môn nào đủ nhỏ.

`counts_toward_total = false` nghĩa là khối không tính vào tổng tín chỉ tốt nghiệp. Client PHẢI tôn trọng
cờ này khi tính và hiển thị tiến độ.

`pass_score` và `max_score` thuộc thang điểm của khung, không phải hằng số toàn hệ thống: mỗi trường có
thang điểm riêng. Client KHÔNG ĐƯỢC viết cứng ngưỡng đạt.

`program_type` lấy từ dữ liệu của khung (từ 1.2.0; trước đó luôn là `standard`):

| Giá trị | Loại chương trình |
| --- | --- |
| `standard` | Chương trình chuẩn |
| `high_quality` | Chương trình chất lượng cao |
| `talented` | Chương trình tài năng |
| `advanced` | Chương trình tiên tiến |

Đây là enum mở theo nguyên tắc 1: về sau có thể thêm giá trị, client gặp giá trị lạ thì hiển thị `name`.

### 6.3 `GET /v1/universities/{uni}/curricula/{curriculum_code}/courses`

```json
{
  "curriculum_code": "HUS-7480113QTD-2022",
  "count": 65,
  "courses": [
    {
      "course_code": "MAT2505",
      "course_name": "Lập trình cơ bản",
      "course_name_en": "Introduction to Programming",
      "credits": 3,
      "teaching_language": "vi",
      "block_code": "III",
      "block_name": "Khối kiến thức theo khối ngành",
      "is_required": true,
      "recommended_semester": 2,
      "prerequisite_groups": [["HUS1011"]],
      "primary_topic": "lap_trinh",
      "topics": ["lap_trinh"],
      "skills": ["lap_trinh"]
    }
  ]
}
```

`is_required = true` khi khối chứa môn có `selection_rule = "all"`.

`recommended_semester` là kỳ dự kiến theo lộ trình của khung, đếm từ 1 đến `standard_semesters`.

### 6.4 `GET /v1/universities/{uni}/students/{student_code}/profile`

Tham số: `term`.

```json
{
  "university_code": "HUS",
  "student_code": "T03",
  "full_name": "Sinh viên test HUS T03",
  "curriculum_code": "HUS-7480113QTD-2022",
  "major_code": "7480113QTD",
  "major_name": "Khoa học máy tính và thông tin",
  "cohort_year": 2025,
  "year_of_study": 2,
  "term": "20261",
  "target_semester": 3,
  "credits_earned": 34,
  "credits_outstanding": 3,
  "total_credits": 129,
  "gpa": 2.76,
  "max_credits_per_term": 40,
  "interests": ["phan_mem"],
  "outstanding_courses": ["MAT2505"],
  "blocks": [
    {"block_code": "I.1", "required_credits": 16, "earned_credits": 8, "counts_toward_total": true},
    {"block_code": "I.2", "required_credits": 5, "earned_credits": 5, "counts_toward_total": true},
    {"block_code": "II", "required_credits": 5, "earned_credits": 2, "counts_toward_total": true},
    {"block_code": "IV", "required_credits": 28, "earned_credits": 13, "counts_toward_total": true},
    {"block_code": "V.1", "required_credits": 49, "earned_credits": 6, "counts_toward_total": true}
  ]
}
```

- `target_semester` = `2 × (year_of_study − 1) + term_no`: thứ tự của học kỳ đang xét trong lộ trình của
  khung. Với `T03` ở kỳ `20261`: `2 × 1 + 1 = 3`.
- `credits_earned` và `credits_outstanding` chỉ tính các khối có `counts_toward_total = true`, và chỉ tính
  lần học gần nhất của mỗi môn.
- `gpa` là `null` khi sinh viên chưa có kết quả nào.
- Endpoint này KHÔNG ĐƯỢC trả về thuộc tính nhạy cảm của sinh viên (`student_attributes`: `fairness_group`,
  `gender`). Dữ liệu đó chỉ phục vụ đánh giá công bằng ngoài luồng xử lý API.

### 6.5 `GET /v1/universities/{uni}/students/{student_code}/course-status`

Tham số: `term`.

Trả về một dòng cho mỗi học phần thuộc khung của sinh viên.

```json
{
  "university_code": "HUS",
  "student_code": "T03",
  "curriculum_code": "HUS-7480113QTD-2022",
  "term": "20261",
  "summary": {"passed": 10, "retake": 1, "eligible": 15, "missing_prerequisite": 33, "block_complete": 6},
  "courses": [
    {
      "course_code": "MAT2505", "course_name": "Lập trình cơ bản", "credits": 3,
      "block_code": "III", "status": "retake",
      "last_attempt": {"term_code": "20252", "attempt_no": 1, "score": 3.0, "letter_grade": "F"},
      "text": "Cần học lại Lập trình cơ bản: bạn chưa đạt môn này ở học kỳ 20252 (điểm 3,0)."
    },
    {
      "course_code": "MAT3533", "course_name": "Học máy", "credits": 3,
      "block_code": "V.1", "status": "missing_prerequisite",
      "missing_prerequisites": [["MAT2323"]],
      "text": "Chưa học được Học máy: cần hoàn thành Xác suất - Thống kê (MAT2323) trước."
    },
    {
      "course_code": "FLF1207", "course_name": "Tiếng Nga B1", "credits": 5,
      "block_code": "I.2", "status": "block_complete",
      "block": {"block_code": "I.2", "block_name": "Ngoại ngữ B1", "required_credits": 5, "earned_credits": 5},
      "text": "Không cần học Tiếng Nga B1: khối Ngoại ngữ B1 đã đủ 5/5 tín chỉ."
    },
    {
      "course_code": "MAT2323", "course_name": "Xác suất - Thống kê", "credits": 4,
      "block_code": "IV", "status": "eligible",
      "text": "Học được Xác suất - Thống kê: đã đủ điều kiện tiên quyết."
    },
    {
      "course_code": "PHI1006", "course_name": "Triết học Mác - Lênin", "credits": 3,
      "block_code": "I.1", "status": "passed",
      "last_attempt": {"term_code": "20251", "attempt_no": 1, "score": 7.5, "letter_grade": "B"},
      "text": "Đã đạt Triết học Mác - Lênin (điểm 7,5)."
    }
  ]
}
```

Trường chỉ xuất hiện khi có nghĩa với trạng thái: `missing_prerequisites` với `missing_prerequisite`,
`block` với `block_complete`, `last_attempt` với `passed` và `retake`.

Môn được miễn có `status = "passed"`, `last_attempt.score = null` và `last_attempt.letter_grade = null`.

`summary` cộng lại bằng số học phần của khung.

### 6.6 `GET` và `POST /v1/universities/{uni}/students/{student_code}/recommendations`

Hai phương thức trả về cùng một cấu trúc. `GET` dùng trọng số mặc định và không nhận giả định; `POST`
nhận trọng số tùy chọn và ba loại what-if: giả định kết quả một môn (`assumptions`), chưa muốn học một môn ở
học kỳ này (`skip`), đổi một môn lấy môn khác (`swap`).

Tham số `GET`: `term`, `limit`.

Body `POST`:

```json
{
  "term": "20261",
  "limit": 5,
  "weights": {"outstanding_retake": 3.0, "overdue": 2.0, "on_time": 2.0,
              "unlocks": 1.5, "strong_topic": 1.0, "interest": 0.5},
  "assumptions": [{"course_code": "MAT2505", "status": "passed", "score": 6.0}],
  "skip": ["MAT2503"],
  "swap": [{"course_code": "HIS1056", "replacement": "HUS1024"}]
}
```

| Trường | Quy định |
| --- | --- |
| `limit` | Mặc định 5, tối đa 20. Ngoài khoảng → `validation_error` |
| `weights` | Gửi một phần được, khóa thiếu lấy mặc định. Giá trị `>= 0`. Khóa lạ → `validation_error` |
| `assumptions` | `status` nhận `passed` hoặc `failed`; `score` trong `[0, max_score]` của khung; `course_code` phải thuộc khung |
| `skip` | Mã các học phần sinh viên chưa muốn học ở `term`. Mỗi mã có `status` là `retake` hoặc `eligible` |
| `swap` | Các cặp `{"course_code", "replacement"}`: bỏ `course_code` như `skip` và đưa `replacement` vào `items`. Cả hai mã có `status` là `retake` hoặc `eligible`; số cặp không vượt `limit` |

Bảng trọng số mặc định chính là bảng trong ví dụ trên.

`status` của `skip` và `swap` được xét sau khi áp `assumptions`. Mỗi mã xuất hiện nhiều nhất một lần trong
`skip` và `swap` cộng lại. Mã không thuộc khung, sai `status`, lặp lại hay khóa lạ → `validation_error`.

`assumptions`, `skip` và `swap` được áp lên bản sao dữ liệu trong bộ nhớ và KHÔNG ĐƯỢC ghi vào cơ sở dữ liệu.

Phản hồi, rút gọn còn hai học phần:

```json
{
  "university_code": "HUS",
  "student_code": "T03",
  "curriculum_code": "HUS-7480113QTD-2022",
  "term": "20261",
  "algorithm_version": "1.1.1",
  "what_if": false,
  "weights": {"outstanding_retake": 3.0, "overdue": 2.0, "on_time": 2.0,
              "unlocks": 1.5, "strong_topic": 1.0, "interest": 0.5},
  "candidate_count": 16,
  "items": [
    {
      "rank": 1, "course_code": "MAT2505", "course_name": "Lập trình cơ bản", "credits": 3,
      "block_code": "III", "status": "retake", "score": 5.7083,
      "reasons": [
        {"code": "outstanding_retake", "contribution": 3.0,
         "text": "Bạn chưa đạt môn này ở học kỳ 20252 (điểm 3,0).",
         "data": {"term_code": "20252", "score": 3.0, "attempt_no": 1}},
        {"code": "unlocks", "contribution": 1.5,
         "text": "Đạt môn này sẽ mở khóa 12 học phần khác của chương trình.",
         "data": {"count": 12, "course_codes": ["MAT1202", "MAT3373E", "MAT3505", "MAT3506", "MAT3507",
                  "MAT3514", "MAT3519", "MAT3539", "MAT3550E", "MAT3554E", "MAT3558", "MAT3560"]}},
        {"code": "overdue", "contribution": 1.0,
         "text": "Môn này dự kiến học ở kỳ 2, bạn đang ở kỳ 3.",
         "data": {"recommended_semester": 2, "target_semester": 3, "semesters_late": 1}},
        {"code": "strong_topic", "contribution": 0.2083,
         "text": "Bạn đang học tốt chủ đề Lập trình: điểm trung bình 5,3 trên 2 môn đã học.",
         "data": {"topic_code": "lap_trinh", "topic_name": "Lập trình", "average_score": 5.25,
                  "course_codes": ["HUS1011", "MAT2505"]}}
      ]
    },
    {
      "rank": 2, "course_code": "MAT2323", "course_name": "Xác suất - Thống kê", "credits": 4,
      "block_code": "IV", "status": "eligible", "score": 3.3333,
      "reasons": [
        {"code": "on_time", "contribution": 2.0,
         "text": "Đúng kỳ dự kiến của chương trình (kỳ 3).",
         "data": {"recommended_semester": 3, "target_semester": 3}},
        {"code": "unlocks", "contribution": 0.75,
         "text": "Đạt môn này sẽ mở khóa 5 học phần khác của chương trình.",
         "data": {"count": 5, "course_codes": ["MAT3452", "MAT3453", "MAT3533", "MAT3534", "MAT3535"]}},
        {"code": "strong_topic", "contribution": 0.5833,
         "text": "Bạn đang học tốt chủ đề Toán: điểm trung bình 7,5 trên 4 môn đã học.",
         "data": {"topic_code": "toan", "topic_name": "Toán", "average_score": 7.5,
                  "course_codes": ["MAT2400", "MAT2501", "MAT2502", "MAT3500"]}}
      ]
    }
  ],
  "not_eligible": [
    {
      "course_code": "MAT3533", "course_name": "Học máy", "credits": 3,
      "block_code": "V.1", "status": "missing_prerequisite",
      "missing_prerequisites": [["MAT2323"]],
      "text": "Chưa học được Học máy: cần hoàn thành Xác suất - Thống kê (MAT2323) trước."
    }
  ]
}
```

Quy định của endpoint này:

1. `items` chỉ chứa học phần có `status` là `retake` hoặc `eligible`, nhiều nhất `limit` phần tử.
   Điều kiện tiên quyết và giới hạn của khối tự chọn là ràng buộc cứng: không giá trị trọng số nào có thể
   đưa một học phần vi phạm vào `items`.
2. `score` PHẢI bằng tổng `contribution` của `reasons`, làm tròn 4 chữ số.
3. `rank` bắt đầu từ 1, liên tục, theo thứ tự ở mục 3.3.
4. `candidate_count` là tổng số học phần có thể gợi ý (`retake` + `eligible`), kể cả phần vượt `limit`.
5. `weights` trong phản hồi là bảng trọng số đã dùng, sau khi ghép giá trị client gửi với giá trị mặc định.
6. `what_if` là `true` khi request có `assumptions`, `skip` hoặc `swap` khác rỗng.
7. `not_eligible` liệt kê mọi học phần còn lại của khung — mọi học phần có `status` là `passed`,
   `block_complete` hoặc `missing_prerequisite` — kèm lý do, cùng cấu trúc với `courses` ở mục 6.5. Vì vậy
   `candidate_count` cộng số phần tử của `not_eligible` bằng số học phần của khung.
8. Trạng thái của một học phần trong `not_eligible` PHẢI trùng trạng thái mà `GET .../course-status` trả về
   với cùng `term` và cùng `assumptions`.
9. Học phần trong `skip` và mọi `swap[].course_code` không có trong `items`; chỗ của chúng thuộc về học phần
   xếp kế tiếp. Mọi `swap[].replacement` có trong `items`, ở vị trí theo mục 3.3 như mọi học phần khác. Quy
   định 1 vẫn là ràng buộc cứng: `replacement` làm khối tự chọn không còn hoàn thành đúng số tín chỉ được →
   `validation_error`. `skip` và `swap` không đổi trạng thái học phần, nên `candidate_count` và
   `not_eligible` giữ nguyên.

### 6.7 `POST /v1/universities/{uni}/students/{student_code}/plan-check`

Body:

```json
{"term": "20261", "course_codes": ["MAT2505", "MAT2323", "MAT2503", "PHI1002", "HIS1056", "MAT3533"]}
```

```json
{
  "university_code": "HUS", "student_code": "T03", "term": "20261",
  "total_credits": 17, "max_credits_per_term": 40, "valid": false,
  "violations": [
    {
      "code": "missing_prerequisite", "course_code": "MAT3533",
      "text": "Học máy chưa học được: cần hoàn thành Xác suất - Thống kê (MAT2323) trước.",
      "data": {"missing_prerequisites": [["MAT2323"]]}
    }
  ]
}
```

- `total_credits` cộng tín chỉ của mọi học phần thuộc khung có trong `course_codes`, mỗi mã một lần dù mã lặp lại.
  Học phần thuộc khối có `counts_toward_total = false` (Kỹ năng bổ trợ) cũng được cộng: chúng không tính vào tổng
  tín chỉ tốt nghiệp nhưng vẫn chiếm tín chỉ của học kỳ. Khoảng tín chỉ của mục 6.11 tính đúng như vậy, nên
  `items` của mục 6.11 đưa vào mục 6.12 ra cùng tổng. `total_credits` trong `data` của vi phạm tín chỉ là chính con
  số này.
- `valid` là `true` khi `violations` rỗng.
- Một học phần có thể sinh nhiều vi phạm.
- Theo mục 4.2, học phần khác trong cùng kế hoạch không được tính là đã đạt khi xét tiên quyết. Trong ví
  dụ trên `MAT3533` vẫn vi phạm dù `MAT2323` có mặt trong kế hoạch.

### 6.8 `GET /v1/data-issues`

```json
{
  "count": 7,
  "issues": [
    {
      "source_code": "QD3568_2023",
      "source_title": "Ban hành CTĐT (điều chỉnh) ngành Khoa học máy tính và thông tin",
      "document_number": "3568/QĐ-ĐHKHTN",
      "entity_type": "prerequisite",
      "entity_key": "*",
      "issue_type": "external_course_code",
      "description": "Một số điều kiện tiên quyết dùng mã không thuộc CTĐT (MAT2301, MAT2303, MAT2311, MAT2316, MAT2318, MAT2319, MAT2321, MAT2406); giữ nguyên văn, không liên kết được",
      "status": "open"
    }
  ]
}
```

`status` nhận `open`, `resolved_in_data`, `closed`.

### 6.9 `GET /v1/universities/{uni}/curricula/{curriculum_code}/prerequisite-graph`

Sơ đồ "môn nào mở khóa môn nào" của một khung. Phản hồi rút gọn còn năm học phần:

```json
{
  "curriculum_code": "HUS-7480113QTD-2022",
  "nodes": [
    {"course_code": "MAT2502", "course_name": "Giải tích 2", "credits": 4,
     "block_code": "IV", "recommended_semester": 2},
    {"course_code": "MAT2323", "course_name": "Xác suất - Thống kê", "credits": 4,
     "block_code": "IV", "recommended_semester": 3},
    {"course_code": "MAT3507", "course_name": "Cơ sở dữ liệu", "credits": 4,
     "block_code": "V.1", "recommended_semester": 4},
    {"course_code": "MAT3533", "course_name": "Học máy", "credits": 3,
     "block_code": "V.1", "recommended_semester": 5},
    {"course_code": "MAT3534", "course_name": "Khai phá dữ liệu", "credits": 3,
     "block_code": "V.2.2", "recommended_semester": 7}
  ],
  "edges": [
    {"course_code": "MAT2323", "group_no": 1, "required_course_code": "MAT2502"},
    {"course_code": "MAT3533", "group_no": 1, "required_course_code": "MAT2323"},
    {"course_code": "MAT3534", "group_no": 1, "required_course_code": "MAT3507"},
    {"course_code": "MAT3534", "group_no": 2, "required_course_code": "MAT2323"}
  ]
}
```

- `nodes` gồm **mọi** học phần của khung, kể cả môn không nối với môn nào, để client tô được trạng thái của
  sinh viên lên toàn bộ khung. Các trường của một nút trùng tên và trùng nghĩa với mục 6.3.
- Mỗi cạnh là một dòng của bảng `prerequisites`, tên trường trùng tên cột: `required_course_code` phải đạt
  trước thì mới học được `course_code`. Hướng mở khóa là từ `required_course_code` tới `course_code`.
- `group_no` giữ quan hệ VÀ/HOẶC của mục 4.2: các cạnh cùng `course_code` và **cùng** `group_no` nối với
  nhau bằng HOẶC, các nhóm **khác** `group_no` nối với nhau bằng VÀ. Trong ví dụ, `MAT3534` cần `MAT3507`
  **và** `MAT2323`. Client KHÔNG ĐƯỢC vẽ mọi cạnh như nhau, vì làm vậy biến HOẶC thành VÀ.
- Gom các cạnh theo `course_code` rồi theo `group_no` phải ra đúng `prerequisite_groups` của mục 6.3. Hai
  endpoint đọc cùng một dữ liệu, nên không bao giờ được lệch nhau.
- Mã không thuộc khung không xuất hiện trong `edges` (mục 4.3). Văn bản gốc của `MAT3533` ghi `MAT2406`
  **hoặc** `MAT2323`, nhưng `MAT2406` không thuộc khung, nên chỉ còn một cạnh. Mọi đầu mút của mọi cạnh
  đều có trong `nodes`.
- Số môn mà một học phần mở khóa là số `course_code` khác nhau trong các cạnh có `required_course_code`
  bằng mã đó, trùng `data.count` của lý do `unlocks` (mục 4.4).

### 6.10 `POST /v1/universities/{uni}/curricula/{curriculum_code}/transcript`

Sinh viên tự nhập bảng điểm của mình: số kỳ đã học, rồi mỗi môn đã học ở kỳ thứ mấy và được bao nhiêu điểm.
Endpoint trả về tiến độ và trạng thái từng học phần của khung, như mục 6.4 và 6.5 gộp lại, nhưng tính từ
bảng điểm trong body thay vì từ cơ sở dữ liệu. Không cần mã sinh viên, và bảng điểm không được lưu (mục 2).

Body:

```json
{
  "semesters_completed": 2,
  "results": [
    {"course_code": "HUS1011", "semester": 1, "score": 7.5},
    {"course_code": "MAT2400", "semester": 1, "score": 7.5},
    {"course_code": "MAT2501", "semester": 1, "score": 7.5},
    {"course_code": "MAT3500", "semester": 1, "score": 7.5},
    {"course_code": "PHI1006", "semester": 1, "score": 7.5},
    {"course_code": "FLF1107", "semester": 2, "score": 7.5},
    {"course_code": "HUS1022", "semester": 2, "score": 7.5},
    {"course_code": "MAT2502", "semester": 2, "score": 7.5},
    {"course_code": "MAT3557", "semester": 2, "score": 7.5},
    {"course_code": "PEC1008", "semester": 2, "score": 7.5},
    {"course_code": "MAT2505", "semester": 2, "score": 3.0}
  ]
}
```

| Trường | Quy định |
| --- | --- |
| `semesters_completed` | Số nguyên trong `[0, 12]`: số học kỳ chính đã học xong, không đếm kỳ hè. `0` là sinh viên mới nhập học, khi đó `results` rỗng |
| `results[].course_code` | Thuộc khung `curriculum_code`; mỗi mã xuất hiện nhiều nhất một lần |
| `results[].semester` | Số nguyên trong `[1, semesters_completed]`: kỳ thứ mấy của sinh viên, đếm từ kỳ nhập học. Môn học ở kỳ hè ghi vào kỳ chính ngay trước nó |
| `results[].score` | Số trong `[0, max_score]` của khung (mục 6.2) |
| `results[].exempted` | `true` khi được miễn môn. Mỗi phần tử có đúng một trong hai trường `score` và `exempted` |

Môn học nhiều lần chỉ nhập lần gần nhất, giống cách mục 6.4 chỉ tính lần học gần nhất. Môn có
`score >= pass_score` là đạt; `letter_grade` tra từ bảng quy đổi điểm của khung. Môn được miễn là đạt và
không có điểm. Sai bất kỳ quy định nào → `validation_error` với đường dẫn tới trường sai (mục 5).

Phản hồi, `courses` rút gọn còn hai học phần:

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
  "warnings": []
}
```

- Body trên là bảng điểm của sinh viên test `T03`, nên mọi trường tiến độ trùng mục 6.4 và mọi trạng thái
  trùng mục 6.5. Đó là một bất biến (mục 7): bảng điểm tự nhập chép đúng kết quả của một sinh viên thì cho
  cùng kết quả với hai endpoint đọc từ cơ sở dữ liệu.
- `target_semester` = `semesters_completed + 1` (mục 3.1).
- Các trường tiến độ tính như mục 6.4: chỉ khối có `counts_toward_total = true`; `gpa` là `null` khi chưa
  có môn nào có điểm. `courses` và `summary` như mục 6.5, trừ `last_attempt` ghi `semester` thay cho
  `term_code` và `attempt_no`.
- `warnings` theo mục 4.7, theo thứ tự `results`. Bảng điểm có cảnh báo vẫn được tính: trạng thái học phần
  chỉ dựa vào môn đạt hay chưa đạt, cảnh báo chỉ nhắc sinh viên kiểm lại chỗ có vẻ nhập nhầm. Ví dụ, ghi
  `MAT2323` và môn tiên quyết của nó `MAT2502` cùng ở kỳ 2 cho:

  ```json
  {"code": "studied_before_prerequisite", "course_code": "MAT2323",
   "text": "Xác suất - Thống kê ghi học ở kỳ 2, không sau kỳ 2 của môn tiên quyết Giải tích 2 (MAT2502): kiểm tra lại kỳ học.",
   "data": {"semester": 2, "prerequisite_code": "MAT2502", "prerequisite_semester": 2}}
  ```

### 6.11 `POST /v1/universities/{uni}/curricula/{curriculum_code}/recommendations`

Gợi ý cho kỳ kế tiếp của bảng điểm tự nhập. Khác mục 6.6 ở chỗ chọn theo khoảng tín chỉ sinh viên đặt
(`min_credits`, `max_credits`) thay cho số môn (`limit`), và mọi học phần học được mà không được xếp đều có
mặt trong `not_selected` kèm lý do.

Body gồm mọi trường của mục 6.10, cộng:

```json
{
  "semesters_completed": 2,
  "results": ["... như mục 6.10 ..."],
  "min_credits": 15,
  "max_credits": 20,
  "weights": {"outstanding_retake": 3.0, "overdue": 2.0, "on_time": 2.0,
              "unlocks": 1.5, "strong_topic": 1.0, "interest": 0.5},
  "skip": ["MAT2503"],
  "include": ["MAT2407"]
}
```

| Trường | Quy định |
| --- | --- |
| `min_credits` | Số nguyên, mặc định 10, không dưới 10 và không vượt `max_credits_per_term` của khung (mục 6.2) |
| `max_credits` | Số nguyên, mặc định `min(max(20, min_credits), max_credits_per_term)`, không vượt `max_credits_per_term` và không nhỏ hơn `min_credits`. Khung DEMO cho tối đa 12 tín chỉ, nên không gửi `max_credits` thì là 12 |
| `weights` | Như mục 6.6 |
| `skip` | Mã các học phần chưa muốn học ở kỳ này. Mỗi mã có `status` là `retake` hoặc `eligible` |
| `include` | Mã các học phần muốn học chắc chắn ở kỳ này, cùng quy định với `skip` |

Mỗi mã xuất hiện nhiều nhất một lần trong `skip` và `include` cộng lại. Endpoint không nhận `assumptions`
(sinh viên sửa thẳng điểm trong `results`), `swap` (đổi môn là `skip` một môn và `include` môn kia) và
`limit`.

Phản hồi, `items` rút gọn còn môn đầu và môn cuối, `not_selected` còn một môn cho mỗi lý do:

```json
{
  "university_code": "HUS",
  "curriculum_code": "HUS-7480113QTD-2022",
  "algorithm_version": "1.1.1",
  "what_if": true,
  "weights": {"outstanding_retake": 3.0, "overdue": 2.0, "on_time": 2.0,
              "unlocks": 1.5, "strong_topic": 1.0, "interest": 0.5},
  "target_semester": 3,
  "credit_window": {"min_credits": 15, "max_credits": 20, "total_credits": 20,
                    "text": "Tổng 20 tín chỉ, trong khoảng 15–20 bạn đặt."},
  "candidate_count": 16,
  "items": [
    {
      "rank": 1, "course_code": "MAT2505", "course_name": "Lập trình cơ bản", "credits": 3,
      "block_code": "III", "status": "retake", "score": 5.7083,
      "reasons": [
        {"code": "outstanding_retake", "contribution": 3.0,
         "text": "Bạn chưa đạt môn này ở kỳ 2 (điểm 3,0).",
         "data": {"semester": 2, "score": 3.0}},
        {"code": "unlocks", "contribution": 1.5,
         "text": "Đạt môn này sẽ mở khóa 12 học phần khác của chương trình.",
         "data": {"count": 12, "course_codes": ["MAT1202", "MAT3373E", "MAT3505", "MAT3506", "MAT3507",
                  "MAT3514", "MAT3519", "MAT3539", "MAT3550E", "MAT3554E", "MAT3558", "MAT3560"]}},
        {"code": "overdue", "contribution": 1.0,
         "text": "Môn này dự kiến học ở kỳ 2, bạn đang ở kỳ 3.",
         "data": {"recommended_semester": 2, "target_semester": 3, "semesters_late": 1}},
        {"code": "strong_topic", "contribution": 0.2083,
         "text": "Bạn đang học tốt chủ đề Lập trình: điểm trung bình 5,3 trên 2 môn đã học.",
         "data": {"topic_code": "lap_trinh", "topic_name": "Lập trình", "average_score": 5.25,
                  "course_codes": ["HUS1011", "MAT2505"]}}
      ]
    },
    {
      "rank": 7, "course_code": "MAT2407", "course_name": "Tối ưu hóa", "credits": 3,
      "block_code": "IV", "status": "eligible", "score": 0.5833,
      "reasons": [
        {"code": "strong_topic", "contribution": 0.5833,
         "text": "Bạn đang học tốt chủ đề Toán: điểm trung bình 7,5 trên 4 môn đã học.",
         "data": {"topic_code": "toan", "topic_name": "Toán", "average_score": 7.5,
                  "course_codes": ["MAT2400", "MAT2501", "MAT2502", "MAT3500"]}}
      ]
    }
  ],
  "not_selected": [
    {
      "course_code": "HUS1024", "course_name": "Nhập môn Robotic", "credits": 3,
      "block_code": "II", "status": "eligible", "score": 2.5833, "reason": "block_full",
      "text": "Chưa xếp Nhập môn Robotic: khối kiến thức theo lĩnh vực chỉ cần 5 tín chỉ và đã có 5 từ môn đã đạt và môn xếp trên.",
      "data": {"block_code": "II", "block_name": "Khối kiến thức theo lĩnh vực", "required_credits": 5,
               "taken_credits": 5, "credits": 3}
    },
    {
      "course_code": "MAT2503", "course_name": "Giải tích 3", "credits": 2,
      "block_code": "IV", "status": "eligible", "score": 2.5833, "reason": "skipped",
      "text": "Bạn chọn chưa học Giải tích 3 ở kỳ này.",
      "data": {}
    },
    {
      "course_code": "MAT2403", "course_name": "Phương trình vi phân", "credits": 3,
      "block_code": "IV", "status": "eligible", "score": 0.7333, "reason": "credit_budget",
      "text": "Chưa xếp Phương trình vi phân: kỳ này đã có 20 tín chỉ, thêm 3 tín chỉ sẽ vượt mức tối đa 20 bạn đặt.",
      "data": {"credits": 3, "total_credits": 20, "max_credits": 20}
    }
  ],
  "not_eligible": [
    {
      "course_code": "MAT3533", "course_name": "Học máy", "credits": 3,
      "block_code": "V.1", "status": "missing_prerequisite",
      "missing_prerequisites": [["MAT2323"]],
      "text": "Chưa học được Học máy: cần hoàn thành Xác suất - Thống kê (MAT2323) trước."
    }
  ],
  "warnings": []
}
```

Đầy đủ, ví dụ trên xếp 7 môn đủ 20 tín chỉ: `MAT2505`, `MAT2323`, `HIS1056`, `PHI1002`, `HUS1012`,
`HIS1001` rồi `MAT2407`. `not_selected` có 9 môn: `HUS1024`, `HUS1021`, `HUS1023` (`block_full`: `HIS1056`
đã đưa khối II lên đủ 5 tín chỉ), `MAT2503` (`skipped`), và `MAT2403`, `MAT1205E`, `POL1001`, `THL1057`,
`MAT4080` (`credit_budget`). Không có `include`, `MAT2407` không vừa 20 tín chỉ và chỗ đó thuộc về
`MAT2403`. Có `include`, nó được xét trước nên đẩy `MAT2403` ra, nhưng vẫn đứng cuối `items` vì `rank`
theo điểm như mọi môn khác.

Quy định của endpoint này:

1. Quy định 1, 2, 3, 5 và 7 của mục 6.6 giữ nguyên: ràng buộc cứng về tiên quyết và khối tự chọn, `score`
   bằng tổng `contribution`, `rank` liên tục theo mục 3.3, `weights` là bảng đã ghép, `not_eligible` liệt kê
   mọi học phần `passed`, `block_complete`, `missing_prerequisite`.
2. Chọn tham lam theo thứ tự xếp hạng: môn trong `include` được xét trước, rồi các môn còn lại từ trên xuống.
   Một môn được nhận khi tổng tín chỉ vẫn không vượt `max_credits` và khối tự chọn của nó vẫn hoàn thành đúng
   được. Môn không vừa thì bỏ qua và XÉT TIẾP môn dưới, nên còn trống 2 tín chỉ thì môn 2 tín chỉ xếp dưới vẫn
   vào được.
3. `credit_window.total_credits` = tổng `credits` của `items`, luôn `<= max_credits`.
4. Mức sàn là `min_credits`, trừ kỳ cuối: khi số tín chỉ còn thiếu để tốt nghiệp (`total_credits` của khung trừ
   `credits_earned` của mục 6.10) nhỏ hơn `min_credits`, `credit_window` có thêm `credits_to_graduate` bằng số đó và
   mức sàn là số đó. Tổng thấp hơn mức sàn chỉ khi không xếp thêm được môn nào: khi đó `warnings` có
   `below_min_credits`, kèm nguyên nhân. Tầng xếp hạng KHÔNG ĐƯỢC phá ràng buộc cứng để đạt mức sàn. Ví dụ bảng
   điểm mẫu `sap-tot-nghiep`: còn 7 tín chỉ để tốt nghiệp, xếp được đúng 7, nên không có cảnh báo và `text` là
   "Tổng 7 tín chỉ: bạn chỉ còn 7 tín chỉ để tốt nghiệp, nên không cần đủ mức tối thiểu 10 bạn đặt."
5. Mỗi học phần có `status` là `retake` hoặc `eligible` nằm ở đúng một trong hai danh sách `items` và
   `not_selected`. Vì vậy `candidate_count` = số phần tử của `items` + số phần tử của `not_selected`, và
   cộng thêm `not_eligible` thì bằng số học phần của khung.
6. `not_selected` theo thứ tự xếp hạng, mỗi phần tử có đúng một `reason` của mục 4.6.
7. Môn trong `skip` nằm trong `not_selected` với `reason = "skipped"`, chỗ của nó thuộc về môn xếp kế tiếp.
   Môn trong `include` luôn có trong `items`; nếu chính các môn `include` làm khối tự chọn không còn hoàn thành
   đúng được, hoặc cộng lại vượt `max_credits` → `validation_error` ở `include[i]`. `skip` và `include` không
   đổi trạng thái học phần, nên `candidate_count` và `not_eligible` giữ nguyên.
8. `what_if` là `true` khi `skip` hoặc `include` khác rỗng.
9. Trạng thái của mọi học phần trong `items`, `not_selected` và `not_eligible` PHẢI trùng trạng thái mà mục
   6.10 trả về với cùng `semesters_completed` và `results`. `warnings` gồm cảnh báo của mục 6.10 rồi
   `below_min_credits` nếu có.
10. Sinh viên tự nhập bảng điểm chưa khai chủ đề quan tâm, nên v1 không bao giờ trả lý do `interest` ở
    endpoint này; trọng số `interest` vẫn có trong `weights`.

### 6.12 `POST /v1/universities/{uni}/curricula/{curriculum_code}/plan-check`

Kiểm tra kế hoạch học kỳ sinh viên tự chọn, dựa trên bảng điểm tự nhập. Khác mục 6.7 ở hai chỗ: môn đã đạt
lấy từ `results` thay cho cơ sở dữ liệu, và tổng tín chỉ được so với khoảng `min_credits`–`max_credits`
sinh viên đặt thay cho chỉ mức tối đa của khung. Không cần mã sinh viên.

Body gồm mọi trường của mục 6.10, cộng:

```json
{
  "semesters_completed": 2,
  "results": ["... như mục 6.10 ..."],
  "course_codes": ["MAT2505", "MAT2323", "MAT2503", "PHI1002", "HIS1056", "MAT3533"],
  "min_credits": 20,
  "max_credits": 24
}
```

| Trường | Quy định |
| --- | --- |
| `course_codes` | Như mục 6.7: giữ nguyên thứ tự và lần lặp. Mã không thuộc khung hay lặp lại là vi phạm, không phải lỗi |
| `min_credits`, `max_credits` | Như mục 6.11, cùng giá trị mặc định |

Phản hồi:

```json
{
  "university_code": "HUS", "curriculum_code": "HUS-7480113QTD-2022", "target_semester": 3,
  "min_credits": 20, "max_credits": 24, "total_credits": 17, "max_credits_per_term": 40, "valid": false,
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
```

Quy định của endpoint này:

1. Môn đã đạt là môn có kết quả đạt trong `results` (mục 6.10). Như mục 4.2, học phần khác trong cùng kế
   hoạch không được tính là đã đạt khi xét tiên quyết.
2. `target_semester` = `semesters_completed + 1`. `min_credits`, `max_credits` là khoảng sinh viên đặt, sau khi lấy
   mặc định. `total_credits` và `valid` như mục 6.7.
3. Vi phạm như mục 6.7, trừ hai mã về tổng tín chỉ:
   - `credit_limit_exceeded` so với `max_credits` thay cho `max_credits_per_term`; `data` có `total_credits`,
     `max_credits`. `course_code` vẫn là môn làm tổng tín chỉ vượt mức, như mục 6.7.
   - `credit_below_minimum` khi `total_credits` thấp hơn mức sàn `min(min_credits, credits_to_graduate)`, như mục
     6.11, quy định 4. `data` có `total_credits` và `min_credits`, trong đó `min_credits` là mức sàn đã dùng.
     Vi phạm này nói về cả kế hoạch nên không có `course_code` (mục 3.2), và nó đứng cuối `violations`.
4. Thiếu tín chỉ ở đây là vi phạm, còn ở mục 6.11 chỉ là cảnh báo `below_min_credits`: ở mục 6.11 hệ thống đã
   xét hết các môn học được mà không vừa thêm môn nào, còn ở đây sinh viên tự chọn và thêm môn được. Vì vậy
   `warnings` chỉ gồm cảnh báo của bảng điểm (mục 6.10), không bao giờ có `below_min_credits`.
5. Lỗi đầu vào theo mục 5, như mục 6.10 và 6.11. `course_codes` chỉ có lỗi kiểu, không có lỗi tra khung.

### 6.13 `GET /v1/universities/{uni}/curricula`

Danh sách khung của một trường, để client cho người dùng chọn khung. Mỗi phần tử có các trường như phần đầu
của mục 6.2 (không có `blocks`), cộng khoa quản lý ngành:

```json
[
  {
    "curriculum_code": "HUS-7460108-2022",
    "university_code": "HUS",
    "major_code": "7460108",
    "major_name": "Khoa học dữ liệu",
    "name": "Chương trình chuẩn",
    "program_type": "standard",
    "effective_from_cohort": 2022,
    "effective_to_cohort": null,
    "total_credits": 127,
    "standard_semesters": 8,
    "max_credits_per_term": 40,
    "pass_score": 4.0,
    "max_score": 10.0,
    "status": "active",
    "faculty_code": "MIM",
    "faculty_name": "Khoa Toán - Cơ - Tin học"
  },
  {
    "curriculum_code": "HUS-7480113QTD-2022",
    "university_code": "HUS",
    "major_code": "7480113QTD",
    "major_name": "Khoa học máy tính và thông tin",
    "name": "Chương trình chuẩn",
    "program_type": "standard",
    "effective_from_cohort": 2022,
    "effective_to_cohort": null,
    "total_credits": 129,
    "standard_semesters": 8,
    "max_credits_per_term": 40,
    "pass_score": 4.0,
    "max_score": 10.0,
    "status": "active",
    "faculty_code": "MIM",
    "faculty_name": "Khoa Toán - Cơ - Tin học"
  }
]
```

Quy định:

1. Sắp theo `curriculum_code`. Không có khung `draft` (mục 6).
2. `faculty_code`, `faculty_name` (từ 1.2.0) là khoa quản lý ngành `major_code`, theo danh mục khoa của trường.
   Client dùng hai trường này để lọc khung theo khoa. Mục 6.2 có thể trả thêm hai trường này; client bỏ qua
   trường lạ (mục 9).
3. `program_type` như mục 6.2.
4. Mã trường không có → `404 university_not_found`. Trường chưa có khung nào thì trả mảng rỗng.

---

## 7. Bất biến

Những tính chất sau là phần bắt buộc của hợp đồng, kiểm thử tự động cho mọi phiên bản.

| Bất biến | Cách kiểm |
| --- | --- |
| Gợi ý không vi phạm quy chế | Mọi `items[].course_code` có trạng thái `eligible` hoặc `retake` trong `test/fixtures/students/expected_course_status.csv` |
| Trạng thái học phần đúng | So toàn bộ `course-status` với `expected_course_status.csv` |
| Lời giải thích khớp điểm | `score == round(sum(reasons[].contribution), 4)` với mọi phần tử của `items` |
| Lời giải thích không có lý do lạ | Mọi `reasons[].code` có mặt trong `weights` của cùng phản hồi |
| Hai endpoint nhất quán | `not_eligible` trùng phần tương ứng của `course-status` |
| Không phụ thuộc nhóm công bằng | Hai sinh viên giống nhau mọi mặt trừ `fairness_group` nhận cùng danh sách gợi ý |
| Không lộ dữ liệu nhạy cảm | Không phản hồi nào chứa khóa `fairness_group` hoặc `gender` |
| Tất định | Hai lần gọi cùng tham số cho phản hồi giống nhau từng byte |
| Có ích | precision@5 của `items` so với `data/synthetic/course_registrations.csv` của học kỳ tương ứng, trung bình trên mọi sinh viên, không thấp hơn **0,85** |
| Lỗi đúng định dạng | Mọi phản hồi từ 400 trở lên khớp lược đồ ở mục 5 |
| Bảng điểm tự nhập trùng cơ sở dữ liệu | Chép kết quả của một sinh viên thành body mục 6.10: tiến độ và trạng thái trùng mục 6.4, 6.5 |
| Khoảng tín chỉ | Ở mục 6.11: `total_credits <= max_credits`; `total_credits` thấp hơn mức sàn (`min_credits`, hoặc `credits_to_graduate` khi có) khi và chỉ khi có `below_min_credits` |
| Không môn học được nào bị bỏ lặng lẽ | Ở mục 6.11: mỗi học phần `retake` hoặc `eligible` ở đúng một trong `items` và `not_selected` |
| Bảng điểm tự nhập không được lưu | Gọi mục 6.10, 6.11 và 6.12 rồi đếm số dòng của mọi bảng: không bảng nào đổi |
| Kế hoạch trong khoảng tín chỉ | Ở mục 6.12: có `credit_below_minimum` khi và chỉ khi `total_credits < min(min_credits, credits_to_graduate)`, có `credit_limit_exceeded` khi và chỉ khi `total_credits > max_credits` |
| Gợi ý khớp kiểm tra kế hoạch | Đưa `items` của mục 6.11 vào `course_codes` của mục 6.12, cùng `results`, `min_credits`, `max_credits`: `total_credits` bằng `credit_window.total_credits`, không có `credit_limit_exceeded`, và có `credit_below_minimum` khi và chỉ khi mục 6.11 có `below_min_credits` |
| Khối tự chọn hoàn thành đúng | Tín chỉ đã đạt cộng tín chỉ trong `items` của mỗi khối `choose_credits` không vượt `required_credits`, và phần còn thiếu ghép đúng được bằng các môn chưa đạt của khối |

Ngưỡng 0,85 của bất biến "Có ích" là **mốc chống thụt lùi, không phải mục tiêu chất lượng**. Lần đo đầu
tiên (2026-10-20, 200 sinh viên của `data/synthetic`, học kỳ `20261`) cho precision@5 = 0,889; ngưỡng là
số đó làm tròn xuống bội 0,05. Không nên đọc 0,889 thành "gợi ý đúng 89%": file đăng ký được sinh theo giả
định sinh viên học đúng kế hoạch — môn đang nợ trước, rồi môn đúng hoặc trễ kỳ — trùng với ba tiêu chí
nặng nhất của tầng xếp hạng. Con số đo mức khớp với lộ trình chuẩn của khung, không đo hành vi của sinh
viên thật. Đổi ngưỡng là thay đổi hợp đồng.

---

## 8. Ngoài phạm vi v1

- Xác thực, phân quyền, giới hạn tần suất.
- Endpoint ghi dữ liệu: đăng ký học phần, sửa kết quả học tập, lưu phản hồi của người dùng.
- Phân trang, lọc và sắp xếp tùy ý trên các danh sách.
- Tiếng Anh cho `text` và `message`.
- Lời giải thích do mô hình ngôn ngữ sinh. Nếu dùng về sau, mô hình ngôn ngữ chỉ diễn đạt lại lời giải
  thích đã có và KHÔNG ĐƯỢC tham gia quyết định học phần nào được gợi ý.
- Xếp lịch học, phòng học, dự đoán điểm.
- Lưu lịch sử gợi ý. Lược đồ có `recommendation_runs`, `recommendation_items`, `recommendation_feedback`
  nhưng v1 không ghi vào chúng.

---

## 9. Quản lý thay đổi

1. `docs/api/openapi.json` được sinh từ code và commit vào repo.
2. CI sinh lại file đó và so với bản đã commit; khác nhau thì build thất bại.
3. Thay đổi thêm vào: cập nhật tài liệu này và `openapi.json` trong cùng pull request.
4. Thay đổi phá vỡ: mở `/v2`, giữ `/v1` cho tới khi các client chuyển xong.
5. Client PHẢI bỏ qua trường lạ trong phản hồi.

Các phiên bản phụ đã phát hành:

| Phiên bản | Thêm |
| --- | --- |
| 1.1.0 | Mục 6.10–6.12: bảng điểm tự nhập |
| 1.2.0 | Trạng thái khung `draft` bị ẩn khỏi v1 (mục 6); `program_type` lấy từ dữ liệu (mục 6.2); mục 6.13 có `faculty_code`, `faculty_name`; production không có sinh viên giả lập (mục 2). Lược đồ 4.1.0 |

---

## 10. Việc còn mở

- Danh sách học phần được mở theo từng học kỳ. Khi có dữ liệu này, `term` sẽ lọc thêm theo khả năng mở lớp,
  và `course-status` có thêm một trạng thái cho học phần đủ điều kiện nhưng kỳ đó không mở.
