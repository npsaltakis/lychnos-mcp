import { Cpu } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { HostStatus } from "../api/types";
import { locale, useT } from "../lib/i18n";
import { Card, cx } from "./ui";

const REFRESH_MS = 15_000;
const WARM_C = 70; // boards throttle around 90 °C, so this leaves time to act
const HOT_C = 85;
const GB = 1024 ** 3;

const num = (n: number, digits = 0) =>
  n.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });

/** One bar: how much is used, with the percentage in the same column on every row. */
function Meter({ label, detail, percent, warn }: { label: string; detail?: string; percent: number; warn: boolean }) {
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 text-sm">
        <dt className="text-muted">{label}</dt>
        <dd className="whitespace-nowrap tabular-nums">
          {detail && <span className="text-xs text-muted">{detail}</span>}
          <span className="inline-block min-w-11 text-right">{Math.round(percent)}%</span>
        </dd>
      </div>
      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-panel-2" aria-hidden>
        <div className={cx("h-full rounded-full", warn ? "bg-red-400" : "bg-accent")} style={{ width: `${Math.min(100, Math.max(1, percent))}%` }} />
      </div>
    </div>
  );
}

/** Temperature line; the scale spans at least 10 °C so that small wobbles stay small. */
function Sparkline({ values, label }: { values: number[]; label: string }) {
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pad = Math.max(0, 10 - (hi - lo)) / 2;
  const y = (v: number) => 30 - ((v - lo + pad) / (hi - lo + 2 * pad)) * 28;
  const path = values.map((v, i) => `${i ? "L" : "M"}${((i / (values.length - 1)) * 100).toFixed(2)},${y(v).toFixed(2)}`).join(" ");
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" className="block h-8 w-full" role="img" aria-label={label}>
      <path d={path} fill="none" className="stroke-accent" strokeWidth={2} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

/** How the computer that runs Lychnos is doing; hidden where it cannot be measured. */
export function HostCard() {
  const tr = useT();
  const [host, setHost] = useState<HostStatus | null>(null);
  const [stale, setStale] = useState(false);

  useEffect(() => {
    const load = () => {
      if (document.hidden) return;
      api
        .systemHost()
        .then((h) => {
          setHost(h);
          setStale(false);
        })
        .catch(() => setStale(true));
    };
    load();
    const timer = setInterval(load, REFRESH_MS);
    document.addEventListener("visibilitychange", load);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, []);

  if (!host?.available) return null;
  const temp = host.temperature_c;
  const temps = host.temperature_history;
  const up = host.uptime_s;
  const hours = up === null ? 0 : Math.floor(up / 3600);

  return (
    <Card className="sm:p-4">
      <div className="flex items-center gap-3">
        <Cpu className="size-8 shrink-0 text-accent" aria-hidden />
        <div className="min-w-0">
          <h2 className="truncate text-sm text-muted">{host.model ?? tr("host.title")}</h2>
          {temp !== null && (
            <p className={cx("text-3xl font-semibold tabular-nums leading-tight", temp >= HOT_C ? "text-red-400" : temp >= WARM_C && "text-amber-300")}>
              <span className="sr-only">{tr("host.temp")}: </span>
              {num(temp, 1)}
              <span className="text-base font-normal text-muted"> °C</span>
            </p>
          )}
          {stale && <p className="text-xs text-amber-300">{tr("host.offline")}</p>}
        </div>
      </div>

      {temps.length >= 2 && (
        <div className="mt-3">
          <Sparkline values={temps} label={tr("host.history", { min: num(Math.min(...temps), 1), max: num(Math.max(...temps), 1) })} />
          <p className="mt-1 flex justify-between text-xs text-muted" aria-hidden>
            <span>{tr("host.lastHour")}</span>
            <span className="tabular-nums">
              {num(Math.min(...temps), 1)}–{num(Math.max(...temps), 1)} °C
            </span>
          </p>
        </div>
      )}

      <dl className="mt-3 space-y-2.5">
        {host.cpu_percent !== null && (
          <Meter label="CPU" percent={host.cpu_percent} warn={host.cpu_percent >= 90} />
        )}
        {host.memory_total_mb !== null && host.memory_used_mb !== null && (
          <Meter
            label="RAM"
            detail={`${num(host.memory_used_mb / 1024, 1)} / ${num(host.memory_total_mb / 1024, 1)} GB`}
            percent={(host.memory_used_mb / host.memory_total_mb) * 100}
            warn={host.memory_used_mb / host.memory_total_mb >= 0.9}
          />
        )}
        {host.disks.map((d, i) => (
          <Meter
            key={d.path}
            label={tr(i === 0 ? "host.disk" : "host.home")}
            detail={tr("host.free", { n: num(d.free_bytes / GB, 1) })}
            percent={(1 - d.free_bytes / d.total_bytes) * 100}
            warn={d.free_bytes / d.total_bytes <= 0.1}
          />
        ))}
      </dl>

      <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-line pt-3 text-xs [&_dd]:tabular-nums [&_dt]:text-muted">
        {host.wifi_signal !== null && (
          <div>
            <dt>Wi-Fi</dt>
            <dd>{host.wifi_signal}%</dd>
          </div>
        )}
        {host.app_memory_mb !== null && (
          <div>
            <dt>Lychnos</dt>
            <dd>{host.app_memory_mb} MB</dd>
          </div>
        )}
        {up !== null && (
          <div>
            <dt>{tr("host.uptime")}</dt>
            <dd>
              {hours >= 24
                ? tr("host.days", { d: Math.floor(hours / 24), h: hours % 24 })
                : tr("host.hours", { h: hours, m: Math.floor((up % 3600) / 60) })}
            </dd>
          </div>
        )}
      </dl>
    </Card>
  );
}
