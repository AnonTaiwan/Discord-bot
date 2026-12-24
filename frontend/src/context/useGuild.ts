import { createContext, useContext } from "react";
import type {
  GuildCoreConfigDTO,
  GuildOverviewResponse,
  GuildResourcesResponse,
  ModuleStatusDTO,
  Snowflake,
} from "../types/api";

export interface GuildContextValue {
  guildId: Snowflake;
  overview: GuildOverviewResponse | null;
  resources: GuildResourcesResponse | null;
  loading: boolean;
  errorMsg: string | null;
  refreshGuild: () => Promise<void>;
  updateModules: (modules: ModuleStatusDTO[]) => void;
  updateSingleModule: (updated: ModuleStatusDTO) => void;
  updateCoreConfig: (coreConfig: GuildCoreConfigDTO) => void;
}

export const GuildContext = createContext<GuildContextValue | null>(null);

export function useGuild(): GuildContextValue {
  const ctx = useContext(GuildContext);
  if (!ctx) {
    throw new Error("useGuild 必須在 GuildProvider 內部使用");
  }
  return ctx;
}
