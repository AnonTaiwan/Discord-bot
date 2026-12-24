import { Navigate, Outlet, useLocation, useParams } from "react-router-dom";
import { GuildProvider } from "../context/GuildContext";
import { useGuild } from "../context/useGuild";
import { Layout } from "./Layout";

function resolveGuildPageTitle(pathname: string): string {
  if (pathname.endsWith("/core")) return "核心頻道與身分組設定";
  if (pathname.endsWith("/modules")) return "功能模組管理";
  if (pathname.endsWith("/enrich")) return "分身與語錄設定（Enrich）";
  if (pathname.endsWith("/logs")) return "紀錄、排程與抽籤池";
  return "伺服器總覽";
}

function GuildLayoutShell() {
  const { overview } = useGuild();
  const location = useLocation();

  return (
    <Layout
      guildName={overview?.name}
      guildIconUrl={overview?.icon_url}
      pageTitle={resolveGuildPageTitle(location.pathname)}
    >
      <Outlet />
    </Layout>
  );
}

export function GuildLayoutRoute() {
  const { guildId } = useParams<{ guildId: string }>();
  if (!guildId) {
    return <Navigate to="/dashboard" replace />;
  }
  return (
    <GuildProvider key={guildId} guildId={guildId}>
      <GuildLayoutShell />
    </GuildProvider>
  );
}
