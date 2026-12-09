import { useEffect, useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import type { ApiClient } from "../api/client";
import { ApiError } from "../api/errors";
import type { RecommendationOptions, SavedPlan, UndoInfo } from "../api/v2/types";
import { ChatPanel } from "../components/ChatPanel";
import { ErrorBanner } from "../components/ErrorBanner";
import { ReasonList } from "../components/ReasonList";
import { useAccount } from "../lib/account";
import { useApi } from "../lib/useApi";

export function MyRecommendationsPage() {
  const { api, session } = useAccount();
  const [opts, setOpts] = useState<RecommendationOptions>({});
  const [result, retry] = useApi((s) => api.recommendations(opts, s), [api, JSON.stringify(opts)]);
  const [min, setMin] = useState("10");
  const [max, setMax] = useState("20");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [overwrite, setOverwrite] = useState<SavedPlan | null>(null);
  const navigate = useNavigate();
  if (!session!.profile) return <Navigate to="/tai-khoan" replace />;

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
        course_codes: (result.data.items ?? []).map((c) => c.course_code),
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
      <Link to="/cua-toi">Sửa bảng điểm đã lưu</Link><Link to="/cua-toi/ke-hoach">Kế hoạch học kỳ</Link>
      <form className="row" onSubmit={(e) => { e.preventDefault(); setOverwrite(null); setOpts({ min_credits: Number(min), max_credits: Number(max) }); }}>
        <label>Tín chỉ tối thiểu<input type="number" required min={10} value={min} onChange={(e) => setMin(e.target.value)} /></label>
        <label>Tín chỉ tối đa<input type="number" required min={Number(min)} value={max} onChange={(e) => setMax(e.target.value)} /></label>
        <button>Áp dụng</button>
      </form>
    </section>
    {result.state === "loading" && <p role="status">Đang tính gợi ý…</p>}
    {result.state === "error" && <ErrorBanner error={result.error} onRetry={retry} />}
    {result.state === "ok" && <section className="panel">
      <h3>Gợi ý kỳ {result.data.target_semester}</h3><p>{result.data.credit_window.text}</p>
      {(result.data.items ?? []).map((c) => <article key={c.course_code}>
        <h4>{c.course_name} ({c.course_code}) · {c.credits} tín chỉ</h4><ReasonList reasons={c.reasons ?? []} score={c.score} />
      </article>)}
      {!(result.data.items ?? []).length && <p>Chưa có môn nào phù hợp với bảng điểm và khoảng tín chỉ này.</p>}
      {(result.data.not_selected ?? []).map((c) => <p key={c.course_code}>{c.text}</p>)}
      {(result.data.not_eligible ?? []).map((c) => <p key={c.course_code}>{c.text}</p>)}
      {(result.data.warnings ?? []).map((w, i) => <p key={i} role="status">{w.text}</p>)}
      <button className="primary" disabled={busy || !(result.data.items ?? []).length} onClick={() => void save()}>Dùng danh sách gợi ý làm kế hoạch</button>
      {overwrite && <div role="alertdialog" aria-label="Thay kế hoạch hiện tại"><p>Kỳ này đã có kế hoạch. Thay bằng danh sách gợi ý sẽ ghi đè các môn đang lưu.</p>
        <button disabled={busy} onClick={() => void save(true)}>Xác nhận thay kế hoạch</button>
        <button disabled={busy} onClick={() => setOverwrite(null)}>Giữ kế hoạch hiện tại</button>
      </div>}
    </section>}
    {error !== null && <ErrorBanner error={error} />}
    {result.state === "ok" && <ChatPanel key={JSON.stringify(opts)} context="recommendations"
      courses={[...(result.data.items ?? []), ...(result.data.not_selected ?? []), ...(result.data.not_eligible ?? [])]}
      minCredits={result.data.credit_window.min_credits} maxCredits={result.data.credit_window.max_credits} />}
  </div>;
}

export function MyPlanPage({ client }: { client: ApiClient }) {
  const { session } = useAccount();
  const [params] = useSearchParams();
  const profile = session!.profile;
  if (!profile) return <Navigate to="/tai-khoan" replace />;
  const semester = Number(params.get("ky") ?? profile.semesters_completed + 1);
  if (!Number.isInteger(semester) || semester < 1 || semester > 13) return <p role="alert">Học kỳ không hợp lệ.</p>;
  return <PlanEditor key={`${profile.curriculum_code}/${semester}`} semester={semester} client={client} curriculum={profile.curriculum_code} />;
}

function PlanEditor({ semester, client, curriculum }: { semester: number; client: ApiClient; curriculum: string }) {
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
  const seconds = undo ? Math.max(0, Math.ceil((Date.parse(undo.expires_at) - now) / 1000)) : 0;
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
  return <><section className="panel">
    <h2>Kế hoạch học kỳ {semester}</h2><Link to="/cua-toi/goi-y">Xem gợi ý kỳ tới</Link>
    {list.state === "ok" && <nav aria-label="Kế hoạch các kỳ">{list.data.plans.map((p) => <Link key={p.semester} className="button-link" to={`/cua-toi/ke-hoach?ky=${p.semester}`}>Kỳ {p.semester}</Link>)}</nav>}
    {!plan && <p>Chưa có kế hoạch. Thêm môn hoặc dùng danh sách gợi ý để bắt đầu.</p>}
    {plan && !plan.editable && <p>Kế hoạch của kỳ đã qua chỉ được xem.</p>}
    {catalog.state === "error" && <ErrorBanner error={catalog.error} onRetry={retryCatalog} />}
    <form onSubmit={save}>
      <fieldset disabled={busy || plan?.editable === false}>
        <legend>Các môn dự định học</legend>
        <ul>{codes.map((code) => <li key={code}>{names.get(code) ?? code} ({code}) <button type="button" aria-label={`Bỏ ${code}`} disabled={busy || (!!plan && dirty && plan.course_codes.includes(code))} onClick={() => {
          if (!plan || !plan.course_codes.includes(code)) setCodes((c) => c.filter((x) => x !== code));
          else void operation(async () => { const result = await api.removeCourses(semester, [code]); accept(result.plan); setUndo(result.undo); setNow(Date.now()); setNotice("Đã bỏ môn. Có thể hoàn tác trong 300 giây."); });
        }}>Bỏ môn</button></li>)}</ul>
        {dirty && plan && <p>Lưu các thay đổi trước khi bỏ một môn đã lưu.</p>}
        <label>Thêm học phần<select value={add} disabled={catalog.state !== "ok"} onChange={(e) => setAdd(e.target.value)}>
          <option value="">Chọn môn</option>{catalog.state === "ok" && catalog.data.courses.filter((c) => !codes.includes(c.course_code)).map((c) => <option key={c.course_code} value={c.course_code}>{c.course_name} ({c.course_code})</option>)}
        </select></label>
        <button type="button" disabled={!add || codes.length >= 30} onClick={() => { setCodes((c) => [...c, add]); setAdd(""); }}>Thêm môn</button>
        <label>Tín chỉ tối thiểu<input type="number" min={10} value={min} onChange={(e) => setMin(e.target.value)} /></label>
        <label>Tín chỉ tối đa<input type="number" min={min ? Number(min) : 10} value={max} onChange={(e) => setMax(e.target.value)} /></label>
        <button className="primary">Lưu kế hoạch</button>
      </fieldset>
    </form>
    {undo && <div className="banner info"><p>{seconds > 0 ? `Còn ${seconds} giây để hoàn tác.` : "Đã hết thời gian hoàn tác."}</p>
      <button disabled={busy || seconds === 0 || dirty} onClick={() => void operation(async () => { const result = await api.undoPlan(semester, undo.undo_token); accept(result.plan); setUndo(null); setNotice("Đã hoàn tác bỏ môn."); })}>Hoàn tác bỏ môn</button>
    </div>}
    {plan && <section aria-label="Kiểm tra kế hoạch"><h3>Kiểm tra kế hoạch đã lưu</h3>
      <p>{plan.check.total_credits} tín chỉ · {plan.check.valid ? "Hợp lệ" : "Cần điều chỉnh"}</p>
      <ul>{plan.check.violations.map((v, i) => <li key={i}>{v.text}</li>)}{plan.check.warnings.map((w, i) => <li key={`w${i}`}>{w.text}</li>)}</ul>
    </section>}
    {notice && <p role="status">{notice}</p>}{error !== null && <ErrorBanner error={error} />}
  </section><ChatPanel context="plan" semester={semester} courses={catalog.state === "ok" ? catalog.data.courses : []} /></>;
}
