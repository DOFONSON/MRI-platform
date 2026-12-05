import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { AlertCircle, ArrowLeft, BrainCircuit, CircleHelp, FileText, LoaderCircle, X } from "lucide-react";
import { api } from "./api";

export const dates = (at: string | null) => at ? new Intl.DateTimeFormat("ru-RU", {
  day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
}).format(new Date(at)) : "Без срока";
export const number = (n: number) => n.toLocaleString("ru-RU", { maximumFractionDigits: 2 });
export const describe = (error: unknown) => error instanceof Error ? error.message : "Произошла ошибка";
export const statuses: Record<string, string> = {
  queued: "В очереди", running: "Выполняется", completed: "Завершено", failed: "Ошибка", skipped: "Пропущено",
  assigned: "Назначено", in_progress: "В процессе", expired: "Срок истёк", ok: "Доступно",
  error: "Недоступно", local: "Локальный режим",
};
export const methodNames: Record<string, string> = { synthseg: "SynthSeg", bet: "FSL BET", fast: "FSL FAST",
  synthstrip: "SynthStrip", freesurfer: "FreeSurfer",
  neurofm: "NeuroFM-S", visual: "MRI Visual Scores", demo: "Проверка конвейера" };
export const scopes = { profile: "Профиль", mri: "МРТ и результаты", tests: "Когнитивные задания", reports: "Отчёты", chat: "Переписка" };
export const roleNames = { client: "Клиент", psychologist: "Психолог", admin: "Администратор" };

export function useData<T>(path: string | null, refresh = 0) {
  const [state, setState] = useState<{ path: string | null; value?: T; error?: string }>({ path });
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    api<T>(path, { signal: controller.signal }).then(
      value => { if (!controller.signal.aborted) setState({ path, value }); },
      error => { if (!controller.signal.aborted) setState({ path, error: describe(error) }); },
    );
    return () => controller.abort();
  }, [path, refresh]);
  return state.path === path ? state : { path };
}

export function Brand() {
  return <div className="brand"><span className="brand-mark"><BrainCircuit size={24} /></span><strong>Нейро<span>Контур</span></strong></div>;
}
export function Heading({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <header className="heading"><div><h1>{title}</h1>{description && <p>{description}</p>}</div>{actions}</header>;
}
export function Panel({ title, children, actions }: { title?: string; children: ReactNode; actions?: ReactNode }) {
  return <section className="panel">{(title || actions) && <div className="panel-head"><h2>{title}</h2>{actions}</div>}{children}</section>;
}
export function Badge({ status, children }: { status?: string; children?: ReactNode }) {
  return <span className={`badge ${status || ""}`}>{children || statuses[status || ""] || status}</span>;
}
export function Empty({ title, detail, icon }: { title: string; detail?: string; icon?: ReactNode }) {
  return <div className="empty"><span className="empty-icon">{icon || <FileText size={23} />}</span><strong>{title}</strong>{detail && <p>{detail}</p>}</div>;
}
export function Problem({ text }: { text?: string }) {
  return text ? <p role="alert" className="problem"><AlertCircle size={18} />{text}</p> : null;
}
export function Loading() { return <p className="loading" role="status"><LoaderCircle size={19} className="loading-icon" aria-hidden="true" />Загрузка…</p>; }

export function ListSkeleton({ rows = 4, label }: { rows?: number; label: string }) {
  return <div className="list-skeleton" role="status" aria-label={label}>
    {Array.from({ length: rows }, (_, index) => <div className="list-row skeleton-row" key={index} aria-hidden="true">
      <span className="skeleton-shape skeleton-icon" />
      <span className="row-main"><span className="skeleton-shape skeleton-title" /><span className="skeleton-shape skeleton-meta" /></span>
      <span className="skeleton-shape skeleton-action" />
    </div>)}
  </div>;
}
export function Back({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return <button className="button plain" onClick={onClick}><ArrowLeft size={18} />{children}</button>;
}
export function InlineInfo({ children }: { children: ReactNode }) {
  return <div className="inline-info"><CircleHelp size={18} /><span>{children}</span></div>;
}
export function Drawer({ title, onClose, children, fullscreen = false, closeLabel = "Выйти из задания", motionless = false }: {
  title: string; onClose: () => void; children: ReactNode; fullscreen?: boolean; closeLabel?: string; motionless?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const element = dialog.current;
    const previous = document.activeElement;
    element?.showModal();
    return () => {
      element?.close();
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, []);
  return <dialog ref={dialog} className={`drawer${fullscreen ? " fullscreen-dialog" : ""}${motionless ? " motionless" : ""}`} aria-labelledby={titleId}
    onCancel={event => { event.preventDefault(); event.stopPropagation(); onClose(); }}
    onClick={event => {
      const bounds = event.currentTarget.getBoundingClientRect();
      if (event.target === event.currentTarget && (event.clientX < bounds.left || event.clientX > bounds.right)) onClose();
    }}>
    <div className="panel-head">
      <h2 id={titleId}>{title}</h2>
      {fullscreen
        ? <button autoFocus className="button" onClick={onClose}><X size={18} />{closeLabel}</button>
        : <button autoFocus className="icon-button" title="Закрыть" onClick={onClose}><X size={21} /></button>}
    </div>
    {children}
  </dialog>;
}
export function DataState({ error, loading }: { error?: string; loading?: boolean }) {
  return error ? <Problem text={error} /> : loading ? <ListSkeleton rows={2} label="Загрузка данных" /> : null;
}

