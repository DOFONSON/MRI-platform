import { useEffect, useRef, useState } from "react";
import { Aperture, CloudUpload, Download, ScanLine } from "lucide-react";
import { api, scoped, send, withQuery, type Job, type Method, type MRIResult, type Study } from "./api";
import { usePagedData, usePageTrigger } from "./ListControls";
import { Viewer, resultVolumes, resultPath, scanPath, type Volume } from "./MriViewer";
import { isDemoResult, ResultMetrics, StudyStatistics } from "./MriStatistics";
import { Badge, DataState, dates, describe, Drawer, Empty, InlineInfo, ListSkeleton, methodNames, number, Panel, Problem, useData } from "./ui";

export function MriWorkspace({ grantId, refresh, changed }: { grantId?: string; refresh: number; changed: () => void }) {
  const allStudies = useData<Study[]>(grantId ? null : "/mri/studies", refresh);
  const pages = usePagedData<Study>(grantId ? scoped("/mri/studies", grantId) : null, 7, 3);
  const data = grantId ? pages : allStudies;
  const studyList = useRef<HTMLDivElement>(null);
  const watchStudy = usePageTrigger<HTMLDivElement>(pages.hasMore && !pages.loading && !pages.error, pages.next, studyList);
  const methods = useData<Method[]>("/mri/methods");
  const [current, setCurrent] = useState<Study | null>(null);
  const resultsPath = scoped("/mri/results", grantId);
  const results = useData<MRIResult[]>(current ? withQuery(resultsPath, { study_id: current.id }) : grantId ? null : resultsPath, refresh);
  const jobs = useData<Job[]>(current ? "/mri/studies/" + current.id + "/jobs" : null, refresh);
  const [selected, setSelected] = useState<string[]>([]);
  const [view, setView] = useState<{ volumes: Volume[]; demo?: boolean } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [creatingDemo, setCreatingDemo] = useState(false);
  const [demoCreated, setDemoCreated] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const available = methods.value?.filter(method => method.enabled) || [];
  const demoEnabled = methods.value?.some(method => method.demo_study);

  async function createDemo() {
    if (!grantId) return;
    setCreatingDemo(true); setError("");
    try {
      const study = await send<Study>("/mri/demo/" + grantId, {});
      setCurrent(study); setSelected([]); setDemoCreated(true); pages.reload(); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setCreatingDemo(false); }
  }

  async function upload(file: File) {
    setBusy(true); setError("");
    try {
      const item = await api<Study>("/mri/studies?filename=" + encodeURIComponent(file.name), {
        method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file,
      });
      setCurrent(item); setUploadOpen(false); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }

  async function start() {
    if (!current) return;
    setBusy(true); setError("");
    try {
      await send("/mri/studies/" + current.id + "/jobs", { methods: selected });
      setSelected([]); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }

  function showResult(result: MRIResult, file: string) {
    const study = current?.id === result.study_id ? current : data.value?.find(item => item.id === result.study_id);
    setView({ volumes: resultVolumes(result, file, study), demo: isDemoResult(result) });
  }

  const visibleResults = current ? results.value?.filter(result => result.study_id === current.id) ?? [] : results.value ?? [];
  const summaryJob = jobs.value?.find(job => visibleResults.some(result => result.job_id === job.id));
  return <div className="stack">
    <Panel title="Исследования" actions={grantId ? demoEnabled && !demoCreated && !data.value?.some(study => study.info.demo_source === "colab") &&
      <button className="button primary" disabled={creatingDemo} onClick={createDemo}><ScanLine size={19} />{creatingDemo ? "Готовим пример…" : "Создать демо-исследование"}</button> :
      <button className="button primary" onClick={() => { setError(""); setUploadOpen(true); }}><CloudUpload size={19} />Загрузить МРТ</button>}>
      {!data.value && (data.error ? <Problem text={data.error} /> :
        <ListSkeleton label="Загрузка списка исследований" />)}
      {data.value?.length === 0 && <Empty title="Исследований пока нет" detail={grantId ? "Здесь появятся доступные для вас исследования клиента." : "Добавьте трёхмерное Т1-взвешенное исследование в формате NIfTI."} icon={<ScanLine size={25} />} />}
      {!!data.value?.length && <div ref={studyList} className={grantId ? "study-scroll" : undefined}
        tabIndex={grantId ? 0 : undefined} role={grantId ? "region" : undefined} aria-label={grantId ? "Список исследований" : undefined}>
      {data.value.map((study, index, list) => <div className={`list-row ${study.id === current?.id ? "selected-row" : ""}`} key={study.id}
        ref={pages.hasMore && index === list.length - 2 ? watchStudy : undefined}>
        <span className="row-icon"><ScanLine size={21} /></span>
        <div className="row-main"><strong>{study.name}</strong><small>{dates(study.created_at)} · {study.info.shape.join(" × ")} · {number(study.info.size_bytes / 1024**2)} МБ</small></div>
        <button className="button small" aria-expanded={study.id === current?.id}
          onClick={() => { setCurrent(study.id === current?.id ? null : study); setSelected([]); setError(""); }}>{study.id === current?.id ? "Свернуть" : "Открыть"}</button>
      </div>)}
      {pages.hasMore && <div className="page-status">
        <DataState error={pages.error} loading={pages.loading} />
        {!pages.loading && <button className="button small" onClick={pages.next}>{pages.error ? "Повторить загрузку" : "Загрузить ещё"}</button>}
      </div>}
      </div>}
      {grantId && pages.error && !pages.value && <button className="button small" onClick={pages.reload}>Повторить загрузку</button>}
    </Panel>
    {!uploadOpen && <Problem text={error} />}
    {current && <Panel title="Карточка исследования" actions={<div className="actions wrap">
      <button className="button small" onClick={() => setView({ volumes: [{ url: scanPath(current), name: "scan" + current.extension }], demo: current.info.demo })}><Aperture size={17} />Срезы</button>
      <a className="button small" href={scanPath(current)}><Download size={17} />Скачать</a>
    </div>}>
      <p className="muted">{current.info.format} · Воксель {current.info.voxel_mm.map(number).join(" × ")} мм</p>
      {current.info.demo && <InlineInfo>{current.info.demo_source === "colab"
        ? "Демонстрационное исследование. Снимок и результаты взяты из готового прогона в Colab."
        : "Демонстрационное исследование. Снимок, маски и показатели синтетические."}</InlineInfo>}
      {summaryJob && <StudyStatistics results={visibleResults.filter(result => result.job_id === summaryJob.id)} />}
      <DataState error={jobs.error} loading={!jobs.value} />
      {jobs.value?.length === 0 && <p className="muted">Обработка ещё не запускалась.</p>}
      {jobs.value?.map(job => <div className="job" key={job.id}>
        <div className="between"><strong>{dates(job.created_at)}</strong><Badge status={job.status} /></div>
        {job.steps.map(step => <div className="step" key={step.id}><span>{methodNames[step.method] || step.method}</span><Badge status={step.status} />
          {step.error && <p className="muted">{step.error}</p>}</div>)}
      </div>)}
      {grantId && !current.info.demo && <div className="section-divider stack compact">
        <div className="between"><h3>Методы обработки</h3>{available.length > 0 && <button className="button small" onClick={() => setSelected(available.map(method => method.code))}>Выбрать все доступные</button>}</div>
        <DataState error={methods.error} loading={!methods.value} />
        {methods.value?.filter(method => method.code !== "demo" || method.enabled).map(method => <label className="check-row" key={method.code}>
          <input type="checkbox" disabled={!method.enabled} checked={selected.includes(method.code)} onChange={event =>
            setSelected(event.target.checked ? [...selected, method.code] : selected.filter(code => code !== method.code))} />
          <span><strong>{method.name}</strong><small>{method.description}{method.dependencies.length > 0 && ` · Подготовка: ${method.dependencies.map(code => methodNames[code]).join(", ")}`}</small></span>
          {!method.enabled && <Badge>Недоступен</Badge>}
        </label>)}
        {available.length > 0 && <button className="button primary fit" disabled={busy || !selected.length || !!jobs.value?.some(job => ["queued", "running"].includes(job.status))} onClick={start}>Запустить обработку</button>}
      </div>}
    </Panel>}
    {(current || !grantId) && <Panel title="Результаты обработки">
      {!results.value && (results.error ? <Problem text={results.error} /> :
        <ListSkeleton rows={3} label="Загрузка результатов обработки" />)}
      {results.value && !visibleResults.length && <Empty title="Результатов пока нет" detail="Показатели и файлы появятся здесь после завершения обработки." />}
      {visibleResults.map(result => <details className="record" key={result.id}>
        <summary><div><strong>{methodNames[result.method] || result.method}</strong><small>{result.study_name} · {dates(result.created_at)}</small></div>{isDemoResult(result) && <Badge status="queued">Демо</Badge>}</summary>
        <ResultMetrics result={result} />
        {result.files.map(name => <div className="list-row" key={name}><div className="row-main">{name}</div>
          {name.endsWith(".nii.gz") && <button className="button small" onClick={() => showResult(result, name)}>Просмотр</button>}
          <a className="icon-button" href={resultPath(result.id, name)} title="Скачать файл"><Download size={18} /></a>
        </div>)}
      </details>)}
    </Panel>}
    <InlineInfo>Показатели обработки предназначены для исследовательского анализа.</InlineInfo>
    {uploadOpen && <Drawer title="Загрузить исследование" onClose={() => !busy && setUploadOpen(false)}>
      <form className="stack" onSubmit={event => { event.preventDefault(); const file = new FormData(event.currentTarget).get("file"); if (file instanceof File && file.size) void upload(file); }}>
        <p className="muted">Трёхмерный файл .nii или .nii.gz. Перед загрузкой удалите идентифицирующие данные из файла и его имени.</p>
        <label className="file-zone"><CloudUpload size={27} /><span>Выберите файл NIfTI</span><input type="file" name="file" accept=".nii,.gz" required disabled={busy} /></label>
        <Problem text={error} /><button className="button primary" disabled={busy}>{busy ? "Загружается…" : "Загрузить файл"}</button>
      </form>
    </Drawer>}
    {view && <Drawer title={view.demo ? "Просмотр МРТ · демо" : "Просмотр МРТ"} onClose={() => setView(null)}><Viewer volumes={view.volumes} /></Drawer>}
  </div>;
}

