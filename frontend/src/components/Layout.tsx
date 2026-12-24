import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Blocks,
  Bot,
  LayoutDashboard,
  LogOut,
  Menu,
  ScrollText,
  Settings,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { useAuth } from "../context/useAuth";

interface LayoutProps {
  children: ReactNode;
  guildName?: string;
  guildIconUrl?: string | null;
  pageTitle?: string;
}

export function Layout({
  children,
  guildName,
  guildIconUrl,
  pageTitle,
}: LayoutProps) {
  const { guildId } = useParams<{ guildId: string }>();
  const { user, logout } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [failedAvatarUrl, setFailedAvatarUrl] = useState<string | null>(null);

  const botDisplayName = user?.bot_name || "機器人";
  const botAvatarUrl = user?.bot_avatar_url ?? null;
  const botAvatarFailed = Boolean(botAvatarUrl) && failedAvatarUrl === botAvatarUrl;

  useEffect(() => {
    document.title = `${botDisplayName} 設定面板`;
  }, [botDisplayName]);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileMenuOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileMenuOpen]);

  const guildNavItems = guildId
    ? [
        {
          to: `/guilds/${guildId}`,
          end: true,
          label: "伺服器總覽",
          icon: LayoutDashboard,
        },
        {
          to: `/guilds/${guildId}/core`,
          end: false,
          label: "核心頻道與身分組",
          icon: Settings,
        },
        {
          to: `/guilds/${guildId}/modules`,
          end: false,
          label: "功能模組管理",
          icon: Blocks,
        },
        {
          to: `/guilds/${guildId}/enrich`,
          end: false,
          label: "分身與語錄設定",
          icon: Sparkles,
        },
        {
          to: `/guilds/${guildId}/logs`,
          end: false,
          label: "紀錄、排程與抽籤池",
          icon: ScrollText,
        },
      ]
    : [];

  const sidebarContent = (
    <div className="flex h-full flex-col border-r border-[#1e1f22] bg-[#2b2d31]">
      {/* Brand header */}
      <div className="flex h-16 items-center gap-3 border-b border-[#1e1f22] px-4">
        <Link
          to="/dashboard"
          onClick={() => setMobileMenuOpen(false)}
          className="flex items-center gap-2.5 text-[#f2f3f5] transition hover:opacity-90"
        >
          {botAvatarUrl && !botAvatarFailed ? (
            <img
              src={botAvatarUrl}
              alt={botDisplayName}
              onError={() => setFailedAvatarUrl(botAvatarUrl)}
              className="h-9 w-9 shrink-0 rounded-xl object-cover shadow-md"
            />
          ) : (
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#5865f2] text-white shadow-md">
              <Bot className="h-5 w-5" />
            </div>
          )}
          <div className="min-w-0">
            <div className="truncate text-sm font-bold tracking-tight">
              {botDisplayName}
            </div>
            <div className="truncate text-[11px] text-[#949ba4]">設定面板</div>
          </div>
        </Link>
      </div>

      {/* Guild context switcher */}
      {guildId && (
        <div className="border-b border-[#1e1f22] p-3">
          <Link
            to="/dashboard"
            onClick={() => setMobileMenuOpen(false)}
            className="mb-2.5 inline-flex items-center gap-1.5 text-xs font-medium text-[#949ba4] transition hover:text-[#f2f3f5]"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            返回伺服器清單
          </Link>
          <div className="flex items-center gap-2.5 rounded-lg bg-[#1e1f22] p-2.5">
            {guildIconUrl ? (
              <img
                src={guildIconUrl}
                alt={guildName ?? "伺服器圖示"}
                className="h-9 w-9 shrink-0 rounded-full object-cover"
              />
            ) : (
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#35373c] text-sm font-bold text-[#dbdee1]">
                {(guildName ?? "S").slice(0, 1).toUpperCase()}
              </div>
            )}
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-semibold text-[#f2f3f5]">
                {guildName ?? "載入伺服器中..."}
              </div>
              <div className="truncate font-mono text-[11px] text-[#949ba4]">
                {guildId}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Navigation */}
      <nav className="flex-1 space-y-1 overflow-y-auto p-3">
        {guildId ? (
          <>
            <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wider text-[#949ba4] uppercase">
              伺服器管理
            </div>
            {guildNavItems.map(({ to, end, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                onClick={() => setMobileMenuOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                    isActive
                      ? "bg-[#5865f2] text-white shadow-xs"
                      : "text-[#b5bac1] hover:bg-[#35373c] hover:text-[#f2f3f5]"
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{label}</span>
              </NavLink>
            ))}
          </>
        ) : (
          <NavLink
            to="/dashboard"
            onClick={() => setMobileMenuOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                isActive
                  ? "bg-[#5865f2] text-white shadow-xs"
                  : "text-[#b5bac1] hover:bg-[#35373c] hover:text-[#f2f3f5]"
              }`
            }
          >
            <LayoutDashboard className="h-4 w-4 shrink-0" />
            <span>伺服器清單</span>
          </NavLink>
        )}

        {user?.is_developer && (
          <div className="pt-4">
            <div className="px-2.5 pb-1 text-[11px] font-semibold tracking-wider text-rose-400/90 uppercase">
              全域開發者
            </div>
            <NavLink
              to="/admin"
              onClick={() => setMobileMenuOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  isActive
                    ? "bg-rose-600 text-white shadow-xs"
                    : "text-rose-200/90 hover:bg-rose-500/15 hover:text-rose-100"
                }`
              }
            >
              <ShieldAlert className="h-4 w-4 shrink-0" />
              <span>開發者控制面板</span>
            </NavLink>
          </div>
        )}
      </nav>

      {/* User Footer */}
      {user && (
        <div className="border-t border-[#1e1f22] bg-[#232428] p-3">
          <div className="flex items-center gap-2.5">
            {user.avatar_url ? (
              <img
                src={user.avatar_url}
                alt={user.global_name ?? user.username}
                className="h-9 w-9 shrink-0 rounded-full object-cover"
              />
            ) : (
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#5865f2] text-sm font-bold text-white">
                {(user.global_name ?? user.username).slice(0, 1).toUpperCase()}
              </div>
            )}
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-semibold text-[#f2f3f5]">
                {user.global_name ?? user.username}
              </div>
              <div className="truncate text-xs text-[#949ba4]">
                @{user.username}
              </div>
            </div>
            <button
              type="button"
              onClick={() => void logout()}
              title="登出帳號"
              aria-label="登出帳號"
              className="rounded-lg p-2 text-[#949ba4] transition hover:bg-[#35373c] hover:text-rose-300"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#1e1f22] text-[#f2f3f5]">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 lg:fixed lg:inset-y-0 lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile Sidebar Overlay */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="導覽選單"
        >
          <div
            className="fixed inset-0 bg-black/60"
            onClick={() => setMobileMenuOpen(false)}
          />
          <div className="relative z-10 w-64 max-w-[80vw]">
            {sidebarContent}
            <button
              type="button"
              onClick={() => setMobileMenuOpen(false)}
              className="absolute top-4 right-3 rounded-lg p-1.5 text-[#949ba4] hover:bg-[#35373c] hover:text-white"
              aria-label="關閉選單"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-2 border-b border-[#2b2d31] bg-[#1e1f22]/90 px-4 backdrop-blur lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="shrink-0 rounded-lg p-2 text-[#b5bac1] hover:bg-[#2b2d31] hover:text-white lg:hidden"
              aria-label="開啟選單"
            >
              <Menu className="h-5 w-5" />
            </button>
            <h1 className="truncate text-lg font-bold text-[#f2f3f5]">
              {pageTitle ?? (guildName ? `${guildName} 設定` : "設定面板")}
            </h1>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            {user?.is_developer && (
              <span className="hidden items-center gap-1 rounded-full bg-rose-500/15 px-2.5 py-1 text-xs font-medium text-rose-300 ring-1 ring-rose-500/30 sm:inline-flex">
                <ShieldAlert className="h-3.5 w-3.5" />
                開發者模式
              </span>
            )}
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 lg:px-8">
          {children}
        </main>
      </div>
    </div>
  );
}
