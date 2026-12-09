import { useEffect, useRef, useState, type FormEvent } from "react";
import type { ChatMessage, ChatMessageIn } from "../api/v2/types";
import { useAccount } from "../lib/account";
import { ErrorBanner } from "./ErrorBanner";

type Course = { course_code: string; course_name: string };
type Turn = { question: string; reply: ChatMessage };
type Context = NonNullable<ChatMessageIn["context"]>;
const SOURCES: Record<Context, string> = { recommendations: "Gợi ý học phần", progress: "Tiến trình học tập", plan: "Kế hoạch đã lưu" };
const SAMPLES: Record<Context, string[]> = {
  recommendations: ["Kỳ này có bao nhiêu tín chỉ?", "Vì sao gợi ý môn này?"],
  progress: ["GPA hiện tại của tôi?", "Còn thiếu điều kiện tốt nghiệp nào?"],
  plan: ["Kế hoạch có vấn đề gì?", "Kế hoạch có bao nhiêu tín chỉ?"],
};

export function ChatPanel({ courses = [], context = "recommendations", semester, minCredits, maxCredits }: {
  courses?: Course[]; context?: Context; semester?: number; minCredits?: number; maxCredits?: number;
}) {
  const { api } = useAccount();
  const [source, setSource] = useState<Context>(context);
  const [selected, setSelected] = useState("");
  const [draft, setDraft] = useState("");
  const [allowModel, setAllowModel] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const request = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => { bottom.current?.scrollIntoView?.({ block: "nearest" }); }, [turns]);
  async function ask(question: string) {
    if (!question.trim() || busy || question.trim().length > 1000) return;
    setBusy(true); setError(null);
    const controller = new AbortController(); request.current = controller;
    try {
      const reply = await api.chat({ question: question.trim(), context: source, allow_model: allowModel,
        ...(selected ? { course_code: selected } : {}), ...(semester ? { semester } : {}),
        min_credits: minCredits ?? 10,
        ...(maxCredits === undefined ? {} : { max_credits: maxCredits }),
      }, controller.signal);
      if (!controller.signal.aborted) {
        setTurns((t) => [...t.slice(-11), { question: question.trim(), reply }]); setDraft("");
      }
    } catch (e) { if (!controller.signal.aborted) setError(e); }
    finally { if (!controller.signal.aborted) setBusy(false); }
  }
  function submit(e: FormEvent) { e.preventDefault(); void ask(draft); }
  return <section className="panel chat-panel" aria-label="Hỏi đáp học tập">
    <div className="panel-head"><div><h2>Hỏi đáp về học tập</h2><p>Giải thích từ dữ liệu tài khoản; chưa tự thay đổi bảng điểm hoặc kế hoạch.</p></div></div>
    <div className="chat-controls">
      <label>Nguồn để giải thích<select value={source} disabled={busy} onChange={(e) => { setSource(e.target.value as Context); setSelected(""); setError(null); }}>
        {Object.entries(SOURCES).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
      </select></label>
      <label>Môn học cần giải thích<select value={selected} disabled={busy} onChange={(e) => setSelected(e.target.value)}>
        <option value="">Không chọn môn cụ thể</option>
        {courses.map((c) => <option key={c.course_code} value={c.course_code}>{c.course_name} ({c.course_code})</option>)}
      </select></label>
    </div>
    <label className="policy-consent"><input type="checkbox" checked={allowModel} disabled={busy} onChange={(e) => setAllowModel(e.target.checked)} />
      Cho phép gửi phần bằng chứng được chọn tới OpenAI để diễn đạt lại. Bằng chứng có thể chứa điểm và tiến trình; không gửi email, mật khẩu hay toàn bộ bảng điểm.
    </label>
    <p className="hint">Không chọn ô trên: chỉ dùng lời giải thích gốc. Nội dung hội thoại không lưu vào tài khoản; tải lại trang sẽ xóa hội thoại.</p>
    <div className="row" aria-label="Câu hỏi mẫu">{SAMPLES[source].map((q) => <button type="button" className="secondary small" key={q} disabled={busy} onClick={() => void ask(q)}>{q}</button>)}</div>
    <ol className="chat-history" aria-live="polite" aria-relevant="additions" aria-label="Hội thoại">
      {turns.map((t, i) => <li key={i}>
        <p className="chat-question"><strong>Bạn:</strong> {t.question}</p>
        <div className="chat-reply"><p>{t.reply.answer}</p>
          {(t.reply.evidence ?? []).length > 0 && <ul aria-label="Bằng chứng học vụ">{(t.reply.evidence ?? []).map((e) => <li key={e.id}>
            <strong>{e.id}</strong> · {e.text}
            <small className="muted">Nguồn: {e.source.includes("/courses") ? "Khung chương trình" : e.source.includes("plans") ? SOURCES.plan : e.source.includes("progress") ? SOURCES.progress : SOURCES.recommendations}</small>
          </li>)}</ul>}
          {(t.reply.choices ?? []).map((code) => <button type="button" className="secondary small" disabled={busy} key={code} onClick={() => { setSelected(code); setDraft(`Giải thích môn ${code}.`); }}>Chọn {code}</button>)}
          {t.reply.notice && <p className="hint">{t.reply.notice}</p>}
          <p className="hint">{t.reply.mode === "paraphrase" ? "AI diễn đạt; hãy đối chiếu bằng chứng." : t.reply.mode === "fallback" ? "Lời giải thích gốc." : "Hướng dẫn hỏi đáp."} Dữ liệu lúc {new Date(t.reply.data_at).toLocaleString("vi-VN")}.</p>
        </div>
      </li>)}
    </ol>
    {busy && <p role="status">Đang lấy dữ liệu và chuẩn bị câu trả lời…</p>}
    {error !== null && <ErrorBanner error={error} />}
    <form className="chat-input" onSubmit={submit}>
      <label>Câu hỏi học tập<textarea required maxLength={1000} rows={2} value={draft} disabled={busy} onChange={(e) => setDraft(e.target.value)} placeholder="Ví dụ: Vì sao chưa học được MAT3533?" /></label>
      <button className="primary" disabled={busy || !draft.trim()}>Gửi câu hỏi</button>
    </form>
    <div ref={bottom} />
  </section>;
}
