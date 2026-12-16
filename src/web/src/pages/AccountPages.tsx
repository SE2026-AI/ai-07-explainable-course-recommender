import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import type { ApiClient } from "../api/client";
import { ApiError } from "../api/errors";
import type { Profile, ProfileIn, SavedTranscript } from "../api/v2/types";
import { CurriculumPicker } from "../components/CurriculumPicker";
import { ErrorBanner } from "../components/ErrorBanner";
import { ProgressBar } from "../components/ProgressBar";
import { safeReturnTo, useAccount } from "../lib/account";
import { vn } from "../lib/format";
import { fromBody, incompleteRows, toBody } from "../lib/transcriptDraft";
import { useApi } from "../lib/useApi";
import { TranscriptEntry } from "./TranscriptEntryPage";

function FieldError({ error, field }: { error: unknown; field: string }) {
  const message = error instanceof ApiError ? error.fieldErrors[field] : undefined;
  return message ? <small role="alert" className="field-error">{message}</small> : null;
}

export function LoginPage({ register = false }: { register?: boolean }) {
  const { api, session, refresh } = useAccount();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const next = safeReturnTo(params.get("next"));
  if (session) return <Navigate to={next} replace />;
  async function submit(event: FormEvent) {
    event.preventDefault(); if (register && !consent) return; setError(null); setBusy(true);
    try {
      await api[register ? "register" : "login"]({ email, password });
      setPassword(""); await refresh(); navigate(next, { replace: true });
    } catch (e) { setError(e); }
    finally { setBusy(false); }
  }
  return <section className="panel account-form login-panel">
    <h2>{register ? "Tạo tài khoản" : "Đăng nhập"}</h2>
    <p className="muted">{register ? "Lưu bảng điểm và kế hoạch học kỳ để dùng lại ở lần sau." : "Mở bảng điểm và kế hoạch bạn đã lưu."}</p>
    <form onSubmit={(e) => void submit(e)}>
      <label>Email<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
      <FieldError error={error} field="email" />
      <label>Mật khẩu<input type="password" autoComplete={register ? "new-password" : "current-password"} minLength={8} maxLength={128} required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
      <FieldError error={error} field="password" />
      {register && <label className="policy-consent"><input type="checkbox" required checked={consent} onChange={(e) => setConsent(e.target.checked)} />Tôi đồng ý với <Link to="/chinh-sach-du-lieu" target="_blank" rel="noopener noreferrer">chính sách dữ liệu</Link>.</label>}
      {error !== null && <ErrorBanner error={error} />}
      {error instanceof ApiError && error.code === "too_many_attempts" && typeof error.details.retry_after_seconds === "number" && <p>Thử lại sau khoảng {error.details.retry_after_seconds} giây.</p>}
      <button className="primary" disabled={busy}>{busy ? "Đang xử lý…" : register ? "Đăng ký" : "Đăng nhập"}</button>
    </form>
    <p><Link to={`${register ? "/dang-nhap" : "/dang-ky"}?next=${encodeURIComponent(next)}`}>{register ? "Đã có tài khoản? Đăng nhập" : "Chưa có tài khoản? Đăng ký"}</Link></p>
    {!register && <p className="muted">Quên mật khẩu? Liên hệ quản trị viên để được đặt lại.</p>}
  </section>;
}

export function AccountPage({ client }: { client: ApiClient }) {
  const { api, session, refresh, clear } = useAccount();
  const profile = session!.profile;
  const [catalog, retry] = useApi((signal) => client.curricula("HUS", signal), [client]);
  const [curriculum, setCurriculum] = useState(profile?.curriculum_code ?? "");
  const [cohort, setCohort] = useState(profile?.cohort_year?.toString() ?? "");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState<ProfileIn | null>(null);
  const [confirmedProfile, setConfirmedProfile] = useState<ProfileIn | null>(null);
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const navigate = useNavigate();
  async function operation(action: () => Promise<void>) {
    setBusy(true); setError(null); setMessage("");
    try { await action(); } catch (e) { setError(e); } finally { setBusy(false); }
  }
  async function choose(event: FormEvent) {
    event.preventDefault();
    const body: ProfileIn = { curriculum_code: curriculum, ...(cohort ? { cohort_year: Number(cohort) } : {}) };
    if (profile && body.curriculum_code !== profile.curriculum_code) {
      await operation(async () => {
        // Bảng điểm còn kết quả thì API trả 409 `transcript_not_empty` (§6.3), nên hỏi xóa bảng điểm trước;
        // hộp đó đã nói kế hoạch cũng bị xóa. Chỉ khi bảng điểm trống mới hỏi riêng về kế hoạch.
        const { results = [] } = await api.transcript();
        if (results.length) { setPending(body); return; }
        const { plans = [] } = await api.plans();
        if (plans.length) setConfirmedProfile(body);
        else await updateProfile(body);
      });
      return;
    }
    await operation(() => updateProfile(body));
  }
  async function updateProfile(body: ProfileIn) {
      try { await api.profile(body); await refresh(); setMessage("Đã lưu khung chương trình."); }
      catch (e) { if (e instanceof ApiError && e.code === "transcript_not_empty") setPending(body); throw e; }
  }
  const exportData = () => void operation(async () => {
    const account = await api.me();
    const transcript = account.profile ? await api.transcript() : null;
    const plans = account.profile ? ((await api.plans()).plans ?? []) : [];
    const url = URL.createObjectURL(new Blob([JSON.stringify({ ...account, transcript, plans }, null, 2)], { type: "application/json" }));
    const link = document.createElement("a"); link.href = url; link.download = "du-lieu-tai-khoan.json"; link.click(); URL.revokeObjectURL(url);
    setMessage("Đã tải dữ liệu tài khoản về máy.");
  });
  return <div className="account-page">
    <header className="page-head">
      <div><h2>Tài khoản</h2><p className="muted">{session!.user.email}</p></div>
      {profile && <Link className="button-link" to="/cua-toi">Mở bảng điểm</Link>}
    </header>
    {message && <p role="status" className="banner info">{message}</p>}
    {error !== null && !pending && !confirmedProfile && <ErrorBanner error={error} />}
    <div className="account-grid">
      <section className="panel account-form">
        <h3>Khung chương trình của tôi</h3>
        {!profile && <p className="banner info">Chọn khung chương trình để bắt đầu nhập bảng điểm.</p>}
        {catalog.state === "error" && <ErrorBanner error={catalog.error} onRetry={retry} />}
        {(catalog.state === "idle" || catalog.state === "loading") && <p role="status">Đang tải danh sách khung…</p>}
        <form onSubmit={(e) => void choose(e)}>
          {catalog.state === "ok" && <CurriculumPicker curricula={catalog.data.filter((c) => c.university_code === "HUS")} value={curriculum} onChange={setCurriculum} />}
          <FieldError error={error} field="curriculum_code" />
          <label>Khóa nhập học (không bắt buộc)<input type="number" min={2000} max={2100} step={1} placeholder="Ví dụ: 2022" value={cohort} onChange={(e) => setCohort(e.target.value)} /></label>
          <FieldError error={error} field="cohort_year" />
          <button className="primary" disabled={busy || catalog.state !== "ok"}>Lưu khung chương trình</button>
        </form>
        {confirmedProfile && <div role="alertdialog" aria-label="Đổi khung và xóa kế hoạch" className="confirm-box">
          <p>Đổi khung sẽ xóa mọi kế hoạch học kỳ đã lưu.</p>
          <div className="row">
            <button className="danger" disabled={busy} onClick={() => void operation(async () => { const body = confirmedProfile; setConfirmedProfile(null); await updateProfile(body); })}>Đổi khung và xóa kế hoạch</button>
            <button className="ghost" disabled={busy} onClick={() => setConfirmedProfile(null)}>Giữ khung hiện tại</button>
          </div>
        </div>}
        {pending && <div role="alertdialog" aria-label="Đổi khung và xóa bảng điểm" className="confirm-box">
          <h4>Bảng điểm hiện tại thuộc khung cũ</h4>
          <p>Đổi khung sẽ xóa bảng điểm và mọi kế hoạch học kỳ. Nếu cần giữ lại, hãy xuất file JSON ở trang Bảng điểm trước.</p>
          <div className="row">
            <button className="danger" disabled={busy} onClick={() => void operation(async () => {
              await api.saveTranscript({ semesters_completed: profile?.semesters_completed ?? 0, results: [] });
              await api.profile(pending); setPending(null); await refresh(); setMessage("Đã xóa bảng điểm và đổi khung.");
            })}>Xóa bảng điểm và đổi khung</button>
            <button className="ghost" disabled={busy} onClick={() => setPending(null)}>Giữ khung hiện tại</button>
          </div>
        </div>}
      </section>
      <div className="account-side">
        <section className="panel account-form">
          <h3>Đổi mật khẩu</h3>
          <form onSubmit={(e) => { e.preventDefault(); void operation(async () => {
            await api.password({ current_password: currentPassword, new_password: newPassword });
            setCurrentPassword(""); setNewPassword(""); setMessage("Đã đổi mật khẩu. Các thiết bị khác đã bị đăng xuất.");
          }); }}>
            <label>Mật khẩu hiện tại<input type="password" autoComplete="current-password" required maxLength={128} value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} /></label>
            <FieldError error={error} field="current_password" />
            <label>Mật khẩu mới<input type="password" autoComplete="new-password" minLength={8} maxLength={128} required value={newPassword} onChange={(e) => setNewPassword(e.target.value)} /></label>
            <FieldError error={error} field="new_password" />
            <button className="secondary" disabled={busy}>Đổi mật khẩu</button>
          </form>
        </section>
        <section className="panel account-form">
          <h3>Dữ liệu của bạn</h3>
          <p className="muted">Tải về một file JSON gồm hồ sơ, bảng điểm và mọi kế hoạch học kỳ. Xem thêm ở <Link to="/chinh-sach-du-lieu">chính sách dữ liệu</Link>.</p>
          <button className="secondary" disabled={busy} onClick={exportData}>Tải dữ liệu tài khoản</button>
        </section>
        <section className="panel account-form danger-zone">
          <h3>Xóa tài khoản</h3>
          <p className="muted">Tài khoản, bảng điểm và kế hoạch sẽ bị xóa vĩnh viễn, không khôi phục được.</p>
          {!deleteOpen ? <button className="secondary" onClick={() => setDeleteOpen(true)}>Xóa tài khoản…</button> :
            <form aria-label="Xác nhận xóa tài khoản" onSubmit={(e) => { e.preventDefault(); void operation(async () => {
              await api.deleteAccount({ password: deletePassword }); setDeletePassword(""); clear(); navigate("/dang-nhap", { replace: true });
            }); }}>
              <label>Nhập mật khẩu để xác nhận<input type="password" autoComplete="current-password" required maxLength={128} value={deletePassword} onChange={(e) => setDeletePassword(e.target.value)} /></label>
              <div className="row">
                <button className="danger" disabled={busy}>Xóa vĩnh viễn tài khoản</button>
                <button type="button" className="ghost" disabled={busy} onClick={() => { setDeleteOpen(false); setDeletePassword(""); }}>Hủy</button>
              </div>
            </form>}
        </section>
      </div>
    </div>
  </div>;
}

export function MyTranscriptPage({ client }: { client: ApiClient }) {
  const { session } = useAccount();
  if (!session!.profile) return <Navigate to="/tai-khoan" replace />;
  return <SavedTranscript key={session!.user.user_id + session!.profile.curriculum_code} client={client} profile={session!.profile} />;
}

function SavedTranscript({ client, profile }: { client: ApiClient; profile: Profile }) {
  const { api, refresh } = useAccount();
  const [stored, retry] = useApi((signal) => api.transcript(signal), [api, profile.curriculum_code]);
  if (stored.state === "error") return <ErrorBanner error={stored.error} onRetry={retry} />;
  if (stored.state !== "ok") return <p role="status">Đang tải bảng điểm đã lưu…</p>;
  return <SavedEditor key={profile.curriculum_code} client={client} stored={stored.data} refresh={refresh} />;
}
function SavedEditor({ client, stored, refresh }: { client: ApiClient; stored: SavedTranscript; refresh(): Promise<void> }) {
  const { api } = useAccount();
  const [semesters, setSemesters] = useState(stored.semesters_completed);
  const [initial, setInitial] = useState(stored);
  const [revision, setRevision] = useState(0);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [legacy, setLegacy] = useState(() => {
    if (stored.updated_at || (stored.results ?? []).length) return null;
    try {
      const raw = localStorage.getItem(`ai07.transcript.HUS.${stored.curriculum_code}`);
      const parsed = raw ? fromBody(JSON.parse(raw)) : null;
      return parsed && Object.keys(parsed.draft).length ? parsed : null;
    } catch { return null; }
  });
  useEffect(() => { setNotice(""); }, [semesters]);
  return <>
    {legacy && <section className="panel callout" role="region" aria-label="Bản nháp trên trình duyệt">
      <h3>Trình duyệt này còn một bản nháp bảng điểm</h3>
      <p>Bản nháp có {Object.keys(legacy.draft).length} môn của khung này và chưa được lưu lên tài khoản. Chỉ đưa lên nếu đây là bảng điểm của bạn.</p>
      <button disabled={busy} onClick={() => {
        if (!Number.isInteger(legacy.semesters) || legacy.semesters < 0 || legacy.semesters > 12 || incompleteRows(legacy.draft).length) {
          setError(new Error("Bản nháp chưa đủ điểm hoặc số kỳ chưa hợp lệ. Hãy hoàn thiện trong chế độ tự nhập trước.")); return;
        }
        setBusy(true); setError(null);
        const body = toBody(legacy.draft, [], legacy.semesters).body;
        api.saveTranscript(body).then(async (saved) => {
          setInitial(saved); setSemesters(saved.semesters_completed); setRevision((n) => n + 1);
          try { localStorage.removeItem(`ai07.transcript.HUS.${stored.curriculum_code}`); } catch { /* Browser storage may be unavailable. */ }
          setLegacy(null); setNotice("Đã đưa bản nháp lên tài khoản."); await refresh();
        }).catch(setError).finally(() => setBusy(false));
      }}>Đưa bản nháp lên tài khoản</button>
      <button className="ghost" disabled={busy} onClick={() => setLegacy(null)}>Không đưa lên tài khoản</button>
    </section>}
    {notice && <p role="status" className="banner info">{notice}</p>}
    {error !== null && <ErrorBanner error={error} />}
    <TranscriptEntry key={revision} client={client} uni="HUS" curriculum={stored.curriculum_code} semesters={semesters} semesterControl={
      <label className="semester-input">Số kỳ đã học xong<input aria-label="Số kỳ đã hoàn thành trên tài khoản" type="number" min={0} max={12} step={1} value={semesters} onChange={(e) => {
        const value = Number(e.target.value); if (Number.isInteger(value) && value >= 0 && value <= 12) setSemesters(value);
      }} /></label>
    } persistence={{
      initial,
      onSemestersChange: setSemesters,
      save: async (body) => {
        await api.saveTranscript(body); setNotice("Đã lưu bảng điểm."); await refresh();
        return api.progress();
      },
    }} />
  </>;
}

export function MyProgressPage({ client }: { client: ApiClient }) {
  const { api, session } = useAccount();
  const code = session!.profile?.curriculum_code;
  const [result, retry] = useApi((signal) => api.progress(signal), [api]);
  // Tiến trình chỉ trả mã khối; tên khối lấy từ khung chương trình. Chưa tải được thì vẫn hiện mã.
  const [detail] = useApi(code ? (signal) => client.curriculum("HUS", code, signal) : null, [client, code]);
  if (!session!.profile) return <Navigate to="/tai-khoan" replace />;
  if (result.state === "error") return <ErrorBanner error={result.error} onRetry={retry} />;
  if (result.state !== "ok") return <p role="status">Đang tải tiến trình…</p>;
  const data = result.data;
  const names = new Map(detail.state === "ok" ? (detail.data.blocks ?? []).map((b) => [b.block_code, b.block_name]) : []);
  const pct = data.total_credits > 0 ? Math.min(100, Math.round((data.credits_earned / data.total_credits) * 100)) : 0;
  const conditions = data.graduation_conditions ?? [];
  const unmet = conditions.filter((c) => !c.met).length;
  const outstanding = data.outstanding_courses ?? [];
  return <div className="account-page">
    <section className="panel">
      <div className="panel-head">
        <div><h2>Tiến trình học tập</h2>{detail.state === "ok" && <p className="muted">{detail.data.major_name}</p>}</div>
        <Link className="button-link" to="/cua-toi/goi-y">Xem gợi ý kỳ {data.target_semester}</Link>
      </div>
      <div className="progress-overview">
        <div className="ring" style={{ ["--pct" as string]: pct }} aria-hidden="true">
          <span className="ring-value">{pct}%</span><span className="ring-label">tín chỉ</span>
        </div>
        <dl className="stat-grid">
          <div className="stat"><dt>Tín chỉ đã tích lũy</dt><dd>{data.credits_earned} / {data.total_credits}</dd></div>
          <div className="stat"><dt>GPA</dt><dd>{data.gpa == null ? "Chưa có điểm" : vn(data.gpa, 2)}</dd></div>
          <div className={outstanding.length ? "stat stat-warn" : "stat"}><dt>Môn đang nợ</dt><dd>{outstanding.length}</dd></div>
          <div className={unmet ? "stat stat-warn" : "stat"}><dt>Điều kiện chưa đạt</dt><dd>{unmet}</dd></div>
        </dl>
      </div>
      <ProgressBar value={data.credits_earned} max={data.total_credits} label="Tín chỉ tốt nghiệp đã hoàn thành" />
      {outstanding.length > 0 && <p className="banner warn">Môn đang nợ: <span className="mono">{outstanding.join(", ")}</span></p>}
    </section>
    <div className="progress-columns">
      <section className="panel">
        <h3>Tiến độ theo khối</h3>
        <ul className="block-bars">{(data.blocks ?? []).map((block) => {
          const name = names.get(block.block_code) ?? block.block_code;
          return <li key={block.block_code} className={block.earned_credits >= block.required_credits ? "done" : undefined}>
            <div className="block-bar-head"><span>{name}</span><span className="mono">{block.earned_credits}/{block.required_credits}</span></div>
            <ProgressBar value={Math.min(block.earned_credits, block.required_credits)} max={block.required_credits} label={name} />
            {!block.counts_toward_total && <small className="muted">Điều kiện riêng, không cộng vào tổng tín chỉ</small>}
          </li>;
        })}</ul>
      </section>
      <section className="panel">
        <h3>Điều kiện tốt nghiệp ngoài tổng tín chỉ</h3>
        {conditions.length === 0 ? <p className="muted">Khung này không có điều kiện riêng.</p> :
          <ul className="conditions">{conditions.map((condition) => <li key={condition.block_code} className={condition.met ? "met" : "unmet"}>
            <div className="condition-head"><strong>{condition.block_name}</strong>
              <span className={`status-tag ${condition.met ? "status-active" : "status-draft"}`}>{condition.met ? "Đã đạt" : "Chưa đạt"}</span></div>
            <p>{condition.text}</p>
            {condition.missing_courses && condition.missing_courses.length > 0 && <p className="hint">Còn thiếu: {condition.missing_courses.join(", ")}</p>}
          </li>)}</ul>}
      </section>
    </div>
  </div>;
}
