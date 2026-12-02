import { useState, type FormEvent } from "react";
import { ClipboardList, ScanLine, Trash2 } from "lucide-react";
import { scoped, send, type Grant, type MRIResult, type Report, type ReportSection, type Study, type TestResult } from "./api";
import { TestMetrics, testNames } from "./Cognitive";
import { MriReportContent, type MRISection } from "./MriReportContent";
import { mriSection, MriReportPicker, type MRISource } from "./MriReportPicker";
import { demoReportText, isColabDemoResult, isDemoResult } from "./MriStatistics";
import { dates, describe, ListSkeleton, Problem, useData } from "./ui";

const maxSections = 60;

function mriSources(studies: Study[], results: MRIResult[]) {
  const grouped = new Map<string, MRISource>(studies.map(study => [study.id, {
    id: study.id, title: study.name, created_at: study.created_at, study, results: [],
  }]));
  for (const result of results) {
    const source = grouped.get(result.study_id) ?? {
      id: result.study_id, title: result.study_name, created_at: result.created_at, results: [],
    };
    source.results.push(result);
    grouped.set(result.study_id, source);
  }
  return [...grouped.values()].sort((a, b) => b.created_at.localeCompare(a.created_at));
}

function testSection(result: TestResult): ReportSection {
  return { kind: "test", title: testNames[result.code], created_at: result.completed_at,
    test_id: result.id, test_result: result, interpretation: "" };
}

function sectionKey(section: ReportSection) {
  return section.kind === "mri" ? "mri-" + section.study_id : "test-" + section.test_id;
}

export function ReportEditor({ grant, report, done }: { grant: Grant; report: Report | null; done: (report: Report) => void }) {
  const canReadMri = grant.permissions.includes("mri");
  const studies = useData<Study[]>(canReadMri ? scoped("/mri/studies", grant.id) : null);
  const mri = useData<MRIResult[]>(canReadMri ? scoped("/mri/results", grant.id) : null);
  const tests = useData<TestResult[]>(grant.permissions.includes("tests") ? scoped("/test-results", grant.id) : null);
  if ([studies, mri, tests].some(resource => resource.path && !resource.value && !resource.error)) {
    return <ListSkeleton label="Загрузка материалов для отчёта" />;
  }
  return <EditorForm grant={grant} report={report} done={done} sources={mriSources(studies.value ?? [], mri.value ?? [])}
    tests={tests.value ?? []} mriError={studies.error || mri.error} testsError={tests.error} />;
}

function EditorForm({ grant, report, done, sources, tests, mriError, testsError }: {
  grant: Grant; report: Report | null; done: (report: Report) => void;
  sources: MRISource[]; tests: TestResult[]; mriError?: string; testsError?: string;
}) {
  const [title, setTitle] = useState(report?.title ?? "");
  const [introduction, setIntroduction] = useState(report?.document?.introduction ?? report?.content ?? "");
  const [conclusion, setConclusion] = useState(report?.document?.conclusion ?? "");
  const [sections, setSections] = useState<ReportSection[]>(() => report?.document?.sections.map(section =>
    section.kind === "mri" && section.result_ids.length === 1 && !section.result_interpretations && section.interpretation
      ? { ...section, result_interpretations: { [section.result_ids[0]]: section.interpretation }, interpretation: "" }
      : section) ?? [
    ...sources.flatMap(source => {
      const linked = source.results.filter(item => report?.processing_results.includes(item.id));
      return linked.length ? [mriSection(source, linked)] : [];
    }),
    ...tests.filter(item => report?.test_results.includes(item.id)).map(testSection),
  ]);
  const [reviewLegacyLinks, setReviewLegacyLinks] = useState(!!(report && !report.document && (
    report.processing_results.some(id => !sources.some(source => source.results.some(row => row.id === id)))
    || report.test_results.some(id => !tests.some(row => row.id === id))
  )));
  const [picker, setPicker] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const selectedMri = sections.filter(section => section.kind === "mri");
  const keys = new Set(sections.map(sectionKey));
  const demo = sources.find(source => source.results.some(isColabDemoResult)) ??
    sources.find(source => source.results.some(isDemoResult));

  function add(section: ReportSection) {
    setSections(items => items.length >= maxSections || items.some(item => sectionKey(item) === sectionKey(section))
      ? items : [...items, section]);
  }

  function update(key: string, change: (item: ReportSection) => ReportSection) {
    setSections(items => items.map(item => sectionKey(item) === key ? change(item) : item));
  }

  function applyMri(picked: MRISection[]) {
    const replacements = new Map(picked.map(section => [section.study_id, section]));
    setSections(items => {
      const previous = new Set(items.map(sectionKey));
      return [...items.flatMap<ReportSection>(item => {
        if (item.kind === "test") return [item];
        const replacement = replacements.get(item.study_id);
        return replacement ? [replacement] : [];
      }), ...picked.filter(item => !previous.has(sectionKey(item)))];
    });
    setPicker(null);
  }

  function availableMri() {
    const available = new Map(sources.map(source => [source.id, source]));
    for (const section of selectedMri) {
      const source = available.get(section.study_id);
      const results = [...new Map([...section.mri_results, ...(source?.results ?? [])]
        .map(result => [result.id, result])).values()];
      available.set(section.study_id, source ? { ...source, results } : {
        id: section.study_id, title: section.title, created_at: section.created_at, results,
      });
    }
    return [...available.values()];
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (sections.some(item => item.kind === "mri" && item.result_ids.length
      ? item.result_ids.some(id => !item.result_interpretations?.[id]?.trim())
      : !item.interpretation.trim())) {
      setError("Заполните интерпретацию для каждого результата обработки и каждого добавленного материала.");
      return;
    }
    if (!introduction.trim() && !conclusion.trim() && !sections.length) {
      setError("Заполните введение или заключение либо добавьте материал.");
      return;
    }
    setBusy(true);
    const payload = { title, document: { introduction, conclusion, sections: sections.map(item => item.kind === "mri" ? {
      kind: item.kind, study_id: item.study_id, result_ids: item.result_ids, interpretation: item.interpretation, images: item.images,
      result_interpretations: Object.fromEntries(item.result_ids.map(id => [id, item.result_interpretations?.[id] ?? ""])),
    } : { kind: item.kind, test_id: item.test_id, interpretation: item.interpretation }) } };
    try {
      const saved = await send<Report>(report ? "/reports/" + report.id : "/grants/" + grant.id + "/reports", payload, report ? "PATCH" : "POST");
      if (!saved.document) throw new Error("Сервер не поддерживает новый редактор. Перезапустите бэкенд после обновления.");
      done(saved);
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }

  return <><form className="report-editor" onSubmit={save}>
    <div className="report-editor-grid">
      <aside className="report-sources" aria-label="Материалы для отчёта">
        <section className="report-editor-card stack compact">
          <div className="between report-mri-source-title"><h3><ScanLine size={19} /> Исследования МРТ</h3>
            <button type="button" className="button small" onClick={() => setPicker("")}
              disabled={!sources.length && !selectedMri.length}>Выбрать МРТ</button></div>
          <Problem text={mriError} />
          {sources.length ? <div className="report-source-scroll" tabIndex={0} role="region" aria-label="Список исследований МРТ">
            {sources.map(source => <div className="list-row" key={source.id}>
              <div className="row-main"><strong>{source.title}</strong><small>{dates(source.created_at)}</small></div>
              <button type="button" className="button small" onClick={() => setPicker(source.id)}
                disabled={!keys.has("mri-" + source.id) && sections.length >= maxSections}>{keys.has("mri-" + source.id) ? "Изменить" : "Добавить"}</button>
            </div>)}
          </div> : !mriError && <p className="muted">Доступных исследований пока нет.</p>}
          {demo && <button type="button" className="button small fit" onClick={() => {
            add(mriSection(demo));
            if (!title.trim()) setTitle("Демонстрационный отчёт по МРТ");
            if (!introduction.trim()) setIntroduction(demoReportText(demo.results));
          }}>Заполнить по демо-МРТ</button>}
        </section>
        <section className="report-editor-card stack compact">
          <h3><ClipboardList size={19} /> Когнитивные тесты</h3>
          <Problem text={testsError} />
          {tests.length ? <div className="report-source-scroll" tabIndex={0} role="region" aria-label="Список результатов когнитивных тестов">
            {tests.map(item => <div className="list-row" key={item.id}>
              <div className="row-main"><strong>{testNames[item.code]}</strong><small>{dates(item.completed_at)}</small></div>
              <button type="button" className="button small" onClick={() => add(testSection(item))}
                disabled={keys.has("test-" + item.id) || sections.length >= maxSections}>{keys.has("test-" + item.id) ? "В отчёте" : "Добавить"}</button>
            </div>)}
          </div> : !testsError && <p className="muted">Завершённых тестов пока нет.</p>}
        </section>
      </aside>
      <div className="report-paper stack">
        <label>Название отчёта<input value={title} onChange={event => setTitle(event.target.value)} maxLength={200} required /></label>
        <label>Введение<textarea value={introduction} onChange={event => setIntroduction(event.target.value)} maxLength={12000} rows={4} /></label>
        {sections.map(section => {
          const key = sectionKey(section);
          return <section className="report-section stack compact" key={key}>
            <header className="between">
              <div><h3>{section.title}</h3><small className="muted">{dates(section.created_at)}</small></div>
              <button className="icon-button" type="button" title={"Убрать " + section.title} onClick={() => setSections(items => items.filter(item => sectionKey(item) !== key))}>
                <Trash2 size={18} />
              </button>
            </header>
            {section.kind === "mri" ? <>
              <MriReportContent section={section} editInterpretation={(id, value) => update(key, item => item.kind === "mri"
                ? { ...item, result_interpretations: { ...item.result_interpretations, [id]: value } } : item)} />
              <button type="button" className="button small fit" onClick={() => setPicker(section.study_id)}>Выбрать результаты и срезы</button>
            </> : <TestMetrics result={section.test_result} />}
            {(section.kind === "test" || !section.result_ids.length || section.interpretation !== "") && <label>
              {section.kind === "mri" && section.result_ids.length ? "Общая интерпретация исследования" : "Интерпретация результатов"}
              <textarea value={section.interpretation} required={section.kind === "test" || !section.result_ids.length} maxLength={5000} rows={3}
                onChange={event => update(key, item => ({ ...item, interpretation: event.target.value }))} />
            </label>}
          </section>;
        })}
        <label>Заключение<textarea value={conclusion} onChange={event => setConclusion(event.target.value)} maxLength={12000} rows={4} /></label>
        {reviewLegacyLinks && <div>
          <Problem text="Некоторые материалы старого черновика больше недоступны." />
          <button type="button" className="button small" onClick={() => setReviewLegacyLinks(false)}>Продолжить с доступными материалами</button>
        </div>}
      </div>
    </div>
    <footer className="report-save"><Problem text={error} /><button className="button primary" disabled={busy || reviewLegacyLinks}>
      {busy ? "Сохраняется…" : "Сохранить черновик"}
    </button></footer>
  </form>
  {picker !== null && <MriReportPicker
    sources={availableMri()}
    initial={selectedMri} initialStudyId={picker} maxStudies={maxSections - (sections.length - selectedMri.length)}
    onClose={() => setPicker(null)} onConfirm={applyMri} />}
  </>;
}
