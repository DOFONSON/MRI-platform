import { useState } from "react";
import type { MRIResult } from "./api";
import { Badge, number } from "./ui";

export const regionNames: Record<string, string> = {
  "total intracranial": "Внутричерепной объём",
  "left cerebral cortex": "Кора слева", "right cerebral cortex": "Кора справа",
  "left cerebral white matter": "Белое вещество слева", "right cerebral white matter": "Белое вещество справа",
  "left hippocampus": "Гиппокамп слева", "right hippocampus": "Гиппокамп справа",
  "left lateral ventricle": "Боковой желудочек слева", "right lateral ventricle": "Боковой желудочек справа",
  "left thalamus": "Таламус слева", "right thalamus": "Таламус справа",
  "left amygdala": "Миндалина слева", "right amygdala": "Миндалина справа",
  "brain stem": "Ствол мозга",
};

const metricNames: Record<string, string> = { volumes_mm3: "Объёмы, мм³", volumes_icv_percent: "Доля внутричерепного объёма, %", brain_age_years: "Расчётный возраст мозга, лет",
  brain_volume_ml: "Объём серого и белого вещества по модели, мл", ventricle_volume_ml: "Объём боковых желудочков по модели, мл", gca: "GCA", mta_left: "MTA слева", mta_right: "MTA справа",
  erica_left: "ERICA слева", erica_right: "ERICA справа", shape: "Размеры тома", voxel_mm: "Размер вокселя, мм",
  registration_space: "Пространство регистрации", resolutions_mm: "Разрешение, мм",
  csf: "Ликвор", gray: "Серое вещество", white: "Белое вещество", reused: "Подготовленный том использован повторно" };

export function ResultMetrics({ result }: { result: MRIResult }) {
  const anatomy = result.method === "synthseg" ? volumes(result.metrics.volumes_mm3) : {};
  const showAnatomy = Object.keys(anatomy).length > 0;
  const entries = Object.entries(result.metrics).filter(([key]) => key !== "demo" && key !== "demo_source" &&
    (!showAnatomy || !["volumes_mm3", "volumes_icv_percent"].includes(key)));
  return <>{showAnatomy && <RegionTable values={anatomy} shares={volumes(result.metrics.volumes_icv_percent)} />}
    {entries.map(([key, value]) =>
    typeof value === "object" && value !== null && !Array.isArray(value)
      ? <div className="stack compact" key={key}><h4>{metricNames[key] || key}</h4><dl className="metrics">
        {Object.entries(value).map(([name, amount]) => <div key={name}><dt>{metricNames[name] || regionNames[name] || name}</dt><dd>{typeof amount === "number" ? number(amount) : String(amount)}</dd></div>)}</dl></div>
      : <p key={key}>{metricNames[key] || key}{typeof value !== "boolean" && <> · {Array.isArray(value) ? value.join(" × ") : typeof value === "number" ? number(value) : String(value)}</>}</p>)}</>;
}

function RegionTable({ values, shares }: { values: Record<string, unknown>; shares: Record<string, unknown> }) {
  const [query, setQuery] = useState("");
  const matched = Object.entries(values).filter(([key]) => (key + " " + (regionNames[key] || ""))
    .toLowerCase().includes(query.trim().toLowerCase()));
  return <section className="region-section stack compact">
    <div className="between">
      <h4>Объёмы анатомических структур</h4>
      <label className="region-search"><span>Найти структуру</span><input type="search" value={query} onChange={event => setQuery(event.target.value)} /></label>
    </div>
    <div className="region-table">
      <table><thead><tr><th scope="col">Структура</th><th scope="col">Объём, мм³</th><th scope="col">Доля, %</th></tr></thead>
        <tbody>{matched.map(([key, value]) => <tr key={key}>
          <th scope="row">{regionNames[key] || key}</th><td>{typeof value === "number" ? number(value) : "—"}</td>
          <td>{typeof shares[key] === "number" ? number(shares[key]) : "—"}</td>
        </tr>)}</tbody>
      </table>
      {!matched.length && <p className="muted">Структуры не найдены.</p>}
    </div>
  </section>;
}

const tissueLabels = { gray: "Серое вещество", white: "Белое вещество", csf: "Ликвор" };
const scoreLabels = [
  ["gca", "GCA", 3], ["mta_left", "MTA слева", 4], ["mta_right", "MTA справа", 4],
  ["erica_left", "ERICA слева", 3], ["erica_right", "ERICA справа", 3],
] as const;
const scoreDefinitions: Record<string, string> = {
  gca: "Шкала глобальной корковой атрофии.",
  mta_left: "Шкала атрофии медиальных отделов височной доли слева.",
  mta_right: "Шкала атрофии медиальных отделов височной доли справа.",
  erica_left: "Шкала атрофии энторинальной коры слева.",
  erica_right: "Шкала атрофии энторинальной коры справа.",
};

export const isDemoResult = (result: MRIResult) => result.metrics.demo === true;
export const isColabDemoResult = (result: MRIResult) => isDemoResult(result) && result.metrics.demo_source === "colab";

function asNumber(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function volumes(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? value as Record<string, unknown> : {};
}

function summarize(results: MRIResult[]) {
  const metrics = (method: string) => results.find(item => item.method === method)?.metrics || {};
  const regions = volumes(metrics("synthseg").volumes_mm3);
  const fast = volumes(metrics("fast").volumes_mm3);
  const neurofm = metrics("neurofm");
  const visual = metrics("visual");
  const tissues = Object.entries(tissueLabels).flatMap(([key, label]) => {
    const value = asNumber(fast[key]);
    return value === null ? [] : [{ key, label, ml: value / 1000 }];
  });
  const scores = scoreLabels.flatMap(([key, label, max]) => {
    const value = asNumber(visual[key]);
    return value === null ? [] : [{ key, label, value, max }];
  });
  return { icv: asNumber(regions["total intracranial"]), age: asNumber(neurofm.brain_age_years),
    brain: asNumber(neurofm.brain_volume_ml), ventricles: asNumber(neurofm.ventricle_volume_ml), tissues, scores };
}

export function StudyStatistics({ results }: { results: MRIResult[] }) {
  const { icv, age, brain, ventricles, tissues, scores } = summarize(results);
  const [pickedScore, setPickedScore] = useState("");
  const stats = [
    { label: "Внутричерепной объём", value: icv === null ? null : icv / 1000, unit: "мл" },
    { label: "Расчётный возраст мозга", value: age, unit: "лет" },
    { label: "Объём мозга по NeuroFM-S", value: brain, unit: "мл" },
    { label: "Боковые желудочки по NeuroFM-S", value: ventricles, unit: "мл" },
  ].filter(stat => stat.value !== null);
  const tissueSum = tissues.reduce((sum, item) => sum + item.ml, 0);
  if (!stats.length && !tissues.length && !scores.length) return null;
  return <section className="mri-statistics stack compact" aria-label="Сводка исследования">
    <div className="between"><h3>Сводка исследования</h3>{results.some(isDemoResult) &&
      <Badge status="queued">{results.some(isColabDemoResult) ? "Демо · результаты Colab" : "Синтетические данные"}</Badge>}</div>
    {stats.length > 0 && <dl className="metrics">
      {stats.map(item => <div key={item.label}><dt>{item.label}</dt><dd className="count-value" key={item.value}>{number(item.value!)} {item.unit}</dd></div>)}
    </dl>}
    <div className="mri-summary-grid">
      {tissues.length > 0 && <div className="stack compact">
        <h3>Ткани по FSL FAST</h3>
        <div className="mri-tissue-bar" aria-hidden="true">
          {tissues.map(item => <span className={`mri-tissue-${item.key}`} key={item.key} style={{ flexGrow: item.ml }} />)}
        </div>
        <dl className="mri-legend stack compact">
          {tissues.map(item => <div key={item.key} className="between">
            <dt><span aria-hidden="true" className={`mri-tissue-${item.key}`} />{item.label}</dt>
            <dd>{number(item.ml)} мл{tissueSum > 0 && ` · ${number(100 * item.ml / tissueSum)}%`}</dd>
          </div>)}
        </dl>
      </div>}
      {scores.length > 0 && <div className="stack compact"><h3>Визуальные оценки</h3>
        <div className="score-chart">{scores.map(item => <button type="button" className="score-item" key={item.key}
          aria-pressed={pickedScore === item.key} onClick={() => setPickedScore(pickedScore === item.key ? "" : item.key)}>
          <span>{item.label}</span><meter aria-label={item.label} min={0} max={item.max} value={item.value} /><strong>{item.value} / {item.max}</strong>
        </button>)}</div>
        {pickedScore && <p className="muted" aria-live="polite">{scoreDefinitions[pickedScore]} Показано значение по шкале модели.</p>}
      </div>}
    </div>
  </section>;
}

export function demoReportText(results: MRIResult[]) {
  return results.some(isColabDemoResult)
    ? "Демонстрационный отчёт по готовым результатам обработки Т1-взвешенного МРТ головного мозга в Colab."
    : "Демонстрационный отчёт по синтетическим данным Т1-взвешенного МРТ головного мозга.";
}

