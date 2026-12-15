import { useState } from "react";
import type { CurriculumSummary } from "../api/schema";

// API-9 adds faculty metadata; older API responses can still be selected.
export type SelectableCurriculum = CurriculumSummary & { faculty_code?: string; faculty_name?: string };
const normalize = (s: string) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d").toLowerCase();

export function CurriculumPicker({ curricula, value, onChange, cards = false }: {
  curricula: SelectableCurriculum[]; value: string; onChange(code: string): void; cards?: boolean;
}) {
  const [faculty, setFaculty] = useState("");
  const [major, setMajor] = useState("");
  const [query, setQuery] = useState("");
  const active = curricula.filter((c) => c.status === "active");
  const faculties = new Map(active.map((c) => [c.faculty_code ?? "unknown", c.faculty_name ?? "Chưa có thông tin khoa"]));
  const inFaculty = active.filter((c) => !faculty || (c.faculty_code ?? "unknown") === faculty);
  const majors = new Map(inFaculty.map((c) => [c.major_code, c.major_name]));
  const shown = inFaculty.filter((c) => (!major || c.major_code === major) && normalize(c.major_name).includes(normalize(query.trim())));
  return <div className="curriculum-picker">
    <label>Tìm theo tên ngành<input type="search" value={query} onChange={(e) => setQuery(e.target.value)} /></label>
    <label>Khoa<select value={faculty} onChange={(e) => { setFaculty(e.target.value); setMajor(""); onChange(""); }}>
      <option value="">Tất cả khoa</option>
      {[...faculties].map(([code, name]) => <option key={code} value={code}>{name}</option>)}
    </select></label>
    <label>Ngành<select value={major} onChange={(e) => { setMajor(e.target.value); onChange(""); }}>
      <option value="">Tất cả ngành</option>
      {[...majors].map(([code, name]) => <option key={code} value={code}>{name}</option>)}
    </select></label>
    {cards ? <div className="option-cards">{shown.map((c) => <label key={c.curriculum_code} className="option-card">
      <input type="radio" name="curriculum" value={c.curriculum_code} checked={value === c.curriculum_code} onChange={() => onChange(c.curriculum_code)} />
      <span className="option-body"><strong>{c.major_name}</strong>
        <span className="muted">{c.name} · khóa từ {c.effective_from_cohort}{c.effective_to_cohort ? ` đến ${c.effective_to_cohort}` : ""}</span>
        <span className="option-meta"><span>{c.total_credits} tín chỉ</span><span>{c.standard_semesters} kỳ chuẩn</span><span className="mono">{c.curriculum_code}</span></span>
      </span>
    </label>)}</div> : <label>Chương trình đào tạo<select required value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Chọn khung của HUS</option>
      {value && !shown.some((c) => c.curriculum_code === value) && <option value={value} disabled>{value} (ngoài bộ lọc)</option>}
      {shown.map((c) => <option key={c.curriculum_code} value={c.curriculum_code}>{c.major_name} · {c.name} · khóa từ {c.effective_from_cohort} · {c.curriculum_code}</option>)}
    </select></label>}
    {shown.length === 0 && <p role="status">Không có khung phù hợp. Hãy đổi khoa, ngành hoặc từ tìm kiếm.</p>}
  </div>;
}
