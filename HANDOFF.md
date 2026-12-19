# HANDOFF — Gitea Orchestra Runner

Tài liệu bàn giao để triển khai & cấu hình orchestra runner trên host thật.

## 1. Chỗ cần điền thủ công (`.env`)

Các giá trị default sau là **placeholder**, cần khai báo trước khi chạy production:

- `ORCHESTRA_ALLOWED_USERS` — whitelist username Gitea được quyền chạy lệnh `/orchestra`.
  Hiện default **rỗng = cho phép tất cả**. Cần khai báo rõ các user được cấp quyền.
- `ORCHESTRA_BOT_USERNAMES` — default `["gitea-orchestra-bot"]`. Dùng để chống lặp (anti-loop).
- `GITEA_WEBHOOK_SECRET` — **tối thiểu 32 ký tự**. Sinh bằng `openssl rand -hex 32`,
  đưa vào `.env` và khai báo cùng giá trị trong webhook Gitea (mục 3).
- `MCP_GITEA_TOKEN` — token quyền `write` cho issue / pull_request, cấp cho bot.
- `ORCHESTRA_PLANTUML_SERVER_URL` — default `https://www.plantuml.com/plantuml/png/`.
  Đổi sang self-host nếu nội bộ (local không có java/plantuml binary).

## 2. gVisor (runsc)

Host hiện **chưa có `runsc`** → hệ thống fallback về Docker/runc
(`settings.SANDBOX_RUNTIME`, default `runsc` nhưng sẽ chạy runc nếu thiếu binary).

Hướng dẫn cài đặt (chưa chạy thật, chỉ liệt kê bước):

1. Cài `runsc` (gVisor) theo OS đang dùng:
   - Debian/Ubuntu: `sudo apt-get install runsc` hoặc tải binary từ
     https://github.com/google/gvisor/releases và đặt vào PATH (vd `/usr/local/bin/runsc`).
   - Xác minh: `runsc --version` và `ls /var/lib/oracle-rsa` (thư mục gVisor dùng).
2. Cấu hình Docker dùng gVisor (không chạy thật, tham khảo):
   ```
   docker run --runtime=runsc ...
   # hoặc cho từng service trong compose thêm:
   #   security_opt:
   #     - seccomp=unconfined
   #   runtime: runsc
   ```
   Hoặc chạy container bằng flag `--security-opt seccomp=unconfined --runtime runsc`.
3. Set `SANDBOX_RUNTIME=runsc` trong `.env` (đã là default; giữ nguyên sau khi có `runsc`).
4. Kiểm tra sandbox thật sự chạy trên gVisor, không phải runc (vd `runc list` không thấy
   container, hoặc đọc log runtime).

> Ràng buộc: cleanup sandbox **giữ lại thư mục `.agent-workflow/`** (trạng thái workflow)
> khi dọn dẹp; không xóa nhầm trạng thái.

## 3. Khai báo webhook Gitea

- Method: `POST`
- URL: `http://<host>:<RUNNER_PORT>/webhook`
- Events: `issue_comment` + `pull_request` (action `merged`)
- Secret (HMAC): dùng cùng giá trị `GITEA_WEBHOOK_SECRET`
- Payload format: **JSON**

## 4. Môi trường LLM

- `ANTHROPIC_API_KEY` — API key chuẩn.
- Hoặc (proxy): `ANTHROPIC_AUTH_TOKEN` + `ANTHROPIC_BASE_URL`.
- `CLAUDE_MODEL` — model dùng (default `claude-sonnet-5-5`).

## 5. Ghi chú ràng buộc

- Mọi sơ đồ **bắt buộc dùng PlantUML (không dùng Mermaid)**, render qua
  `ORCHESTRA_PLANTUML_SERVER_URL`.
- Release gate: PR chỉ nhắm vào **`develop`**.
- User **tự merge `develop` → `main`** (không tự động).
- Cleanup sandbox giữ `.agent-workflow/`.
