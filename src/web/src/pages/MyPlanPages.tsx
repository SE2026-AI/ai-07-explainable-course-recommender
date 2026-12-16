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
  const target = result.state === "ok" ? result.data.target_semester : null;
  return <div className="split account-recs">
    <aside className="panel controls sticky">
      <h2>{target ? `Kỳ ${target}` : "Kỳ tới"}</h2>
      {result.state === "ok" && <div className="plan-action">
        {items.length > 0 ? <>
          <p className="plan-figure"><strong>{result.data.credit_window.total_credits}</strong> tín chỉ</p>
          <p className="plan-figure-meta">{items.length} môn được gợi ý</p>
        </> : <p>Chưa có môn nào phù hợp với bảng điểm và khoảng tín chỉ này.</p>}
        <button className="primary" disabled={busy || !items.length} onClick={() => void save()}>Lưu làm kế hoạch kỳ {target}</button>
        {overwrite && <div role="alertdialog" aria-label="Thay kế hoạch hiện tại" className="confirm-box">
          <p>Kỳ {target} đã có kế hoạch. Lưu danh sách này sẽ thay các môn đang có.</p>
          <div className="row">
            <button disabled={busy} onClick={() => void save(true)}>Thay kế hoạch</button>
            <button className="ghost" disabled={busy} onClick={() => setOverwrite(null)}>Giữ kế hoạch hiện tại</button>
          </div>
        </div>}
        {error !== null && <ErrorBanner error={error} />}
      </div>}
      <form className="credit-form" onSubmit={(e) => {
        e.preventDefault(); setOverwrite(null);
        setOpts((o) => ({ skip: o.skip, include: o.include, ...(min.trim() ? { min_credits: Number(min) } : {}), ...(max.trim() ? { max_credits: Number(max) } : {}) }));
      }}>
        <label>Tín chỉ tối thiểu<input type="number" min={10} max={40} placeholder={window ? String(window.min_credits) : ""} value={min} onChange={(e) => setMin(e.target.value)} /></label>
        <label>Tín chỉ tối đa<input type="number" min={min ? Number(min) : 10} max={40} placeholder={window ? String(window.max_credits) : ""} value={max} onChange={(e) => setMax(e.target.value)} /></label>
        <div className="row controls-actions">
          <button className="secondary">Áp dụng</button>
          <button type="button" className="ghost" onClick={() => { setMin(""); setMax(""); setOverwrite(null); setOpts({ skip: [], include: [] }); }}>Đặt lại</button>
        </div>
      </form>
    </aside>
    <div className="results">
      {result.state === "loading" && <p role="status">Đang tính gợi ý…</p>}
      {result.state === "error" && <ErrorBanner error={result.error} onRetry={retry} />}
      {result.state === "ok" && <Results data={result.data} include={opts.include} onSkip={choose("skip")} onInclude={choose("include")} onUnset={unset} />}
    </div>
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
  const byCode = new Map(catalog.state === "ok" ? catalog.data.courses.map((c) => [c.course_code, c]) : []);
  const dirty = JSON.stringify(codes) !== JSON.stringify(plan?.course_codes ?? []) || min !== (plan?.min_credits?.toString() ?? "") || max !== (plan?.max_credits?.toString() ?? "");
  async function operation(action: () => Promise<void>) {
    setBusy(true); setError(null); setNotice("");
    try { await action(); }
    catch (e) {
      setError(e);
      if (e instanceof ApiError && e.code === "plan_version_conflict") {
        setUndo(null);
        try { accept(await api.plan(semester)); setNotice("Kế hoạch vừa được sửa ở nơi khác. Đã tải bản mới nhất, hãy xem lại trước khi sửa tiếp."); }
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
  const chosenCredits = codes.reduce((sum, code) => sum + (byCode.get(code)?.credits ?? 0), 0);
  const status = editable ? (plan ? "Kỳ tới, có thể chỉnh sửa." : "Chưa có kế hoạch cho kỳ này.")
    : plan ? (semester < next ? "Kỳ đã qua, kế hoạch chỉ để xem." : `Chưa tới kỳ này nên chỉ xem được; kỳ sửa được là kỳ ${next}.`) : "";
  return <div className="account-page">
    <section className="panel">
      <div className="panel-head">
        <div><h2>Kế hoạch học kỳ {semester}</h2>{status && <p className="muted">{status}</p>}</div>
        {list.state === "ok" && <nav aria-label="Kế hoạch các kỳ" className="semester-tabs">{semesterLinks(list.data.plans ?? [], next).map((k) =>
          <Link key={k} aria-current={k === semester ? "page" : undefined} to={`/cua-toi/ke-hoach?ky=${k}`}>Kỳ {k}{k === next ? " · kỳ tới" : ""}</Link>)}</nav>}
      </div>
      {!plan && !editable && <p role="status">{semester < next ? `Kỳ ${semester} đã qua và không có kế hoạch đã lưu.` : `Kỳ ${semester} chưa tới. Chỉ lập được kế hoạch cho kỳ kế tiếp (kỳ ${next}).`}{" "}
        {next <= MAX_SEMESTER && <Link to={`/cua-toi/ke-hoach?ky=${next}`}>Mở kế hoạch kỳ {next}</Link>}</p>}
      {catalog.state === "error" && <ErrorBanner error={catalog.error} onRetry={retryCatalog} />}
    </section>
    {undo && <div className="banner info undo-bar">
      <span>{seconds > 0 ? `Còn ${seconds} giây để hoàn tác.` : "Đã hết thời gian hoàn tác."}</span>
      <button className="secondary small" disabled={busy || seconds === 0 || dirty} onClick={() => void operation(async () => { const result = await api.undoPlan(semester, undo.undo_token); accept(result.plan); setUndo(null); setNotice("Đã hoàn tác bỏ môn."); })}>Hoàn tác</button>
    </div>}
    {notice && <p role="status" className="banner info">{notice}</p>}{error !== null && <ErrorBanner error={error} />}
    {(plan || editable) && <div className="plan-layout">
      <form className="panel" onSubmit={save}>
        <fieldset className="plan-editor" disabled={busy || !editable}>
          <legend>Các môn dự định học</legend>
          {codes.length === 0 && <p className="muted">Chưa có môn nào. Thêm môn ở dưới, hoặc <Link to="/cua-toi/goi-y">lấy danh sách từ trang Gợi ý</Link>.</p>}
          <ul>{codes.map((code) => <li key={code}>
            <span className="plan-course"><strong>{byCode.get(code)?.course_name ?? code}</strong> <span className="mono muted">{code}</span></span>
            <span className="plan-course-credits">{byCode.get(code)?.credits ?? "–"} tín chỉ</span>
            <button type="button" className="ghost small" aria-label={`Bỏ ${code}`} disabled={busy || (!!plan && dirty && plan.course_codes.includes(code))} onClick={() => {
              if (!plan || !plan.course_codes.includes(code)) setCodes((c) => c.filter((x) => x !== code));
              else void operation(async () => { const result = await api.removeCourses(semester, [code]); accept(result.plan); setUndo(result.undo); setUndoDeadline(Date.now() + UNDO_SECONDS * 1000); setNow(Date.now()); setNotice("Đã bỏ môn."); });
            }}>Bỏ môn</button>
          </li>)}</ul>
          {dirty && plan && <p className="hint">Lưu các thay đổi trước khi bỏ một môn đã lưu.</p>}
          {editable && <>
            <div className="plan-add"><label>Thêm học phần<select value={add} disabled={catalog.state !== "ok"} onChange={(e) => setAdd(e.target.value)}>
              <option value="">Chọn môn</option>{catalog.state === "ok" && catalog.data.courses.filter((c) => !codes.includes(c.course_code)).map((c) => <option key={c.course_code} value={c.course_code}>{c.course_name} ({c.course_code})</option>)}
            </select></label>
            <button type="button" className="secondary" disabled={!add || codes.length >= 30} onClick={() => { setCodes((c) => [...c, add]); setAdd(""); }}>Thêm môn</button></div>
            <div className="plan-credits"><label>Tín chỉ tối thiểu<input type="number" min={10} max={40} placeholder="Mặc định" value={min} onChange={(e) => setMin(e.target.value)} /></label>
            <label>Tín chỉ tối đa<input type="number" min={min ? Number(min) : 10} max={40} placeholder="Mặc định" value={max} onChange={(e) => setMax(e.target.value)} /></label></div>
            <button className="primary">Lưu kế hoạch</button>
          </>}
        </fieldset>
      </form>
      <aside className="panel plan-check" aria-label="Kiểm tra kế hoạch">
        <h3>Tổng tín chỉ</h3>
        <p className="plan-figure"><strong>{plan && !dirty ? plan.check.total_credits : chosenCredits}</strong> tín chỉ</p>
        {plan && !dirty && <p><span className={`status-tag ${plan.check.valid ? "status-active" : "status-draft"}`}>{plan.check.valid ? "Hợp lệ" : "Cần điều chỉnh"}</span></p>}
        {(dirty || !plan) && <p className="hint">Tiên quyết và giới hạn tín chỉ được kiểm tra sau khi lưu.</p>}
        {plan && !dirty && ((plan.check.violations ?? []).length > 0 || (plan.check.warnings ?? []).length > 0) && <ul className="check-list">
          {(plan.check.violations ?? []).map((v, i) => <li key={i} className="violation">{v.text}</li>)}
          {(plan.check.warnings ?? []).map((w, i) => <li key={`w${i}`}>{w.text}</li>)}
        </ul>}
      </aside>
    </div>}
  </div>;
}
