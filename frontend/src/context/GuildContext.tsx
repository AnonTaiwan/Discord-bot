import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError } from "../api/client";
import type {
  GuildCoreConfigDTO,
  GuildOverviewResponse,
  GuildResourcesResponse,
  ModuleStatusDTO,
  Snowflake,
} from "../types/api";
import { GuildContext } from "./useGuild";
import { useToast } from "./useToast";

function recomputeEnabledCount(modules: ModuleStatusDTO[]): number {
  return modules.filter((m) => !m.is_global_dev_only && m.enabled).length;
}

/**
 * Provides cached `overview` and `resources` across all nested guild routes.
 * Mount with `key={guildId}` so switching guilds cleanly resets state and
 * aborts in-flight requests.
 */
export function GuildProvider({
  guildId,
  children,
}: {
  guildId: Snowflake;
  children: ReactNode;
}) {
  const toast = useToast();
  const [overview, setOverview] = useState<GuildOverviewResponse | null>(null);
  const [resources, setResources] = useState<GuildResourcesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const sessionGenRef = useRef(0);
  const isMountedRef = useRef(true);

  const runFetch = useCallback(
    async (controller: AbortController, gen: number) => {
      try {
        const [ov, res] = await Promise.all([
          api.getGuildOverview(guildId, controller.signal),
          api.getGuildResources(guildId, controller.signal),
        ]);
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setOverview(ov);
          setResources(res);
          setErrorMsg(null);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!isMountedRef.current || sessionGenRef.current !== gen) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "無法載入伺服器資料，請稍後再試。";
        setErrorMsg(msg);
        toast.error(msg);
      } finally {
        if (
          !controller.signal.aborted &&
          isMountedRef.current &&
          sessionGenRef.current === gen
        ) {
          setLoading(false);
        }
      }
    },
    [guildId, toast],
  );

  useEffect(() => {
    isMountedRef.current = true;
    const gen = ++sessionGenRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    if (guildId) {
      void runFetch(controller, gen);
    }
    return () => {
      isMountedRef.current = false;
      sessionGenRef.current += 1;
      abortRef.current?.abort();
    };
  }, [guildId, runFetch]);

  const refreshGuild = useCallback(async () => {
    if (!guildId || !isMountedRef.current) return;
    abortRef.current?.abort();
    const gen = ++sessionGenRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    setErrorMsg(null);
    await runFetch(controller, gen);
  }, [guildId, runFetch]);

  const updateModules = useCallback((modules: ModuleStatusDTO[]) => {
    setOverview((prev) =>
      prev
        ? {
            ...prev,
            modules,
            enabled_module_count: recomputeEnabledCount(modules),
          }
        : prev,
    );
  }, []);

  const updateSingleModule = useCallback((updated: ModuleStatusDTO) => {
    setOverview((prev) => {
      if (!prev) return prev;
      const modules = prev.modules.map((m) =>
        m.module_key === updated.module_key ? updated : m,
      );
      return {
        ...prev,
        modules,
        enabled_module_count: recomputeEnabledCount(modules),
      };
    });
  }, []);

  const updateCoreConfig = useCallback((coreConfig: GuildCoreConfigDTO) => {
    setOverview((prev) => (prev ? { ...prev, core_config: coreConfig } : prev));
  }, []);

  const value = useMemo(
    () => ({
      guildId,
      overview,
      resources,
      loading,
      errorMsg,
      refreshGuild,
      updateModules,
      updateSingleModule,
      updateCoreConfig,
    }),
    [
      guildId,
      overview,
      resources,
      loading,
      errorMsg,
      refreshGuild,
      updateModules,
      updateSingleModule,
      updateCoreConfig,
    ],
  );

  return (
    <GuildContext.Provider value={value}>{children}</GuildContext.Provider>
  );
}
