import { Trash2 } from "lucide-react";
import type { ReportImage, ReportSection } from "./api";
import { ResultMetrics, StudyStatistics } from "./MriStatistics";
import { dates, methodNames } from "./ui";

export type MRISection = Extract<ReportSection, { kind: "mri" }>;

export function MriReportContent({ section, editInterpretation }: {
  section: MRISection; editInterpretation?: (id: string, value: string) => void;
}) {
  const original = section.images.filter(image => !image.result_id);
  return <>
    <StudyStatistics results={section.mri_results} />
    <ReportFigures images={original} />
    {section.mri_results.map(result => {
      const method = methodNames[result.method] || result.method;
      const interpretation = section.result_interpretations?.[result.id] ?? "";
      const hasDetails = result.files.length > 0 || Object.keys(result.metrics).some(name => name !== "demo" && name !== "demo_source");
      return <section className="report-mri-result stack compact" key={result.id}>
        <div><h4>{method}</h4><small className="muted">{dates(result.created_at)}</small></div>
        {hasDetails && <details className="record report-result-details">
          <summary>Показатели и файлы</summary>
          <ResultMetrics result={result} />
          {result.files.length > 0 && <p className="muted">Файлы обработки · {result.files.join(", ")}</p>}
        </details>}
        <ReportFigures images={section.images.filter(image => image.result_id === result.id)} />
        {editInterpretation ? <label>Интерпретация · {method}
          <textarea value={interpretation} required maxLength={5000} rows={3}
            onChange={event => editInterpretation(result.id, event.target.value)} />
        </label> : interpretation && <div className="stack compact">
          <strong>Интерпретация результата</strong><p className="preserve">{interpretation}</p>
        </div>}
      </section>;
    })}
  </>;
}

export function ReportFigures({ images, remove }: { images: ReportImage[]; remove?: (index: number) => void }) {
  if (!images.length) return null;
  return <div className="report-figures">
    {images.map((image, index) => <figure key={index}>
      <img src={image.data} alt={image.caption} loading="lazy" />
      <figcaption>{image.caption}{remove && <button type="button" className="icon-button" title="Убрать снимок" onClick={() => remove(index)}>
        <Trash2 size={17} />
      </button>}</figcaption>
    </figure>)}
  </div>;
}
