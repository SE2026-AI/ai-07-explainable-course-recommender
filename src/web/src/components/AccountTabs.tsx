import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useAccount } from "../lib/account";

const TABS = [
  { to: "/cua-toi", label: "Bảng điểm", end: true },
  { to: "/cua-toi/tien-trinh", label: "Tiến trình" },
  { to: "/cua-toi/goi-y", label: "Gợi ý kỳ tới" },
  { to: "/cua-toi/ke-hoach", label: "Kế hoạch" },
];

/**
 * Khung chung của bốn trang học tập trong tài khoản: một hàng tab thay cho các liên kết rải rác ở từng trang.
 * Chưa chọn khung thì các trang tự chuyển sang /tai-khoan, nên không vẽ tab.
 */
export function StudyArea({ children }: { children: ReactNode }) {
  const { session } = useAccount();
  const profile = session?.profile;
  if (!profile) return children;
  return <div className="study-area">
    <div className="study-bar">
      <nav aria-label="Học tập của tôi" className="study-tabs">
        {TABS.map((t) => <NavLink key={t.to} to={t.to} end={t.end}>{t.label}</NavLink>)}
      </nav>
      <p className="study-meta">
        <span className="mono">{profile.curriculum_code}</span> · đã học {profile.semesters_completed} kỳ
      </p>
    </div>
    {children}
  </div>;
}
