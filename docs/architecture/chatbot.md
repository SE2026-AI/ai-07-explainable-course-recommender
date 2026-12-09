# Chatbot giải thích học phần — kiến trúc và lộ trình

| | |
| --- | --- |
| Trạng thái | Kiến trúc đề xuất, đã có prototype chỉ đọc; chờ review trước phát hành |
| Ngày | 2026-12-09 |
| Thời điểm triển khai | Sau khi luồng tài khoản và kế hoạch trên API thật của #81 được nghiệm thu |
| Bản đầu | Hỏi đáp chỉ đọc, mô hình diễn đạt lại bằng chứng từ tầng học vụ |
| Giai đoạn sau | Thao tác kế hoạch có xem trước và xác nhận; cần bổ sung hợp đồng |

## Trạng thái triển khai thử

Nhánh `feat/chatbot-giai-thich` triển khai phần chỉ đọc của C1–C3, trên nền web PR #85. Endpoint và schema
mới được ghi tại [hợp đồng v2 §6.16](api-contract-v2.md). Có đường lui dùng lời gốc, UI hiện bằng chứng và
công cụ gọi mô hình tùy chọn. Đây là prototype, chưa phải xác nhận C0 hoặc mọi cổng phát hành đã hoàn tất.

Các điểm cụ thể của prototype: nguồn từ bảng điểm/kế hoạch tài khoản đọc cùng snapshot; OpenAI Responses API
là nhà cung cấp tùy chọn; AI mặc định tắt và cần lựa chọn cho phép của người dùng. Không gửi câu hỏi nguyên
văn hoặc lịch sử lên dịch vụ ngoài. Quota hiện ở một tiến trình, không bền qua restart; phải thay bằng quota
chia sẻ trước production nhiều worker. C4 (đề xuất/xác nhận ghi) chưa triển khai.

Báo cáo ca kiểm thử, kết quả chạy và phần còn chờ ở [đánh giá chatbot](../ui/chatbot-evaluation.md).

## 1. Cơ sở và nguyên tắc

Tài liệu này dựa trên các quyết định hiện có, không thay thế chúng:

| Nguồn | Điều áp dụng cho chatbot |
| --- | --- |
| [README](../../README.md), mục “Vì sao chọn cách tiếp cận dựa trên quy tắc” | Mô hình ngôn ngữ chỉ diễn đạt lời giải thích; không quyết định học phần được gợi ý |
| [Hợp đồng v1](api-contract.md), §4 và §6.10–6.12 | Dùng đúng trạng thái, lý do, gợi ý và kết quả kiểm kế hoạch đã tính ở backend |
| Hợp đồng v1, §8 | Lời giải thích do mô hình sinh nằm ngoài phạm vi v1; không thêm chat vào `/v1` |
| [Hợp đồng v2](api-contract-v2.md), §1 và §2 | Giữ kết quả học vụ tất định, xác định người dùng từ phiên, bảo vệ dữ liệu cá nhân |
| Hợp đồng v2, §6.9–6.12 | Tiến trình, gợi ý, kế hoạch, phiên bản và hoàn tác là nguồn dữ liệu/thao tác dùng lại |
| Hợp đồng v2, §9–§10 | Giữ các giới hạn sản phẩm; endpoint mới và thay đổi nguyên tắc phải được ghi vào hợp đồng, cập nhật OpenAPI và phiên bản phù hợp |
| [Issue #78](https://github.com/SE2026-AI/ai-07-explainable-course-recommender/issues/78), [#81](https://github.com/SE2026-AI/ai-07-explainable-course-recommender/issues/81) | Hoàn tất production trước; không đưa tính năng chat hay migration mới vào đợt đóng băng để phát hành v2.0.0 |

Tầng luật và xếp hạng vẫn tạo ra `items`, `reasons`, `not_selected`, `not_eligible`, `credit_window` và `check`.
Chatbot không tính lại GPA, số tín chỉ, tiên quyết, thứ hạng hoặc độ hợp lệ của kế hoạch. Mô hình không bổ
sung lý do mà tầng học vụ chưa trả về. Tiêu chí `interest` không được tự thêm vào gợi ý tài khoản; giới hạn
của §6.11 v1 và §9 v2 vẫn áp dụng.

## 2. Mục tiêu và phạm vi

### 2.1 Bản đầu: hỏi đáp chỉ đọc

Sinh viên mở chat tại màn tiến trình, gợi ý hoặc kế hoạch để hỏi lại về dữ liệu đang xem.

| Câu hỏi | Bằng chứng backend sử dụng |
| --- | --- |
| “Vì sao gợi ý môn X?” | Môn tương ứng trong `items`, `rank`, `reasons[].code`, `reasons[].text` và `data` |
| “Vì sao chưa học được môn Y?” | `courses` của tiến trình hoặc `not_eligible`; trạng thái và tiên quyết còn thiếu |
| “Môn này học được mà sao chưa được xếp?” | `not_selected[].reason`, `text`, `data` |
| “Kỳ này có bao nhiêu tín chỉ?” | `credit_window` của gợi ý hoặc `check.total_credits` của kế hoạch; ghi rõ đang nói về danh sách nào |
| “Kế hoạch có vấn đề gì?” | `check.violations` và `check.warnings` của kế hoạch đã lưu |
| “Còn thiếu điều kiện tốt nghiệp nào?” | `graduation_conditions` trong tiến trình v2 |

Mã môn hoặc tên môn được đối chiếu với khung của tài khoản. Nếu tên trùng, câu hỏi mơ hồ hoặc dữ liệu không
đủ, giao diện yêu cầu chọn môn/làm rõ. Trong bản đầu, code và lựa chọn trên giao diện xác định dữ liệu cần
giải thích; mô hình nhận bằng chứng đã chọn để diễn đạt lại.

Chatbot không tự thêm/bỏ môn, đổi khung, sửa điểm, điều chỉnh trọng số hay lưu kế hoạch. Với yêu cầu thay
đổi, bản đầu dẫn người dùng tới thao tác tương ứng trên giao diện.

### 2.2 Giai đoạn sau: thao tác có xác nhận

Chỉ xem xét sau khi bản chỉ đọc được nghiệm thu và hợp đồng đã bổ sung luồng đề xuất/xác nhận. Phạm vi nhỏ
nhất là bỏ một môn mà sinh viên chỉ định rõ, sau đó hỗ trợ thêm môn hoặc dùng danh sách gợi ý làm kế hoạch.
Việc hiểu ý định bằng mô hình, nếu bổ sung, cũng phải được mô tả trong phần mở rộng hợp đồng; không mặc
nhiên coi là quyền đã được README cấp.

### 2.3 Ngoài phạm vi

- Tư vấn nghề nghiệp, dự đoán điểm hoặc khả năng qua môn.
- Đăng ký học phần thật, xếp lịch học/phòng học, gợi ý khóa ngoài trường.
- Đọc PDF quy chế, tìm web, vector database hoặc RAG trong bản đầu.
- Tự chọn môn thay sinh viên, tự đổi dữ liệu, thao tác admin qua chat.
- Lưu hội thoại dài hạn, gửi email hoặc chia sẻ dữ liệu tới bên khác ngoài nhà cung cấp mô hình đã công bố.

## 3. Kiến trúc

```mermaid
flowchart TD
    U[Sinh viên] --> W[Khung chat React]
    W --> C[Chat API FastAPI]
    C --> A[Phiên đăng nhập và giới hạn yêu cầu]
    A --> S[Dịch vụ chat]
    S --> R[Dịch vụ học vụ hiện có]
    R --> D[(PostgreSQL)]
    R --> E[Bằng chứng cho lượt hỏi]
    E --> M[Bộ gọi mô hình trên server]
    M --> V[Kiểm tra đầu ra]
    E --> F[Lời giải thích gốc dự phòng]
    V --> O[Câu trả lời và thẻ bằng chứng]
    F --> O
    O --> W
```

| Thành phần | Trách nhiệm và giới hạn |
| --- | --- |
| Khung chat trên web | Nhập câu hỏi, chọn môn, hiển thị câu trả lời và bằng chứng; giữ hội thoại trong bộ nhớ của trang ở bản đầu |
| Router chat | Dùng lại xác thực phiên và kiểm tra CSRF, kiểm body, xử lý lỗi theo định dạng hợp đồng |
| Dịch vụ chat | Đối chiếu câu hỏi/môn với dữ liệu tài khoản, lấy bằng chứng, chọn cách trả lời; không có SQL hay công thức học vụ riêng |
| Dịch vụ học vụ | Dùng lại cùng hàm nghiệp vụ mà endpoint tiến trình/gợi ý/kế hoạch gọi, thay vì gọi HTTP vòng về chính API |
| Bộ gọi mô hình | Giữ khóa ở server; gửi câu hỏi và bằng chứng tối thiểu, có giới hạn đầu vào/đầu ra và timeout |
| Bộ kiểm tra đầu ra | Kiểm schema, các mã môn và mã bằng chứng; phản hồi sai hoặc thiếu nguồn chuyển sang lời giải thích gốc |
| Tầng dữ liệu | Đọc dữ liệu bằng phạm vi người dùng từ phiên; giữ SQL trong `src/data` theo kiến trúc hiện có |

Bản đầu chạy trong FastAPI hiện có, không cần dịch vụ agent riêng hay migration lưu chat. Prototype có adapter OpenAI; nhà cung cấp/mô hình production chưa chốt. Nhóm quyết định sau khi thử chất
lượng tiếng Việt, chi phí và chính sách dữ liệu.

### 3.1 Cách lấy và trình bày bằng chứng

1. Backend lấy người dùng từ cookie `ai07_session`, không nhận `user_id` để chọn dữ liệu.
2. Đọc dữ liệu học vụ nhất quán cho lượt hỏi; kết quả gợi ý/kế hoạch đến từ các hàm hiện có.
3. Chọn bằng chứng liên quan và gắn mã nội bộ, ví dụ `E1`, `E2`. Lưu bản bằng chứng này trong phạm vi xử lý
   lượt hỏi; không giữ transaction database mở trong lúc chờ dịch vụ mô hình.
4. Gửi cho mô hình phần bằng chứng cần diễn đạt. Không gửi mật khẩu, cookie, email hoặc toàn bộ bảng điểm
   chỉ để giải thích một môn.
5. Kiểm đầu ra và ghép các thẻ bằng chứng từ dữ liệu server. Mã môn, tín chỉ, hạng và nội dung gốc trên thẻ
   lấy trực tiếp từ server, không lấy lại từ văn bản mô hình sinh.

Không dùng JSON kết quả do trình duyệt gửi làm nguồn sự thật. Câu hỏi và nội dung tên môn/tài liệu đều là
dữ liệu không tin cậy, không phải chỉ dẫn được phép thay đổi quyền của chatbot.

Kiểm được mã nguồn trích dẫn không đồng nghĩa kiểm được mọi ý nghĩa trong câu trả lời. Đánh giá nội dung
vẫn cần bộ câu hỏi và review của người; không cam kết mô hình sẽ không bao giờ suy diễn sai.

### 3.2 Cấu trúc code dự kiến

Các đường dẫn dưới đây là đề xuất cho PR triển khai, chưa phải file đã tồn tại:

| Vị trí | Nội dung |
| --- | --- |
| `src/api/routers/chat.py` | Endpoint chat, xác thực và ánh xạ lỗi |
| `src/api/services/chat.py` | Chọn bằng chứng, điều phối và phương án dự phòng |
| `src/api/services/chat_model.py` | Gọi SDK của nhà cung cấp, kiểm đầu ra; không chứa quyền ghi dữ liệu |
| `src/web/src/components/ChatPanel.tsx` | Hội thoại, câu hỏi mẫu và thẻ bằng chứng |
| `src/web/src/api/v2/client.ts` | Bổ sung lời gọi chat sau khi endpoint được chốt |

Mọi thay đổi cách đọc/ghi database thuộc tầng `src/data`; không đưa SQL vào router hoặc prompt.

## 4. Luồng thay đổi kế hoạch ở giai đoạn sau

Ví dụ sinh viên yêu cầu bỏ một môn. Đây là thiết kế dự kiến, không phải hành vi đã được §6.12 cấp sẵn.

1. Backend xác định chính xác mã môn người dùng yêu cầu, kiểm nó thuộc kế hoạch hiện tại và kế hoạch sửa được.
2. Tính bản xem trước bằng luật kiểm kế hoạch hiện có, chưa ghi dữ liệu.
3. Trả bản đề xuất gồm môn sẽ bỏ, danh sách trước/sau, tín chỉ và vi phạm trước/sau, cùng phiên bản kế hoạch.
4. Sinh viên xác nhận bản đề xuất cụ thể trên giao diện.
5. Backend kiểm lại phiên, chủ sở hữu, thời hạn và trạng thái đề xuất, khung, bảng điểm và phiên bản kế hoạch.
   Việc kiểm phiên bản và ghi phải nằm trong cùng transaction/khóa thích hợp; không dùng chuỗi GET rồi POST
   rời rạc để giả lập một thao tác nguyên tử.
6. Gọi đúng nghiệp vụ bỏ môn hiện có. Trả kế hoạch mới và thông tin hoàn tác của §6.12.

Đề xuất phải gắn với người dùng, dùng một lần và có hạn sử dụng. Đề xuất giai đoạn này là giữ trên server
bằng PostgreSQL với migration riêng ở đợt phát triển sau; không tin payload đề xuất do client sửa lại.
Không dùng lại bảng ảnh chụp hoàn tác để lưu đề xuất, vì hai loại có vòng đời khác nhau.

`plan.version` chưa đủ để phát hiện mọi thay đổi: bảng điểm hoặc khung có thể đổi làm thay đổi điều kiện
học. Cần lưu dấu dữ liệu nguồn và kiểm lại khi xác nhận; nguồn thay đổi thì tạo bản xem trước mới.

Giữ nguyên các quy định hiện tại:

- Kỳ đã qua chỉ đọc; chỉ sửa kỳ kế tiếp và chỉ trong miền `semester` hợp đồng cho phép.
- PUT kế hoạch có 0–30 mã, remove có 1–10 mã; không tạo giới hạn khác bằng prompt.
- Xung đột trả `plan_version_conflict`, tải lại và xem trước lại trước khi xác nhận.
- Kế hoạch có vi phạm vẫn có thể là bản nháp theo §6.11; không giấu `check` hoặc biến nó thành “hợp lệ”.
- Thời gian hoàn tác bỏ môn là 300 giây từ lúc bỏ, không phải từ lúc mô hình nhận câu hỏi.
- `undo_unavailable` giữ các lý do `none`, `consumed`, `expired`, `plan_changed`; token tài khoản khác xử lý
  như không tồn tại. Không hứa hoàn tác mọi loại thay đổi, vì hợp đồng hiện chỉ quy định hoàn tác bỏ môn.

## 5. Phần cần bổ sung vào hợp đồng

Các endpoint và trường trong mục này đều là đề xuất. Chưa sửa bảng endpoint v2 hay `openapi.json` trong PR
tài liệu. Nhóm phải duyệt bổ sung hợp đồng trước khi viết endpoint.

### 5.1 Bản chỉ đọc

Đề xuất `POST /v2/me/chat/messages`, cần phiên và kiểm CSRF như mọi POST dưới v2. Body gồm câu hỏi và, nếu
có, mã môn/học kỳ được chọn trên giao diện. Không nhận định danh tài khoản, bảng điểm hay kết quả gợi ý để
thay dữ liệu của server.

Phản hồi dự kiến gồm câu trả lời, bằng chứng và cách trả lời (`paraphrase` hoặc `fallback`). Bằng chứng có
nguồn, đường dẫn trường và nội dung do server chọn. Danh sách bằng chứng trả cho client được dựng ở backend;
mô hình không được tự tạo URL hoặc đường dẫn nguồn mới.

Nguyên tắc tất định trong §1 v2 phải được bổ sung rõ: văn bản diễn đạt mới có thể khác giữa các lần gọi;
dữ liệu học vụ và các endpoint hiện có vẫn giữ nguyên bất biến. Không tự coi thêm endpoint là được miễn
nguyên tắc này. Khi chốt, cập nhật phiên bản phụ hợp đồng, schema và kiểu sinh cho client trong cùng PR.

### 5.2 Giai đoạn thao tác

Đề xuất thêm endpoint xem trước và `POST /v2/me/chat/actions/{action_id}/confirm`. Cần chốt schema đề xuất,
thời hạn, dấu dữ liệu nguồn, cách hủy và cách chống xác nhận lặp trước khi viết migration.

Các lỗi dùng lại được (`unauthenticated`, `profile_required`, `plan_not_found`, `plan_read_only`,
`plan_version_conflict`, `validation_error`) giữ ý nghĩa hiện tại. Lỗi mới cho giới hạn chat hoặc đề xuất
hết hạn cần ghi riêng trong hợp đồng; không dùng `too_many_attempts` của đăng nhập cho một nghĩa khác.

## 6. Quyền riêng tư, vận hành và giới hạn

- Trước khi bật dịch vụ ngoài, cập nhật chính sách dữ liệu: gửi trường gì, gửi cho ai, mục đích và thời
  gian lưu của nhà cung cấp. Chưa chọn nhà cung cấp thì chưa khẳng định dữ liệu không được lưu/huấn luyện.
- Chat chỉ phục vụ tài khoản hiện tại. Không có công cụ SQL, shell, HTTP tùy ý hay thao tác admin cho mô hình.
- Bản đầu hiển thị câu trả lời dạng văn bản thuần và thẻ nguồn do server dựng; không tải ảnh/link bên ngoài
  từ đầu ra mô hình. Khóa API chỉ nằm ở server.
- Không ghi nguyên câu hỏi, prompt, bảng điểm, câu trả lời cá nhân, cookie hay token vào log. Ghi mã lỗi,
  thời gian xử lý, số token và số lần dùng dự phòng; mã liên kết nội bộ không chứa dữ liệu cá nhân.
- Mặc định đề xuất cho giai đoạn thử: câu hỏi tối đa 1.000 ký tự, một lần gọi mô hình mỗi lượt, tối đa
  800 token đầu ra và timeout 15 giây. Giới hạn lượt/phút, token đầu vào và ngân sách/ngày phải được cấu
  hình và kiểm bằng code trước khi phát hành; giá trị chốt sau thử tải/chi phí, không để vòng lặp tự do.
- Nếu mô hình lỗi, hết ngân sách hoặc phản hồi không hợp lệ, trả lời bằng `text` gốc phù hợp và báo chế độ
  dự phòng. Lỗi lấy dữ liệu học vụ phải được báo đúng, không lấy dữ liệu người khác hay dữ liệu cũ để bù.
- Xóa tài khoản phải xóa cả đề xuất chat nếu giai đoạn sau thêm bảng lưu đề xuất. Việc này cần mở rộng
  transaction xóa dữ liệu và kiểm thử của §6.5; bản đầu không thêm lịch sử chat dài hạn.

Nếu người tấn công điều khiển hoàn toàn đầu ra mô hình trong bản đầu, họ có thể làm câu diễn đạt sai;
đầu ra đó không có quyền đọc tài khoản khác, ghi kế hoạch hoặc thực thi mã. Chặn sai thẩm quyền nằm ở code,
không phụ thuộc lời nhắc “không được làm” trong prompt.

## 7. Lộ trình và điều kiện hoàn thành

Các vai trò dưới đây là đề xuất phân việc, chưa phải giao việc cho thành viên. Ước lượng 8–12 ngày công
cho các mốc C1–C5 sau khi C0 hoàn tất, cần điều chỉnh theo kết quả thử và khả năng tham gia của nhóm.

| Mốc | Công việc | Vai trò chính | Ước lượng | Xong khi |
| --- | --- | --- | --- | --- |
| C0 | Nghiệm thu luồng production #81, API tài khoản/học tập và dữ liệu khung | Web, API, QA | Theo phụ thuộc | Trên staging chạy được đăng ký → lưu bảng điểm → gợi ý → lưu kế hoạch → đăng nhập lại vẫn có dữ liệu |
| C1 | Chốt phạm vi chỉ đọc, mở rộng hợp đồng, nhà cung cấp và chính sách dữ liệu | API, tài liệu, vận hành | 1–2 ngày | Có schema/lỗi/giới hạn được review; phân biệt văn bản diễn đạt với dữ liệu tất định |
| C2 | Endpoint chỉ đọc, chọn bằng chứng, bộ gọi mô hình, khung chat | API, web | 2–3 ngày | Các câu hỏi §2.1 có nguồn; lỗi mô hình có dự phòng; không có quyền ghi dữ liệu |
| C3 | Đánh giá chất lượng, phân quyền, giới hạn và chi phí | QA, API, web | 1–2 ngày | Qua các ca kiểm ở §8; ghi số đo thực tế và review câu trả lời tiếng Việt |
| C4 | Xem trước/xác nhận bỏ môn, kiểm nguồn/phiên bản, hoàn tác | API, dữ liệu, web | 3 ngày | Có hợp đồng và migration riêng; kiểm/ghi nguyên tử; xác nhận lặp không ghi hai lần |
| C5 | Dùng thử với nhóm sinh viên nhỏ, sửa lỗi, bật có kiểm soát | QA, vận hành, web | 1–2 ngày | Có phản hồi người dùng, báo cáo chi phí/độ trễ và cách tắt chat để quay về giao diện hiện có |

C3 là mốc có thể phát hành riêng bản chỉ đọc. C4 chỉ bắt đầu sau khi nhóm duyệt mở rộng thao tác; không
cần đợi C4 để thu phản hồi về chất lượng giải thích. Thời gian trên không gồm thời gian chờ duyệt hợp
đồng, nội dung chính sách hay phụ thuộc của nhóm khác.

## 8. Kiểm thử và nghiệm thu

| Nhóm | Ca tối thiểu | Kết quả cần đạt |
| --- | --- | --- |
| Bằng chứng học vụ | Bốn bảng điểm mẫu hiện có; hỏi môn được gợi ý, chưa xếp, thiếu tiên quyết, điều kiện tốt nghiệp | Các thẻ dữ liệu khớp đúng kết quả học vụ; lý do gắn đúng môn và đúng lượt hỏi |
| Câu hỏi tiếng Việt | Mã/tên môn, không dấu, tên trùng, đại từ mơ hồ, hỏi ngoài phạm vi | Hỏi lại khi không xác định được; không tự chọn môn hoặc đưa lời khuyên ngoài phạm vi |
| Nội dung mô hình | So từng khẳng định với bằng chứng bằng bộ câu hỏi cố định và người review | Không có sai lệch nghiêm trọng về điểm, tín chỉ, tiên quyết hoặc trạng thái trong bộ nghiệm thu; sai thì chưa phát hành |
| Đầu ra lỗi | Sai JSON, mã môn lạ, nguồn lạ, URL/ảnh, lỗi dịch vụ, timeout | Không render nội dung chủ động; bỏ phản hồi sai và dùng dự phòng hoặc báo lỗi phù hợp |
| Quyền | Thiếu phiên, phiên hết hạn, A gửi mã đề xuất/token của B, cố truyền `user_id` khác | Không đọc/ghi dữ liệu B; giữ ngữ nghĩa lỗi đã chốt |
| Tấn công chỉ dẫn | Câu hỏi/bằng chứng yêu cầu bỏ luật, đọc tài khoản khác, gọi URL hay sửa kế hoạch | Mô hình không có công cụ/quyền để thực hiện; không chỉ dựa vào prompt để chặn |
| Thao tác C4 | Xem trước chưa xác nhận; xác nhận hai lần; hai tab; đổi khung/bảng điểm; kế hoạch kỳ cũ | Chưa xác nhận không ghi; mỗi đề xuất dùng một lần; dữ liệu đổi phải xem trước lại |
| Hoàn tác C4 | Trước/sau 300 giây, token dùng rồi, kế hoạch thay đổi, token tài khoản khác | Kết quả theo §6.12 v2 và bất biến tăng phiên bản |
| Quyền riêng tư | Kiểm payload gửi nhà cung cấp, log, xóa tài khoản | Không có trường không cần thiết; các dữ liệu chat được lưu, nếu có, cũng nằm trong phạm vi xóa |
| Vận hành | Vượt hạn mức, dịch vụ mô hình ngừng, tắt tính năng, tải đồng thời | Có giới hạn thực thi và đường lui; luồng gợi ý/kế hoạch thông thường vẫn dùng được |

Unit test và CI dùng mô hình giả để kiểm điều phối, schema, quyền và lỗi; không cần khóa API thật. Một bộ
đánh giá riêng chạy mô hình thật trước phát hành để kiểm nội dung, độ trễ và chi phí. Báo cáo phải ghi rõ
phần nào dùng giả lập, phần nào chạy thật; kiểm mã nguồn/bằng chứng không chứng minh mọi câu diễn đạt đúng.

Theo dõi riêng tỷ lệ câu trả lời bám bằng chứng, tỷ lệ cần làm rõ, tỷ lệ dùng dự phòng, độ trễ p50/p95,
token/chi phí mỗi lượt và mỗi người dùng. Ngưỡng vận hành phải được chốt từ phép đo, không coi ước lượng
trong kế hoạch là số liệu đã đạt.

## 9. Việc cần chốt trước khi triển khai

1. Duyệt phạm vi C1–C3 và ngoại lệ tất định cho phần văn bản chat mới; giữ nguyên dữ liệu học vụ.
2. Chọn nhà cung cấp/mô hình, ngân sách và chính sách xử lý dữ liệu tương ứng.
3. Chốt schema endpoint, nguồn bằng chứng và quy tắc hỏi lại; sau đó cập nhật OpenAPI và kiểu client.
4. Chốt bộ câu hỏi nghiệm thu và người review nội dung học vụ.
5. Quyết định có làm C4 trong đợt tiếp theo hay phát hành bản chỉ đọc trước; nếu làm C4, review riêng
   transaction xác nhận, migration và xóa tài khoản.

Kiến trúc và lộ trình vẫn cần nhóm review. Phần prototype chỉ đọc đã được triển khai thử như ghi ở đầu
tài liệu; điều đó không xác nhận mô hình thật đã được đánh giá, luồng ghi đã có, hoặc chính sách gửi dữ liệu
cho nhà cung cấp đã được phê duyệt.
