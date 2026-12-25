# 多伺服器架構與 Web 設定面板部署指南

本指南說明如何從舊版單伺服器環境升級至多伺服器架構，並完成 Web 設定面板（FastAPI + React）的建置、Discord OAuth2 設定與反向代理部署。

---

## 1. 升級前備份 SQLite 資料庫

在執行任何資料庫遷移前，請先停止現有的機器人程序，並完整備份 `sqlite.db`（若啟用 WAL 模式，亦包含 `-wal` 與 `-shm` 檔案）：

```bash
# 建議使用 sqlite3 線上備份指令建立一致的快照
sqlite3 sqlite.db ".backup 'sqlite.db.bak.$(date +%Y%m%d_%H%M%S)'"

# 或在確認機器人已完全停止後直接複製
cp sqlite.db "sqlite.db.bak.$(date +%Y%m%d_%H%M%S)"
```

---

## 2. 單伺服器升級：`LEGACY_GUILD_ID` 一次性遷移環境變數

多伺服器資料庫遷移（`alembic upgrade head`，機器人啟動時會自動執行）需要將既有的單伺服器資料回填至對應的 `guild_id`。

- **既有單伺服器升級**：首次啟動前，必須透過環境變數 `LEGACY_GUILD_ID` 指定原本的 Discord 伺服器 ID，否則遷移會中止並拋出 `RuntimeError`：

```bash
LEGACY_GUILD_ID=123456789012345678 .venv/bin/python bot.py
```

- **全新安裝**：若 `sqlite.db` 尚不存在或沒有任何舊版資料，無須設定 `LEGACY_GUILD_ID`。
- 遷移完成後，後續重啟不再需要設定 `LEGACY_GUILD_ID`。

---

## 3. 建置前端設定面板

FastAPI 後端會直接提供 `frontend/dist/index.html` 與靜態資源。若尚未建置前端，開啟設定面板時會收到 **HTTP 503** 提示頁面（不影響 Discord 機器人運作）。

請在專案根目錄執行（需安裝 Node.js 20+）：

```bash
cd frontend
npm ci
npm run build
```

建置完成後，確認 `frontend/dist/index.html` 已產生。

---

## 4. Discord Developer Portal OAuth2 設定

1. 前往 [Discord Developer Portal](https://discord.com/developers/applications) 並選擇您的機器人應用程式。
2. 在左側選單進入 **OAuth2**，記下 **Client ID** 與 **Client Secret**。
3. 在 **Redirects** 欄位新增以下回呼網址（須與 `config/config.yaml` 中的 `web.public_base_url` 完全一致）：
   - 正式環境：`https://bot.example.com/api/auth/callback`
   - 本機開發：`http://localhost:8000/api/auth/callback`
4. 儲存變更。

---

## 5. `config/config.yaml` 設定範例

請先產生長度至少 32 字元的隨機 `session_secret`：

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

接著在 `config/config.yaml` 中補齊 `discord` 與 `web` 區塊：

```yaml
discord:
  token: "YOUR_BOT_TOKEN"
  client_id: "YOUR_DISCORD_CLIENT_ID"
  client_secret: "YOUR_DISCORD_CLIENT_SECRET"
  developer_ids:
    - 123456789012345678  # 可存取 /admin 全域開發者控制面板的使用者 ID

database:
  filename: "sqlite.db"

web:
  enabled: true
  host: "127.0.0.1"          # 建議僅監聽本機，對外透過反向代理提供 HTTPS
  port: 8000
  public_base_url: "https://bot.example.com"
  session_secret: "REPLACE_WITH_AT_LEAST_32_CHARS_RANDOM_SECRET"
  cookie_secure: true        # 正式 HTTPS 環境請務必保持 true；本機純 HTTP 測試時改為 false
  trusted_proxy_ips: "127.0.0.1"
  auth_rate_limit: 10
  auth_rate_window_seconds: 60
  mutation_rate_limit: 60
  mutation_rate_window_seconds: 60
```

> **注意**：`web.enabled` 設為 `false`、`web.session_secret` 少於 32 字元，或缺少 `discord.client_id` / `discord.client_secret` 時，系統僅會停用 Web 設定面板，Discord 機器人仍會正常運作。

---

## 6. 反向代理設定（Nginx / Caddy）

正式環境請務必透過 HTTPS 反向代理轉發至 `127.0.0.1:8000`，並於 `config/config.yaml` 維持：

- `cookie_secure: true`
- `trusted_proxy_ips: "127.0.0.1"`（若反向代理位於其他主機或 Docker 網段，請改為該代理 IP）

### Nginx 範例

```nginx
server {
    listen 443 ssl http2;
    server_name bot.example.com;

    ssl_certificate     /etc/letsencrypt/live/bot.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/bot.example.com/privkey.pem;

    # 配合 Enrich 角色頭像上傳上限（12 MiB）
    client_max_body_size 15m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### Caddy 範例

```caddyfile
bot.example.com {
    reverse_proxy 127.0.0.1:8000 {
        header_up X-Real-IP {remote_host}
    }
}
```

完成後重啟反向代理與機器人，即可透過 `https://bot.example.com` 使用 Discord 帳號登入並管理各伺服器模組設定。
