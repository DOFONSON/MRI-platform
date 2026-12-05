import { useEffect, useRef, useState } from "react";
import { Aperture, CloudUpload, Download, ScanLine } from "lucide-react";
import { api, scoped, send, withQuery, type Job, type Method, type MRIResult, type Study } from "./api";
import { usePagedData, usePageTrigger } from "./ListControls";
import { Viewer, resultVolumes, resultPath, scanPath, type Volume } from "./MriViewer";
import { isDemoResult, ResultMetrics, StudyStatistics } from "./MriStatistics";
import { JobProgress } from "./Overview";
import { Badge, DataState, dates, describe, Drawer, Empty, InlineInfo, ListSkeleton, methodNames, number, Panel, Problem, useData } from "./ui";

const methodGroups = [
  { title: "Анатомическая сегментация", codes: ["synthseg"] },
  { title: "Выделение головного мозга", codes: ["bet", "synthstrip"] },
  { title: "Анализ мозговых тканей", codes: ["fast"] },
  { title: "Предобработка и регистрация", codes: ["freesurfer"] },
  { title: "Оценка возраста мозга", codes: ["neurofm"] },
  { title: "Визуальные показатели атрофии", codes: ["visual"] },
  { title: "Проверка конвейера", codes: ["demo"] },
];

export function MriWorkspace({ grantId, studyId, refresh, changed }: { grantId?: string; studyId?: string; refresh: number; changed: () => void }) {
  const allStudies = useData<Study[]>(grantId ? null : "/mri/studies", refresh);
  const pages = usePagedData<Study>(grantId ? scoped("/mri/studies", grantId) : null, 7, 3);
  const data = grantId ? pages : allStudies;
  const studyList = useRef<HTMLDivElement>(null);
  const watchStudy = usePageTrigger<HTMLDivElement>(pages.hasMore && !pages.loading && !pages.error, pages.next, studyList);
  const methods = useData<Method[]>("/mri/methods");
  const [current, setCurrent] = useState<Study | null>(null);
  const openedLink = useRef(false);
  const studyCard = useRef<HTMLDivElement>(null);
  const listedStudy = data.value?.find(study => study.id === studyId);
  const lookup = useData<Study[]>(grantId && studyId && data.value && !listedStudy && !openedLink.current
    ? scoped("/mri/studies", grantId) : null);
  const linkedStudy = listedStudy ?? lookup.value?.find(study => study.id === studyId);
  useEffect(() => {
    if (!linkedStudy || openedLink.current) return;
    openedLink.current = true;
    setCurrent(linkedStudy);
  }, [linkedStudy]);
  useEffect(() => {
    if (studyId && current?.id === studyId) studyCard.current?.scrollIntoView({ block: "start" });
  }, [current?.id, studyId]);
  const resultsPath = scoped("/mri/results", grantId);
  const results = useData<MRIResult[]>(current ? withQuery(resultsPath, { study_id: current.id }) : null, refresh);
  const jobs = useData<Job[]>(current ? "/mri/studies/" + current.id + "/jobs" : null, refresh);
  const [selected, setSelected] = useState<string[]>([]);
  const [view, setView] = useState<{ volumes: Volume[]; demo?: boolean; metrics?: MRIResult["metrics"] } | null>(null);
  const [resultsOpen, setResultsOpen] = useState(false);
  const [resultId, setResultId] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [creatingDemo, setCreatingDemo] = useState(false);
  const [demoCreated, setDemoCreated] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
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
      setCurrent(item); setUploadOpen(false); setFile(null); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }

  function chooseFile(files: FileList | null) {
    const candidate = files?.[0];
    if (!candidate) return;
    if (files?.length !== 1 || !candidate.size || !/\.nii(?:\.gz)?$/i.test(candidate.name)) {
      setError("Выберите один непустой NIfTI-файл .nii или .nii.gz.");
      return;
    }
    setFile(candidate); setError("");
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
    setView({ volumes: resultVolumes(result, file, study), demo: isDemoResult(result),
      metrics: result.method === "synthseg" ? result.metrics : undefined });
  }

  const visibleResults = results.value?.filter(result => result.study_id === current?.id) ?? [];
  const selectedResult = visibleResults.find(result => result.id === resultId) ?? visibleResults[0];
  const summaryJob = jobs.value?.find(job => visibleResults.some(result => result.job_id === job.id));
  return <div className="stack">
    <Panel title="Исследования" actions={grantId ? demoEnabled && !demoCreated && !data.value?.some(study => study.info.demo_source === "colab") &&
      <button className="button primary" disabled={creatingDemo} onClick={createDemo}><ScanLine size={19} />{creatingDemo ? "Готовим пример…" : "Создать демо-исследование"}</button> :
      <button className="button primary" onClick={() => { setError(""); setFile(null); setUploadOpen(true); }}><CloudUpload size={19} />Загрузить МРТ</button>}>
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
    {studyId && !openedLink.current && (lookup.error || ((grantId ? lookup.value : data.value) && !linkedStudy)) &&
      <Problem text={lookup.error || "Исследование недоступно."} />}
    {current && <div ref={studyCard}><Panel title="Карточка исследования" actions={<div className="actions wrap">
      <button className="button small" onClick={() => setView({ volumes: [{ url: scanPath(current), name: "scan" + current.extension }], demo: current.info.demo })}><Aperture size={17} />Срезы</button>
      <a className="button small" href={scanPath(current)}><Download size={17} />Скачать</a>
      {(visibleResults.length > 0 || results.error) && <button className="button small" onClick={() => {
        setResultId(""); setResultsOpen(true);
      }}>Показатели и файлы</button>}
    </div>}>
      <p className="muted">{current.info.format} · Воксель {current.info.voxel_mm.map(number).join(" × ")} мм</p>
      {current.info.demo && <InlineInfo>{current.info.demo_source === "colab"
        ? "Демонстрационное исследование. Снимок и результаты взяты из готового прогона в Colab."
        : "Демонстрационное исследование. Снимок, маски и показатели синтетические."}</InlineInfo>}
      {summaryJob && <StudyStatistics results={visibleResults.filter(result => result.job_id === summaryJob.id)} />}
      <DataState error={jobs.error} loading={!jobs.value} />
      {jobs.value?.length === 0 && <p className="muted">Обработка ещё не запускалась.</p>}
      {jobs.value?.map(job => <div className="job" key={job.id}>
        <strong>{dates(job.created_at)}</strong><JobProgress job={job} />
        {job.steps.map(step => <div className="step" key={step.id}><span>{methodNames[step.method] || step.method}</span><Badge status={step.status} />
          {step.error && <p className="muted">{step.error}</p>}</div>)}
      </div>)}
      {grantId && !current.info.demo && <div className="section-divider stack compact">
        <div className="between"><h3>Методы обработки</h3>{available.length > 0 && <button className="button small" onClick={() => setSelected(available.map(method => method.code))}>Выбрать все доступные</button>}</div>
        <DataState error={methods.error} loading={!methods.value} />
        <div className="method-grid">{methodGroups.map(group => {
          const options = methods.value?.filter(method => group.codes.includes(method.code) && (method.code !== "demo" || method.enabled));
          if (!options?.length) return null;
          return <fieldset className="method-group" key={group.title}><legend>{group.title}</legend>{options.map(method => {
            const status = jobs.value?.[0]?.steps.find(step => step.method === method.code)?.status;
            const hasResult = visibleResults.some(result => result.method === method.code);
            return <label className="check-row" key={method.code}>
              <input type="checkbox" disabled={!method.enabled} checked={selected.includes(method.code)} onChange={event =>
                setSelected(event.target.checked ? [...selected, method.code] : selected.filter(code => code !== method.code))} />
              <span><strong>{method.name}</strong><small>{method.description}{method.dependencies.length > 0 && ` · Подготовка: ${method.dependencies.map(code => methodNames[code]).join(", ")}`}</small></span>
              {status ? <Badge status={status} /> : !method.enabled && <Badge>Недоступен</Badge>}
              {hasResult && <Badge status="completed">Есть результат</Badge>}
            </label>;
          })}</fieldset>;
        })}</div>
        {available.length > 0 && <button className="button primary fit" disabled={busy || !selected.length || !!jobs.value?.some(job => ["queued", "running"].includes(job.status))} onClick={start}>Запустить обработку</button>}
      </div>}
    </Panel></div>}
    {resultsOpen && current && <Drawer title="Показатели и файлы" onClose={() => setResultsOpen(false)}>
      <Problem text={results.error} />
      {selectedResult && <>
        <label>Метод обработки<select value={selectedResult.id} onChange={event => setResultId(event.target.value)}>
          {visibleResults.map(result => <option key={result.id} value={result.id}>
            {methodNames[result.method] || result.method} · {dates(result.created_at)}
          </option>)}
        </select></label>
        <ResultMetrics key={selectedResult.id} result={selectedResult} />
        {selectedResult.files.map(name => <div className="list-row" key={name}><div className="row-main">{name}</div>
          {/\.nii(?:\.gz)?$/i.test(name) && <button className="button small" onClick={() => showResult(selectedResult, name)}>Просмотр</button>}
          <a className="icon-button" href={resultPath(selectedResult.id, name)} title="Скачать файл"><Download size={18} /></a>
        </div>)}
      </>}
    </Drawer>}
    <InlineInfo>Показатели обработки предназначены для исследовательского анализа.</InlineInfo>
    {uploadOpen && <Drawer title="Загрузить исследование" onClose={() => !busy && setUploadOpen(false)}>
      <form className="stack" onSubmit={event => { event.preventDefault(); if (file) void upload(file); }}>
        <p className="muted">Трёхмерный файл .nii или .nii.gz. Перед загрузкой удалите идентифицирующие данные из файла и его имени.</p>
        <label className={`file-zone ${dragging ? "drag-active" : ""}`} onDragOver={event => {
          event.preventDefault(); if (!busy) { event.dataTransfer.dropEffect = "copy"; setDragging(true); }
        }} onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false); }}
          onDrop={event => { event.preventDefault(); setDragging(false); if (!busy) chooseFile(event.dataTransfer.files); }}>
          <CloudUpload size={27} /><span>Перетащите NIfTI сюда или выберите файл</span>
          <input type="file" accept=".nii,.nii.gz,.gz" disabled={busy} onChange={event => chooseFile(event.target.files)} />
        </label>
        {file && <p className="file-selected"><strong>{file.name}</strong> · {number(file.size / 1024**2)} МБ</p>}
        <Problem text={error} /><button className="button primary" disabled={busy || !file}>{busy ? "Загружается…" : "Загрузить файл"}</button>
      </form>
    </Drawer>}
    {view && <Drawer fullscreen title={view.demo ? "Просмотр МРТ · демо" : "Просмотр МРТ"} closeLabel="Закрыть просмотр" onClose={() => setView(null)}>
      <Viewer volumes={view.volumes} metrics={view.metrics} />
    </Drawer>}
  </div>;
}

