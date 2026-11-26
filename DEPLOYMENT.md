# Deployment Information

## Public URL
https://day14-agent-jf3y.onrender.com

## Platform
Render (Blueprint `06-lab-complete/render.yaml`), gói free:
- `day14-agent` — Web Service, runtime Docker, build từ `06-lab-complete/Dockerfile` (`rootDir: 06-lab-complete`)
- `day14-redis` — Key Value (Redis), chỉ nhận kết nối nội bộ (`ipAllowList: []`)

Agent nghe theo biến `PORT` do Render cấp (cổng 10000), health check của Render gọi `GET /health`.

## Test Commands

```bash
BASE="https://day14-agent-jf3y.onrender.com"
AGENT_API_KEY="<key trong Render → day14-agent → Environment>"

# Health check
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/health"     # 200 — {"status":"ok"}

# Readiness (kết nối Redis)
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/ready"      # 200 — {"status":"ready"}

# Không có API key → bị chặn
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' -d '{"question":"Hello"}'   # 401

# Có API key → trả lời
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$BASE/ask" \
  -H 'Content-Type: application/json' -H "X-API-Key: $AGENT_API_KEY" \
  -d '{"question":"Hello"}'                                         # 200
```

Kết quả chạy ngày 2026-11-26:

```
200
200
401
200
```

## Environment Variables Set
Đặt trên Render qua Blueprint, **không ghi trong code / repo**:

| Biến | Giá trị / nguồn |
|---|---|
| `ENVIRONMENT` | `production` |
| `AGENT_API_KEY` | `generateValue: true` — Render tự sinh, xem trong tab Environment |
| `REDIS_URL` | `fromService` → connection string của `day14-redis` |
| `RATE_LIMIT_PER_MINUTE` | `10` |
| `DAILY_BUDGET_USD` | `1.0` |
| `PORT` | Render tự cấp (10000) |

## Screenshots
- [Dashboard — agent + Redis](screenshots/dashboard.png)
- [Service running — logs](screenshots/running.png)
- [Test results — 200/200/401/200](screenshots/test.png)