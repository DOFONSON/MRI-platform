import { useEffect, useRef, useState } from "react";
import { Camera } from "lucide-react";
import type { Niivue } from "@niivue/niivue";
import type { MRIResult, Study } from "./api";
import { Problem } from "./ui";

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

export function Viewer({ volumes, onCapture }: { volumes: Volume[]; onCapture?: (data: string, plane: string) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const instance = useRef<Niivue | null>(null);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  const [plane, setPlane] = useState(0);
  useEffect(() => {
    let cancelled = false;
    let viewer: Niivue | null = null;
    const element = canvas.current;
    import("@niivue/niivue").then(async ({ Niivue }) => {
      if (cancelled || !element) return;
      viewer = new Niivue({ backColor: [0.06, 0.08, 0.13, 1], show3Dcrosshair: true, isOrientCube: true });
      await viewer.attachToCanvas(element);
      if (cancelled) { viewer.cleanup(); return; }
      await viewer.loadVolumes(volumes);
      if (!cancelled) { instance.current = viewer; setReady(true); }
    }).catch(() => { if (!cancelled) setError("Не удалось показать том. Проверьте поддержку WebGL 2 или скачайте файл."); });
    return () => { cancelled = true; instance.current = null; viewer?.cleanup(); };
  }, [volumes]);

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

  return <>
    <div className="viewer"><canvas ref={canvas} aria-label="Просмотр объёма МРТ" /></div>
    <Problem text={error} />
    {!ready && !error && <p className="muted" role="status">Загружается объём…</p>}
    {ready && <div className="actions wrap">{planes.map((label, index) =>
      <button key={label} type="button" className="button small" aria-pressed={plane === index} onClick={() => {
        const nv = instance.current;
        if (nv) {
          nv.setSliceType([nv.sliceTypeMultiplanar, nv.sliceTypeAxial, nv.sliceTypeCoronal, nv.sliceTypeSagittal, nv.sliceTypeRender][index]);
          setPlane(index);
        }
      }}>{label}</button>)}
      {onCapture && <button className="button primary small" type="button" onClick={capture}><Camera size={17} />Прикрепить снимок к отчёту</button>}
    </div>}
  </>;
}

