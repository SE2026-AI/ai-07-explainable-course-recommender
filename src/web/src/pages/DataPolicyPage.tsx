import { Link } from "react-router-dom";

const ISSUES = "https://github.com/SE2026-AI/ai-07-explainable-course-recommender/issues";

/** DOC-1: chính sách dữ liệu, khớp hợp đồng v2 §2.5 và cấu hình vận hành trong docs/setup.md. */
export function DataPolicyPage() {
  return <article className="panel data-policy">
    <h2>Chính sách dữ liệu</h2>
    <p className="muted">Áp dụng từ ngày 16/12/2026.</p>
    <p>AI-07 là dự án của một nhóm sinh viên, giúp lập kế hoạch học tập theo khung chương trình. Đây không phải hệ thống chính thức của trường và không thực hiện đăng ký học phần.</p>
    <ul className="policy-summary" aria-label="Tóm tắt">
      <li>Dùng thử không cần tài khoản, bảng điểm không được lưu trên máy chủ.</li>
      <li>Tài khoản chỉ cần email và mật khẩu, không hỏi họ tên hay mã sinh viên.</li>
      <li>Bạn tự tải về hoặc xóa toàn bộ dữ liệu của mình bất cứ lúc nào.</li>
      <li>Dữ liệu không được bán hay chia sẻ cho bên thứ ba.</li>
    </ul>

    <h3>Dữ liệu được lưu</h3>
    <p>Khi bạn có tài khoản, hệ thống lưu email, mật khẩu đã băm, khung chương trình, khóa nhập học nếu bạn nhập, bảng điểm và kế hoạch học kỳ. Các dữ liệu này chỉ dùng để tính tiến trình, gợi ý và kiểm tra kế hoạch cho chính bạn.</p>
    <p>Ở chế độ dùng thử, bảng điểm được gửi lên máy chủ để tính kết quả rồi bỏ đi. Bản nháp nằm trong trình duyệt của bạn; nếu dùng máy chung, hãy xóa dữ liệu trang khi dùng xong.</p>

    <h3>Đăng nhập và phiên</h3>
    <p>Để chặn dò mật khẩu, mỗi lần đăng nhập được ghi lại kèm email và địa chỉ IP đã băm bằng khóa bí mật của máy chủ. Hệ thống không lưu địa chỉ IP gốc, và các bản ghi này tự xóa sau một ngày.</p>
    <p>Sau khi đăng nhập, trình duyệt giữ một cookie phiên mà mã JavaScript trên trang không đọc được. Phiên hết hạn sau 7 ngày hoặc khi bạn đăng xuất. Trang không dùng cookie quảng cáo hay công cụ theo dõi.</p>

    <h3>Cách tính gợi ý</h3>
    <p>Gợi ý được tính bằng luật học vụ và tiêu chí xếp hạng ngay trên máy chủ của dự án. Hệ thống không gửi dữ liệu của bạn tới bất kỳ dịch vụ AI hay bên thứ ba nào; phông chữ và mọi tài nguyên của trang cũng được tải từ chính máy chủ này.</p>

    <h3>Ai có thể xem dữ liệu</h3>
    <p>Trang quản trị chỉ cho phép tra cứu tài khoản theo email và đặt lại mật khẩu, không có chức năng xem bảng điểm hay kế hoạch. Thành viên nhóm vận hành có quyền truy cập cơ sở dữ liệu, chỉ để vận hành, khắc phục sự cố và sao lưu.</p>
    <p>Nhật ký máy chủ không ghi địa chỉ truy cập, mật khẩu, cookie, bảng điểm hay kế hoạch. Email trong nhật ký lỗi được che bớt, ví dụ <span className="mono">s***@hus.edu.vn</span>. Nhật ký được ghi đè theo dung lượng.</p>

    <h3>Thời gian lưu</h3>
    <ul>
      <li>Tài khoản, bảng điểm và kế hoạch: đến khi bạn xóa tài khoản.</li>
      <li>Bản ghi đăng nhập: một ngày.</li>
      <li>Bản sao lưu cơ sở dữ liệu: tạo mỗi ngày và giữ 14 ngày; bản sao cất ngoài máy chủ được mã hóa. Dữ liệu đã xóa biến mất khỏi mọi bản sao lưu chậm nhất sau 14 ngày.</li>
      <li>Khi dự án ngừng hoạt động, toàn bộ dữ liệu và bản sao lưu được xóa trong vòng 30 ngày.</li>
    </ul>

    <h3>Tải về và xóa dữ liệu</h3>
    <p>Bạn có thể xuất bảng điểm dạng JSON ở trang <Link to="/cua-toi">Bảng điểm</Link>, và tải toàn bộ hồ sơ, bảng điểm cùng mọi kế hoạch ở trang <Link to="/tai-khoan">Tài khoản</Link>. Xóa tài khoản cần nhập mật khẩu; thao tác này xóa ngay tài khoản, mọi phiên đăng nhập, hồ sơ, bảng điểm, kế hoạch, lịch sử kế hoạch và các bản ghi đăng nhập của email đó.</p>

    <h3>Liên hệ và thay đổi</h3>
    <p>Câu hỏi về dữ liệu xin gửi qua <a href={ISSUES}>trang issue của dự án trên GitHub</a>. Trang này công khai, vì vậy đừng đăng mật khẩu, bảng điểm hay thông tin cá nhân. Khi chính sách thay đổi, nội dung mới và ngày áp dụng sẽ được cập nhật tại đây.</p>
  </article>;
}
