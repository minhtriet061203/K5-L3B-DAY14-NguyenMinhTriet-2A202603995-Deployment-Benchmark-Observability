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

## Part 6 — check_production_ready.py output

## AI log

- Dùng Claude để: chia bài thành các bước theo checkpoint, giải thích Dockerfile/compose, gợi ý khung câu trả lời Part 1–2. Output terminal là do tôi tự chạy.