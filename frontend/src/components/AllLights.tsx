import { Palette, Power, PowerOff } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import type { BatchResult, Command } from "../api/types";
import { PRESETS, rgbToHex } from "../lib/color";
import { reportError } from "../lib/commands";
import { t, useT } from "../lib/i18n";
import { notify } from "../store/toasts";
import { Button, PageHeader, swatchClass } from "./ui";

export function summarizeBatch(title: string, result: BatchResult): void {
  const confirmed = result.results.filter((r) => r.outcome === "confirmed").length;
  const failed = result.results.filter((r) => r.outcome === "failed");
  const total = result.results.length;
  if (result.outcome === "nothing_to_do") {
    notify("info", title, t("batch.nothing"));
  } else if (result.outcome === "all_confirmed") {
    notify("success", title, t("batch.allOk", { ok: confirmed, total }));
  } else if (result.outcome === "failed") {
    notify("error", title, failed[0]?.error?.message ?? t("batch.failed"));
  } else {
    notify("warning", title, t("batch.partial", { ok: confirmed, total, failed: failed.length }));
  }
}

/** Home page header: how many lights are on, everything on/off, and one colour for all on demand. */
export function AllLights({ count, onCount }: { count: number; onCount: number }) {
  const tr = useT();
  const [busy, setBusy] = useState<string | null>(null);
  const [colors, setColors] = useState(false);

  const run = async (key: string, title: string, command: Command) => {
    setBusy(key);
    try {
      summarizeBatch(title, await api.groupCommand(command));
    } catch (err) {
      reportError(null, err);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="mb-6">
      <PageHeader
        className="mb-0"
        title={tr("home.title")}
        subtitle={tr("all.onCount", { on: onCount, total: count })}
        actions={
          <>
            <Button
              variant={onCount === 0 ? "primary" : "secondary"}
              busy={busy === "on"}
              disabled={busy !== null}
              onClick={() => run("on", tr("all.on"), { type: "set_power", on: true })}
            >
              <Power className="size-4" aria-hidden /> {tr("all.on")}
            </Button>
            <Button
              busy={busy === "off"}
              disabled={busy !== null}
              onClick={() => run("off", tr("all.off"), { type: "set_power", on: false })}
            >
              <PowerOff className="size-4" aria-hidden /> {tr("all.off")}
            </Button>
            <Button
              aria-label={tr("all.colorAll")}
              title={tr("all.colorAll")}
              aria-expanded={colors}
              aria-controls="all-colors"
              onClick={() => setColors(!colors)}
              className={colors ? "border-accent text-accent" : undefined}
            >
              <Palette className="size-4" aria-hidden />
            </Button>
          </>
        }
      />
      <div id="all-colors" role="group" aria-label={tr("all.colorAll")} hidden={!colors} className="mt-4">
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-1 w-full text-sm text-muted sm:w-auto" aria-hidden>{tr("all.colorAll")}</span>
          {PRESETS.map((p) => (
            <button
              key={p.key}
              title={tr(p.key)}
              aria-label={tr("all.colorAllAria", { color: tr(p.key) })}
              disabled={busy !== null}
              onClick={() => run(`c-${p.key}`, tr("all.colorAllAria", { color: tr(p.key) }), { type: "set_color", color: p.rgb })}
              className={swatchClass}
              style={{ background: rgbToHex(p.rgb) }}
            />
          ))}
        </div>
      </div>
    </div>
  );
}
