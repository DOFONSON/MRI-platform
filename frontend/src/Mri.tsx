import { useEffect, useRef, useState } from "react";
import { Aperture, CloudUpload, Download, ScanLine } from "lucide-react";
import type { Niivue } from "@niivue/niivue";
import { api, scoped, send, type Job, type Method, type MRIResult, type Study } from "./api";
import { isDemoResult, regionNames, StudyStatistics } from "./MriStatistics";
import { Badge, DataState, dates, describe, Drawer, Empty, InlineInfo, methodNames, number, Panel, Problem, useData } from "./ui";

const scanPath = (study: Study) => "/api/mri/studies/" + study.id + "/file";
const resultPath = (id: string, name: string) => "/api/mri/results/" + id + "/files/" + encodeURIComponent(name);
type Volume = { url: string; name: string; colormap?: string; opacity?: number };

function Viewer({ volumes }: { volumes: Volume[] }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const instance = useRef<Niivue | null>(null);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let cancelled = false;
    let viewer: Niivue | null = null;
    const element = canvas.current;
    import("@niivue/niivue").then(async ({ Niivue }) => {
      if (cancelled || !element) return;
      viewer = new Niivue({ backColor: [0.06, 0.08, 0.13, 1], show3Dcrosshair: true, isOrientCube: true });
      await viewer.attachToCanvas(element);
      if (cancelled) { viewer.cleanup(); return; }
      await viewer.loadVolumes(volumes);
      if (!cancelled) { instance.current = viewer; setReady(true); }
    }).catch(() => { if (!cancelled) setError("Не удалось показать том. Проверьте поддержку WebGL 2 или скачайте файл."); });
    return () => { cancelled = true; instance.current = null; viewer?.cleanup(); };
  }, [volumes]);
  return <>
    <div className="viewer"><canvas ref={canvas} aria-label="Просмотр объёма МРТ" /></div>
    <Problem text={error} />
    {!ready && !error && <p className="muted" role="status">Загружается объём…</p>}
    {ready && <div className="actions wrap">{(["Срезы", "Аксиальный", "Корональный", "Сагиттальный", "3D"] as const).map((label, index) =>
      <button key={label} className="button small" onClick={() => {
        const nv = instance.current;
        if (nv) nv.setSliceType([nv.sliceTypeMultiplanar, nv.sliceTypeAxial, nv.sliceTypeCoronal, nv.sliceTypeSagittal, nv.sliceTypeRender][index]);
      }}>{label}</button>)}</div>}
  </>;
}

const metricNames: Record<string, string> = { volumes_mm3: "Объёмы, мм³", volumes_icv_percent: "Доля внутричерепного объёма, %", brain_age_years: "Расчётный возраст мозга, лет",
  brain_volume_ml: "Объём серого и белого вещества по модели, мл", ventricle_volume_ml: "Объём боковых желудочков по модели, мл", gca: "GCA", mta_left: "MTA слева", mta_right: "MTA справа",
  erica_left: "ERICA слева", erica_right: "ERICA справа", shape: "Размеры тома", voxel_mm: "Размер вокселя, мм",
  registration_space: "Пространство регистрации", resolutions_mm: "Разрешение, мм",
  csf: "Ликвор", gray: "Серое вещество", white: "Белое вещество", reused: "Подготовленный том использован повторно", demo: "Демонстрационный результат" };

export function MriWorkspace({ grantId, refresh, changed }: { grantId?: string; refresh: number; changed: () => void }) {
  const data = useData<Study[]>(scoped("/mri/studies", grantId), refresh);
  const results = useData<MRIResult[]>(scoped("/mri/results", grantId), refresh);
  const methods = useData<Method[]>("/mri/methods");
  const [studyId, setStudyId] = useState("");
  const current = data.value?.find(item => item.id === studyId);
  const jobs = useData<Job[]>(current ? "/mri/studies/" + current.id + "/jobs" : null, refresh);
  const [selected, setSelected] = useState<string[]>([]);
  const [view, setView] = useState<{ volumes: Volume[]; demo?: boolean } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [creatingDemo, setCreatingDemo] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const available = methods.value?.filter(method => method.enabled) || [];
  const demoEnabled = methods.value?.some(method => method.demo_study);

  async function createDemo() {
    if (!grantId) return;
    setCreatingDemo(true); setError("");
    try {
      const study = await send<Study>("/mri/demo/" + grantId, {});
      setStudyId(study.id); setSelected([]); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setCreatingDemo(false); }
  }

  async function upload(file: File) {
    setBusy(true); setError("");
    try {
      const item = await api<Study>("/mri/studies?filename=" + encodeURIComponent(file.name), {
        method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file,
      });
      setStudyId(item.id); setUploadOpen(false); changed();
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
    const study = data.value?.find(item => item.id === result.study_id);
    const url = resultPath(result.id, file);
    const overlay = result.method === "synthseg" || result.method === "fast" || (result.method === "synthstrip" && file === "brain-mask.nii.gz");
    const volumes = overlay && study ? [
      { url: scanPath(study), name: "scan" + study.extension },
      { url, name: file, colormap: "warm", opacity: 0.48 },
    ] : [{ url, name: file }];
    setView({ volumes, demo: isDemoResult(result) });
  }

  const visibleResults = results.value?.filter(result => !current || result.study_id === current.id) || [];
  const summaryJob = jobs.value?.find(job => visibleResults.some(result => result.job_id === job.id));
  return <div className="stack">
    <Panel title="Исследования" actions={grantId ? demoEnabled && !data.value?.some(study => study.info.demo_source === "colab") &&
      <button className="button primary" disabled={creatingDemo} onClick={createDemo}><ScanLine size={19} />{creatingDemo ? "Готовим пример…" : "Создать демо-исследование"}</button> :
      <button className="button primary" onClick={() => { setError(""); setUploadOpen(true); }}><CloudUpload size={19} />Загрузить МРТ</button>}>
      <DataState error={data.error} loading={!data.value} />
      {data.value?.length === 0 && <Empty title="Исследований пока нет" detail={grantId ? "Здесь появятся доступные для вас исследования клиента." : "Добавьте трёхмерное Т1-взвешенное исследование в формате NIfTI."} icon={<ScanLine size={25} />} />}
      {data.value?.map(study => <div className={`list-row ${study.id === studyId ? "selected-row" : ""}`} key={study.id}>
        <span className="row-icon"><ScanLine size={21} /></span>
        <div className="row-main"><strong>{study.name}</strong><small>{dates(study.created_at)} · {study.info.shape.join(" × ")} · {number(study.info.size_bytes / 1024**2)} МБ</small></div>
        <button className="button small" onClick={() => { setStudyId(study.id === studyId ? "" : study.id); setSelected([]); setError(""); }}>{study.id === studyId ? "Свернуть" : "Открыть"}</button>
      </div>)}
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
    <Panel title="Результаты обработки">
      <DataState error={results.error} loading={!results.value} />
      {results.value && !visibleResults.length && <Empty title="Результатов пока нет" detail="Показатели и файлы появятся здесь после завершения обработки." />}
      {visibleResults.map(result => <details className="record" key={result.id}>
        <summary><div><strong>{methodNames[result.method] || result.method}</strong><small>{result.study_name} · {dates(result.created_at)}</small></div>{isDemoResult(result) && <Badge status="queued">Демо</Badge>}</summary>
        {Object.entries(result.metrics).filter(([key]) => key !== "demo" && key !== "demo_source").map(([key, value]) =>
          typeof value === "object" && value !== null && !Array.isArray(value)
            ? <div className="stack compact" key={key}><h3>{metricNames[key] || key}</h3><dl className="metrics">
              {Object.entries(value).map(([name, amount]) => <div key={name}><dt>{metricNames[name] || regionNames[name] || name}</dt><dd>{typeof amount === "number" ? number(amount) : String(amount)}</dd></div>)}</dl></div>
            : <p key={key}>{metricNames[key] || key}{typeof value !== "boolean" && <> · {Array.isArray(value) ? value.join(" × ") : typeof value === "number" ? number(value) : String(value)}</>}</p>)}
        {result.files.map(name => <div className="list-row" key={name}><div className="row-main">{name}</div>
          {name.endsWith(".nii.gz") && <button className="button small" onClick={() => showResult(result, name)}>Просмотр</button>}
          <a className="icon-button" href={resultPath(result.id, name)} title="Скачать файл"><Download size={18} /></a>
        </div>)}
      </details>)}
    </Panel>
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

