import { useCallback, useEffect, useRef, useState, type FormEvent, type RefObject } from "react";
import { api, withQuery } from "./api";
import { describe, Problem } from "./ui";

type Page<T> = { items: T[]; next_cursor: string | null };
type PageState<T> = { key: string; value?: T[]; cursor: string | null; remaining?: T[]; loading: boolean; error?: string };

export function usePagedData<T extends { created_at: string }>(path: string | null, firstSize: number, pageSize: number) {
  const [revision, setRevision] = useState(0);
  const key = JSON.stringify([path, revision]);
  const [state, setState] = useState<PageState<T>>({ key, cursor: null, loading: !!path });
  const request = useRef<AbortController | null>(null);

  const load = useCallback(async (cursor: string | null) => {
    if (!path || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setState(previous => ({
      key, cursor, loading: true, value: cursor && previous.key === key ? previous.value : undefined,
    }));
    const url = withQuery(path, { take: String(cursor ? pageSize : firstSize), before: cursor ?? undefined });
    try {
      const page = await api<Page<T> | T[]>(url, { signal: controller.signal });
      if (controller.signal.aborted) return;
      if (Array.isArray(page)) {
        const params = new URLSearchParams(path.split("?", 2)[1]);
        const items = filterCreatedPeriod(page, {
          from: params.get("created_from") ?? undefined, before: params.get("created_before") ?? undefined,
        });
        setState({ key, cursor: null, loading: false, value: items.slice(0, firstSize), remaining: items.slice(firstSize) });
        return;
      }
      if (!page || !Array.isArray(page.items) ||
        (page.next_cursor !== null && (typeof page.next_cursor !== "string" || !page.next_cursor || page.next_cursor === cursor))) {
        throw new Error("Сервер вернул список в неподдерживаемом формате.");
      }
      setState(previous => ({
        key, cursor: page.next_cursor, loading: false,
        value: cursor && previous.key === key ? [...(previous.value ?? []), ...page.items] : page.items,
      }));
    } catch (error) {
      if (!controller.signal.aborted) setState(previous => ({
        ...previous, loading: false, error: describe(error),
      }));
    } finally {
      if (request.current === controller) request.current = null;
    }
  }, [path, key, firstSize, pageSize]);

  useEffect(() => {
    void load(null);
    return () => {
      request.current?.abort();
      request.current = null;
    };
  }, [load]);

  const visible = state.key === key ? state : { key, cursor: null, loading: !!path };
  const { cursor, remaining, loading } = visible;
  const hasMore = !!cursor || !!remaining?.length;
  const next = useCallback(() => {
    if (loading) return;
    if (cursor) {
      void load(cursor);
    } else if (remaining?.length) {
      setState(previous => previous.key === key && previous.remaining === remaining ? {
        ...previous, value: [...(previous.value ?? []), ...remaining.slice(0, pageSize)],
        remaining: remaining.slice(pageSize),
      } : previous);
    }
  }, [cursor, remaining, loading, load, key, pageSize]);
  return { ...visible, hasMore, next, reload: () => setRevision(value => value + 1) };
}

export function usePageTrigger<T extends HTMLElement>(enabled: boolean, next: () => void, root?: RefObject<HTMLElement | null>) {
  const [target, setTarget] = useState<T | null>(null);
  useEffect(() => {
    if (!enabled || !target || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) next();
    }, { root: root?.current });
    observer.observe(target);
    return () => observer.disconnect();
  }, [enabled, target, next, root]);
  return setTarget;
}

export type Period = { from?: string; before?: string };

export function filterCreatedPeriod<T extends { created_at: string }>(items: T[], period: Period) {
  if (!period.from && !period.before) return items;
  const start = period.from ? Date.parse(period.from) : -Infinity;
  const end = period.before ? Date.parse(period.before) : Infinity;
  return items.filter(item => {
    const time = Date.parse(item.created_at);
    return time >= start && time < end;
  });
}

export function inPeriod(path: string, period: Period) {
  return withQuery(path, { created_from: period.from, created_before: period.before });
}

export function PeriodFilter({ onApply }: { onApply: (period: Period) => void }) {
  const [error, setError] = useState("");

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const from = String(form.get("from") ?? "");
    const to = String(form.get("to") ?? "");
    if (from && to && from > to) {
      setError("Начало периода должно быть раньше окончания или совпадать с ним.");
      return;
    }
    const end = to ? new Date(to + "T00:00:00") : undefined;
    end?.setDate(end.getDate() + 1);
    setError("");
    onApply({ from: from ? new Date(from + "T00:00:00").toISOString() : undefined, before: end?.toISOString() });
  }

  return <form className="period-filter" aria-label="Фильтр по дате создания" onSubmit={apply}
    onReset={() => { setError(""); onApply({}); }}>
    <label>Дата создания с<input type="date" name="from" max="9999-12-30" /></label>
    <label>По<input type="date" name="to" max="9999-12-30" /></label>
    <div className="actions wrap"><button className="button primary" type="submit">Найти</button>
      <button className="button" type="reset">Сбросить</button></div>
    <Problem text={error} />
  </form>;
}
