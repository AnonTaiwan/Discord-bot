import { useEffect, useState } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { AlertCircle, Bot } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/useAuth";

const OAUTH_ERROR_MESSAGES: Record<string, string> = {
  oauth_cancelled: "您已取消 Discord 授權登入。",
  invalid_state: "登入驗證階段已過期或無效，請重新點選登入。",
  oauth_failed: "Discord 登入驗證失敗，請稍後再試。",
  rate_limited: "Discord API 請求過於頻繁，請稍候幾秒後再試。",
};

function sanitizeNextPath(raw: string | null): string | null {
  if (!raw) return null;
  if (!raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) {
    return null;
  }
  return raw;
}

function DiscordLogo({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 127.14 96.36"
      fill="currentColor"
      aria-hidden="true"
      className={className}
    >
      <path d="M107.7,8.07A105.15,105.15,0,0,0,81.47,0a72.06,72.06,0,0,0-3.36,6.83A97.68,97.68,0,0,0,49,6.83,72.37,72.37,0,0,0,45.64,0,105.89,105.89,0,0,0,19.39,8.09C2.79,32.65-1.71,56.6.54,80.21h0A105.73,105.73,0,0,0,32.71,96.36,77.7,77.7,0,0,0,39.6,85.25a68.42,68.42,0,0,1-10.85-5.18c.91-.66,1.8-1.34,2.66-2a75.57,75.57,0,0,0,64.32,0c.87.71,1.76,1.39,2.66,2a68.68,68.68,0,0,1-10.87,5.19,77,77,0,0,0,6.89,11.1A105.25,105.25,0,0,0,126.6,80.22h0C129.24,52.84,122.09,29.11,107.7,8.07ZM42.45,65.69C36.18,65.69,31,60,31,53s5-12.74,11.43-12.74S54,46,53.89,53,48.84,65.69,42.45,65.69Zm42.24,0C78.41,65.69,73.25,60,73.25,53s5-12.74,11.44-12.74S96.23,46,96.12,53,91.08,65.69,84.69,65.69Z" />
    </svg>
  );
}

export function LoginPage() {
  const { user, loading, authError } = useAuth();
  const [searchParams] = useSearchParams();
  const [botName, setBotName] = useState<string | null>(null);
  const [botAvatarUrl, setBotAvatarUrl] = useState<string | null>(null);
  const [failedAvatarUrl, setFailedAvatarUrl] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api
      .getBotInfo(controller.signal)
      .then((info) => {
        if (controller.signal.aborted) return;
        setBotName(info.bot_name ?? null);
        setBotAvatarUrl(info.bot_avatar_url ?? null);
      })
      .catch(() => {
        // Non-fatal: keep default fallback icon and title
      });
    return () => controller.abort();
  }, []);

  const avatarFailed =
    Boolean(botAvatarUrl) && failedAvatarUrl === botAvatarUrl;
  const displayTitle = botName ? `${botName} 設定面板` : "Discord 機器人設定面板";

  useEffect(() => {
    document.title = displayTitle;
  }, [displayTitle]);

  const nextPath = sanitizeNextPath(searchParams.get("next"));
  const errorCode = searchParams.get("error");
  const errorMessage = errorCode
    ? (OAUTH_ERROR_MESSAGES[errorCode] ?? "登入過程發生錯誤，請重新嘗試。")
    : authError;

  if (!loading && user) {
    return <Navigate to={nextPath ?? "/dashboard"} replace />;
  }

  const loginUrl = nextPath
    ? `/api/auth/login?next=${encodeURIComponent(nextPath)}`
    : "/api/auth/login";

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#1e1f22] px-4 py-12 text-[#f2f3f5]">
      <div className="w-full max-w-md rounded-2xl border border-[#3f4147] bg-[#2b2d31] p-8 shadow-2xl">
        <div className="flex flex-col items-center text-center">
          {botAvatarUrl && !avatarFailed ? (
            <img
              src={botAvatarUrl}
              alt={botName ?? "機器人"}
              onError={() => setFailedAvatarUrl(botAvatarUrl)}
              className="h-16 w-16 rounded-2xl object-cover shadow-lg shadow-[#5865f2]/25"
            />
          ) : (
            <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-[#5865f2] text-white shadow-lg shadow-[#5865f2]/25">
              <Bot className="h-9 w-9" />
            </div>
          )}
          <h1 className="mt-5 text-2xl font-bold tracking-tight">
            {displayTitle}
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-[#b5bac1]">
            透過 Discord 帳號登入以管理您的伺服器設定。
          </p>
        </div>

        {errorMessage && (
          <div className="mt-5 flex items-start gap-2.5 rounded-xl border border-[#da373c]/40 bg-[#da373c]/10 px-4 py-3 text-sm text-[#f27474]">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{errorMessage}</span>
          </div>
        )}

        <div className="mt-7">
          <a
            href={loginUrl}
            className="flex w-full items-center justify-center gap-2.5 rounded-xl bg-[#5865f2] px-5 py-3.5 text-[15px] font-semibold tracking-wide text-white shadow-lg shadow-[#5865f2]/25 ring-1 ring-inset ring-white/15 transition-all hover:bg-[#4752c4] hover:shadow-xl hover:shadow-[#5865f2]/35 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/60 active:scale-[0.99]"
          >
            <DiscordLogo className="h-5 w-5 shrink-0" />
            <span>使用 Discord 帳號登入</span>
          </a>
        </div>

        <p className="mt-6 text-center text-xs text-[#949ba4]">
          尚未將機器人加入伺服器？登入後即可在伺服器清單一鍵邀請。
        </p>
      </div>
    </div>
  );
}
