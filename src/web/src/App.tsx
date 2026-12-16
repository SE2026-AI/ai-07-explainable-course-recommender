import { Link, NavLink, Navigate, Route, Routes } from "react-router-dom";
import { createApiClient, type ApiClient } from "./api/client";
import { createLiveAccountClient } from "./api/v2/client";
import { createMockAccountClient } from "./api/v2/mock";
import type { AccountClient } from "./api/v2/types";
import { ErrorBanner } from "./components/ErrorBanner";
import { useApi } from "./lib/useApi";
import { AccountNav, AccountProvider, RequireAccount } from "./lib/account";
import { StudyArea } from "./components/AccountTabs";
import { AccountPage, LoginPage, MyProgressPage, MyTranscriptPage } from "./pages/AccountPages";
import { MyRecommendationsPage, MyPlanPage } from "./pages/MyPlanPages";
import { AdminPage } from "./pages/AdminPage";
import { DataPolicyPage } from "./pages/DataPolicyPage";
import { CatalogPage } from "./pages/CatalogPage";
import { DataIssuesPage } from "./pages/DataIssuesPage";
import { StudentPickerPage } from "./pages/StudentPickerPage";
import { TranscriptEntryPage } from "./pages/TranscriptEntryPage";
import { TranscriptRecommendationsPage } from "./pages/TranscriptRecommendationsPage";
import { TranscriptWizardPage } from "./pages/TranscriptWizardPage";
import { CourseStatusPage } from "./pages/student/CourseStatusPage";
import { GraphPage } from "./pages/student/GraphPage";
import { PlanPage } from "./pages/student/PlanPage";
import { ProfilePage } from "./pages/student/ProfilePage";
import { RecommendationsPage } from "./pages/student/RecommendationsPage";
import { StudentLayout } from "./pages/student/StudentLayout";

const defaultClient = createApiClient();
const defaultAccountClient = (import.meta.env.PROD || import.meta.env.VITE_API_MODE === "live") ? createLiveAccountClient() : createMockAccountClient();

export default function App({ client = defaultClient, accountClient = defaultAccountClient }: { client?: ApiClient; accountClient?: AccountClient }) {
  const [meta, retryMeta] = useApi((s) => client.meta(s), [client]);
  return (
    <AccountProvider api={accountClient}><div className="app-shell">
      <a className="skip-link" href="#main">
        Chuyển đến nội dung chính
      </a>
      <header className="top">
        <div className="top-inner">
          <Link to="/" className="brand" aria-label="Trang chủ: Gợi ý học phần có giải thích">
            <img src="/hus-logo.png" alt="Trường Đại học Khoa học Tự nhiên, ĐHQGHN" className="brand-logo" />
            <span className="brand-divider" aria-hidden="true" />
            <h1 className="brand-title">Gợi ý học phần có giải thích</h1>
          </Link>
          <nav aria-label="Điều hướng chính" className="top-tools">
            <NavLink to="/" end>
              Tự nhập bảng điểm
            </NavLink>
            {!import.meta.env.PROD && <NavLink to="/students">Sinh viên mẫu</NavLink>}
            <NavLink to="/catalog">Khung chương trình</NavLink>
            <NavLink to="/data-issues">Vấn đề dữ liệu</NavLink>
            <AccountNav />
            {!import.meta.env.PROD && client.mode === "mock" && <span className="badge mock">mock</span>}
          </nav>
        </div>
      </header>
      <main className="main app-main" id="main">
        {meta.state === "error" && <ErrorBanner error={meta.error} onRetry={retryMeta} />}
        {!import.meta.env.PROD && client.mode === "mock" && (
          <p className="banner info">
            Chế độ mock: phát lại nguyên văn ví dụ trong api-contract.md, không phụ thuộc mã sinh viên, học kỳ hay trọng
            số đã chọn.
          </p>
        )}
        <Routes>
          <Route path="/quan-tri" element={<RequireAccount><AdminPage /></RequireAccount>} />
          <Route path="/chinh-sach-du-lieu" element={<DataPolicyPage />} />
          <Route path="/cua-toi/goi-y" element={<RequireAccount><StudyArea><MyRecommendationsPage /></StudyArea></RequireAccount>} />
          <Route path="/cua-toi/ke-hoach" element={<RequireAccount><StudyArea><MyPlanPage client={client} /></StudyArea></RequireAccount>} />
          <Route path="/dang-nhap" element={<LoginPage />} />
          <Route path="/dang-ky" element={<LoginPage register />} />
          <Route path="/tai-khoan" element={<RequireAccount><AccountPage client={client} /></RequireAccount>} />
          <Route path="/cua-toi" element={<RequireAccount><StudyArea><MyTranscriptPage client={client} /></StudyArea></RequireAccount>} />
          <Route path="/cua-toi/tien-trinh" element={<RequireAccount><StudyArea><MyProgressPage client={client} /></StudyArea></RequireAccount>} />
          <Route path="/" element={<TranscriptWizardPage client={client} />} />
          <Route path="/bang-diem" element={<TranscriptEntryPage client={client} />} />
          <Route path="/goi-y" element={<TranscriptRecommendationsPage client={client} />} />
          {!import.meta.env.PROD && <>
          <Route path="/students" element={<StudentPickerPage client={client} />} />
          <Route path="/students/:uni/:student" element={<StudentLayout client={client} />}>
            <Route index element={<Navigate to="profile" replace />} />
            <Route path="profile" element={<ProfilePage />} />
            <Route path="status" element={<CourseStatusPage />} />
            <Route path="recommendations" element={<RecommendationsPage />} />
            <Route path="plan" element={<PlanPage />} />
            <Route path="graph" element={<GraphPage />} />
          </Route>
          </>}
          <Route path="/catalog" element={<CatalogPage client={client} />} />
          <Route path="/data-issues" element={<DataIssuesPage client={client} />} />
          <Route
            path="*"
            element={
              <section className="panel">
                <h2>Không tìm thấy trang</h2>
                <p>Đường dẫn này không tồn tại hoặc đã được đổi.</p>
                <Link to="/">Về trang chủ</Link>
              </section>
            }
          />
        </Routes>
        {!import.meta.env.PROD && accountClient.mode === "mock" && <p className="banner info account-mock-note">Tài khoản v2 đang dùng mock: chỉ nhập thông tin giả, không dùng mật khẩu thật. Mock không kiểm tra mật khẩu khi đăng nhập và không lưu dữ liệu sau khi tải lại trang. Tiến trình, gợi ý và kiểm tra kế hoạch là phản hồi mẫu, không phải kết quả tính từ bảng điểm vừa lưu.</p>}
      </main>
      <footer className="foot">
        <div className="foot-inner">
          <span>AI-07 · Công cụ hỗ trợ lập kế hoạch học tập, không phải hệ thống chính thức của trường.</span>
          <Link to="/chinh-sach-du-lieu">Chính sách dữ liệu</Link>
          {/* §6.1: hiện algorithm_version để truy được nguyên nhân khi kết quả gợi ý thay đổi. */}
          {meta.state === "ok" && (
            <span className="mono" data-testid="meta">
              API {meta.data.api_version} · thuật toán {meta.data.algorithm} {meta.data.algorithm_version} · học kỳ mặc
              định {meta.data.default_term}
            </span>
          )}
        </div>
      </footer>
    </div></AccountProvider>
  );
}
