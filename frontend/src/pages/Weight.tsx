import { Loader2, Scale, Trash2 } from "lucide-react";
import { Fragment, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { Weighing, WeightReport } from "../api/types";
import { Button, Card, Empty, PageHeader } from "../components/ui";
import { WeightChart, changeSince, fmtKg } from "../components/WeightCard";
import { reportError } from "../lib/commands";
import { locale, useT } from "../lib/i18n";
import { hhmm } from "../lib/time";
import { useDevices } from "../store/devices";

/** "2026-12-28" as a local date (new Date(iso) would read it as UTC). */
const localDay = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString();
const short = (d: Date) => d.toLocaleDateString(locale(), { day: "numeric", month: "short" });

function signed(value: number | null): string {
  if (value === null) return "—";
  const sign = value > 0.05 ? "+" : value < -0.05 ? "−" : "±";
  return `${sign}${fmtKg(Math.abs(value))}`;
}

function Stat({ label, value }: { label: string; value: number | null }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 text-lg font-medium tabular-nums">
        {signed(value)}
        {value !== null && <span className="text-sm font-normal text-muted"> kg</span>}
      </dd>
    </div>
  );
}

function DeleteCell({ weighing }: { weighing: Weighing }) {
  const tr = useT();
  const at = new Date(weighing.ts);
  return (
    <td className="text-right">
      <Button
        variant="ghost"
        className="size-10 p-0"
        aria-label={`${tr("common.delete")}: ${short(at)} ${hhmm(at)}, ${fmtKg(weighing.kg)} kg`}
        onClick={() => api.deleteWeighing(weighing.id).catch((err) => reportError(null, err))}
      >
        <Trash2 className="size-4" aria-hidden />
      </Button>
    </td>
  );
}

const th = "pb-2 text-left text-xs font-normal text-muted";

export function Weight() {
  const tr = useT();
  const version = useDevices((s) => s.weightVersion);
  const [report, setReport] = useState<WeightReport | null>(null);

  useEffect(() => {
    api.weightReport().then(setReport).catch((err) => reportError(null, err));
  }, [version]);

  const rows = useMemo(() => (report ? report.days.map((d) => d.weighing).reverse() : []), [report]);
  const header = <PageHeader title={tr("nav.weight")} subtitle={tr("weight.subtitle")} />;

  if (!report) {
    return (
      <>
        {header}
        <Loader2 className="size-6 animate-spin text-muted" aria-label={tr("app.loading")} />
      </>
    );
  }
  if (!report.days.length) {
    return (
      <>
        {header}
        <Empty icon={<Scale className="size-8" aria-hidden />} title={tr("weight.empty")}>
          {tr("weight.emptyHint")}
        </Empty>
      </>
    );
  }

  const latest = report.days[0];
  const now = new Date();
  const isToday = sameDay(localDay(latest.day), now);
  const monday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - ((now.getDay() + 6) % 7));

  return (
    <>
      {header}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem] lg:grid-rows-[auto_1fr] lg:items-start">
        <Card>
          <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4">
            <div>
              <h2 className="text-sm text-muted">{tr(isToday ? "weight.today" : "weight.last")}</h2>
              <p className="text-4xl font-semibold tabular-nums leading-tight">
                {fmtKg(latest.weighing.kg)} <span className="text-lg font-normal text-muted">kg</span>
              </p>
              <p className="text-sm text-muted">
                {isToday ? hhmm(new Date(latest.weighing.ts)) : `${short(localDay(latest.day))} · ${tr("weight.notToday")}`}
              </p>
            </div>
            <dl className="flex flex-wrap gap-x-6 gap-y-3">
              <Stat label={tr("weight.sincePrevious")} value={latest.change} />
              <Stat label={tr("scale.week")} value={changeSince(rows, 7)} />
            </dl>
          </div>
          <div className="mt-5">
            {rows.length >= 2 ? <WeightChart rows={rows} /> : <p className="text-sm text-muted">{tr("scale.needMore")}</p>}
          </div>
        </Card>

        <Card className="lg:col-start-2 lg:row-span-2 lg:row-start-1">
          <h2 className="font-semibold">{tr("weight.weekly")}</h2>
          <p className="mb-3 text-xs text-muted">{tr("weight.weekHint")}</p>
          <ul className="divide-y divide-line">
            {report.weeks.map((w) => {
              const start = localDay(w.start);
              const end = new Date(start.getFullYear(), start.getMonth(), start.getDate() + 6);
              return (
                <li key={w.start} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <div>
                    <p>
                      {short(start)} – {short(end)}
                    </p>
                    <p className="text-xs text-muted">
                      {w.days === 1 ? tr("weight.weekDay") : tr("weight.weekDays", { n: w.days })}
                      {sameDay(start, monday) && ` · ${tr("weight.thisWeek")}`}
                    </p>
                  </div>
                  <div className="text-right tabular-nums">
                    <p className="font-medium whitespace-nowrap">{fmtKg(w.kg)} kg</p>
                    <p className="text-xs text-muted">{signed(w.change)}</p>
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>

        <Card>
          <h2 className="mb-3 font-semibold">{tr("weight.daily")}</h2>
          <table className="w-full text-sm">
            <thead>
              <tr>
                <th className={th}>{tr("weight.day")}</th>
                <th className={`${th} text-right!`}>{tr("weight.kg")}</th>
                <th className={`${th} text-right!`}>{tr("weight.change")}</th>
                <th className="w-12">
                  <span className="sr-only">{tr("common.delete")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {report.days.map((d) => (
                <Fragment key={d.day}>
                  <tr className="border-t border-line">
                    <td className="py-1.5">
                      {localDay(d.day).toLocaleDateString(locale(), { weekday: "short", day: "numeric", month: "short" })}
                      <span className="text-muted"> · {hhmm(new Date(d.weighing.ts))}</span>
                    </td>
                    <td className="text-right font-medium tabular-nums whitespace-nowrap">{fmtKg(d.weighing.kg)} kg</td>
                    <td className="text-right tabular-nums text-muted">{signed(d.change)}</td>
                    <DeleteCell weighing={d.weighing} />
                  </tr>
                  {d.others.map((w) => (
                    <tr key={w.id} className="text-muted">
                      <td className="pl-4">{hhmm(new Date(w.ts))}</td>
                      <td className="text-right tabular-nums whitespace-nowrap">{fmtKg(w.kg)} kg</td>
                      <td />
                      <DeleteCell weighing={w} />
                    </tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
          <p className="mt-3 text-xs text-muted">{tr("scale.deleteHint")}</p>
        </Card>
      </div>
    </>
  );
}
