import { Camera, ImageUp, Loader2, ScanSearch } from "lucide-react";
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import { ApiError, api } from "../api/client";
import type { VisionResult } from "../api/types";
import { Button, Card, Empty, PageHeader } from "../components/ui";
import { locale, useT, type MessageKey } from "../lib/i18n";
import { objectName } from "../lib/objects";

const MAX_SIDE = 1280; // the model looks at 640 pixels; more only makes the upload slower

/** A smaller upright JPEG, so a phone photo uploads quickly and its location data stays on the phone. */
async function shrink(file: File): Promise<Blob> {
  const image = await createImageBitmap(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(image.width, image.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(image.width * scale));
  canvas.height = Math.max(1, Math.round(image.height * scale));
  const context = canvas.getContext("2d")!;
  context.fillStyle = "#fff"; // transparent PNGs would turn black
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  image.close();
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("no image"))), "image/jpeg", 0.9),
  );
}

const ERRORS: Record<string, MessageKey> = {
  vision_unavailable: "vision.unavailable",
  bad_photo: "vision.badPhoto",
  conflict: "vision.busy",
  network_error: "common.networkError",
};

const percent = (n: number) => `${n * 100}%`;

export function Vision() {
  const tr = useT();
  const camera = useRef<HTMLInputElement>(null);
  const gallery = useRef<HTMLInputElement>(null);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [photo, setPhoto] = useState<string | null>(null);
  const [result, setResult] = useState<VisionResult | null>(null);
  const [error, setError] = useState<MessageKey | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.vision().then((s) => setAvailable(s.available)).catch(() => setAvailable(true));
  }, []);
  useEffect(() => () => void (photo && URL.revokeObjectURL(photo)), [photo]);

  const analyse = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = ""; // the same photo can be chosen again
    if (!file || busy) return;
    setBusy(true);
    setResult(null);
    setError(null);
    setPhoto(null);
    try {
      let blob: Blob;
      try {
        blob = await shrink(file);
      } catch {
        setError("vision.badPhoto");
        return;
      }
      setPhoto(URL.createObjectURL(blob));
      setResult(await api.detectObjects(blob));
    } catch (err) {
      setError((err instanceof ApiError && ERRORS[err.code]) || "vision.failed");
    } finally {
      setBusy(false);
    }
  };

  const header = <PageHeader title={tr("nav.vision")} subtitle={tr("vision.subtitle")} />;
  if (available === false) {
    return (
      <>
        {header}
        <Empty icon={<ScanSearch className="size-8" aria-hidden />} title={tr("vision.unavailable")}>
          <code>python -m app.integrations.vision_setup</code>
        </Empty>
      </>
    );
  }

  const objects = result?.objects ?? [];
  return (
    <>
      {header}
      <input ref={camera} type="file" accept="image/*" capture="environment" hidden onChange={analyse} />
      <input ref={gallery} type="file" accept="image/*" hidden onChange={analyse} />
      <div className="mb-4 flex flex-wrap gap-2">
        <Button
          variant="primary"
          className="not-pointer-coarse:hidden"
          disabled={busy}
          onClick={() => camera.current?.click()}
        >
          <Camera className="size-4" aria-hidden />
          {tr("vision.take")}
        </Button>
        <Button disabled={busy} onClick={() => gallery.current?.click()}>
          <ImageUp className="size-4" aria-hidden />
          {tr("vision.choose")}
        </Button>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start">
        {photo ? (
          <div className="relative mx-auto w-fit overflow-hidden rounded-2xl border border-line">
            <img src={photo} alt={tr("vision.photo")} className="block max-h-[70vh] max-w-full" />
            {objects.map((o, i) => (
              <div
                key={i}
                aria-hidden
                className="absolute rounded-md border-2 border-accent shadow-[0_0_0_1px_rgba(0,0,0,0.6)]"
                style={{ left: percent(o.box[0]), top: percent(o.box[1]), width: percent(o.box[2]), height: percent(o.box[3]) }}
              >
                <span className="absolute top-0 left-0 rounded-br-md bg-accent px-1.5 text-xs font-medium whitespace-nowrap text-black">
                  {i + 1}
                </span>
              </div>
            ))}
          </div>
        ) : (
          !error && !busy && (
            <Empty icon={<ScanSearch className="size-8" aria-hidden />} title={tr("vision.empty")}>
              {tr("vision.emptyHint")}
            </Empty>
          )
        )}

        <div aria-live="polite">
          {busy && (
            <p className="flex items-center gap-2 text-sm text-muted">
              <Loader2 className="size-4 animate-spin" aria-hidden />
              {tr("vision.working")}
            </p>
          )}
          {error && <p className="text-sm text-red-300">{tr(error)}</p>}
          {result && (
            <Card>
              <h2 className="mb-2 font-semibold">{tr(objects.length ? "vision.found" : "vision.nothing")}</h2>
              {!objects.length && <p className="text-sm text-muted">{tr("vision.nothingHint")}</p>}
              <ol className="divide-y divide-line">
                {objects.map((o, i) => (
                  <li key={i} className="flex items-center justify-between gap-3 py-2 text-sm">
                    <span>
                      <span className="mr-2 text-muted tabular-nums">{i + 1}.</span>
                      {objectName(o.label)}
                    </span>
                    <span className="text-muted tabular-nums">{Math.round(o.score * 100)}%</span>
                  </li>
                ))}
              </ol>
              <p className="mt-3 text-xs text-muted">
                {tr("vision.took", { n: result.seconds.toLocaleString(locale()) })}
              </p>
            </Card>
          )}
        </div>
      </div>
    </>
  );
}
