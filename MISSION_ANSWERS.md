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

## Part 4 — API Security

## Part 5 — Scaling & Reliability

## Part 6 — check_production_ready.py output

## AI log

- Dùng Claude để: chia bài thành các bước theo checkpoint, giải thích Dockerfile/compose, gợi ý khung câu trả lời Part 1–2. Output terminal là do tôi tự chạy.