import { useState } from "react";
import { Download, FilePenLine, FileText } from "lucide-react";
import { scoped, send, type Grant, type MRIResult, type Report, type TestResult } from "./api";
import { inPeriod, PeriodFilter, usePagedData, usePageTrigger, type Period } from "./ListControls";
import { TestMetrics } from "./Cognitive";
import { isDemoResult, StudyStatistics } from "./MriStatistics";
import { MriReportContent } from "./MriReportContent";
import { ReportEditor } from "./ReportEditor";
import { Badge, DataState, dates, describe, Drawer, Empty, InlineInfo, ListSkeleton, methodNames, Panel, Problem, useData } from "./ui";

export function ReportsWorkspace({ grant, reportId, refresh, changed }: { grant?: Grant; reportId?: string; refresh: number; changed: () => void }) {
  const [period, setPeriod] = useState<Period>({});
  const allReports = useData<Report[]>(grant ? null : "/reports", refresh);
  const pages = usePagedData<Report>(grant ? inPeriod(scoped("/reports", grant.id), period) : null, 10, 10);
  const data = grant ? pages : allReports;
  const watchMore = usePageTrigger<HTMLDivElement>(pages.hasMore && !pages.loading && !pages.error, pages.next);
  const [selected, setSelected] = useState<Report | null>(null);
  const [mode, setMode] = useState<"new" | "edit" | "view" | null>(reportId ? "view" : null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const activeId = selected?.id ?? reportId;
  const detail = useData<Report>(mode === "view" && activeId ? "/reports/" + encodeURIComponent(activeId) : null, refresh);
  const active = detail.value ?? (selected && "document" in selected ? selected : null);
  async function publish(report: Report) {
    setBusy(true); setError("");
    try {
      await send("/reports/" + report.id + "/publish", {});
      setMode(null); setNotice("Отчёт опубликован и доступен клиенту."); pages.reload(); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  return <Panel title="Отчёты" actions={grant && <button className="button primary" onClick={() => { setSelected(null); setError(""); setMode("new"); }}><FilePenLine size={18} />Создать отчёт</button>}>
    {notice && <p role="status" className="success">{notice}</p>}
    {grant && <PeriodFilter onApply={value => {
      if (value.from === period.from && value.before === period.before) pages.reload();
      setPeriod(value);
    }} />}
    {!data.value && (data.error ? <Problem text={data.error} /> : <ListSkeleton label="Загрузка отчётов" />)}
    {grant && pages.error && !pages.value && <button className="button small" onClick={pages.reload}>Повторить загрузку</button>}
    {data.value?.length === 0 && <Empty title={period.from || period.before ? "За выбранный период отчётов нет" : grant ? "Отчётов пока нет" : "Опубликованных отчётов пока нет"} />}
    {data.value?.map(report => <div className="list-row" key={report.id}>
      <span className="row-icon"><FileText size={20} /></span><div className="row-main"><strong>{report.title}</strong><small>{dates(grant ? report.created_at : report.published_at || report.created_at)}</small></div>
      {report.demo && <Badge status="queued">Демо</Badge>}
      <Badge status={report.published_at ? "completed" : "queued"}>{report.published_at ? "Опубликовано" : "Черновик"}</Badge>
      <button className="button small" onClick={() => { setSelected(report); setError(""); setMode("view"); }}>Открыть</button>
    </div>)}
    {pages.hasMore && <div className="page-status" ref={watchMore}>
      <DataState error={pages.error} loading={pages.loading} />
      {!pages.loading && <button className="button small" onClick={pages.next}>{pages.error ? "Повторить загрузку" : "Загрузить ещё"}</button>}
    </div>}
    {mode === "view" && <Drawer title={active?.title || selected?.title || "Отчёт"} onClose={() => !busy && setMode(null)}>
      {!active ? <DataState error={detail.error} loading /> : <div className="stack">
        <div className="between report-view-top">
          <small className="muted">{dates(active.published_at || active.created_at)}</small>
          <a className="button small" href={"/api/reports/" + active.id + "/pdf"}><Download size={17} />Скачать PDF</a>
        </div>
        <ReportBody report={active} grant={grant} refresh={refresh} />
        <Problem text={error} />
        {grant && active.grant_id === grant.id && !active.published_at && <div className="actions wrap">
          <button className="button" onClick={() => { setSelected(active); setMode("edit"); }} disabled={busy}>Редактировать</button>
          <button className="button primary" onClick={() => publish(active)} disabled={busy}>Опубликовать для клиента</button>
        </div>}
      </div>}
    </Drawer>}
    {grant && (mode === "new" || mode === "edit") && <Drawer fullscreen title={mode === "new" ? "Новый отчёт" : "Редактировать отчёт"}
      closeLabel="Закрыть редактор" onClose={() => setMode(null)}>
      <ReportEditor grant={grant} report={mode === "edit" ? selected : null} done={report => {
        setSelected(report); setMode("view"); pages.reload(); changed();
      }} />
    </Drawer>}
  </Panel>;
}

function ReportBody({ report, grant, refresh }: { report: Report; grant?: Grant; refresh: number }) {
  const { document, author } = report;
  return <>
    {report.demo && <InlineInfo>Демонстрационный отчёт по МРТ.</InlineInfo>}
    {document ? <>
      {document.introduction && <section className="stack compact"><h3>Введение</h3><p className="preserve">{document.introduction}</p></section>}
      {document.sections.map(section => <section className="report-section stack compact"
        key={section.kind === "mri" ? "mri-" + section.study_id : "test-" + section.test_id}>
        <div><h3>{section.title}</h3><small className="muted">{dates(section.created_at)}</small></div>
        {section.kind === "mri" ? <MriReportContent section={section} /> : <TestMetrics result={section.test_result} />}
        {section.interpretation && <div className="stack compact">
          <h4>{section.kind === "mri" && section.result_ids.length ? "Общая интерпретация исследования" : "Интерпретация результатов"}</h4>
          <p className="preserve">{section.interpretation}</p>
        </div>}
      </section>)}
      {document.conclusion && <section className="stack compact"><h3>Заключение</h3><p className="preserve">{document.conclusion}</p></section>}
    </> : <>
      <p className="preserve">{report.content}</p>
      <ReportLinks report={report} grant={grant} refresh={refresh} />
    </>}
    {author && <section className="report-author stack compact">
      <h3>Психолог</h3>
      <strong>{author.full_name}</strong>
      {author.specialization && <p>{author.specialization}</p>}
      {author.organizations.length > 0 && <p>{author.organizations.join(", ")}</p>}
    </section>}
  </>;
}

function ReportLinks({ report, grant, refresh }: { report: Report; grant?: Grant; refresh: number }) {
  const mri = useData<MRIResult[]>(report.processing_results.length && (!grant || grant.permissions.includes("mri")) ? scoped("/mri/results", grant?.id) : null, refresh);
  const tests = useData<TestResult[]>(report.test_results.length && (!grant || grant.permissions.includes("tests")) ? scoped("/test-results", grant?.id) : null, refresh);
  const relatedMri = mri.value?.filter(item => report.processing_results.includes(item.id)) || [];
  const relatedTests = tests.value?.filter(item => report.test_results.includes(item.id)) || [];
  const demoJob = relatedMri.find(isDemoResult)?.job_id;
  if (!relatedMri.length && !relatedTests.length) return null;
  return <div className="stack compact"><h3>Связанные результаты</h3>
    {demoJob && <StudyStatistics results={relatedMri.filter(item => item.job_id === demoJob)} />}
    {relatedMri.map(item => <div key={item.id} className="check-row">{methodNames[item.method]} · {item.study_name} · {dates(item.created_at)}{isDemoResult(item) && <Badge status="queued">Демо</Badge>}</div>)}
    {relatedTests.map(item => <div key={item.id} className="check-row">Когнитивное задание · {dates(item.completed_at)} · {Math.round(item.metrics.accuracy * 100)}%</div>)}
  </div>;
}
