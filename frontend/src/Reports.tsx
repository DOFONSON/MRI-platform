import { useState, type FormEvent } from "react";
import { FilePenLine, FileText } from "lucide-react";
import { scoped, send, type Grant, type MRIResult, type Report, type TestResult } from "./api";
import { Badge, DataState, dates, describe, Drawer, Empty, methodNames, Panel, Problem, useData } from "./ui";

export function ReportsWorkspace({ grant, refresh, changed }: { grant?: Grant; refresh: number; changed: () => void }) {
  const data = useData<Report[]>(scoped("/reports", grant?.id), refresh);
  const [selected, setSelected] = useState<Report | null>(null);
  const [mode, setMode] = useState<"new" | "edit" | "view" | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  async function publish(report: Report) {
    setBusy(true); setError("");
    try {
      await send("/reports/" + report.id + "/publish", {});
      setMode(null); setNotice("Отчёт опубликован и доступен клиенту."); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  return <Panel title="Отчёты" actions={grant && <button className="button primary" onClick={() => { setSelected(null); setError(""); setMode("new"); }}><FilePenLine size={18} />Создать отчёт</button>}>
    {notice && <p role="status" className="success">{notice}</p>}
    <DataState error={data.error} loading={!data.value} />
    {data.value?.length === 0 && <Empty title={grant ? "Отчётов пока нет" : "Опубликованных отчётов пока нет"} detail="Отчёты могут включать наблюдения психолога и ссылки на результаты." />}
    {data.value?.map(report => <div className="list-row" key={report.id}>
      <span className="row-icon"><FileText size={20} /></span><div className="row-main"><strong>{report.title}</strong><small>{dates(report.published_at || report.created_at)}</small></div>
      <Badge status={report.published_at ? "completed" : "queued"}>{report.published_at ? "Опубликовано" : "Черновик"}</Badge>
      <button className="button small" onClick={() => { setSelected(report); setError(""); setMode("view"); }}>Открыть</button>
    </div>)}
    {mode && <Drawer title={mode === "view" ? selected?.title || "Отчёт" : mode === "new" ? "Новый отчёт" : "Редактировать отчёт"} onClose={() => !busy && setMode(null)}>
      {mode === "view" && selected ? <div className="stack">
        <small className="muted">{dates(selected.published_at || selected.created_at)}</small>
        <p className="preserve">{selected.content}</p>
        <ReportLinks report={selected} grant={grant} refresh={refresh} />
        <Problem text={error} />
        {grant && selected.grant_id === grant.id && !selected.published_at && <div className="actions wrap">
          <button className="button" onClick={() => setMode("edit")} disabled={busy}>Редактировать</button>
          <button className="button primary" onClick={() => publish(selected)} disabled={busy}>Опубликовать для клиента</button>
        </div>}
      </div> : grant && <ReportForm grant={grant} report={selected} done={report => { setSelected(report); setMode("view"); changed(); }} />}
    </Drawer>}
  </Panel>;
}

function ReportLinks({ report, grant, refresh }: { report: Report; grant?: Grant; refresh: number }) {
  const mri = useData<MRIResult[]>(report.processing_results.length && (!grant || grant.permissions.includes("mri")) ? scoped("/mri/results", grant?.id) : null, refresh);
  const tests = useData<TestResult[]>(report.test_results.length && (!grant || grant.permissions.includes("tests")) ? scoped("/test-results", grant?.id) : null, refresh);
  const relatedMri = mri.value?.filter(item => report.processing_results.includes(item.id)) || [];
  const relatedTests = tests.value?.filter(item => report.test_results.includes(item.id)) || [];
  if (!relatedMri.length && !relatedTests.length) return null;
  return <div className="stack compact"><h3>Связанные результаты</h3>
    {relatedMri.map(item => <div key={item.id} className="check-row">{methodNames[item.method]} · {item.study_name} · {dates(item.created_at)}</div>)}
    {relatedTests.map(item => <div key={item.id} className="check-row">Когнитивное задание · {dates(item.completed_at)} · {Math.round(item.metrics.accuracy * 100)}%</div>)}
  </div>;
}

function ReportForm({ grant, report, done }: { grant: Grant; report: Report | null; done: (report: Report) => void }) {
  const mri = useData<MRIResult[]>(grant.permissions.includes("mri") ? scoped("/mri/results", grant.id) : null);
  const tests = useData<TestResult[]>(grant.permissions.includes("tests") ? scoped("/test-results", grant.id) : null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    const form = new FormData(event.currentTarget);
    const payload = { title: form.get("title"), content: form.get("content"), processing_results: form.getAll("mri"), test_results: form.getAll("test") };
    try {
      done(await send<Report>(report ? "/reports/" + report.id : "/grants/" + grant.id + "/reports", payload, report ? "PATCH" : "POST"));
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  return <form className="stack" onSubmit={save}>
    <label>Название<input name="title" defaultValue={report?.title} maxLength={200} required /></label>
    <label>Текст отчёта<textarea name="content" rows={9} defaultValue={report?.content} maxLength={25000} required /></label>
    <DataState error={mri.error || tests.error} loading={!!((mri.path && !mri.value) || (tests.path && !tests.value))} />
    {!!(mri.value?.length || tests.value?.length) && <fieldset className="check-group"><legend>Связанные результаты</legend>
      {mri.value?.map(item => <label className="check-row" key={item.id}><input type="checkbox" name="mri" value={item.id} defaultChecked={report?.processing_results.includes(item.id)} />{methodNames[item.method]} · {item.study_name} · {dates(item.created_at)}</label>)}
      {tests.value?.map(item => <label className="check-row" key={item.id}><input type="checkbox" name="test" value={item.id} defaultChecked={report?.test_results.includes(item.id)} />Когнитивное задание · {dates(item.completed_at)}</label>)}
    </fieldset>}
    <Problem text={error} /><button className="button primary" disabled={busy || !!(mri.path && !mri.value && !mri.error) || !!(tests.path && !tests.value && !tests.error)}>Сохранить черновик</button>
  </form>;
}

