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

const tissueLabels = { gray: "Серое вещество", white: "Белое вещество", csf: "Ликвор" };
const scoreLabels = [
  ["gca", "GCA", 3], ["mta_left", "MTA слева", 4], ["mta_right", "MTA справа", 4],
  ["erica_left", "ERICA слева", 3], ["erica_right", "ERICA справа", 3],
] as const;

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
      {stats.map(item => <div key={item.label}><dt>{item.label}</dt><dd>{number(item.value!)} {item.unit}</dd></div>)}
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
        <dl className="mri-score-list stack compact">
          {scores.map(item => <div className="between" key={item.key}><dt>{item.label}</dt><dd>{item.value} / {item.max}</dd></div>)}
        </dl>
      </div>}
    </div>
  </section>;
}

export function demoReportText(results: MRIResult[]) {
  const { icv, age, brain, ventricles, tissues, scores } = summarize(results);
  const lines = [results.some(isColabDemoResult)
    ? "Демонстрационный отчёт по готовым результатам обработки МРТ в Colab."
    : "Демонстрационный отчёт. Все показатели и изображения синтетические.", "",
    "Т1-взвешенное МРТ головного мозга", ""];
  if (icv !== null) lines.push(`SynthSeg. Внутричерепной объём ${number(icv / 1000)} мл. Объёмы отдельных структур приведены в приложенном результате.`);
  if (tissues.length) lines.push(`FSL FAST. ${tissues.map(item => `${item.label} — ${number(item.ml)} мл`).join(", ")}.`);
  if (age !== null) {
    const values = [`расчётный возраст мозга ${number(age)} лет`];
    if (brain !== null) values.push(`объём мозга ${number(brain)} мл`);
    if (ventricles !== null) values.push(`объём боковых желудочков ${number(ventricles)} мл`);
    lines.push(`NeuroFM-S. ${values.join(", ")}.`);
  }
  if (scores.length) lines.push(`MRI Visual Scores. ${scores.map(item => `${item.label} ${item.value}/${item.max}`).join(", ")}.`);
  lines.push("", "К отчёту приложены этапы выделения мозга и подготовки томов к визуальным оценкам.");
  return lines.join("\n");
}

