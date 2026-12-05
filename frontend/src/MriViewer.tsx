import { useEffect, useRef, useState } from "react";
import { Camera, RotateCcw, SlidersHorizontal } from "lucide-react";
import type { Niivue } from "@niivue/niivue";
import type { MRIResult, Study } from "./api";
import { regionNames } from "./MriStatistics";
import { number, Problem } from "./ui";

export const scanPath = (study: Study) => "/api/mri/studies/" + study.id + "/file";
export const resultPath = (id: string, name: string) => "/api/mri/results/" + id + "/files/" + encodeURIComponent(name);
export type Volume = { url: string; name: string; colormap?: string; opacity?: number };

export function resultVolumes(result: MRIResult, file: string, study?: Study) {
  const url = resultPath(result.id, file);
  const overlay = result.method === "synthseg" || result.method === "fast" || (result.method === "synthstrip" && file === "brain-mask.nii.gz");
  return overlay && study ? [
    { url: scanPath(study), name: "scan" + study.extension },
    { url, name: file, colormap: "warm", opacity: 0.48 },
  ] : [{ url, name: file }];
}

const planes = ["Срезы", "Аксиальный", "Корональный", "Сагиттальный", "3D"] as const;

export function Viewer({ volumes, onCapture, metrics }: { volumes: Volume[]; onCapture?: (data: string, plane: string) => void;
  metrics?: MRIResult["metrics"] }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const instance = useRef<Niivue | null>(null);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [plane, setPlane] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [brightness, setBrightness] = useState(0);
  const [contrast, setContrast] = useState(100);
  const [opacity, setOpacity] = useState(volumes[1]?.opacity ?? 1);
  const [region, setRegion] = useState("");
  const initialWindow = useRef<[number, number] | null>(null);
  const regionValues = metrics?.volumes_mm3 as Record<string, number> | undefined;
  const regionPercent = metrics?.volumes_icv_percent as Record<string, number> | undefined;
  useEffect(() => {
    let cancelled = false;
    let viewer: Niivue | null = null;
    const element = canvas.current;
    import("@niivue/niivue").then(async ({ Niivue }) => {
      if (cancelled || !element) return;
      viewer = new Niivue({ backColor: [0.06, 0.08, 0.13, 1], show3Dcrosshair: true, isOrientCube: true, yoke3Dto2DZoom: true });
      await viewer.attachToCanvas(element);
      if (cancelled) { viewer.cleanup(); return; }
      await viewer.loadVolumes(volumes);
      if (!cancelled) {
        const { cal_min, cal_max } = viewer.volumes[0];
        initialWindow.current = typeof cal_min === "number" && typeof cal_max === "number" &&
          Number.isFinite(cal_min) && Number.isFinite(cal_max) && cal_min < cal_max ? [cal_min, cal_max] : null;
        instance.current = viewer;
        setReady(true);
      }
    }).catch(() => { if (!cancelled) setError("Не удалось показать том. Проверьте поддержку WebGL 2 или скачайте файл."); });
    return () => { cancelled = true; instance.current = null; viewer?.cleanup(); };
  }, [volumes]);

  useEffect(() => {
    if (!ready) return;
    const frame = requestAnimationFrame(() => {
      const nv = instance.current;
      if (!nv) return;
      const window = initialWindow.current;
      const base = nv.volumes[0];
      let updated = false;
      if (window) {
        const width = window[1] - window[0];
        const center = (window[1] + window[0]) / 2 - width * brightness / 100;
        const half = width * 50 / contrast;
        if (base.cal_min !== center - half || base.cal_max !== center + half) {
          base.cal_min = center - half; base.cal_max = center + half; updated = true;
        }
      }
      if (nv.volumes[1] && nv.volumes[1].opacity !== opacity) {
        nv.volumes[1].opacity = opacity;
        updated = true;
      }
      if (updated) nv.updateGLVolume();
    });
    return () => cancelAnimationFrame(frame);
  }, [brightness, contrast, opacity, ready]);

  function resize(value: number) {
    const nv = instance.current;
    if (!nv) return;
    setZoom(value);
    const [x, y, z] = nv.scene.pan2Dxyzmm;
    nv.setPan2Dxyzmm([x, y, z, value]);
  }

  function capture() {
    if (!canvas.current || !instance.current || !onCapture) return;
    try {
      const source = canvas.current;
      const image = document.createElement("canvas");
      const scale = Math.min(1, 1400 / Math.max(source.width, source.height));
      image.width = Math.max(1, Math.round(source.width * scale));
      image.height = Math.max(1, Math.round(source.height * scale));
      const ctx = image.getContext("2d");
      if (!ctx) throw new Error();
      instance.current.drawScene();
      ctx.drawImage(source, 0, 0, image.width, image.height);
      let data = image.toDataURL("image/jpeg", .85);
      if (data.length > 500_000) data = image.toDataURL("image/jpeg", .6);
      if (!data.startsWith("data:image/jpeg;base64,") || data.length > 500_000) throw new Error();
      onCapture(data, planes[plane]);
    } catch {
      setError("Не удалось прикрепить снимок текущего вида.");
    }
  }

  return <section className="viewer-workspace">
    {ready && <div className="viewer-toolbar actions wrap" role="group" aria-label="Плоскость просмотра">{planes.map((label, index) =>
      <button key={label} type="button" className="button small" aria-pressed={plane === index} onClick={() => {
        const nv = instance.current;
        if (nv) {
          nv.setSliceType([nv.sliceTypeMultiplanar, nv.sliceTypeAxial, nv.sliceTypeCoronal, nv.sliceTypeSagittal, nv.sliceTypeRender][index]);
          setPlane(index);
        }
      }}>{label}</button>)}
      {onCapture && <button className="button primary small" type="button" onClick={capture}><Camera size={17} />Прикрепить снимок к отчёту</button>}
    </div>}
    <div className="viewer"><canvas ref={canvas} aria-label="Просмотр объёма МРТ" />
      {!ready && !error && <div className="viewer-placeholder" role="status"><span className="skeleton-shape" />Загрузка объёма</div>}
    </div>
    <Problem text={error} />
    {ready && <details className="viewer-display" open>
      <summary><SlidersHorizontal size={17} />Настройки отображения</summary>
      <div className="viewer-settings">
        <label>Масштаб · {number(zoom * 100)}%<input type="range" min=".5" max="3" step=".05" value={zoom}
          onChange={event => resize(event.target.valueAsNumber)} /></label>
        {initialWindow.current && <>
          <label>Яркость<input type="range" min="-50" max="50" value={brightness} onChange={event => setBrightness(event.target.valueAsNumber)} /></label>
          <label>Контрастность<input type="range" min="50" max="200" value={contrast} onChange={event => setContrast(event.target.valueAsNumber)} /></label>
        </>}
        {volumes.length > 1 && <label>Непрозрачность маски · {number(opacity * 100)}%
          <input type="range" min="0" max="1" step=".01" value={opacity} onChange={event => setOpacity(event.target.valueAsNumber)} /></label>}
        <button type="button" className="button small fit" onClick={() => {
          instance.current?.setPan2Dxyzmm([0, 0, 0, 1]);
          setZoom(1); setBrightness(0); setContrast(100); setOpacity(volumes[1]?.opacity ?? 1);
        }}><RotateCcw size={15} />Сбросить</button>
      </div>
    </details>}
    {!!Object.keys(regionValues ?? {}).length && <div className="viewer-region stack compact">
      <label>Анатомический показатель
        <select value={region} onChange={event => setRegion(event.target.value)}><option value="">Выберите структуру</option>
          {Object.keys(regionValues ?? {}).map(key => <option value={key} key={key}>{regionNames[key] || key}</option>)}</select></label>
      {region && typeof regionValues?.[region] === "number" && <p>{number(regionValues[region])} мм³
        {typeof regionPercent?.[region] === "number" && <> · {number(regionPercent[region])}% внутричерепного объёма</>}</p>}
    </div>}
  </section>;
}

