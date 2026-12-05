export type Role = "client" | "psychologist" | "admin";
export type Permission = "profile" | "mri" | "tests" | "reports" | "chat";
export type Person = { id: string; name: string; role: Role };
export type Profile = Person & { email: string; details: Record<string, string>; organizations: string[] };
export type Account = Person & { email: string; active: boolean; created_at: string };
export type Grant = { id: string; person: Person; client_id: string; permissions: Permission[]; revoked_at: string | null; created_at: string };
export type Study = { id: string; name: string; extension: string; created_at: string;
  info: { shape: number[]; voxel_mm: number[]; size_bytes: number; format: string; demo?: boolean; demo_source?: string } };
export type Method = { code: string; name: string; description: string; enabled: boolean; dependencies: string[]; demo_study: boolean };
export type Step = { id: string; method: string; status: string; result_id: string | null; error: string | null };
export type Job = { id: string; study_id: string; status: string; created_at: string; steps: Step[] };
export type MRIResult = { id: string; job_id: string; study_id: string; study_name: string; method: string; files: string[];
  metrics: Record<string, unknown>; created_at: string };
export type TestCode = "reaction" | "flanker" | "stroop" | "nback" | "switching";
export type Catalog = Record<TestCode, { name: string; description: string; count: number; keys: string[] }>;
export type Answer = { key: string | null; reaction_ms: number };
type ConditionScore = { correct: number; total: number; median_ms: number | null };
export type TestResult = { id: string; code: TestCode; version: string; completed_at: string;
  metrics: { trials: number; correct: number; errors: number; omissions: number; accuracy: number; mean_reaction_ms: number | null; median_reaction_ms: number | null;
    memory?: { targets: number; hits: number; foils: number; correct_rejections: number; false_alarms: number };
    switching?: { repeat: ConditionScore; switch: ConditionScore; cost_ms: number | null } } };
export type Assignment = { id: string; grant_id: string; due_at: string | null; status: string; created_at: string;
  tests: { id: string; code: TestCode; version: string; result: TestResult | null }[] };
export type TrialSet = { id: string; code: TestCode; trials: { label: string; color?: string; delay_ms: number;
  cue?: "parity" | "size"; seed?: boolean; window_ms?: number }[] };
export type ReportImage = { data: string; caption: string; result_id?: string | null; filename?: string | null };
export type ReportSection = { title: string; created_at: string; interpretation: string } & (
  { kind: "mri"; study_id: string; result_ids: string[]; mri_results: MRIResult[]; images: ReportImage[];
    result_interpretations?: Record<string, string> | null } |
  { kind: "test"; test_id: string; test_result: TestResult }
);
export type ReportDocument = { introduction: string; sections: ReportSection[]; conclusion: string };
export type ReportAuthor = { full_name: string; specialization: string; organizations: string[] };
export type Report = { id: string; grant_id: string; title: string; content: string; created_at: string;
  published_at: string | null; processing_results: string[]; test_results: string[]; demo: boolean;
  document?: ReportDocument | null; author?: ReportAuthor | null };
export type ChatAttachment = { id: string; name: string; size_bytes: number; preview: boolean };
export type Message = { id: string; sender_id: string; content: string; sent_at: string; attachments?: ChatAttachment[] };
export type Activity = { action: string; created_at: string };
export type Material = { kind: "study" | "processing_result" | "test_result" | "report"; id: string; name: string };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.method && options.method !== "GET") headers.set("X-MRI-Request", "1");
  if (typeof options.body === "string") headers.set("Content-Type", "application/json");
  const response = await fetch("/api" + path, { ...options, headers, credentials: "same-origin" });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, typeof data.detail === "string" ? data.detail : "Не удалось выполнить запрос");
  }
  return response.status === 204 ? undefined as T : await response.json() as T;
}

export const send = <T,>(path: string, body: unknown, method = "POST") =>
  api<T>(path, { method, body: JSON.stringify(body) });

export function withQuery(path: string, values: Record<string, string | undefined>) {
  const [route, current] = path.split("?", 2);
  const params = new URLSearchParams(current);
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined) params.set(key, value);
  }
  const query = params.toString();
  return query ? route + "?" + query : route;
}

export const scoped = (path: string, grantId?: string) => withQuery(path, { grant_id: grantId });

