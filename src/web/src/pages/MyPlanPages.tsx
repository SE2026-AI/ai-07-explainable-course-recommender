import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import type { ApiClient } from "../api/client";
import { ApiError } from "../api/errors";
import type { RecommendationOptions, SavedPlan, UndoInfo } from "../api/v2/types";
import { ErrorBanner } from "../components/ErrorBanner";
import { useAccount } from "../lib/account";
import { useApi } from "../lib/useApi";
import { Results } from "./TranscriptRecommendationsPage";

const MAX_SEMESTER = 12;
/** Thời gian giữ ảnh chụp hoàn tác của `POST .../remove` (§6.12). */
const UNDO_SECONDS = 300;

/** Các kỳ đã có kế hoạch, cộng kỳ kế tiếp nếu chưa có, theo thứ tự tăng dần. */
function semesterLinks(plans: { semester: number }[], next: number): number[] {
  const all = new Set(plans.map((p) => p.semester));
  if (next <= MAX_SEMESTER) all.add(next);
  return [...all].sort((a, b) => a - b);
}

/** Phần tùy chọn của POST /v2/me/recommendations: khoảng tín chỉ, `skip`, `include` (§6.10, như §6.11 v1). */
type RecOptions = RecommendationOptions & { skip: string[]; include: string[] };

export function MyRecommendationsPage() {
  const { api, session } = useAccount();
  const [opts, setOpts] = useState<RecOptions>({ skip: [], include: [] });
  const [result, retry] = useApi((s) => api.recommendations(opts, s), [api, JSON.stringify(opts)]);
  const [min, setMin] = useState("");
  const [max, setMax] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [overwrite, setOverwrite] = useState<SavedPlan | null>(null);
  const navigate = useNavigate();
  if (!session!.profile) return <Navigate to="/tai-khoan" replace />;
  const window = result.state === "ok" ? result.data.credit_window : null;
  const items = result.state === "ok" ? result.data.items ?? [] : [];

  // Một mã chỉ nằm ở một trong hai danh sách (§6.11 v1), nên chuyển sang danh sách này thì bỏ khỏi danh sách kia.
  const without = (o: RecOptions, code: string) => ({ ...o, skip: o.skip.filter((c) => c !== code), include: o.include.filter((c) => c !== code) });
  const choose = (list: "skip" | "include") => (code: string) => { setOverwrite(null); setOpts((o) => ({ ...without(o, code), [list]: [...without(o, code)[list], code] })); };
  const unset = (code: string) => { setOverwrite(null); setOpts((o) => without(o, code)); };

  async function save(confirmed = false) {
    if (result.state !== "ok") return;
    setBusy(true); setError(null);
    try {
      let current = overwrite;
      if (!confirmed) {
        try { current = await api.plan(result.data.target_semester); }
        catch (e) { if (!(e instanceof ApiError && e.code === "plan_not_found")) throw e; }
        if (current) { setOverwrite(current); return; }
      }
      await api.savePlan(result.data.target_semester, {
        course_codes: items.map((c) => c.course_code),
        min_credits: result.data.credit_window.min_credits, max_credits: result.data.credit_window.max_credits,
        ...(current ? { version: current.version } : {}),
      });
      navigate(`/cua-toi/ke-hoach?ky=${result.data.target_semester}`);
    } catch (e) {
      setError(e);
      if (e instanceof ApiError && e.code === "plan_version_conflict") setOverwrite(null);
    } finally { setBusy(false); }
  }
  return <div className="account-page">
    <section className="panel"><h2>Gợi ý kỳ tới của tôi</h2>
      <p className="row"><Link to="/cua-toi">Sửa bảng điểm đã lưu</Link><Link to="/cua-toi/ke-hoach">Kế hoạch học kỳ</Link></p>
      <form className="row" onSubmit={(e) => {
        e.preventDefault(); setOverwrite(null);
        setOpts((o) => ({ skip: o.skip, include: o.include, ...(min.trim() ? { min_credits: Number(min) } : {}), ...(max.trim() ? { max_credits: Number(max) } : {}) }));
      }}>
        <label>Tín chỉ tối thiểu<input type="number" min={10} max={40} placeholder={window ? String(window.min_credits) : ""} value={min} onChange={(e) => setMin(e.target.value)} /></label>
        <label>Tín chỉ tối đa<input type="number" min={min ? Number(min) : 10} max={40} placeholder={window ? String(window.max_credits) : ""} value={max} onChange={(e) => setMax(e.target.value)} /></label>
        <button>Áp dụng</button>
        <button type="button" className="ghost" onClick={() => { setMin(""); setMax(""); setOverwrite(null); setOpts({ skip: [], include: [] }); }}>Đặt lại</button>
      </form>
      {result.state === "ok" && <div className="plan-action">
        <p>{items.length > 0 ? `Kỳ ${result.data.target_semester}: ${items.length} môn, ${result.data.credit_window.total_credits} tín chỉ.` : "Chưa có môn nào phù hợp với bảng điểm và khoảng tín chỉ này."}</p>
        <button className="primary" disabled={busy || !items.length} onClick={() => void save()}>Dùng danh sách gợi ý làm kế hoạch</button>
        {overwrite && <div role="alertdialog" aria-label="Thay kế hoạch hiện tại"><p>Kỳ này đã có kế hoạch. Thay bằng danh sách gợi ý sẽ ghi đè các môn đang lưu.</p>
          <button disabled={busy} onClick={() => void save(true)}>Xác nhận thay kế hoạch</button>
          <button disabled={busy} onClick={() => setOverwrite(null)}>Giữ kế hoạch hiện tại</button>
        </div>}
        {error !== null && <ErrorBanner error={error} />}
      </div>}
    </section>
    {result.state === "loading" && <p role="status">Đang tính gợi ý…</p>}
    {result.state === "error" && <ErrorBanner error={result.error} onRetry={retry} />}
    {result.state === "ok" && <Results data={result.data} include={opts.include} onSkip={choose("skip")} onInclude={choose("include")} onUnset={unset} />}
  </div>;
}

export function MyPlanPage({ client }: { client: ApiClient }) {
  const { session } = useAccount();
  const [params] = useSearchParams();
  const profile = session!.profile;
  if (!profile) return <Navigate to="/tai-khoan" replace />;
  const next = profile.semesters_completed + 1;
  const semester = Number(params.get("ky") ?? next);
  // §6.11: `semester` từ 1 đến 12; chỉ kế hoạch của kỳ kế tiếp (`semesters_completed + 1`) sửa được.
  if (!Number.isInteger(semester) || semester < 1 || semester > MAX_SEMESTER) {
    return <section className="panel"><p role="alert">Học kỳ không hợp lệ.</p><Link to={`/cua-toi/ke-hoach?ky=${Math.min(next, MAX_SEMESTER)}`}>Mở kế hoạch kỳ kế tiếp</Link></section>;
  }
  return <PlanEditor key={`${profile.curriculum_code}/${semester}`} semester={semester} next={next} client={client} curriculum={profile.curriculum_code} />;
}

function PlanEditor({ semester, next, client, curriculum }: { semester: number; next: number; client: ApiClient; curriculum: string }) {
  const { api } = useAccount();
  const [loaded, retry] = useApi(async (s) => {
    try { return await api.plan(semester, s); }
    catch (e) { if (e instanceof ApiError && e.code === "plan_not_found") return null; throw e; }
  }, [api, semester]);
  const [list] = useApi((s) => api.plans(s), [api]);
  const [catalog, retryCatalog] = useApi((s) => client.curriculumCourses("HUS", curriculum, s), [client, curriculum]);
  const [plan, setPlan] = useState<SavedPlan | null>(null);
  const [codes, setCodes] = useState<string[]>([]);
  const [min, setMin] = useState("");
  const [max, setMax] = useState("");
  const [add, setAdd] = useState("");
  const [undo, setUndo] = useState<UndoInfo | null>(null);
  // Đếm ngược theo đồng hồ của trình duyệt kể từ lúc nhận phản hồi, không so `expires_at` với giờ máy: giờ máy
  // lệch thì nút hoàn tác bị khóa sớm hoặc mở quá hạn. Server vẫn là bên quyết định (`undo_unavailable`).
  const [undoDeadline, setUndoDeadline] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState("");
  function accept(value: SavedPlan | null) {
    setPlan(value); setCodes(value?.course_codes ?? []);
    setMin(value?.min_credits?.toString() ?? ""); setMax(value?.max_credits?.toString() ?? "");
  }
  useEffect(() => { if (loaded.state === "ok") accept(loaded.data); }, [loaded]);
  useEffect(() => {
    if (!undo) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [undo]);
  const seconds = undo ? Math.max(0, Math.ceil((undoDeadline - now) / 1000)) : 0;
  const editable = plan ? plan.editable : semester === next;
  const names = new Map(catalog.state === "ok" ? catalog.data.courses.map((c) => [c.course_code, c.course_name]) : []);
  const dirty = JSON.stringify(codes) !== JSON.stringify(plan?.course_codes ?? []) || min !== (plan?.min_credits?.toString() ?? "") || max !== (plan?.max_credits?.toString() ?? "");
  async function operation(action: () => Promise<void>) {
    setBusy(true); setError(null); setNotice("");
    try { await action(); }
    catch (e) {
      setError(e);
      if (e instanceof ApiError && e.code === "plan_version_conflict") {
        setUndo(null);
        try { accept(await api.plan(semester)); setNotice("Kế hoạch đã được sửa ở tab khác. Đã tải bản mới nhất; hãy kiểm tra lại trước khi sửa."); }
        catch (reloadError) { setError(reloadError); retry(); }
      }
      if (e instanceof ApiError && e.code === "undo_unavailable") { setUndo(null); retry(); }
    } finally { setBusy(false); }
  }
  function save(e: FormEvent) {
    e.preventDefault();
    void operation(async () => {
      accept(await api.savePlan(semester, { course_codes: codes, ...(plan ? { version: plan.version } : {}),
        ...(min ? { min_credits: Number(min) } : {}), ...(max ? { max_credits: Number(max) } : {}) }));
      setUndo(null); setNotice("Đã lưu kế hoạch.");
    });
  }
  if (loaded.state === "error") return <ErrorBanner error={loaded.error} onRetry={retry} />;
  if (loaded.state !== "ok") return <p role="status">Đang tải kế hoạch…</p>;
  return <section className="panel">
    <h2>Kế hoạch học kỳ {semester}</h2><Link to="/cua-toi/goi-y">Xem gợi ý kỳ tới</Link>
    {list.state === "ok" && <nav aria-label="Kế hoạch các kỳ" className="row">{semesterLinks(list.data.plans ?? [], next).map((k) =>
      <Link key={k} className="button-link" aria-current={k === semester ? "page" : undefined} to={`/cua-toi/ke-hoach?ky=${k}`}>Kỳ {k}{k === next ? " (kỳ kế tiếp)" : ""}</Link>)}</nav>}
    {!plan && editable && <p>Chưa có kế hoạch. Thêm môn hoặc dùng danh sách gợi ý để bắt đầu.</p>}
    {!plan && !editable && <p role="status">{semester < next ? `Kỳ ${semester} đã qua và không có kế hoạch đã lưu.` : `Kỳ ${semester} chưa tới. Chỉ lập được kế hoạch cho kỳ kế tiếp (kỳ ${next}).`}{" "}
      {next <= MAX_SEMESTER && <Link to={`/cua-toi/ke-hoach?ky=${next}`}>Mở kế hoạch kỳ {next}</Link>}</p>}
    {plan && !plan.editable && <p>{semester < next ? "Kế hoạch của kỳ đã qua chỉ được xem." : `Kỳ ${semester} chưa tới nên kế hoạch này chỉ được xem; chỉ sửa được kỳ kế tiếp (kỳ ${next}).`}</p>}
    {catalog.state === "error" && <ErrorBanner error={catalog.error} onRetry={retryCatalog} />}
    {(plan || editable) && <form onSubmit={save}>
      <fieldset className="plan-editor" disabled={busy || !editable}>
        <legend>Các môn dự định học</legend>
        <ul>{codes.map((code) => <li key={code}>{names.get(code) ?? code} ({code}) <button type="button" aria-label={`Bỏ ${code}`} disabled={busy || (!!plan && dirty && plan.course_codes.includes(code))} onClick={() => {
          if (!plan || !plan.course_codes.includes(code)) setCodes((c) => c.filter((x) => x !== code));
          else void operation(async () => { const result = await api.removeCourses(semester, [code]); accept(result.plan); setUndo(result.undo); setUndoDeadline(Date.now() + UNDO_SECONDS * 1000); setNow(Date.now()); setNotice("Đã bỏ môn."); });
        }}>Bỏ môn</button></li>)}</ul>
        {dirty && plan && <p>Lưu các thay đổi trước khi bỏ một môn đã lưu.</p>}
        <div className="plan-add"><label>Thêm học phần<select value={add} disabled={catalog.state !== "ok"} onChange={(e) => setAdd(e.target.value)}>
          <option value="">Chọn môn</option>{catalog.state === "ok" && catalog.data.courses.filter((c) => !codes.includes(c.course_code)).map((c) => <option key={c.course_code} value={c.course_code}>{c.course_name} ({c.course_code})</option>)}
        </select></label>
        <button type="button" disabled={!add || codes.length >= 30} onClick={() => { setCodes((c) => [...c, add]); setAdd(""); }}>Thêm môn</button></div>
        <div className="plan-credits"><label>Tín chỉ tối thiểu<input type="number" min={10} max={40} placeholder="Để trống: mặc định" value={min} onChange={(e) => setMin(e.target.value)} /></label>
        <label>Tín chỉ tối đa<input type="number" min={min ? Number(min) : 10} max={40} placeholder="Để trống: mặc định" value={max} onChange={(e) => setMax(e.target.value)} /></label></div>
        <button className="primary">Lưu kế hoạch</button>
      </fieldset>
    </form>}
    {undo && <div className="banner info"><p>{seconds > 0 ? `Còn ${seconds} giây để hoàn tác.` : "Đã hết thời gian hoàn tác."}</p>
      <button disabled={busy || seconds === 0 || dirty} onClick={() => void operation(async () => { const result = await api.undoPlan(semester, undo.undo_token); accept(result.plan); setUndo(null); setNotice("Đã hoàn tác bỏ môn."); })}>Hoàn tác bỏ môn</button>
    </div>}
    {plan && <section aria-label="Kiểm tra kế hoạch"><h3>Kiểm tra kế hoạch đã lưu</h3>
      <p>{plan.check.total_credits} tín chỉ · {plan.check.valid ? "Hợp lệ" : "Cần điều chỉnh"}</p>
      <ul>{(plan.check.violations ?? []).map((v, i) => <li key={i}>{v.text}</li>)}{(plan.check.warnings ?? []).map((w, i) => <li key={`w${i}`}>{w.text}</li>)}</ul>
    </section>}
    {notice && <p role="status">{notice}</p>}{error !== null && <ErrorBanner error={error} />}
  </section>;
}
