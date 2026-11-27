import { useEffect, useRef, useState, type FormEvent } from "react";
import { FileLock2, MessageSquare, Search, Send, ShieldCheck, UserRoundPlus } from "lucide-react";
import { api, send, type Grant, type Material, type Message, type MRIResult, type Permission, type Person, type Profile, type Report, type Study, type TestResult } from "./api";
import { Badge, DataState, dates, describe, Drawer, Empty, methodNames, Panel, Problem, scopes, useData } from "./ui";

function ScopeChoices({ value, set }: { value: Permission[]; set: (next: Permission[]) => void }) {
  return <fieldset className="check-group"><legend>Категории данных</legend>
    {Object.entries(scopes).map(([key, label]) => <label className="check-row" key={key}>
      <input type="checkbox" checked={value.includes(key as Permission)} onChange={event =>
        set(event.target.checked ? [...value, key as Permission] : value.filter(item => item !== key))} />{label}
    </label>)}
  </fieldset>;
}

type Psychologist = Person & { specialization: string };
const kindScope: Record<Material["kind"], Permission> = { study: "mri", processing_result: "mri", test_result: "tests", report: "reports" };

function TransferForm({ grant, done }: { grant: Grant; done: () => void }) {
  const studies = useData<Study[]>(grant.permissions.includes("mri") ? "/mri/studies" : null);
  const mri = useData<MRIResult[]>(grant.permissions.includes("mri") ? "/mri/results" : null);
  const tests = useData<TestResult[]>(grant.permissions.includes("tests") ? "/test-results" : null);
  const reports = useData<Report[]>(grant.permissions.includes("reports") ? "/reports" : null);
  const [selected, setSelected] = useState<Material[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const items: Material[] = [
    ...(studies.value || []).map(row => ({ kind: "study" as const, id: row.id, name: row.name })),
    ...(mri.value || []).map(row => ({ kind: "processing_result" as const, id: row.id, name: `${methodNames[row.method]} · ${row.study_name}` })),
    ...(tests.value || []).map(row => ({ kind: "test_result" as const, id: row.id, name: `Когнитивное задание · ${dates(row.completed_at)}` })),
    ...(reports.value || []).map(row => ({ kind: "report" as const, id: row.id, name: row.title })),
  ];
  const waiting = [studies, mri, tests, reports].find(resource => resource.path && !resource.value && !resource.error);
  async function transfer(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      await send("/grants/" + grant.id + "/transfers", { items: selected.map(({ id, kind }) => ({ id, kind })) });
      done();
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  return <form className="stack" onSubmit={transfer}>
    <p className="muted">Выбранные записи станут доступны психологу {grant.person.name} в рамках текущего разрешения.</p>
    <DataState loading={!!waiting} error={studies.error || mri.error || tests.error || reports.error} />
    {!items.length && !waiting && <Empty title="Нет доступных материалов" />}
    {items.map(item => <label className="check-row" key={item.id}>
      <input type="checkbox" checked={selected.some(value => value.id === item.id)} onChange={event =>
        setSelected(event.target.checked ? [...selected, item] : selected.filter(value => value.id !== item.id))} />
      <span><strong>{item.name}</strong><small>{scopes[kindScope[item.kind]]}</small></span>
    </label>)}
    <Problem text={error} /><button className="button primary" disabled={!selected.length || busy}>Передать выбранные</button>
  </form>;
}

export function AccessWorkspace({ refresh, changed }: { refresh: number; changed: () => void }) {
  const grants = useData<Grant[]>("/grants", refresh);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const people = useData<Psychologist[]>(query ? "/psychologists?q=" + encodeURIComponent(query) : null);
  const [mode, setMode] = useState<"new" | "edit" | "transfer" | "revoke" | null>(null);
  const [grant, setGrant] = useState<Grant | null>(null);
  const [person, setPerson] = useState<Psychologist | null>(null);
  const [permissions, setPermissions] = useState<Permission[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  function close(message = "") { setMode(null); setError(""); setNotice(message); }
  async function save(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      if (mode === "new" && person) await send("/grants", { psychologist_id: person.id, permissions });
      if (mode === "edit" && grant) await send("/grants/" + grant.id, { permissions }, "PATCH");
      if (mode === "revoke" && grant) await api("/grants/" + grant.id, { method: "DELETE" });
      close(mode === "revoke" ? "Доступ отозван." : "Разрешение сохранено."); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  function open(current: Grant, next: "edit" | "transfer" | "revoke") {
    setGrant(current); setPermissions(current.permissions); setMode(next); setError(""); setNotice("");
  }
  return <div className="stack">
    <Panel title="Разрешения" actions={<button className="button primary" onClick={() => {
      setPerson(null); setQuery(""); setSearch(""); setPermissions([]); setNotice(""); setMode("new");
    }}><UserRoundPlus size={18} />Предоставить доступ</button>}>
      {notice && <p className="success" role="status"><ShieldCheck size={18} />{notice}</p>}
      <DataState error={grants.error} loading={!grants.value} />
      {grants.value?.length === 0 && <Empty icon={<FileLock2 size={24} />} title="Доступ пока никому не предоставлен" detail="Найдите психолога и выберите категории данных, которые хотите ему открыть." />}
      {grants.value?.map(item => <div className="job" key={item.id}>
        <div className="between"><strong>{item.person.name}</strong><Badge status={item.revoked_at ? "failed" : "completed"}>{item.revoked_at ? "Завершено" : "Активно"}</Badge></div>
        <p className="muted">{item.permissions.map(scope => scopes[scope]).join(" · ")}</p>
        <small className="muted">{dates(item.revoked_at || item.created_at)}</small>
        {!item.revoked_at && <div className="actions wrap">
          <button className="button small" onClick={() => open(item, "edit")}>Изменить</button>
          <button className="button small" onClick={() => open(item, "transfer")}>Передать материалы</button>
          <button className="button small danger" onClick={() => open(item, "revoke")}>Отозвать доступ</button>
        </div>}
      </div>)}
    </Panel>
    {mode && <Drawer title={{ new: "Предоставить доступ", edit: "Изменить разрешение", transfer: "Передать материалы", revoke: "Отозвать доступ" }[mode]} onClose={() => !busy && close()}>
      {mode === "transfer" && grant ? <TransferForm grant={grant} done={() => { close("Материалы переданы."); changed(); }} /> : <>
        {mode === "new" && <form className="actions" onSubmit={event => { event.preventDefault(); setQuery(search.trim()); setPerson(null); }}>
          <input aria-label="Имя или почта психолога" placeholder="Имя или почта психолога" value={search} onChange={event => setSearch(event.target.value)} required minLength={2} />
          <button className="button" aria-label="Найти психолога"><Search size={19} /></button>
        </form>}
        {mode === "new" && query && <div className="stack compact">
          <DataState error={people.error} loading={!people.value} />
          {people.value?.length === 0 && <Empty title="Психолог не найден" />}
          {people.value?.map(item => <label className="check-row" key={item.id}>
            <input type="radio" name="psychologist" checked={person?.id === item.id} onChange={() => setPerson(item)} />
            <span><strong>{item.name}</strong>{item.specialization && <small>{item.specialization}</small>}</span>
          </label>)}
        </div>}
        {(mode !== "new" || person) && <form className="stack" onSubmit={save}>
          {mode === "revoke" ? <p>После отзыва {grant?.person.name} потеряет доступ к материалам и активной переписке.</p> : <ScopeChoices value={permissions} set={setPermissions} />}
          <Problem text={error} /><button className={`button ${mode === "revoke" ? "danger-fill" : "primary"}`} disabled={busy || (mode !== "revoke" && !permissions.length)}>{mode === "revoke" ? "Подтвердить отзыв" : "Сохранить разрешение"}</button>
        </form>}
      </>}
    </Drawer>}
  </div>;
}

export function ChatWorkspace({ profile, grant, refresh, changed }: { profile: Profile; grant?: Grant; refresh: number; changed: () => void }) {
  const data = useData<Grant[]>(grant ? null : "/grants", refresh);
  const [selected, setSelected] = useState("");
  const chats = (grant ? [grant] : data.value || []).filter(item => item.permissions.includes("chat") || profile.role === "client");
  const current = chats.find(item => item.id === selected) || chats[0];
  return <div className={grant ? "stack" : "chat-grid"}>
    {!grant && <Panel title="Диалоги">
      <DataState error={data.error} loading={!data.value} />
      {data.value && !chats.length && <Empty title="Диалогов пока нет" detail="Переписка доступна после предоставления разрешения." icon={<MessageSquare size={24} />} />}
      {chats.map(item => <button className={`chat-person ${current?.id === item.id ? "current" : ""}`} key={item.id} onClick={() => setSelected(item.id)}>
        <span className="avatar">{item.person.name.slice(0, 1)}</span><span><strong>{item.person.name}</strong><small>{item.revoked_at || !item.permissions.includes("chat") ? "Архив" : "Активный диалог"}</small></span>
      </button>)}
    </Panel>}
    {current && <ChatMessages key={current.id} profile={profile} grant={current} refresh={refresh} changed={changed} />}
  </div>;
}

function ChatMessages({ profile, grant, refresh, changed }: { profile: Profile; grant: Grant; refresh: number; changed: () => void }) {
  const path = "/grants/" + grant.id + "/messages";
  const rows = useData<Message[]>(path, refresh);
  const [older, setOlder] = useState<Message[]>([]);
  const [hasOlder, setHasOlder] = useState(true);
  const [content, setContent] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const tail = useRef<HTMLDivElement>(null);
  const visible = [...new Map([...older, ...rows.value || []].map(row => [row.id, row])).values()];
  const last = visible.at(-1)?.id;
  useEffect(() => { tail.current?.scrollIntoView({ block: "nearest" }); }, [last]);

  async function transmit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try { await send(path, { content }); setContent(""); changed(); }
    catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  async function previous() {
    const first = visible[0];
    if (!first) return;
    try {
      const page = await api<Message[]>(path + "?before=" + encodeURIComponent(first.id));
      setHasOlder(page.length === 100); setOlder([...page, ...visible]);
    } catch (failure) { setError(describe(failure)); }
  }
  return <Panel title={grant.person.name} actions={<Badge status={grant.revoked_at ? "" : "completed"}>{grant.revoked_at || !grant.permissions.includes("chat") ? "Архив" : "Взаимодействие активно"}</Badge>}>
    <DataState error={rows.error} loading={!rows.value} />
    <div className="messages" aria-label="История сообщений">
      {hasOlder && (rows.value?.length === 100 || older.length > 0) && <button className="button small fit" onClick={previous}>Показать более ранние</button>}
      {rows.value?.length === 0 && <Empty title="Сообщений пока нет" icon={<MessageSquare size={24} />} />}
      {visible.map(row => <article key={row.id} className={`bubble ${row.sender_id === profile.id ? "mine" : ""}`}>
        <p>{row.content}</p><small>{dates(row.sent_at)}</small>
      </article>)}
      <div ref={tail} />
    </div>
    <Problem text={error} />
    {!grant.revoked_at && grant.permissions.includes("chat") && <form className="chat-compose" onSubmit={transmit}>
      <textarea aria-label="Сообщение" placeholder="Напишите сообщение" rows={2} maxLength={4000} value={content} onChange={event => setContent(event.target.value)} required />
      <button className="button primary" aria-label="Отправить сообщение" disabled={busy || !content.trim()}><Send size={19} /></button>
    </form>}
  </Panel>;
}

