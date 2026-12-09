import { Link } from "react-router-dom";

export function DataPolicyPage() {
  return <article className="panel data-policy">
    <h2>Chính sách dữ liệu</h2>
    <p>AI-07 là dự án hỗ trợ lập kế hoạch học tập, không phải hệ thống chính thức của trường và không thực hiện đăng ký học phần.</p>
    <h3>Dữ liệu và mục đích sử dụng</h3>
    <p>Khi dùng tài khoản, hệ thống lưu email, mật khẩu đã băm, khung chương trình, khóa nhập học nếu bạn cung cấp, bảng điểm và kế hoạch học kỳ. Hệ thống không yêu cầu họ tên hay mã sinh viên. Bảng điểm và kế hoạch dùng để tính tiến trình, gợi ý và kiểm tra kế hoạch cho chính bạn.</p>
    <p>Để chặn dò mật khẩu, mỗi lần đăng nhập được ghi kèm email và địa chỉ IP đã băm bằng khóa bí mật của máy chủ; địa chỉ IP gốc không được lưu, và các bản ghi này tự xóa sau một ngày. Sau khi đăng nhập, trình duyệt giữ một cookie phiên mà trang web không đọc được bằng JavaScript; phiên hết hạn sau 7 ngày hoặc khi bạn đăng xuất.</p>
    <p>Nhật ký của máy chủ không chứa mật khẩu, cookie, bảng điểm hay kế hoạch; email trong nhật ký được che bớt.</p>
    <p>Gợi ý được tính bằng các luật học vụ và tiêu chí xếp hạng ngay trên máy chủ của dự án. Hệ thống không gửi dữ liệu của bạn tới bất kỳ dịch vụ AI hay bên thứ ba nào.</p>
    <p>Luồng dùng thử không cần tài khoản gửi bảng điểm để tính kết quả, không lưu lên máy chủ. Bản nháp có thể lưu trong trình duyệt; hãy xóa dữ liệu trang trên thiết bị dùng chung.</p>
    <h3>Truy cập và thời gian lưu</h3>
    <p>Bảng điểm và kế hoạch gắn với tài khoản đăng nhập. Quản trị viên có thể tra email và đặt lại mật khẩu; người vận hành có quyền truy cập cơ sở dữ liệu để vận hành và sao lưu. Dữ liệu được giữ để bạn tiếp tục sử dụng ở lần đăng nhập sau, cho đến khi bạn xóa tài khoản.</p>
    <h3>Xuất và xóa dữ liệu</h3>
    <p>Bạn có thể xuất bảng điểm JSON từ <Link to="/cua-toi">Bảng điểm của tôi</Link>. Trong <Link to="/tai-khoan">Tài khoản</Link>, bạn có thể xuất thêm hồ sơ và mọi kế hoạch học kỳ dưới dạng JSON. Chức năng xóa tài khoản yêu cầu mật khẩu xác nhận, rồi xóa cùng lúc tài khoản, mọi phiên đăng nhập, hồ sơ, bảng điểm, kế hoạch, lịch sử kế hoạch và các bản ghi đăng nhập của email đó trong dữ liệu đang phục vụ.</p>
    <h3>Liên hệ</h3>
    <p>Gửi câu hỏi cho nhóm qua <a href="https://github.com/SE2026-AI/ai-07-explainable-course-recommender/issues">trang liên hệ của dự án</a>. Không đăng mật khẩu hay bảng điểm cá nhân lên trang công khai này.</p>
    <p className="banner info">Nội dung thời hạn lưu bản sao lưu và đầu mối liên hệ riêng đang chờ nhóm vận hành xác nhận trước khi phát hành chính thức.</p>
  </article>;
}
