import { Loader2, Scale, Trash2 } from "lucide-react";
import { Fragment, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import type { Weighing, WeightReport } from "../api/types";
import { Button, Card, Empty, PageHeader, cx } from "../components/ui";
import { WeightChart, changeSince, fmtKg } from "../components/WeightChart";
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

/** The weighing that counts for each day, oldest first. */
const mornings = (report: WeightReport) => report.days.map((d) => d.weighing).reverse();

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

const RANGES = [30, 90, 365] as const;
const th = "pb-2 text-left text-xs font-normal text-muted";

export function Weight() {
  const tr = useT();
  const version = useDevices((s) => s.weightVersion);
  const [report, setReport] = useState<WeightReport | null>(null);
  const [range, setRange] = useState<(typeof RANGES)[number]>(30);
  const [longer, setLonger] = useState<{ range: number; rows: Weighing[] } | null>(null);

  useEffect(() => {
    api.weightReport(30).then(setReport).catch((err) => reportError(null, err));
  }, [version]);
  useEffect(() => {
    if (range === 30) return;
    let current = true;
    api
      .weightReport(range)
      .then((r) => current && setLonger({ range, rows: mornings(r) }))
      .catch((err) => reportError(null, err));
    return () => {
      current = false;
    };
  }, [range, version]);

  const rows = useMemo(() => (report ? mornings(report) : []), [report]);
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
  const charted = range !== 30 && longer?.range === range ? longer.rows : rows;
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
            {charted.length >= 2 ? <WeightChart rows={charted} /> : <p className="text-sm text-muted">{tr("scale.needMore")}</p>}
            <div className="mt-3 flex gap-1 sm:max-w-sm" role="group" aria-label={tr("use.range")}>
              {RANGES.map((r) => (
                <button
                  key={r}
                  type="button"
                  aria-pressed={range === r}
                  onClick={() => setRange(r)}
                  className={cx(
                    "min-h-10 flex-1 rounded-lg border px-1 text-xs whitespace-nowrap pointer-coarse:min-h-11",
                    range === r ? "border-accent bg-accent/15 text-accent" : "border-line text-muted hover:text-gray-200",
                  )}
                >
                  {tr("use.days", { n: r })}
                </button>
              ))}
            </div>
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
