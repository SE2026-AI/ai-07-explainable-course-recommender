import { useState } from "react";
import { ApiError } from "../api/errors";
import type { AdminCurriculum, User } from "../api/v2/types";
import { ErrorBanner } from "../components/ErrorBanner";
import { useAccount } from "../lib/account";
import { useApi } from "../lib/useApi";

/** Trạng thái khung theo hợp đồng v2 §7 (API-8): `draft` → `active` → `retired`. */
const STATUS_LABEL: Record<string, string> = { draft: "Nháp", active: "Đang dùng", retired: "Ngừng dùng" };
const ROLE_LABEL: Record<string, string> = { student: "Sinh viên", admin: "Quản trị viên" };

export function AdminPage() {
  const { session } = useAccount();
  if (session?.user.role !== "admin") return <p role="alert">Bạn không có quyền quản trị.</p>;
  return <AdminEditor />;
}

function AdminEditor() {
  const { api } = useAccount();
  const [catalog, retry] = useApi((s) => api.adminCurricula(s), [api]);
  const [email, setEmail] = useState("");
  const [users, setUsers] = useState<User[]>([]);
  const [searched, setSearched] = useState(false);
  const [reset, setReset] = useState<User | null>(null);
  const [password, setPassword] = useState("");
  const [replace, setReplace] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [confirm, setConfirm] = useState<{ curriculum: AdminCurriculum; action: "activate" | "retire" } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  async function operation(action: () => Promise<void>) {
    setBusy(true); setError(null); setNotice("");
    try { await action(); } catch (e) { setError(e); } finally { setBusy(false); }
  }
  const details = error instanceof ApiError && Array.isArray(error.details.errors) ? error.details.errors : [];
  return <div className="account-page"><section className="panel">
    <h2>Quản trị khung chương trình</h2>
    {catalog.state === "error" && <ErrorBanner error={catalog.error} onRetry={retry} />}
    {(catalog.state === "idle" || catalog.state === "loading") && <p role="status">Đang tải khung chương trình…</p>}
    {catalog.state === "ok" && <div className="table-scroll"><table className="admin-table"><thead><tr><th>Khung</th><th>Trạng thái</th><th>Số sinh viên</th><th>Thao tác</th></tr></thead><tbody>
      {catalog.data.curricula.map((c) => <tr key={c.curriculum_code}><td><strong>{c.name}</strong> · ngành {c.major_code} · {c.total_credits} tín chỉ<br /><span className="mono">{c.curriculum_code}</span></td><td><span className={`status-tag status-${c.status}`}>{STATUS_LABEL[c.status] ?? c.status}</span></td><td>{c.student_count}</td><td>
        {c.status === "draft" && <><button disabled={busy} onClick={() => setReplace(c.curriculum_code)}>Thay gói {c.curriculum_code}</button><button disabled={busy} onClick={() => setConfirm({ curriculum: c, action: "activate" })}>Kích hoạt {c.curriculum_code}</button></>}
        {c.status === "active" && <button disabled={busy} onClick={() => setConfirm({ curriculum: c, action: "retire" })}>Ngừng {c.curriculum_code}</button>}
      </td></tr>)}
    </tbody></table></div>}
    {confirm && <div role="alertdialog" aria-label="Xác nhận đổi trạng thái khung">
      <p>{confirm.action === "activate" ? "Kích hoạt" : "Ngừng"} {confirm.curriculum.curriculum_code}? Có {confirm.curriculum.student_count} sinh viên đang chọn khung này.</p>
      <button disabled={busy} onClick={() => void operation(async () => { await api.curriculumStatus(confirm.curriculum.curriculum_code, confirm.action); setConfirm(null); retry(); setNotice("Đã cập nhật trạng thái khung."); })}>Xác nhận đổi trạng thái</button>
      <button disabled={busy} onClick={() => setConfirm(null)}>Hủy</button>
    </div>}
    <form aria-label="Tải gói chương trình" onSubmit={(e) => { e.preventDefault(); void operation(async () => {
      if (!file) return;
      if (file.size > 2 * 1024 * 1024) throw new Error("Gói JSON không được vượt 2 MB.");
      let body: unknown;
      try { body = JSON.parse(await file.text()); } catch { throw new Error("File không phải JSON hợp lệ."); }
      if (!body || typeof body !== "object" || Array.isArray(body)) throw new Error("Gói phải là một đối tượng JSON.");
      await api.importCurriculum(body as Record<string, unknown>, replace || undefined); setFile(null); setReplace(""); retry(); setNotice("Đã lưu gói ở trạng thái nháp.");
    }); }}>
      <h3>{replace ? `Thay gói nháp ${replace}` : "Tải gói chương trình mới"}</h3>
      <label>Gói chương trình JSON<input key={notice} type="file" accept=".json,application/json" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      <button disabled={busy || !file}>{replace ? "Lưu thay gói nháp" : "Tải gói lên"}</button>
      {replace && <button type="button" disabled={busy} onClick={() => setReplace("")}>Chuyển sang thêm khung mới</button>}
    </form>
  </section><section className="panel account-form">
    <h2>Tra cứu tài khoản</h2>
    <form onSubmit={(e) => { e.preventDefault(); setUsers([]); setSearched(false); setReset(null); setPassword(""); void operation(async () => { setUsers((await api.adminUsers(email.trim())).users); setSearched(true); }); }}>
      <label>Email cần tìm<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label><button disabled={busy}>Tìm tài khoản</button>
    </form>
    {searched && users.length === 0 && <p>Không tìm thấy tài khoản.</p>}
    <ul>{users.map((u) => <li key={u.user_id}>{u.email} · {ROLE_LABEL[u.role] ?? u.role} <button disabled={busy} onClick={() => { setReset(u); setPassword(""); }}>Đặt lại mật khẩu cho {u.email}</button></li>)}</ul>
    {reset && <form aria-label="Đặt lại mật khẩu" onSubmit={(e) => { e.preventDefault(); void operation(async () => { await api.resetPassword(reset.user_id, password); setPassword(""); setReset(null); setNotice("Đã đặt lại mật khẩu và đăng xuất mọi phiên của tài khoản."); }); }}>
      <p>Đặt lại mật khẩu cho {reset.email}. Mọi phiên đăng nhập của người này sẽ bị đăng xuất.</p>
      <label>Mật khẩu tạm thời<input type="password" autoComplete="new-password" minLength={8} maxLength={128} required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
      <button disabled={busy}>Xác nhận đặt lại mật khẩu</button><button type="button" disabled={busy} onClick={() => { setReset(null); setPassword(""); }}>Hủy</button>
    </form>}
  </section>
    {notice && <p role="status">{notice}</p>}{error !== null && <ErrorBanner error={error} />}
    {details.length > 0 && <ul aria-label="Lỗi trong gói chương trình">{details.map((item, i) => {
      if (!item || typeof item !== "object") return null;
      const row = item as Record<string, unknown>;
      return <li key={i}><code>{String(row.path ?? "")}</code>: {String(row.message ?? "")}</li>;
    })}</ul>}
  </div>;
}
