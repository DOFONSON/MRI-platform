import { createRoot } from "react-dom/client";
import { useCallback, useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  Activity as ActivityIcon, BadgeCheck, ClipboardList, FileText, Gauge, LayoutDashboard,
  LogOut, Menu, MessageSquare, Microscope, ScanLine, Search, Shield, ShieldCheck, UserRound, UsersRound, X,
} from "lucide-react";
import { ApiError, api, send, type Account, type Activity, type Grant, type Profile } from "./api";
import { Landing } from "./Landing";
import { Overview } from "./Overview";
import { ThemeToggle, useTheme } from "./Theme";
import { TestWorkspace } from "./Cognitive";
import { MriWorkspace } from "./Mri";
import { ReportsWorkspace } from "./Reports";
import { AccessWorkspace, ChatWorkspace } from "./Sharing";
import { Back, Badge, Brand, DataState, dates, describe, Drawer, Empty, Heading, InlineInfo, Loading, number, Panel, Problem, roleNames, scopes, useData } from "./ui";
import "@fontsource-variable/manrope";
import "./style.css";
import "./design.css";

type Nav = { id: string; title: string; icon: typeof ActivityIcon };
const overview = { id: "overview", title: "Обзор", icon: LayoutDashboard };
const chat = { id: "chat", title: "Сообщения", icon: MessageSquare };
const profileNav = { id: "profile", title: "Профиль", icon: UserRound };
const history = { id: "history", title: "История", icon: ActivityIcon };
const navigation: Record<Profile["role"], Nav[]> = {
  client: [overview, { id: "mri", title: "МРТ-исследования", icon: ScanLine }, { id: "tests", title: "Задания", icon: ClipboardList },
    { id: "reports", title: "Отчёты", icon: FileText }, chat, { id: "access", title: "Доступ к данным", icon: Shield }, history, profileNav],
  psychologist: [overview, { id: "clients", title: "Клиенты", icon: UsersRound }, chat, history, profileNav],
  admin: [{ id: "overview", title: "Состояние платформы", icon: Gauge }, { id: "accounts", title: "Пользователи", icon: UsersRound },
  { id: "events", title: "Технические события", icon: ActivityIcon }],
};
const notes: Record<string, string> = {
  mri: "Загрузка, просмотр срезов и результаты обработки.", tests: "Назначенные процедуры и результаты выполнения.",
  reports: "Заключения по результатам исследований и заданий.", chat: "Переписка в рамках вашего взаимодействия.",
  access: "Персональные разрешения психологам и передача материалов.", history: "События и операции в вашем кабинете.",
  profile: "Данные вашей учётной записи.", clients: "Клиенты, предоставившие вам индивидуальный доступ.",
  accounts: "Учётные записи и управление их доступностью.", events: "Последние события платформы.",
};
function goto(location: string) { window.location.hash = location; }
function useLocation() {
  const [location, setLocation] = useState(window.location.hash.slice(1));
  useEffect(() => {
    const handler = () => setLocation(window.location.hash.slice(1));
    window.addEventListener("hashchange", handler);
    return () => window.removeEventListener("hashchange", handler);
  }, []);
  return location;
}

function AuthPage({ onAuth, theme }: { onAuth: (person: Profile) => void; theme: ReturnType<typeof useTheme> }) {
  const [register, setRegister] = useState(false);
  const [privacy, setPrivacy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError("");
    const form = Object.fromEntries(new FormData(event.currentTarget));
    try { onAuth(await send<Profile>(register ? "/auth/register" : "/auth/login", form)); }
    catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  return <Landing theme={<ThemeToggle {...theme} />}>
    <section className="auth-body">
      <div className="auth-card">
        <h2>{register ? "Создать аккаунт" : "Войти в кабинет"}</h2>
        <p className="muted">{register ? "Выберите роль и введите данные для регистрации." : "Введите электронную почту и пароль."}</p>
        <form className="stack" key={String(register)} onSubmit={submit}>
          {register && <><label>Имя<input autoComplete="name" name="name" required maxLength={120} /></label>
            <label>Роль<select name="role"><option value="client">Клиент</option><option value="psychologist">Психолог</option></select></label></>}
          <label>Электронная почта<input type="email" name="email" autoComplete="email" placeholder="name@example.ru" required maxLength={254} /></label>
          <label>Пароль<input type="password" name="password" autoComplete={register ? "new-password" : "current-password"} minLength={register ? 12 : 1} maxLength={128} required />{register && <small>Минимум 12 символов</small>}</label>
          <Problem text={error} /><button className="button primary" disabled={busy}>{busy ? "Подождите…" : register ? "Зарегистрироваться" : "Войти"}</button>
        </form>
        <p className="auth-switch">{register ? "Уже есть аккаунт?" : "Впервые здесь?"} <button className="text-button" onClick={() => { setRegister(!register); setError(""); }} disabled={busy}>{register ? "Войти" : "Зарегистрироваться"}</button></p>
        <button className="text-button" onClick={() => setPrivacy(true)}>Как используются данные</button>
      </div>
    </section>
    {privacy && <Drawer title="Как используются данные" onClose={() => setPrivacy(false)}>
      <p>Платформа хранит профиль, исследования, ответы на задания, отчёты и сообщения для работы клиента с психологом.</p>
      <p>Клиент выбирает психологов и категории данных, к которым предоставляет доступ. Разрешение можно изменить или отозвать в кабинете.</p>
      <p>При смене специалиста клиент выбирает материалы для передачи. Переписка остаётся в прежнем взаимодействии.</p>
      <p>Для проверки и исследовательской работы используйте обезличенные материалы. Показатели МРТ и заданий интерпретирует специалист.</p>
    </Drawer>}
  </Landing>;
}

function ProfileForm({ user, onUpdate }: { user: Profile; onUpdate: (person: Profile) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(""); setSaved(false);
    const raw = Object.fromEntries(new FormData(event.currentTarget));
    const organizations = String(raw.organizations || "").split(",").map(name => name.trim()).filter(Boolean);
    try { onUpdate(await send<Profile>("/me", { ...raw, organizations }, "PATCH")); setSaved(true); }
    catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  return <Panel title="Личные данные"><form className="stack profile-form" onSubmit={save}>
    <div className="form-grid"><label>Имя<input name="name" defaultValue={user.name} required maxLength={120} /></label>
      <label>Электронная почта<input type="email" value={user.email} readOnly /></label></div>
    <div className="form-grid">
        <label>Фамилия<input name="surname" autoComplete="family-name" maxLength={120} defaultValue={user.details.surname || ""} /></label>
        <label>Отчество<input name="patronymic" autoComplete="additional-name" maxLength={120} defaultValue={user.details.patronymic || ""} /></label>
    </div>
    {user.role === "client" ? <div className="form-grid">
      <label>Дата рождения<input type="date" name="birth_date" defaultValue={user.details.birth_date || ""} /></label>
      <label>Пол<select name="sex" defaultValue={user.details.sex || ""}><option value="">Не указан</option><option value="female">Женский</option><option value="male">Мужской</option><option value="other">Другой</option></select></label>
    </div> : <>
      <label>Специализация<input name="specialization" maxLength={255} defaultValue={user.details.specialization} /></label>
      <label>Организации<input name="organizations" defaultValue={user.organizations.join(", ")} placeholder="Название организации" /><small>Несколько названий можно указать через запятую.</small></label>
      <label>О специалисте<textarea rows={4} name="description" maxLength={2000} defaultValue={user.details.description} /></label>
    </>}
    <Problem text={error} />{saved && <p className="success" role="status"><BadgeCheck size={18} />Профиль сохранён.</p>}
    <button className="button primary fit" disabled={busy}>Сохранить</button>
  </form></Panel>;
}

const actionNames: Record<string, string> = {
  "account.registered": "Создан аккаунт", "account.login": "Вход в кабинет", "account.enabled": "Аккаунт активирован",
  "account.disabled": "Аккаунт отключён", "account.admin_created": "Создан администратор", "grant.created": "Предоставлен доступ",
  "grant.updated": "Изменено разрешение", "grant.ended": "Доступ прекращён", "transfer.created": "Переданы материалы",
  "mri.uploaded": "Загружено исследование", "mri.queued": "МРТ поставлена в очередь", "mri.completed": "Обработка МРТ завершена",
  "mri.demo_created": "Создано демонстрационное исследование",
  "mri.failed": "Сбой обработки МРТ", "tests.assigned": "Назначены когнитивные задания", "tests.completed": "Выполнено когнитивное задание",
  "report.created": "Создан черновик отчёта", "report.published": "Опубликован отчёт",
};
function Events({ admin, refresh }: { admin?: boolean; refresh: number }) {
  const data = useData<(Activity & { id?: string })[]>(admin ? "/admin/events" : "/history", refresh);
  return <Panel title="Недавние события">
    <DataState error={data.error} loading={!data.value} />
    {data.value?.length === 0 && <Empty title="Событий пока нет" />}
    {data.value?.map((row, index) => <div className="list-row" key={row.id || index}><span className="row-icon"><ActivityIcon size={18} /></span>
      <div className="row-main"><strong>{actionNames[row.action] || row.action}</strong><small>{dates(row.created_at)}</small></div></div>)}
  </Panel>;
}

function Clients({ user, id, initialTab, itemId, refresh, changed }: { user: Profile; id?: string; initialTab?: string; itemId?: string; refresh: number; changed: () => void }) {
  const data = useData<Grant[]>("/grants", refresh);
  const selected = data.value?.find(item => item.id === id);
  const [query, setQuery] = useState("");
  const matches = data.value?.filter(item => item.person.name.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
  return <>
    {!selected && <Heading title="Клиенты" description={notes.clients} />}
    <DataState error={data.error} loading={!data.value} />
    {selected ? <ClientCard key={[selected.id, initialTab, itemId].join("/")} initialTab={initialTab} itemId={itemId} user={user} grant={selected} refresh={refresh} changed={changed} /> :
      data.value && <Panel title="Активные взаимодействия">
        {id && <Problem text="Карточка клиента недоступна." />}
        {!!data.value.length && <label className="client-search"><span>Поиск по имени</span>
          <input type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Имя клиента" /></label>}
        {data.value.length > 0 && !matches?.length && <Empty title="Клиенты не найдены" />}
        {!data.value.length && <Empty title="Клиентов пока нет" detail="Здесь появятся клиенты, которые предоставят вам доступ к своим данным." icon={<UsersRound size={25} />} />}
        {matches?.map(item => <div className="list-row" key={item.id}><span className="avatar">{item.person.name.slice(0, 1)}</span>
          <div className="row-main"><strong>{item.person.name}</strong><small>{item.permissions.map(key => scopes[key]).join(" · ")}</small></div>
          <button className="button small" onClick={() => goto("clients/" + item.id)}>Открыть</button></div>)}
      </Panel>}
  </>;
}

function ClientCard({ user, grant, initialTab, itemId, refresh, changed }: { user: Profile; grant: Grant; initialTab?: string; itemId?: string; refresh: number; changed: () => void }) {
  const [tab, setTab] = useState(grant.permissions.find(key => key === initialTab) ?? grant.permissions[0]);
  const view = grant.permissions.includes(tab) ? tab : grant.permissions[0];
  const details = useData<{ details: Record<string, string> }>(view === "profile" ? "/grants/" + grant.id + "/client" : null, refresh);
  const [end, setEnd] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function finish() {
    setBusy(true); setError("");
    try { await api("/grants/" + grant.id, { method: "DELETE" }); changed(); goto("clients"); }
    catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  return <>
    <Back onClick={() => goto("clients")}>Все клиенты</Back>
    <Heading title={grant.person.name} description={"Доступ предоставлен " + dates(grant.created_at)} actions={<button className="button danger" onClick={() => setEnd(true)}>Завершить взаимодействие</button>} />
    <nav className="tabs" aria-label="Карточка клиента">{grant.permissions.map(key => <button key={key} aria-current={view === key ? "page" : undefined} onClick={() => setTab(key)}>{scopes[key]}</button>)}</nav>
    <div className="workspace-tab" key={view}>
      {view === "profile" && <Panel title="Профиль клиента">
        <DataState error={details.error} loading={!details.value} />
        {details.value && <dl className="metrics">
          <div><dt>Фамилия</dt><dd>{details.value.details.surname || "Не указана"}</dd></div>
          <div><dt>Отчество</dt><dd>{details.value.details.patronymic || "Не указано"}</dd></div>
          <div><dt>Дата рождения</dt><dd>{details.value.details.birth_date || "Не указана"}</dd></div>
          <div><dt>Пол</dt><dd>{({ female: "Женский", male: "Мужской", other: "Другой" } as Record<string, string>)[details.value.details.sex] || "Не указан"}</dd></div></dl>}
      </Panel>}
      {view === "mri" && <MriWorkspace grantId={grant.id} studyId={initialTab === view ? itemId : undefined} refresh={refresh} changed={changed} />}
      {view === "tests" && <TestWorkspace grant={grant} assignmentId={initialTab === view ? itemId : undefined} refresh={refresh} changed={changed} />}
      {view === "reports" && <ReportsWorkspace grant={grant} reportId={initialTab === view ? itemId : undefined} refresh={refresh} changed={changed} />}
      {view === "chat" && <ChatWorkspace profile={user} grant={grant} refresh={refresh} changed={changed} />}
    </div>
    {end && <Drawer title="Завершить взаимодействие" onClose={() => !busy && setEnd(false)}>
      <p>Ваш доступ к данным клиента и активному диалогу будет прекращён.</p><Problem text={error} />
      <button className="button danger-fill" onClick={finish} disabled={busy}>Подтвердить завершение</button>
    </Drawer>}
  </>;
}

type SystemStatus = {
  components: Record<string, string>; queue: Record<string, number>; stalled: number;
  workspace_disk: { total: number; free: number }; failures: { job_id: string; method: string; at: string }[]
};
function AdminOverview({ refresh }: { refresh: number }) {
  const data = useData<SystemStatus>("/admin/status", refresh);
  const status = data.value;
  const components: Record<string, string> = { database: "База данных", storage: "Файловое хранилище", broker: "Брокер", worker: "Обработчик" };
  return <>
    <Heading title="Состояние платформы" description="Доступность сервисов, нагрузка и вычислительные задачи."
      actions={<a className="button" href="#events"><ActivityIcon size={17} />Технические события</a>} />
    <DataState error={data.error} loading={!status} />
    {status && <>
      <div className="overview-grid"><Panel title="Доступность компонентов">
        {Object.entries(status.components).map(([key, value]) => <div className="list-row" key={key}><div className="row-main">{components[key] || key}</div><Badge status={value} /></div>)}
      </Panel><Panel title="Рабочий диск API">
          <p className="disk-number">{number(status.workspace_disk.free / 1024 ** 3)} ГБ</p>
          <p className="muted">Свободно из {number(status.workspace_disk.total / 1024 ** 3)} ГБ</p>
          <progress max={status.workspace_disk.total} value={status.workspace_disk.total - status.workspace_disk.free} />
        </Panel></div>
      <Panel title="Очередь обработки">
        <dl className="metrics">{["queued", "running", "completed", "failed"].map(key => <div key={key}><dt><Badge status={key} /></dt><dd className="count-value" key={status.queue[key]}>{status.queue[key] || 0}</dd></div>)}<div><dt>Ожидают восстановления</dt><dd>{status.stalled}</dd></div></dl>
      </Panel>
      <Panel title="Последние сбои">
        {!status.failures.length && <Empty title="Сбоев обработки нет" icon={<ActivityIcon size={22} />} />}
        {status.failures.map((item, index) => <div className="list-row" key={index}><div className="row-main"><strong>{item.method}</strong><small>{item.job_id}</small></div><span>{dates(item.at)}</span></div>)}
      </Panel>
    </>}
  </>;
}

function AdminAccounts({ refresh, changed }: { refresh: number; changed: () => void }) {
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const data = useData<Account[]>("/admin/users?q=" + encodeURIComponent(query) + "&offset=" + offset, refresh);
  const [target, setTarget] = useState<Account | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function update() {
    if (!target) return;
    setBusy(true); setError("");
    try { await send("/admin/users/" + target.id, { active: !target.active }, "PATCH"); setTarget(null); changed(); }
    catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  return <Panel title="Учётные записи">
    <form className="actions" onSubmit={event => { event.preventDefault(); setOffset(0); setQuery(String(new FormData(event.currentTarget).get("q")).trim()); }}>
      <input name="q" aria-label="Поиск по электронной почте" placeholder="Поиск по электронной почте" maxLength={120} /><button className="button"><Search size={17} />Найти</button>
    </form>
    <DataState error={data.error} loading={!data.value} />
    {data.value?.length === 0 && <Empty title="Аккаунты не найдены" />}
    {data.value?.map(item => <div className="list-row" key={item.id}><span className="avatar">{item.name.slice(0, 1)}</span>
      <div className="row-main"><strong>{item.name}</strong><small>{item.email} · {roleNames[item.role]}</small></div>
      <Badge status={item.active ? "completed" : "failed"}>{item.active ? "Активен" : "Отключён"}</Badge>
      {item.role !== "admin" && <button className="button small" onClick={() => { setTarget(item); setError(""); }}>{item.active ? "Отключить" : "Активировать"}</button>}
    </div>)}
    <div className="actions"><button className="button small" disabled={!offset} onClick={() => setOffset(offset - 50)}>Предыдущие</button>
      <button className="button small" disabled={data.value?.length !== 50} onClick={() => setOffset(offset + 50)}>Следующие</button></div>
    {target && <Drawer title={target.active ? "Отключить аккаунт" : "Активировать аккаунт"} onClose={() => !busy && setTarget(null)}>
      <p>{target.name} · {target.email}</p><Problem text={error} /><button className="button primary" onClick={update} disabled={busy}>Подтвердить</button>
    </Drawer>}
  </Panel>;
}

function Shell({ user, onUpdate, onExit, theme }: { user: Profile; onUpdate: (person: Profile) => void; onExit: () => void; theme: ReturnType<typeof useTheme> }) {
  const [rawSection, id, tab, itemId] = useLocation().split("/");
  const nav = navigation[user.role];
  const section = nav.find(item => item.id === rawSection) || nav[0];
  const [menu, setMenu] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [exitError, setExitError] = useState("");
  const changed = useCallback(() => setRefresh(value => value + 1), []);

  useEffect(() => {
    let socket: WebSocket | undefined;
    let retry = 0;
    let closed = false;
    function connect() {
      if (user.role === "admin" || closed) return;
      socket = new WebSocket((window.location.protocol === "https:" ? "wss://" : "ws://") + window.location.host + "/api/events/live");
      socket.onmessage = changed;
      socket.onclose = () => { if (!closed) retry = window.setTimeout(connect, 5000); };
    }
    connect();
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      api<Profile>("/me").catch(error => { if (error instanceof ApiError && error.status === 401) onExit(); });
      changed();
    }, 12000);
    return () => { closed = true; socket?.close(); window.clearInterval(timer); window.clearTimeout(retry); };
  }, [changed, onExit, user.role]);

  let view: ReactNode;
  const heading = <Heading title={section.title} description={notes[section.id]} />;
  switch (section.id) {
    case "overview": view = user.role === "admin" ? <AdminOverview refresh={refresh} /> : <Overview user={user} refresh={refresh} />; break;
    case "mri": view = <>{heading}<MriWorkspace key={id} studyId={id} refresh={refresh} changed={changed} /></>; break;
    case "tests": view = <>{heading}<TestWorkspace key={id} assignmentId={id} refresh={refresh} changed={changed} /></>; break;
    case "reports": view = <>{heading}<ReportsWorkspace key={id} reportId={id} refresh={refresh} changed={changed} /></>; break;
    case "access": view = <>{heading}<AccessWorkspace refresh={refresh} changed={changed} /></>; break;
    case "chat": view = <>{heading}<ChatWorkspace key={id} dialogId={id} profile={user} refresh={refresh} changed={changed} /></>; break;
    case "profile": view = <>{heading}<ProfileForm user={user} onUpdate={onUpdate} /></>; break;
    case "clients": view = <Clients user={user} id={id} initialTab={tab} itemId={itemId} refresh={refresh} changed={changed} />; break;
    case "accounts": view = <>{heading}<AdminAccounts refresh={refresh} changed={changed} /></>; break;
    default: view = <>{heading}<Events admin={section.id === "events"} refresh={refresh} /></>;
  }
  async function exit() {
    try { await api("/auth/logout", { method: "POST" }); onExit(); }
    catch (failure) { setExitError(describe(failure)); }
  }
  return <div className="layout">
    <a className="skip-link" href="#workspace" onClick={event => { event.preventDefault(); document.getElementById("workspace")?.focus(); }}>Перейти к содержимому</a>
    {menu && <button className="nav-scrim" aria-label="Закрыть меню" onClick={() => setMenu(false)} />}
    <aside className={`sidebar ${menu ? "open" : ""}`}>
      <div className="sidebar-brand"><Brand /><button className="icon-button mobile-only" onClick={() => setMenu(false)} aria-label="Закрыть меню"><X size={22} /></button></div>
      <div className="sidebar-role"><span>{roleNames[user.role]}</span><ThemeToggle {...theme} /></div>
      <nav className="sidebar-nav" aria-label="Разделы кабинета">{nav.map(({ id: key, title, icon: Icon }) =>
        <a key={key} href={"#" + key} onClick={() => setMenu(false)} aria-current={section.id === key ? "page" : undefined}><Icon size={19} /><span>{title}</span></a>)}</nav>
      <div className="sidebar-footer"><div className="sidebar-user"><span className="avatar">{user.name.slice(0, 1)}</span><span><strong>{user.name}</strong><small>{user.email}</small></span></div>
        <button className="logout" onClick={exit}><LogOut size={18} />Выйти</button><Problem text={exitError} /></div>
    </aside>
    <div className="main-area">
      <main id="workspace" tabIndex={-1} className="content" key={section.id}>
        <button className="button mobile-only mobile-menu-toggle" aria-label="Открыть меню" onClick={() => setMenu(true)}><Menu size={23} /></button>
        <div className="route-content" key={section.id}>{view}</div>
      </main>
    </div>
  </div>;
}

function App() {
  const theme = useTheme();
  const [user, setUser] = useState<Profile | null | undefined>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    api<Profile>("/me", { signal: controller.signal }).then(setUser).catch(failure => {
      if (controller.signal.aborted) return;
      if (failure instanceof ApiError && failure.status === 401) setUser(null);
      else setError(describe(failure));
    });
    return () => controller.abort();
  }, [attempt]);
  const exit = useCallback(() => { setUser(null); goto("overview"); }, []);
  if (user === undefined) return <main className="app-loading"><Brand />{error ? <>
    <Problem text={error} /><button className="button" onClick={() => { setError(""); setAttempt(value => value + 1); }}>Повторить подключение</button>
  </> : <Loading />}</main>;
  if (!user) return <AuthPage theme={theme} onAuth={person => { setUser(person); goto("overview"); }} />;
  return <Shell theme={theme} user={user} onUpdate={setUser} onExit={exit} key={user.id} />;
}

createRoot(document.getElementById("root")!).render(<App />);

