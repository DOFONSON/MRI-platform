import { useState } from "react";
import { Aperture } from "lucide-react";
import type { MRIResult, ReportImage, Study } from "./api";
import { ReportFigures, type MRISection } from "./MriReportContent";
import { ResultMetrics } from "./MriStatistics";
import { resultVolumes, scanPath, Viewer, type Volume } from "./MriViewer";
import { dates, Drawer, Empty, methodNames, Problem } from "./ui";

export type MRISource = { id: string; title: string; created_at: string; study?: Study; results: MRIResult[] };
type SliceSource = { studyId: string; label: string; volumes: Volume[]; result?: MRIResult; filename?: string };
const maxImages = 12;

export function mriSection(source: MRISource, results = source.results): MRISection {
  return {
    kind: "mri", study_id: source.id, title: source.title, created_at: source.created_at,
    result_ids: results.map(item => item.id), mri_results: results, interpretation: "", result_interpretations: {}, images: [],
  };
}

export function MriReportPicker({ sources, initial, initialStudyId, maxStudies, onClose, onConfirm }: {
  sources: MRISource[]; initial: MRISection[]; initialStudyId?: string; maxStudies: number;
  onClose: () => void; onConfirm: (sections: MRISection[]) => void;
}) {
  const [choices, setChoices] = useState(initial);
  const [images, setImages] = useState(() => Object.fromEntries(initial.map(section => [section.study_id, section.images])));
  const [slice, setSlice] = useState<SliceSource | null>(null);
  const [error, setError] = useState("");

  function figures(section: MRISection) {
    return (images[section.study_id] ?? []).filter(image => !image.result_id || section.result_ids.includes(image.result_id));
  }

  const imageCount = choices.reduce((count, section) => count + figures(section).length, 0);
  const resultCount = choices.reduce((count, section) => count + section.result_ids.length, 0);
  const droppedImages = Object.values(images).reduce((count, files) => count + files.length, 0) - imageCount;

  function choose(source: MRISource, results: MRIResult[] | null) {
    const current = choices.find(section => section.study_id === source.id);
    if (results && !current && choices.length >= maxStudies) {
      setError("В отчёте уже достигнут лимит материалов.");
      return;
    }
    setError("");
    if (!results) {
      setChoices(choices.filter(section => section.study_id !== source.id));
      return;
    }
    const section = mriSection(source, results);
    const stored = initial.find(item => item.study_id === source.id);
    section.interpretation = (current ?? stored)?.interpretation ?? "";
    const notes = { ...stored?.result_interpretations, ...current?.result_interpretations };
    section.result_interpretations = Object.fromEntries(section.result_ids.map(id => [id, notes[id] ?? ""]));
    setChoices(current ? choices.map(item => item === current ? section : item) : [...choices, section]);
  }

  function capture(data: string, plane: string) {
    if (!slice) return;
    const source = sources.find(item => item.id === slice.studyId);
    if (!source) return;
    const current = choices.find(item => item.study_id === source.id);
    if (imageCount >= maxImages || (!current && choices.length >= maxStudies)) {
      setError("Достигнут лимит снимков или материалов.");
      setSlice(null);
      return;
    }
    const selected = current?.mri_results ?? [];
    if (!current || (slice.result && !current.result_ids.includes(slice.result.id))) {
      choose(source, slice.result ? [...selected, slice.result] : selected);
    }
    const image: ReportImage = { data, caption: slice.label + " · " + plane, result_id: slice.result?.id, filename: slice.filename };
    setImages(value => ({ ...value, [source.id]: [...(value[source.id] ?? []), image] }));
    setSlice(null);
  }

  return <Drawer title="Выбрать исследования МРТ" onClose={onClose}>
    <div className="mri-picker-list stack compact">
      {!sources.length && <Empty title="Доступных исследований пока нет" />}
      {sources.map(source => {
        const study = source.study;
        const selected = choices.find(item => item.study_id === source.id);
        const selectedIds = selected?.result_ids ?? [];
        const checked = !!selected && selectedIds.length === source.results.length;
        const selectedImages = selected ? figures(selected) : [];
        return <section className="mri-picker-study stack compact" key={source.id}>
          <label className="check-row">
            <input type="checkbox" checked={checked} ref={element => { if (element) element.indeterminate = !!selected && !checked; }}
              onChange={event => choose(source, event.target.checked ? source.results : null)} />
            <span><strong>{source.title}</strong><small>{dates(source.created_at)} · Выбрано {selectedIds.length} из {source.results.length}</small></span>
          </label>
          <details className="record" open={source.id === initialStudyId || sources.length === 1 ? true : undefined}>
            <summary>Отдельные результаты и срезы</summary>
            {study && <button className="button small" type="button" disabled={imageCount >= maxImages}
              onClick={() => setSlice({ studyId: source.id, label: "Исходное МРТ",
                volumes: [{ url: scanPath(study), name: "scan" + study.extension }] })}>
              <Aperture size={17} />Исходное МРТ
            </button>}
            {!source.results.length && <p className="muted">Результатов обработки пока нет.</p>}
            {source.results.map(result => {
              const label = methodNames[result.method] ?? result.method;
              return <div className="mri-picker-result stack compact" key={result.id}>
                <label className="check-row">
                  <input type="checkbox" checked={selectedIds.includes(result.id)} onChange={event => {
                    const items = source.results.filter(item => item.id === result.id ? event.target.checked : selectedIds.includes(item.id));
                    const keepOriginal = study && selectedImages.some(image => !image.result_id);
                    choose(source, items.length || keepOriginal ? items : null);
                  }} />
                  <span><strong>{label}</strong><small>{dates(result.created_at)}</small></span>
                </label>
                {Object.keys(result.metrics).some(key => key !== "demo" && key !== "demo_source") && <details className="record">
                  <summary>Показатели</summary>
                  <ResultMetrics result={result} />
                </details>}
                {result.files.filter(filename => /\.nii(?:\.gz)?$/i.test(filename)).map(filename =>
                  <div className="list-row" key={filename}>
                    <span className="row-main">{filename}</span>
                    <button className="button small" type="button" disabled={imageCount >= maxImages}
                      onClick={() => setSlice({ studyId: source.id, label: label + " · " + filename, result, filename,
                        volumes: resultVolumes(result, filename, study) })}>Открыть срезы</button>
                  </div>)}
              </div>;
            })}
          </details>
          <ReportFigures images={selectedImages} remove={index => setImages(value => ({
            ...value, [source.id]: value[source.id].filter(image => image !== selectedImages[index]),
          }))} />
        </section>;
      })}
    </div>
    <div className="mri-picker-footer stack compact">
      <Problem text={error || (imageCount > maxImages ? "В отчёт можно добавить до 12 снимков." : resultCount > 100 ?
        "В отчёт можно добавить до 100 результатов обработки." : "")} />
      {droppedImages > 0 && <p className="muted">При сохранении будут убраны снимки снятых с выбора материалов ({droppedImages}).</p>}
      <div className="actions wrap">
        <button type="button" className="button primary" disabled={imageCount > maxImages || resultCount > 100 || (!choices.length && !initial.length)}
          onClick={() => onConfirm(choices.map(section => ({ ...section, images: figures(section) })))}>Применить выбор</button>
        <button type="button" className="button" onClick={onClose}>Отмена</button>
      </div>
    </div>
    {slice && <Drawer fullscreen title={slice.label} closeLabel="Вернуться к выбору" onClose={() => setSlice(null)}>
      <div className="report-slice stack"><Viewer volumes={slice.volumes} onCapture={capture} /></div>
    </Drawer>}
  </Drawer>;
}
