import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ClipboardList } from "lucide-react";
import { api, scoped, send, type Answer, type Assignment, type Catalog, type Grant, type TestCode, type TestResult, type TrialSet } from "./api";
import { filterCreatedPeriod, inPeriod, PeriodFilter, type Period } from "./ListControls";
import { Badge, DataState, dates, describe, Drawer, Empty, InlineInfo, number, Panel, Problem, useData } from "./ui";

const responseNames: Record<string, string> = { space: "Ответить", left: "← Влево", right: "Вправо →", red: "Красный", blue: "Синий", green: "Зелёный" };
const colors: Record<string, string> = { red: "#e34950", blue: "#286dd5", green: "#14945a" };
export const testNames = { reaction: "Простая реакция", flanker: "Задание Фланкера", stroop: "Цвет и слово" };
const keyNames: Record<string, string> = { Space: "space", ArrowLeft: "left", ArrowRight: "right", Digit1: "red", Digit2: "blue", Digit3: "green" };

function TrialRunner({ test, keys, done }: { test: TrialSet; keys: string[]; done: (answers: Answer[]) => void }) {
  const [stage, setStage] = useState<"idle" | "wait" | "stimulus" | "done">("idle");
  const [index, setIndex] = useState(0);
  const [interrupted, setInterrupted] = useState(false);
  const shown = useRef(0);
  const stimulus = useRef<HTMLSpanElement>(null);
  const active = useRef(false);
  const answers = useRef<Answer[]>([]);
  const doneRef = useRef(done);
  doneRef.current = done;
  const respond = useCallback((key: string | null) => {
    if (!active.current) return;
    active.current = false;
    const elapsed = key ? Math.min(5000, Math.max(1, Math.round(performance.now() - shown.current))) : 5000;
    answers.current.push({ key, reaction_ms: elapsed });
    if (index + 1 >= test.trials.length) {
      setStage("done"); doneRef.current([...answers.current]);
    } else {
      setIndex(index + 1); setStage("wait");
    }
  }, [index, test.trials.length]);

  useEffect(() => {
    if (stage !== "wait") return;
    const timer = window.setTimeout(() => setStage("stimulus"), test.trials[index].delay_ms);
    return () => window.clearTimeout(timer);
  }, [stage, test.trials, index]);

  useEffect(() => {
    if (stage !== "stimulus") return;
    let timeout = 0;
    const frame = requestAnimationFrame(() => {
      if (!stimulus.current) return;
      stimulus.current.style.visibility = "visible";
      shown.current = performance.now();
      active.current = true;
      timeout = window.setTimeout(() => respond(null), 5000);
    });
    return () => { active.current = false; cancelAnimationFrame(frame); window.clearTimeout(timeout); };
  }, [stage, respond]);

  useEffect(() => {
    function pressed(event: KeyboardEvent) {
      if (!["wait", "stimulus"].includes(stage) || event.repeat || event.altKey || event.ctrlKey || event.metaKey) return;
      const key = keyNames[event.code];
      if (keys.includes(key)) { event.preventDefault(); respond(key); }
    }
    function visibility() {
      if (document.hidden && ["wait", "stimulus"].includes(stage)) {
        active.current = false;
        setStage("idle"); setIndex(0); setInterrupted(true); answers.current = [];
      }
    }
    window.addEventListener("keydown", pressed);
    document.addEventListener("visibilitychange", visibility);
    return () => { window.removeEventListener("keydown", pressed); document.removeEventListener("visibilitychange", visibility); };
  }, [keys, respond, stage]);

  const trial = test.trials[index];
  if (stage === "idle") {
    return <div className="trial-intro">
      <h3>Как выполнить задание</h3>
      <p className="muted">{test.code === "reaction" ? "Дождитесь круга, затем нажмите пробел или кнопку." : test.code === "flanker" ? "Определите направление средней стрелки. Используйте клавиши влево/вправо или кнопки." : "Выберите цвет букв. Клавиши 1, 2 и 3 соответствуют красному, синему и зелёному."}</p>
      {interrupted && <Problem text="Задание прервано после переключения вкладки. Начните заново." />}
      <button className="button primary" onClick={() => setStage("wait")}>Начать</button>
    </div>;
  }
  if (stage === "done") return null;
  return <div className="trial-stage">
    <div className="between">
      <span className="muted">Проба {index + 1} из {test.trials.length}</span>
      <progress aria-label="Прогресс задания" value={index} max={test.trials.length} />
    </div>
    <div className="stimulus" aria-live="off" style={{ color: trial.color ? colors[trial.color] : undefined }}><span ref={stimulus} style={{ visibility: stage === "stimulus" ? "hidden" : "visible" }}>{stage === "stimulus" ? trial.label : "+"}</span></div>
    <div className="trial-answers">{keys.map(key => <button key={key} className="button" onPointerDown={event => { if (event.button === 0) respond(key); }} onClick={event => { if (event.detail === 0) respond(key); }}>{responseNames[key]}</button>)}</div>
  </div>;
}

export function TestMetrics({ result }: { result: TestResult }) {
  const metrics = result.metrics;
  return <dl className="metrics">
    <div><dt>Точность</dt><dd>{number(metrics.accuracy * 100)}%</dd></div>
    <div><dt>Верно</dt><dd>{metrics.correct} из {metrics.trials}</dd></div>
    <div><dt>Ошибки и пропуски</dt><dd>{metrics.errors} ({metrics.omissions})</dd></div>
    <div><dt>Средняя реакция</dt><dd>{metrics.mean_reaction_ms === null ? "—" : number(metrics.mean_reaction_ms) + " мс"}</dd></div>
    <div><dt>Медианная реакция</dt><dd>{metrics.median_reaction_ms === null ? "—" : number(metrics.median_reaction_ms) + " мс"}</dd></div>
  </dl>;
}

export function TestWorkspace({ grant, refresh, changed }: { grant?: Grant; refresh: number; changed: () => void }) {
  const [period, setPeriod] = useState<Period>({});
  const data = useData<Assignment[]>(inPeriod(scoped("/assignments", grant?.id), period), refresh);
  const assignments = data.value && filterCreatedPeriod(data.value, period);
  const results = useData<TestResult[]>(grant ? null : "/test-results", refresh);
  const grants = useData<Grant[]>(grant ? null : "/grants", refresh);
  const catalog = useData<Catalog>("/tests/catalog");
  const [choice, setChoice] = useState<TestCode[]>([]);
  const [test, setTest] = useState<TrialSet | null>(null);
  const [pending, setPending] = useState<Answer[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [detail, setDetail] = useState<TestResult | null>(null);
  const raw = useData<TestResult & { answers: (Answer & { correct: boolean })[] }>(detail ? "/test-results/" + detail.id : null);

  async function assign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError("");
    const form = event.currentTarget;
    const due = String(new FormData(form).get("due") || "");
    try {
      await send("/grants/" + grant?.id + "/assignments", { codes: choice, due_at: due ? new Date(due).toISOString() : null });
      setChoice([]); form.reset(); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  async function open(id: string) {
    setBusy(true); setError("");
    try { setTest(await api<TrialSet>("/assignment-tests/" + id)); }
    catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }
  async function save(answers: Answer[]) {
    if (!test) return;
    setBusy(true); setPending(answers); setError("");
    try {
      const result = await send<TestResult>("/assignment-tests/" + test.id + "/submit", { answers });
      setPending(null); setTest(null); setDetail(result); changed();
    } catch (failure) { setError(describe(failure)); }
    finally { setBusy(false); }
  }

  return <div className="stack">
    {(grant && catalog.value) && <Panel title="Назначить задания">
      <form className="stack compact" onSubmit={assign}>
        {Object.entries(catalog.value).map(([key, item]) => <label className="check-row" key={key}>
          <input type="checkbox" checked={choice.includes(key as TestCode)} onChange={event => setChoice(event.target.checked ? [...choice, key as TestCode] : choice.filter(code => code !== key))} />
          <span><strong>{item.name}</strong><small>{item.description} · {item.count} проб</small></span>
        </label>)}
        <label>Срок выполнения <input type="datetime-local" name="due" /></label>
        <button className="button primary fit" disabled={busy || !choice.length}>Назначить выбранные</button>
      </form>
    </Panel>}
    {!test && <Problem text={error} />}
    <Panel title="Назначения">
      {grant && <PeriodFilter onApply={setPeriod} />}
      <DataState error={data.error || catalog.error} loading={!data.value || !catalog.value} />
      {assignments?.length === 0 && <Empty title={period.from || period.before ? "За выбранный период назначений нет" : "Назначений пока нет"} icon={<ClipboardList size={24} />} />}
      {!!assignments?.length && <div className="assignment-list">
      {assignments.map(assignment => {
        const relationship = grants.value?.find(item => item.id === assignment.grant_id);
        const canRun = !!relationship && !relationship.revoked_at && relationship.permissions.includes("tests");
        return <article className="assignment-card" key={assignment.id}><div className="between">
          <strong>Назначено <time dateTime={assignment.created_at}>{dates(assignment.created_at)}</time></strong><Badge status={assignment.status} /></div>
          <small className="muted">{assignment.due_at ? "Срок до " + dates(assignment.due_at) : "Без срока"}</small>
          {assignment.tests.map(item => <div className="list-row" key={item.id}><div className="row-main">{testNames[item.code]}</div>
            {item.result ? <button className="button small" onClick={() => setDetail(item.result)}>Результат</button> :
              !grant && canRun && assignment.status !== "expired" ? <button className="button primary small" disabled={busy} onClick={() => open(item.id)}>Пройти</button> :
                <Badge>{canRun || grant ? "Ожидает выполнения" : "Доступ закрыт"}</Badge>}
          </div>)}
        </article>;
      })}
      </div>}
    </Panel>
    {!grant && <Panel title="Результаты заданий">
      <DataState error={results.error} loading={!results.value} />
      {results.value?.length === 0 && <Empty title="Завершённых заданий пока нет" />}
      {results.value?.map(result => <div className="list-row" key={result.id}><div className="row-main"><strong>{testNames[result.code]}</strong><small>{dates(result.completed_at)}</small></div>
        <button className="button small" onClick={() => setDetail(result)}>Открыть</button></div>)}
    </Panel>}
    <InlineInfo>Задания регистрируют точность и время реакции. Эти показатели требуют профессиональной интерпретации.</InlineInfo>
    {test && <Drawer fullscreen title={testNames[test.code]} onClose={() => { if (!busy) { setTest(null); setPending(null); setError(""); } }}>
      <DataState error={catalog.error} loading={!catalog.value} />
      {pending ? <div className="trial-intro">
        <p role="status">Все пробы выполнены.</p>
        <Problem text={error} />
        <button className="button primary" disabled={busy} onClick={() => save(pending)}>{busy ? "Сохраняется…" : "Повторить сохранение"}</button>
      </div> : catalog.value && <TrialRunner key={test.id} test={test} keys={catalog.value[test.code].keys} done={save} />}
    </Drawer>}
    {detail && <Drawer title={testNames[detail.code]} onClose={() => setDetail(null)}>
      <TestMetrics result={detail} />
      <DataState error={raw.error} loading={!raw.value} />
      {raw.value && <details className="record"><summary>Ответы по пробам</summary>
        {raw.value.answers.map((answer, index) => <div className="list-row" key={index}>
          <span>Проба {index + 1}</span><span>{answer.key ? number(answer.reaction_ms) + " мс" : "Пропуск"}</span><Badge status={answer.correct ? "completed" : "failed"}>{answer.correct ? "Верно" : "Ошибка"}</Badge>
        </div>)}
      </details>}
    </Drawer>}
  </div>;
}

