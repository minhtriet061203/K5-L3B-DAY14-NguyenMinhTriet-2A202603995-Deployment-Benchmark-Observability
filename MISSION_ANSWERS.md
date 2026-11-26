# Day 14 — Mission Answers

Nguyễn Minh Triết · 2A202603995 · K5-L3B

## Part 1 — Localhost vs Production

### Exercise 1.1 — Anti-patterns trong `01-localhost-vs-production/develop/app.py`

| # | Anti-pattern | Dòng | Hậu quả |
|---|---|---|---|
| 1 | Hardcode secret: `OPENAI_API_KEY = "sk-..."`, `DATABASE_URL` chứa mật khẩu | 17–18 | Push lên GitHub là lộ key / mật khẩu DB |
| 2 | In secret ra log: `print(f"[DEBUG] Using key: {OPENAI_API_KEY}")` | 34 | Ai đọc được log là có key |
| 3 | Config cứng, không đọc env: `DEBUG = True`, `MAX_TOKENS = 500` | 21–22 | Đổi môi trường phải sửa code |
| 4 | Dùng `print()` thay vì logging có cấu trúc | 33, 38, 48 | Không có level/timestamp, log aggregator không parse được |
| 5 | Không có `/health`, `/ready` | — | Platform không biết agent chết để restart, LB không biết lúc nào route traffic |
| 6 | `host="localhost"` | 51 | Trong container không nhận kết nối từ ngoài |
| 7 | Port cứng `8000`, không đọc `PORT` | 52 | Railway/Render cấp PORT qua env → app nghe sai cổng |
| 8 | `reload=True` | 53 | Chế độ dev chạy trên production |
| 9 | Không xử lý SIGTERM | — | Deploy/scale down cắt ngang request đang chạy |

### Exercise 1.2 — Chạy bản develop

```
$ curl -X POST "http://localhost:8000/ask?question=Hello"
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

Log server:

```
INFO:     Uvicorn running on http://localhost:8000 (Press CTRL+C to quit)
INFO:     Started reloader process [4947] using WatchFiles
[DEBUG] Got question: Hello
[DEBUG] Using key: sk-hardcoded-fake-key-never-do-this
[DEBUG] Response: Đây là câu trả lời từ AI agent (mock). ...
INFO:     127.0.0.1:32790 - "POST /ask?question=Hello HTTP/1.1" 200 OK
```

Nhận xét: app chạy được nhưng lộ API key trong log, chỉ nghe `localhost`, bật reloader (chế độ dev), log bằng `print` → chưa production-ready.

### Exercise 1.3 — So sánh develop vs production

| Feature | Develop | Production | Tại sao quan trọng? |
|---|---|---|---|
| Config | Hardcode trong code | Env vars qua `config.py` (`Settings` + `validate()`) | Một bản code chạy mọi môi trường; thiếu `AGENT_API_KEY` ở production thì fail fast |
| Secrets | Hardcode + in ra log | Đọc từ env, log chỉ ghi `question_length` | Không lộ key qua Git và log |
| Health check | Không có | `/health` (liveness) + `/ready` (readiness, 503 khi chưa sẵn sàng) | Platform tự restart khi chết; LB chỉ route vào instance sẵn sàng |
| Logging | `print()` | JSON `{"time","level","msg"}` | Dễ lọc/tìm trong Loki, Datadog, CloudWatch |
| Shutdown | Đột ngột | `lifespan` dọn dẹp + handler SIGTERM | Request đang chạy được xử lý xong khi deploy/scale |
| Host/Port | `localhost:8000` cố định | `HOST=0.0.0.0`, `PORT` từ env | Chạy được trong container và trên cloud |
| Reload | Luôn bật | Chỉ khi `DEBUG=true` | Production không chạy chế độ dev |

Output bản production:

```
$ curl http://localhost:8000/health
{"status":"ok","uptime_seconds":13.9,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T07:50:31.543753+00:00"}

$ curl http://localhost:8000/ready
{"ready":true}

$ curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic.","model":"gpt-4o-mini"}
```

## Part 2 — Docker

### Exercise 2.1 — `02-docker/develop/Dockerfile`

1. **Base image:** `python:3.11` (bản Python đầy đủ, ~1 GB).
2. **Working directory:** `/app`.
3. **Vì sao COPY requirements.txt trước:** Docker cache theo layer. Code đổi mà requirements không đổi thì layer `pip install` được dùng lại → build lại chỉ vài giây. Nếu `COPY . .` trước thì sửa 1 dòng code cũng phải cài lại toàn bộ thư viện.
4. **CMD vs ENTRYPOINT:** `CMD` là lệnh mặc định, bị thay khi `docker run image <lệnh khác>`. `ENTRYPOINT` là lệnh cố định của container; tham số sau tên image được nối vào làm đối số.

### Exercise 2.2 — Build và chạy image develop

```
$ docker build -f 02-docker/develop/Dockerfile -t my-agent:develop .
$ docker run --rm -p 8000:8000 my-agent:develop
$ curl -X POST "http://localhost:8000/ask?question=What%20is%20Docker"
{"answer":"Container là cách đóng gói app để chạy ở mọi nơi. Build once, run anywhere!"}
```

### Exercise 2.3 — Multi-stage build (`02-docker/production/Dockerfile`)

- **Stage 1 `builder`:** `python:3.11-slim`, cài `gcc`, `libpq-dev`, `pip install --user` thư viện vào `/root/.local`.
- **Stage 2 `runtime`:** `python:3.11-slim`, chỉ copy `/root/.local` + `main.py` + `utils/`, tạo user non-root `appuser`, có `HEALTHCHECK`, chạy `uvicorn --workers 2`.
- **Vì sao nhỏ hơn:** base slim thay vì full; gcc, build tools, cache apt/pip ở lại stage builder, không vào image cuối.

Kích thước đo được:

```
$ docker images | grep my-agent
my-agent:advanced   2c1e7419ea46    240MB    57.4MB
my-agent:develop    223ae1338ad3   1.67GB     426MB
```

| Image | Disk usage | Content size (nén) |
|---|---|---|
| my-agent:develop (`python:3.11`, single-stage) | 1.67 GB | 426 MB |
| my-agent:advanced (`python:3.11-slim`, multi-stage) | 240 MB | 57.4 MB |
| Giảm | **~85.6%** | **~86.5%** |

Image production nhỏ hơn ~7 lần, dưới ngưỡng 500 MB → pull/deploy nhanh hơn, ít package thừa hơn nên bề mặt tấn công nhỏ hơn.

### Exercise 2.4 — Docker Compose stack

```
Client ──:80──▶ nginx ──▶ agent (FastAPI :8000)
                              ├──▶ redis  (:6379)
                              └──▶ qdrant (:6333)
   (cùng network "internal"; chỉ nginx mở port ra ngoài)
```

- 4 service: `agent`, `redis`, `qdrant`, `nginx`.
- Agent gọi redis/qdrant bằng tên service (`redis://redis:6379`, `http://qdrant:6333`) qua network nội bộ.
- `depends_on` + `condition: service_healthy` đảm bảo agent chỉ start khi redis, qdrant đã healthy.
- Nginx là reverse proxy, là cửa duy nhất mở ra ngoài.

Test qua Nginx:

```
$ curl http://localhost/health
{"status":"ok","uptime_seconds":2.7,"version":"2.0.0","timestamp":"2026-11-26T08:04:53.616358"}

$ curl -X POST http://localhost/ask -H "Content-Type: application/json" -d '{"question":"Explain microservices"}'
{"answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

## Part 3 — Cloud Deployment

### Exercise 3.2 — Deploy Render (nền tảng chính)
Deploy chính agent Part 6 (`06-lab-complete/`) bằng Render Blueprint, kèm Redis (Key Value) của Render.

- **URL:** https://day14-agent-jf3y.onrender.com
- Chi tiết, lệnh test và biến môi trường: xem [DEPLOYMENT.md](DEPLOYMENT.md)

```
$ curl ... "$BASE/health"                      → 200
$ curl ... "$BASE/ready"                       → 200
$ curl -X POST "$BASE/ask" (không key)         → 401
$ curl -X POST "$BASE/ask" -H "X-API-Key: ..." → 200
```

Log trên Render là JSON (`{"event": "startup", "environment": "production"}`), app nghe cổng 10000 do Render cấp qua `PORT`, Render gọi `/health` mỗi 5 giây.

### So sánh `railway.toml` và `render.yaml`
| | `railway.toml` | `render.yaml` (Blueprint) |
|---|---|---|
| Định dạng | TOML | YAML |
| Phạm vi | Cấu hình **một service** (build + deploy) | Khai báo **cả hạ tầng**: nhiều service, database, Redis trong một file (Infrastructure as Code) |
| Build | `builder = "DOCKERFILE"` | `runtime: docker` + `rootDir`, `dockerfilePath`, `dockerContext` |
| Health check | `healthcheckPath = "/health"` | `healthCheckPath: /health` |
| Biến môi trường | Không khai báo trong file; đặt bằng CLI `railway variables` hoặc dashboard | Khai báo ngay trong file: giá trị thường, `generateValue: true` (tự sinh secret), `sync: false` (nhập tay trên dashboard), `fromService` (lấy connection string của service khác) |
| Redis | Tạo riêng (`railway add`), rồi tham chiếu `${{Redis.REDIS_URL}}` | Khai báo `type: keyvalue` trong cùng file, nối bằng `fromService` |
| Cách deploy | `railway up` upload code từ máy | Đọc code từ GitHub, tự deploy lại khi push |

Vì sao khác: Railway hướng tới deploy nhanh từ CLI nên file chỉ cần phần build/deploy; Render Blueprint mô tả toàn bộ stack để tái tạo lại môi trường từ repo, nên secret phải được khai báo theo cách không lộ giá trị (`generateValue` / `sync: false`).

### Exercise 3.3 — Cloud Run (đọc `cloudbuild.yaml`, `service.yaml`)
Pipeline CI/CD của Cloud Build chạy 4 bước nối tiếp nhau (`waitFor`):
1. **test** — dùng `python:3.11-slim`, cài requirements và chạy `pytest`; test fail thì dừng pipeline.
2. **build** — build Docker image, gắn tag `$COMMIT_SHA` và `latest`, dùng `--cache-from` image `latest` để tận dụng layer cache.
3. **push** — đẩy image lên Container Registry (`gcr.io/$PROJECT_ID/ai-agent`).
4. **deploy** — `gcloud run deploy` image theo `$COMMIT_SHA` lên region `asia-southeast1`, `min-instances=1` (tránh cold start), `max-instances=10`, 512Mi / 1 CPU, secret lấy từ **Secret Manager** (`--set-secrets`).

`service.yaml` mô tả cùng service dạng Knative: autoscale 1–10 instance (target 80 request đồng thời mỗi instance), giới hạn CPU/RAM, secret qua `secretKeyRef`, và `livenessProbe` / `startupProbe` gọi `/health`.

## Part 4 — API Security

### Exercise 4.1 — API key (`04-api-gateway/develop`)
Chạy: `AGENT_API_KEY=secret-key-123 python app.py`

```
$ curl -i -X POST http://localhost:8000/ask -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 401 Unauthorized
{"detail":"Missing API key. Include header: X-API-Key: <your-key>"}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: wrong-key" -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 403 Forbidden
{"detail":"Invalid API key."}

$ curl -i -X POST http://localhost:8000/ask -H "X-API-Key: secret-key-123" -H "Content-Type: application/json" -d '{"question":"Hello"}'
HTTP/1.1 200 OK
{"question":"Hello","answer":"Đây là câu trả lời từ AI agent (mock). Trong production, đây sẽ là response từ OpenAI/Anthropic."}
```

- **Check key ở đâu:** hàm `verify_api_key` dùng `APIKeyHeader(name="X-API-Key", auto_error=False)`, gắn vào `/ask` bằng `Depends(verify_api_key)`. Key hợp lệ đọc từ env `AGENT_API_KEY`.
- **Sai key:** thiếu header → **401**, có header nhưng sai → **403**. (Part 6 yêu cầu cả hai trường hợp đều 401.)
- **Rotate key:** đổi biến môi trường `AGENT_API_KEY` rồi restart, không sửa code. Muốn không downtime thì cho phép cả key cũ và key mới trong một thời gian chuyển tiếp rồi mới bỏ key cũ.

### Exercise 4.2 — JWT (`04-api-gateway/production`)
Flow: client `POST /auth/token` với username/password → server trả JWT có chữ ký (chứa `username`, `role`, thời hạn) → client gửi `Authorization: Bearer <token>` → server chỉ cần xác minh chữ ký và hạn, không tra database.

```
$ TOKEN=$(curl -s -X POST http://localhost:8000/auth/token -H "Content-Type: application/json" \
    -d '{"username":"student","password":"demo123"}' | python -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

$ curl -i -X POST http://localhost:8000/ask -H "Authorization: Bearer <TOKEN>" -H "Content-Type: application/json" -d '{"question":"Explain JWT"}'
HTTP/1.1 200 OK
x-content-type-options: nosniff
x-frame-options: DENY
x-xss-protection: 1; mode=block
referrer-policy: strict-origin-when-cross-origin

{"question":"Explain JWT","answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé.","usage":{...}}
```

### Exercise 4.3 — Rate limiting
```
$ for i in {1..12}; do curl ... -w "$i: %{http_code}\n" ...; done
1: 200
2: 200
3: 200
4: 200
5: 200
6: 200
7: 200
8: 200
9: 200
10: 429
11: 429
12: 429

$ curl -i -X POST http://localhost:8000/ask -H "Authorization: Bearer <TOKEN>" ...
HTTP/1.1 429 Too Many Requests
x-ratelimit-limit: 10
x-ratelimit-remaining: 0
x-ratelimit-reset: 1795682397
retry-after: 50

{"detail":{"error":"Rate limit exceeded","limit":10,"window_seconds":60,"retry_after_seconds":50}}
```
1 request ở Exercise 4.2 + 9 request đầu của vòng lặp = 10 request trong 60 giây → request thứ 11 bị chặn.

- **Algorithm:** sliding window — mỗi user có một `deque` timestamp; mỗi lần gọi xoá các timestamp cũ hơn 60 giây rồi đếm.
- **Limit:** user 10 req/phút (`rate_limiter_user`), admin 100 req/phút (`rate_limiter_admin`).
- **Admin "bypass":** không tắt hẳn limit mà chọn limiter theo `role` trong JWT — admin (tài khoản `teacher`) dùng limiter 100 req/phút.
- **Hạn chế:** state nằm trong RAM của process → nhiều instance thì mỗi instance đếm riêng, restart là mất. Production cần chuyển sang Redis (làm ở Part 6).

### Exercise 4.4 — Cost guard
- Chi phí mỗi request tính theo token: $0.15 / 1M input, $0.60 / 1M output (giá gpt-4o-mini).
- `check_budget(user)` gọi **trước** LLM: user dùng ≥ **$1/ngày** → **402 Payment Required**; tổng hệ thống ≥ $10/ngày → 503. Dùng tới 80% budget thì log warning.
- `record_usage(user, input_tokens, output_tokens)` gọi **sau** LLM để cộng dồn; record tự reset khi sang ngày mới.
- Bản Redis (dùng cho Part 6): key `budget:<user>:<YYYY-MM-DD>`, `INCRBYFLOAT` để cộng, `EXPIRE` để tự xoá → mọi instance dùng chung, không mất khi restart.
- **Rate limit vs cost guard:** rate limit chống gọi quá *nhanh* (spam, DoS); cost guard chống tiêu quá *nhiều tiền* (câu hỏi dài, nhiều token dù gọi chậm). Cần cả hai.

## Part 5 — Scaling & Reliability

### Exercise 5.1 — Health & readiness (`05-scaling-reliability/develop`)
```
$ curl -s http://localhost:8000/health
{"status":"ok","uptime_seconds":18.9,"version":"1.0.0","environment":"development","timestamp":"2026-11-26T08:44:54.889695+00:00","checks":{"memory":{"status":"ok","used_percent":48.6}}}
$ curl -s http://localhost:8000/ready
{"ready":true,"in_flight_requests":1}
```
- **Liveness (`/health`)**: "process còn sống không?" — luôn trả 200 khi process chạy, không phụ thuộc dependency bên ngoài. Fail → platform **restart** container.
- **Readiness (`/ready`)**: "đã sẵn sàng nhận traffic chưa?" — kiểm tra dependency (Redis, DB, model đã load). Trả 503 → load balancer **ngừng route traffic** vào instance đó nhưng không restart.
- Nếu `/health` phụ thuộc Redis, Redis chết sẽ làm platform restart tất cả instance liên tục dù restart không sửa được gì → vì vậy chỉ `/ready` mới check Redis.

### Exercise 5.2 — Graceful shutdown
Gửi request rồi `kill -TERM` ngay khi request đang chạy:
```
$ python app.py > /tmp/agent.log 2>&1 &
$ curl -s -X POST "http://localhost:8000/ask?question=Long%20task" &
$ kill -TERM $PID
{"answer":"Agent đang hoạt động tốt! (mock response) Hỏi thêm câu hỏi đi nhé."}

---- log ----
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
INFO:     Shutting down
INFO:     127.0.0.1:42748 - "POST /ask?question=Long%20task HTTP/1.1" 200 OK
INFO:     Waiting for application shutdown.
2026-11-26 08:45:25,941 INFO 🔄 Graceful shutdown initiated...
2026-11-26 08:45:25,941 INFO ✅ Shutdown complete
INFO:     Application shutdown complete.
INFO:     Finished server process [19004]
2026-11-26 08:45:25,941 INFO Received signal 15 — uvicorn will handle graceful shutdown
```
Uvicorn nhận SIGTERM → ngừng nhận request mới (`Shutting down`) → request đang chạy vẫn hoàn thành với **200** → chạy phần shutdown của `lifespan` → thoát. Không request nào bị cắt ngang.

### Exercise 5.3 — Stateless design
Bản production lưu session/history trong **Redis** (`storage: redis`) thay vì dict trong RAM. Khi chạy nhiều instance, mỗi instance có RAM riêng: nếu history ở RAM thì request sau rơi vào instance khác sẽ mất ngữ cảnh, và restart/scale down là mất dữ liệu. Đưa state ra Redis thì instance nào cũng đọc được, instance có thể tắt/bật/thay thế tuỳ ý.

### Exercise 5.4 — Load balancing (Nginx + 3 instance)
```
$ docker compose -p k5-day14-scaling up -d --build --scale agent=3
$ docker compose -p k5-day14-scaling ps
k5-day14-scaling-agent-1   Up About a minute (healthy)   8000/tcp
k5-day14-scaling-agent-2   Up About a minute (healthy)   8000/tcp
k5-day14-scaling-agent-3   Up About a minute (healthy)   8000/tcp
k5-day14-scaling-nginx-1   Up About a minute             0.0.0.0:8080->80/tcp
k5-day14-scaling-redis-1   Up About a minute (healthy)   6379/tcp

$ for i in {1..10}; do curl -s http://localhost:8080/health | ... instance_id; done
instance-7ebf76
instance-142e7b
instance-1a38eb
instance-7ebf76
instance-142e7b
instance-1a38eb
instance-7ebf76
instance-142e7b
instance-1a38eb
instance-7ebf76
```
Nginx (`upstream agent_cluster { server agent:8000; }`) phân tải **round-robin** qua 3 instance. Docker DNS trả về IP của cả 3 container cho tên `agent`.

Quan sát thêm: chạy test ngay khi vừa `up` thì nhận **502 Bad Gateway** — log Nginx ghi `no live upstreams` vì các agent còn `health: starting`. Đợi agent `(healthy)` thì hết lỗi → đây là lý do cần readiness check và `depends_on: condition: service_healthy`.

### Exercise 5.5 — Test stateless
```
$ python test_stateless.py
Session ID: 3682ac06-de8a-467d-8c98-e30a3f39a425

Request 1: [instance-1a38eb]  Q: What is Docker?
Request 2: [instance-142e7b]  Q: Why do we need containers?
Request 3: [instance-1a38eb]  Q: What is Kubernetes?
Request 4: [instance-7ebf76]  Q: How does load balancing work?
Request 5: [instance-142e7b]  Q: What is Redis used for?
------------------------------------------------------------
Total requests: 5
Instances used: {'instance-7ebf76', 'instance-1a38eb', 'instance-142e7b'}
✅ All requests served despite different instances!

--- Conversation History ---
Total messages: 10
✅ Session history preserved across all instances via Redis!
```
5 câu trong cùng một session được 3 instance khác nhau xử lý, nhưng history vẫn đủ 10 message (5 user + 5 assistant) → state nằm trong Redis, không phụ thuộc instance nào phục vụ.

## Part 6 — check_production_ready.py output

Chạy trong `06-lab-complete/` (WSL2 + Docker 29.5.2, chế độ đầy đủ):

```
================================================================
  📋 Checklist Deliverable
     ✅ Dockerfile (multi-stage, < 500 MB)
     ✅ docker-compose.yml (agent + redis)
     ✅ .dockerignore
     ✅ Health check endpoint (GET /health)
     ✅ Readiness endpoint (GET /ready)
     ✅ API Key authentication
     ✅ Rate limiting
     ✅ Cost guard
     ✅ Config từ environment variables
     ✅ Structured logging
     ✅ Graceful shutdown
     ✅ Public URL ready (Railway / Render config)
----------------------------------------------------------------
  Result: 12/12 tiêu chí đạt · 41/41 checks passed
  🎉 PASS 12/12 — PRODUCTION READY! Deploy nào!
================================================================
```

Ghi chú: image 56 MB (multi-stage `python:3.11-slim`, user non-root); rate limit 429 sau 5 request và vẫn 429 sau khi restart agent (state trong Redis); `docker stop` thoát exit code 0 trong 1.0s.

## AI log

- Dùng Claude để: chia bài thành các bước theo checkpoint, giải thích Dockerfile/compose, gợi ý khung câu trả lời Part 1–2. Output terminal là do tôi tự chạy.