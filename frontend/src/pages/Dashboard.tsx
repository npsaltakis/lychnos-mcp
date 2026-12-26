import { CalendarClock, ChevronRight, Lightbulb, Play } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Scene } from "../api/types";
import { AllLights, summarizeBatch } from "../components/AllLights";
import { HostCard } from "../components/HostCard";
import { RoomSection } from "../components/RoomSection";
import { WeatherCard } from "../components/WeatherCard";
import { WeightCard } from "../components/WeightCard";
import { Button, Card, Empty, PageHeader } from "../components/ui";
import { useActivity, useAutomations, useRooms, useScenes } from "../hooks/useData";
import { reportError } from "../lib/commands";
import { useT } from "../lib/i18n";
import { changeLabel, sourceLabel } from "../lib/labels";
import { formatAgo, formatUpcoming } from "../lib/time";
import { sortedViews, useDevices } from "../store/devices";

export function Dashboard() {
  const t = useT();
  const devices = useDevices((s) => s.devices);
  const rooms = useRooms();
  const scenes = useScenes();
  const automations = useAutomations();
  const activity = useActivity(5);
  const [activating, setActivating] = useState<string | null>(null);

  const registered = sortedViews(devices).filter((v) => v.device.registered);
  const onCount = registered.filter((v) => v.runtime.state.power === true).length;
  const roomIds = new Set(rooms.map((r) => r.id));
  const sections = rooms
    .map((room) => ({ room, views: registered.filter((v) => v.device.room_id === room.id) }))
    .filter((s) => s.views.length > 0);
  const unassigned = registered.filter((v) => !v.device.room_id || !roomIds.has(v.device.room_id));
  const upcoming = automations
    .filter((a) => a.enabled && a.next_run_at)
    .sort((a, b) => (a.next_run_at! < b.next_run_at! ? -1 : 1))
    .slice(0, 3);

  const activate = async (scene: Scene) => {
    setActivating(scene.id);
    try {
      summarizeBatch(scene.name, await api.activateScene(scene.id));
    } catch (err) {
      reportError(null, err);
    } finally {
      setActivating(null);
    }
  };

  const groups = sections.length + (unassigned.length > 0 ? 1 : 0);

  return (
    <>
      {registered.length === 0 ? (
        <PageHeader title={t("home.title")} subtitle={t("home.subtitle")} />
      ) : (
        <AllLights count={registered.length} onCount={onCount} />
      )}
      <div className="grid items-start gap-x-6 gap-y-8 grid-cols-[minmax(0,1fr)] xl:grid-cols-[minmax(0,1fr)_19rem] xl:grid-rows-[auto_1fr]">
        {/* The lights come first, on every screen size */}
        <div className="space-y-6">
          {registered.length === 0 && (
            <Empty icon={<Lightbulb className="size-8" />} title={t("home.emptyTitle")}>
              {t("home.emptyBefore")}
              <Link to="/devices" className="text-accent underline">
                {t("nav.devices")}
              </Link>
              {t("home.emptyAfter")}
            </Empty>
          )}

          {scenes.length > 0 && (
            <section
              aria-labelledby="home-scenes"
              className="-mx-4 flex items-center gap-2 overflow-x-auto px-4 py-1 [scrollbar-width:none] sm:mx-0 sm:flex-wrap sm:overflow-visible sm:p-0"
            >
              <h2 id="home-scenes" className="mr-1 shrink-0 text-sm text-muted">
                {t("home.scenes")}
              </h2>
              {scenes.map((scene) => (
                <Button key={scene.id} className="shrink-0" busy={activating === scene.id} disabled={activating !== null} onClick={() => activate(scene)}>
                  <Play className="size-4" aria-hidden />
                  {scene.name}
                </Button>
              ))}
            </section>
          )}

          {sections.map(({ room, views }) => (
            <RoomSection key={room.id} room={room} views={views} only={groups === 1} />
          ))}
          {unassigned.length > 0 && <RoomSection room={null} views={unassigned} only={groups === 1} />}

          {registered.length > 0 && rooms.length === 0 && (
            <p className="text-sm text-muted">
              {t("home.roomsTipBefore")}
              <Link to="/devices" className="text-accent underline">
                {t("nav.devices")}
              </Link>
              {t("home.roomsTipAfter")}
            </p>
          )}
        </div>

        <aside aria-label={t("home.info")} className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-1 lg:grid-cols-2 xl:row-span-2 xl:grid-cols-1">
          {/* One stack, stretched to the same height, so there is no hole beside the weight chart */}
          <div className="grid grid-cols-1 gap-3 empty:hidden">
            <WeatherCard />
            {upcoming.length > 0 && (
              <Card className="sm:p-4">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-sm font-medium text-muted">{t("home.upcoming")}</h2>
                  <Link to="/automations" className="inline-flex items-center text-xs text-muted hover:text-white">
                    {t("home.all")} <ChevronRight className="size-3.5" aria-hidden />
                  </Link>
                </div>
                <ul className="space-y-2">
                  {upcoming.map((a) => (
                    <li key={a.id} className="flex items-center justify-between gap-3 text-sm">
                      <span className="inline-flex min-w-0 items-center gap-2">
                        <CalendarClock className="size-4 shrink-0 text-accent" aria-hidden />
                        <span className="truncate">{a.name}</span>
                      </span>
                      <span className="shrink-0 tabular-nums text-muted">{formatUpcoming(a.next_run_at)}</span>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
            <HostCard />
          </div>
          <WeightCard />
        </aside>

        {/* Fills the space under the lights on wide screens, last on small ones */}
        {activity.length > 0 && (
          <Card className="sm:p-4 xl:col-start-1 xl:row-start-2">
            <div className="mb-1 flex items-center justify-between">
              <h2 className="text-sm font-medium text-muted">{t("home.recent")}</h2>
              <Link to="/log" className="inline-flex items-center text-xs text-muted hover:text-white">
                {t("nav.log")} <ChevronRight className="size-3.5" aria-hidden />
              </Link>
            </div>
            <ul className="divide-y divide-line text-sm">
              {activity.map((e) => (
                <li key={e.id} className="py-2 sm:flex sm:items-baseline sm:justify-between sm:gap-4">
                  <p className="min-w-0 truncate">
                    <span className="font-medium">{e.device_name}</span> · {changeLabel(e.command)}
                  </p>
                  <p className="shrink-0 text-xs text-muted">
                    {sourceLabel(e.source)} · {formatAgo(e.ts)}
                  </p>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </>
  );
}
