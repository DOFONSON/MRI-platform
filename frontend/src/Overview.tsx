import { useState } from "react";
import { Activity, CalendarDays, ClipboardList, FileText, ScanLine, ShieldCheck, UsersRound } from "lucide-react";
import { scoped, type Assignment, type Grant, type Job, type MRIResult, type Profile, type Report, type Study } from "./api";
import { Badge, dates, Empty, Heading, ListSkeleton, methodNames, Panel, Problem, scopes, useData } from "./ui";

export function JobProgress({ job }: { job: Job }) {
  const done = job.steps.filter(step => step.status === "completed" || step.status === "failed" || step.status === "skipped").length;
  return <div className="job-progress">
    <div className="between"><span>Завершено {done} из {job.steps.length} этапов</span><Badge status={job.status} /></div>
    <progress aria-label="Прогресс обработки МРТ" max={job.steps.length || 1} value={done} />
  </div>;
}

const shortcutIcons = [ScanLine, ClipboardList, FileText, UsersRound];

export function Overview({ user, refresh }: { user: Profile; refresh: number }) {
  const client = user.role === "client";
  const grants = useData<Grant[]>("/grants", refresh);
  const active = grants.value?.filter(item => !item.revoked_at) ?? [];
  const [picked, setPicked] = useState("");
  const grant = client ? undefined : active.find(item => item.id === picked) ?? active[0];
  const scope = (path: string, permission: Grant["permissions"][number]) =>
    client ? path : grant?.permissions.includes(permission) ? scoped(path, grant.id) : null;
  const studies = useData<Study[]>(scope("/mri/studies", "mri"), refresh);
  const results = useData<MRIResult[]>(scope("/mri/results", "mri"), refresh);
  const tests = useData<Assignment[]>(scope("/assignments", "tests"), refresh);
  const reports = useData<Report[]>(scope("/reports", "reports"), refresh);
  const processedStudy = results.value?.find(result => studies.value?.some(item => item.id === result.study_id));
  const study = studies.value?.find(item => item.id === processedStudy?.study_id) ?? studies.value?.[0];
  const jobs = useData<Job[]>(study ? "/mri/studies/" + study.id + "/jobs" : null, refresh);
  const latestJob = jobs.value?.[0];
  const assigned = tests.value?.filter(item => ["assigned", "in_progress"].includes(item.status) &&
    (!client || active.some(peer => peer.id === item.grant_id && peer.permissions.includes("tests"))));
  const operatorTarget = grant ? "#clients/" + grant.id : "#clients";
  const destination = (section: "mri" | "tests" | "reports" | "chat", id?: string) => {
    const root = client ? "#" + section : grant?.permissions.includes(section) ? operatorTarget + "/" + section : operatorTarget;
    return id ? root + "/" + encodeURIComponent(id) : root;
  };
  const primaryTarget = destination("mri");
  const shortcuts = [
    { title: "Исследования МРТ", value: studies.value?.length, href: primaryTarget },
    { title: "Активные задания", value: assigned?.length, href: destination("tests") },
    { title: "Отчёты", value: reports.value?.length, href: destination("reports") },
    { title: client ? "Психологи с доступом" : "Активные клиенты", value: grants.value ? active.length : undefined, href: client ? "#access" : "#clients" },
  ];
  const loadingRows = (data: { value?: unknown; error?: string; path: string | null }, label: string) =>
    data.error ? <Problem text={data.error} /> : !data.value && data.path ? <ListSkeleton rows={2} label={label} /> : null;
  return <>
    <Heading title="Обзор" description={client ? "Исследования, задания и отчёты психолога." : "Исследования и задания по выбранному клиенту."}
      actions={<span className="date-chip"><CalendarDays size={16} />{new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric" }).format(new Date())}</span>} />
    <section className="workspace-banner">
      <div><h2>{client ? "Ваши исследования" : "Работа с клиентами"}</h2>
        <p>{client ? "Загрузите МРТ или откройте результаты последней обработки." : "Откройте карточку, чтобы запустить обработку, назначить тесты или составить отчёт."}</p>
        <div className="actions wrap"><a className="button light" href={primaryTarget}>{client ? "Открыть МРТ" : grant ? "Открыть карточку" : "К списку клиентов"}</a>
          {client && <a className="button banner-secondary" href="#tests">Назначенные задания</a>}</div></div>
      {client ? <ScanLine className="workspace-motif" size={140} strokeWidth={0.75} aria-hidden="true" /> :
        active.length > 0 && <label className="workspace-select">Клиент
          <select value={grant?.id} onChange={event => setPicked(event.target.value)}>{active.map(peer =>
            <option value={peer.id} key={peer.id}>{peer.person.name}</option>)}</select></label>}
    </section>
    <div className="dashboard-kpis" aria-label="Сводка">
      {shortcuts.map(({ title, value, href }, index) => {
        const Icon = shortcutIcons[index];
        return <a className="dashboard-kpi" href={href} key={title}><span className={"row-icon kpi-" + index}><Icon size={19} /></span>
          <strong key={value} className="count-value">{value ?? "—"}</strong><span>{title}</span></a>;
      })}
    </div>
    <div className="dashboard-grid">
      <div className="dashboard-column">
      <Panel title="Последняя обработка" actions={<a className="text-button" href={primaryTarget}>Все исследования</a>}>
        {loadingRows(studies, "Загрузка исследований")}
        {loadingRows(jobs, "Загрузка обработки")}
        {study ? <>
          <div className="list-row"><span className="row-icon"><ScanLine size={20} /></span><div className="row-main"><strong>{study.name}</strong><small>{dates(study.created_at)}</small></div>
            <a className="button small" href={destination("mri", study.id)}>{latestJob ? "К обработке" : "Открыть МРТ"}</a></div>
          {latestJob ? <JobProgress job={latestJob} /> : jobs.value && <p className="muted">Обработка этого исследования ещё не запускалась.</p>}
        </> : !studies.error && (!studies.path || studies.value) && <Empty title={studies.path ? "Исследований пока нет" : "МРТ недоступны для выбранного клиента"} icon={<Activity size={21} />} />}
        {results.error && <Problem text={results.error} />}
        {results.value?.slice(0, 3).map(result => <div className="list-row" key={result.id}>
          <div className="row-main"><strong>{methodNames[result.method] ?? result.method}</strong><small>{result.study_name} · {dates(result.created_at)}</small></div>
          <Badge status="completed">Результат готов</Badge></div>)}
      </Panel>
      <Panel title="Последние отчёты" actions={reports.path && <a className="text-button" href={destination("reports")}>Все отчёты</a>}>
        {loadingRows(reports, "Загрузка отчётов")}
        {reports.value?.slice(0, 4).map(report => <div className="list-row" key={report.id}><span className="row-icon"><FileText size={18} /></span>
          <div className="row-main"><strong>{report.title}</strong><small>{dates(report.published_at || report.created_at)}</small></div>
          <Badge status={report.published_at ? "completed" : "queued"}>{report.published_at ? "Опубликован" : "Черновик"}</Badge>
          <a className="button small" href={destination("reports", report.id)}>Открыть отчёт</a></div>)}
        {!reports.error && (!reports.path || reports.value?.length === 0) && <Empty title={reports.path ? "Отчётов пока нет" : "Отчёты недоступны"} />}
      </Panel>
      </div>
      <div className="dashboard-column">
      <Panel title="Активные задания" actions={tests.path && <a className="text-button" href={destination("tests")}>Все задания</a>}>
        {loadingRows(tests, "Загрузка заданий")}
        {assigned?.slice(0, 4).map(item => <div className="list-row" key={item.id}>
          <div className="row-main"><strong>{item.tests.length} {item.tests.length === 1 ? "тест" : "теста"}</strong><small>{item.due_at ? "До " + dates(item.due_at) : "Без срока"}</small></div>
          <Badge status={item.status} /><a className="button small" href={destination("tests", item.id)}>К заданиям</a></div>)}
        {!tests.error && (!tests.path || assigned?.length === 0) && <Empty title={tests.path ? "Активных заданий нет" : "Задания недоступны"} icon={<ClipboardList size={21} />} />}
      </Panel>
      <Panel title={client ? "Доступ психологов" : "Разрешения клиента"} actions={<a className="text-button" href={client ? "#access" : operatorTarget}>{client ? "Управлять" : "Карточка клиента"}</a>}>
        {loadingRows(grants, "Загрузка разрешений")}
        {client ? active.slice(0, 4).map(peer => <div className="list-row" key={peer.id}><span className="avatar">{peer.person.name.slice(0, 1)}</span>
          <div className="row-main"><strong>{peer.person.name}</strong><small>{peer.permissions.map(permission => scopes[permission]).join(" · ")}</small></div>
          {peer.permissions.includes("chat") && <a className="button small" href={destination("chat", peer.id)}>Открыть чат</a>}</div>) :
          grant && <div className="stack compact">
            <ul className="grant-permissions">{grant.permissions.map(permission => <li key={permission}><ShieldCheck size={17} />{scopes[permission]}</li>)}</ul>
            {grant.permissions.includes("chat") && <a className="button small fit" href={destination("chat")}>Открыть чат</a>}
          </div>}
        {grants.value && !active.length && <Empty title={client ? "Доступ ещё никому не предоставлен" : "Активных взаимодействий нет"} icon={<ShieldCheck size={21} />} />}
      </Panel>
      </div>
    </div>
  </>;
}
