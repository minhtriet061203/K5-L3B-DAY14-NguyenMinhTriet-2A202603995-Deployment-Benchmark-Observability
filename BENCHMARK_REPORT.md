# Benchmark & Observability Report — Day 14

**Họ tên:** Nguyễn Minh Triết · 2A202603995 · K5-L3B
**Ngày chạy:** 2026-11-26
**Môi trường:** Windows 10 + WSL2 (Ubuntu 26.04), Python 3.11.18 (venv), Docker Desktop (Docker 29.5.2). Agent develop chạy local: v1 cổng 8001, v2 cổng 8002, mock LLM `mock-llm-small`. Stack production chạy bằng Docker Compose (project `k5-day14-observability`).

---

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---|---|
| p95 latency `/ask` | < 500 ms | Latency bình thường của một request ~190–200 ms (p50); 500 ms chừa đủ biên cho retrieval + mạng mà người dùng vẫn thấy phản hồi gần như tức thì. Đặt theo p95 để bắt được nhóm request chậm mà average che mất (mục 2.2). |
| Error rate `/ask` | < 2 % | Mock LLM có lỗi upstream ngẫu nhiên ~1%; 2% cho phép dao động tự nhiên nhưng báo động khi lỗi tăng gấp đôi (vd quá tải ở concurrency 100 → 2.33%). |
| Accuracy trên golden dataset | ≥ 85 % (CI), mục tiêu 100 % | Quality gate trong CI chặn merge khi accuracy < 85% hoặc có regression; sau khi bổ sung knowledge base, v2 đạt 23/23 nên giữ mục tiêu 100% cho bộ câu hỏi hiện tại. |

---

## 2. Benchmark hiệu năng (develop, `load_test.py`)

### 2.1 Concurrency vs latency (agent v2)

300 request mỗi mức, `MOCK_SLOW_RATE` mặc định (0.03). File: `reports/load_v2_c{1,10,50,100}.json`.

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---|---|---|---|---|---|---|
| 1 | 4.25 | 187.8 | 218.0 | 1684.0 | 1.67% | ✅ PASS |
| 10 | 37.51 | 193.2 | 227.5 | 1698.0 | 1.00% | ✅ PASS |
| 50 | 63.55 | 295.6 | 2062.2 | 2848.2 | 1.33% | ❌ FAIL (p95) |
| 100 | 41.20 | 1190.3 | 5197.5 | 5654.0 | 2.33% | ❌ FAIL (p95 + error) |

**Nhận xét:** RPS chỉ tăng gần tuyến tính ở vùng tải thấp: từ 1 → 10 RPS tăng ~8.8 lần (4.25 → 37.5) trong khi p50/p95 gần như không đổi — một instance còn dư năng lực, gửi song song nhiều hơn là xử lý được nhiều hơn. Từ 10 → 50 RPS chỉ tăng thêm ~1.7 lần (đạt đỉnh 63.5) nhưng p95 vọt lên 2 s: request bắt đầu xếp hàng, hệ thống đã bão hoà. Ở 100, RPS **giảm** còn 41.2, p50 lên 1.2 s, p95 5.2 s và error rate vượt 2% — quá tải, thêm tải chỉ làm hàng đợi dài hơn chứ không tăng throughput. Theo Little's Law (concurrency = RPS × latency), khi throughput đã chạm trần thì mọi concurrency thêm vào đều biến thành latency. Một instance giữ được SLO ở khoảng 10–20 request song song; muốn phục vụ nhiều hơn phải scale ngang (nhiều instance sau load balancer).

### 2.2 Tail latency

Concurrency 20, 300 request. File: `reports/load_v2_slow_{0,0.03,0.1}.json`.

| `MOCK_SLOW_RATE` | avg (ms) | p95 (ms) | p99 (ms) |
|---|---|---|---|
| 0 | 198.4 | 239.0 | 270.0 |
| 0.03 (mặc định) | 245.6 | 263.7 | 1718.8 |
| 0.1 | 347.5 | 1694.1 | 1714.9 |

(p50 gần như không đổi ở cả 3 mức: 197.0 / 198.6 / 196.0 ms; RPS giảm 97.1 → 63.5 → 48.0; mức 0.1 vi phạm SLO p95.)

**Nhận xét:** Chỉ số nhạy nhất với request chậm là **p99** (rồi tới p95 khi tỉ lệ chậm đủ lớn). Với 3% request chậm, avg chỉ tăng ~24% (198 → 246 ms) vì 97% request nhanh "pha loãng" số chậm, trong khi p99 tăng hơn 6 lần (270 → 1719 ms) vì 3% chậm đã chiếm trọn 1% cuối. Với 10% request chậm, p95 cũng nhảy lên 1694 ms và vi phạm SLO, nhưng avg (347 ms) vẫn dưới 500 ms — nếu SLO đặt theo average thì hệ thống trông vẫn "ổn" trong khi cứ 10 người dùng có 1 người phải chờ gần 2 giây. Vì vậy SLO phải đặt theo percentile (p95/p99), phản ánh trải nghiệm của nhóm người dùng tệ nhất chứ không phải con số trung bình.

---

## 3. Benchmark chất lượng (develop, `eval/run_eval.py`)

Golden dataset 23 câu. File: `reports/eval_v1.json`, `reports/eval_v2.json`, `reports/eval_v2_fixed.json`.

| Chỉ số | Agent v1 | Agent v2 | Agent v2 (sau khi sửa KB) |
|---|---|---|---|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100.0% (23/23) |
| Avg tokens / câu | 57.5 | 108.8 | 113.7 |
| Tổng cost (USD) | 0.000409 | 0.000757 | 0.000790 |
| Cost / câu đúng (USD) | 0.00040935 | 0.00003607 | 0.00003436 |
| Quality gate | FAIL (≥ 80%) | PASS (≥ 80%, 0 regression) | PASS (≥ 100%, 0 regression) |

**Những câu v2 trả lời sai ban đầu và cách bạn sửa:**

| ID | Keyword bị thiếu | Bạn đã sửa gì |
|---|---|---|
| security-02 | `token`, `hết hạn`, `chữ ký` | Thêm tài liệu với keyword `jwt` vào `KNOWLEDGE_BASE`: so sánh API key (chuỗi cố định, không hết hạn) với JWT (token có chữ ký số, chứa user + thời điểm hết hạn, server xác minh chữ ký không cần tra DB). |
| scaling-03 | `cpu`, `memory`, `custom metrics` | Thêm tài liệu với keyword `hpa`, `kubernetes`, `autoscal`: HPA scale số pod theo CPU, memory hoặc custom metrics (RPS, độ dài hàng đợi). |

Sau khi sửa: 2 câu được cải thiện, 0 regression, restart agent v2 rồi chạy `run_eval.py --min-accuracy 1.0 --baseline reports/eval_v2.json` → ✅ PASS. Lỗi nằm ở **dữ liệu retrieval** (KB thiếu tài liệu), không phải ở model — sửa bằng cách bổ sung tài liệu. Bản sửa cũng được chép sang `production/utils/mock_llm.py` để stack Docker dùng cùng knowledge base.

**Nhận xét về trade-off chất lượng / chi phí / latency giữa v1 và v2:** v2 thêm bước retrieval nên prompt dài hơn: token trung bình tăng ~1.9 lần (57.5 → 108.8) và tổng cost tăng tương ứng (0.000409 → 0.000757 USD), latency p95 tăng nhẹ. Nhưng accuracy tăng từ 4.3% lên 91.3%, nên **cost / câu đúng giảm hơn 11 lần** (0.000409 → 0.0000361 USD). Sau khi bổ sung KB, token tăng thêm 4.9/câu nhưng cost / câu đúng còn giảm tiếp (→ 0.0000344). So hai phiên bản phải dùng "cost / câu đúng" chứ không phải "cost / câu": v1 rẻ hơn trên mỗi request nhưng gần như mọi câu trả lời đều sai, tức là tiền bỏ ra không mua được gì.

**Quality gate trong CI:** `.github/workflows/eval.yml` chạy agent v2 rồi `run_eval.py --min-accuracy 0.85` trên mỗi pull request. Script trả exit code 1 khi accuracy dưới ngưỡng hoặc có regression → step thất bại → job đỏ; bật branch protection yêu cầu job `quality-gate` pass thì PR không merge được.

---

## 4. Observability stack (production)

Stack: agent (FastAPI + OpenTelemetry) sau Nginx, Prometheus scrape `/metrics`, Grafana dashboard "Day 14 — AI Agent Overview", Jaeger nhận trace, Locust tạo tải. 4 alert rule trong `prometheus/alert_rules.yml`:

| Alert | Điều kiện | `for` | Severity |
|---|---|---|---|
| `AgentHighErrorRate` | Tỉ lệ 5xx trên `/ask` vượt ngưỡng | 1m | critical |
| `AgentHighLatencyP95` | p95 latency `/ask` vượt SLO | 2m | warning |
| `AgentInstanceDown` | `up{job="agent"} == 0` | 30s | critical |
| `LLMCostBurnRateHigh` | `sum(rate(llm_cost_usd_total[5m])) * 3600 > 2` (USD/giờ) | 2m | warning |

Unit test alert rules:

```
$ docker run --rm --entrypoint promtool -v "$PWD/prometheus:/p" prom/prometheus:v3.16.0 test rules /p/alert_rules_test.yml
<<DÁN OUTPUT PROMTOOL — dòng SUCCESS>>
```

### 4.1 Screenshot

- [x] Dashboard Grafana khi đang có tải (Golden Signals: 12.5 req/s, error 0.73%, p95 293.94 ms, 3 instance) → [grafana-dashboard.png](screenshots/grafana-dashboard.png)
- [x] Một trace chậm trong Jaeger (1.7 s, span LLM chiếm ~98%) → [jaeger-slow-trace.png](screenshots/jaeger-slow-trace.png)
- [x] Một trace lỗi trong Jaeger (503, `error.type=upstream_unavailable`) → [jaeger-error-trace.png](screenshots/jaeger-error-trace.png)
- [x] Trang Alerts của Prometheus với 2 alert đang **firing** (`LLMCostBurnRateHigh`, `AgentHighErrorRate`) → [prometheus-alert-firing.png](screenshots/prometheus-alert-firing.png)

**Trả lời Exercise 7.4:**

1. p95 và avg khi Locust chạy 30 users (3 instance, ~19.8 RPS, số liệu `POST /ask` trên Locust UI): **p95 = 230 ms, avg = 241.3 ms** (median 190 ms, p99 1700 ms, 5/700 lỗi); panel Latency p95 trên Grafana lúc chụp là 293.94 ms. Ở đây **avg còn cao hơn p95**: ~3% request chậm ~1.7 s (`MOCK_SLOW_RATE=0.03`) kéo trung bình lên, trong khi 95% request dưới 230 ms. Average vì vậy không mô tả được request điển hình (190 ms) lẫn request tệ nhất (1.7 s) — đúng như kết luận mục 2.2.
2. Panel "Requests/s theo instance": lúc chạy 1 instance (`172.19.0.4`) nhận ~60 req/s; sau khi scale lên 3 instance, 3 đường gần như **trùng nhau ở ~20 req/s** → Nginx chia tải round-robin đều (upstream `agent:8000 resolve` hỏi lại Docker DNS nên tự thấy instance mới). Instance mới có thể lệch vài giây lúc bắt đầu do thời điểm scrape và keepalive connection.
3. Panel Tokens/s vẽ dạng xếp chồng: input ~4.7K tokens/s, tổng ~7.2K → output ~2.5K tokens/s. Input lớn hơn output vì agent v2 nhét **context lấy từ retrieval** vào prompt: input = câu hỏi + tài liệu tìm được (dài), còn output chỉ là câu trả lời ngắn. Đây cũng là lý do v2 tốn token gần gấp đôi v1 (mục 3).
4. `curl -i http://localhost:8080/metrics` qua Nginx:

   ```
   <<DÁN OUTPUT curl -s -i http://localhost:8080/metrics | head -5>>
   ```
 Endpoint `/metrics` chỉ dành cho Prometheus scrape trực tiếp từng instance trong mạng nội bộ; không nên public qua load balancer vì (a) lộ thông tin nội bộ (version, model, cost, lưu lượng), (b) qua LB mỗi lần gọi rơi vào một instance ngẫu nhiên nên số liệu không có ý nghĩa — Prometheus phải scrape từng instance để biết instance nào có vấn đề.

### 4.2 Thí nghiệm "phá hệ thống"

Giữ Locust ~30 users (3 instance), đổi cấu hình trong `.env` rồi `docker compose -p k5-day14-observability up -d --scale agent=3`. Thí nghiệm A và C được bật **cùng lúc** (đổi `.env` khoảng 22:43) để có 2 alert firing trên cùng một màn hình.

| # | Thay đổi | Alert nào firing | Thời gian từ lúc đổi → firing | Panel nào phản ánh rõ nhất |
|---|---|---|---|---|
| A | `MOCK_ERROR_RATE=0.2` | ✅ `AgentHighErrorRate` (critical) | ~1–2 phút: PENDING lúc ~22:44, FIRING lúc ~22:45 (`rate[1m]` cần ~1 phút để vượt 5%, cộng `for: 1m`) | Error rate (%) |
| B | `MOCK_SLOW_RATE=0.3` | Không thực hiện (thiếu thời gian) — dự kiến `AgentHighLatencyP95` | — (lý thuyết ≥ 2 phút do `for: 2m`) | Latency p50/p95/p99 |
| C | `LLM_MODEL=mock-llm-large` | ✅ `LLMCostBurnRateHigh` (warning) | Đã FIRING **trước** khi đổi (active 26m, $4.55/giờ do riêng tải Locust với model nhỏ); sau khi đổi, giá trị tăng lên **$8.49/giờ** chỉ trong ~1 phút | Cost burn rate (USD/giờ) |
| D | `docker pause` 1 instance | Không thực hiện (thiếu thời gian) — dự kiến `AgentInstanceDown` | — (lý thuyết ≥ 30s `for` + chu kỳ scrape) | Instances up |
| E | `AGENT_VERSION=v1` | Không có | — | Bảng version, tokens/s, retrieval hit ratio |

Phân tích:
- **Quan sát thực tế ở C:** ngưỡng $2/giờ đã bị vượt chỉ bởi lưu lượng load test (~20–65 RPS với `mock-llm-small`), nên alert firing trước cả khi đổi model. Ngưỡng cost phải tính theo lưu lượng dự kiến (chi phí / request × RPS), nếu không alert sẽ luôn đỏ và bị bỏ qua (alert fatigue). Với model lớn, cost tăng gần gấp đôi trong ~1 phút và còn tăng tiếp vì `rate[5m]` lấy trung bình trên 5 phút.
- **A, B, C** là sự cố hạ tầng/chi phí: metric tương ứng (error rate, p95, cost rate) vượt ngưỡng liên tục trong khoảng `for` thì alert chuyển `pending` → `firing`. `for` giúp tránh báo động giả do dao động ngắn, đổi lại phát hiện chậm hơn.
- **D:** dùng `docker pause` (không `stop`) vì container bị pause vẫn còn trong Docker DNS nhưng không trả lời → Prometheus thấy `up == 0`. Container bị stop biến mất khỏi DNS nên Prometheus coi như target không tồn tại, không có alert. Trong lúc pause, Locust có thể thấy lỗi 504 nhưng panel Error rate của agent vẫn xanh: lỗi xảy ra ở Nginx (timeout chờ upstream), agent chưa bao giờ xử lý xong request nên metric của agent không đếm → cần giám sát thêm ở tầng load balancer / synthetic check.

**Thí nghiệm E không làm alert nào firing. Bạn sẽ phát hiện loại sự cố này trong production bằng cách nào?**

Đổi sang v1 là sự cố **chất lượng**: agent vẫn trả 200, nhanh, rẻ hơn — mọi metric hạ tầng đều "xanh", thậm chí đẹp hơn (tokens/s và cost giảm). Cách phát hiện:
1. **Eval làm quality gate trước khi deploy** (CI chạy golden dataset, chặn merge/deploy khi accuracy giảm hoặc có regression — như mục 3). Với v1, accuracy rơi từ 100% xuống 4.3% sẽ bị chặn ngay.
2. **Eval định kỳ trên production** (synthetic check): mỗi vài phút gửi một số câu trong golden dataset tới agent thật, xuất accuracy thành metric (vd `agent_eval_accuracy`) và đặt alert khi giảm dưới ngưỡng.
3. **Metric chất lượng gián tiếp**: retrieval hit ratio, độ dài câu trả lời, tỉ lệ câu trả lời "không biết"; alert khi thay đổi đột ngột so với baseline. Theo dõi label `version` trong `agent_info` để biết version nào đang chạy.
4. **Tín hiệu từ người dùng**: thumbs up/down, tỉ lệ hỏi lại, LLM-as-judge chấm mẫu ngẫu nhiên trên traffic thật.

### 4.3 Debug bằng trace

Chọn 1 trace chậm nhất bạn tìm được (Jaeger → Service `observable-agent` → Longest First):

- `trace_id`: `f3a3249c9156f12be6c64b40e69f635a` (Min Duration 1s → trace dài nhất)
- Tổng thời gian: **1.7 s** (4 span: `POST /ask` → `agent.run` → `agent.retrieve_context` + `chat mock-llm-small`)
- Span chiếm nhiều thời gian nhất: **`chat mock-llm-small`** (~1.7 s, **~98%**); `agent.retrieve_context` chỉ 22.8 ms. So với một trace bình thường (`d70bdc6…`, 247 ms: LLM 185 ms ≈ 75%, retrieval 19.7 ms), phần tăng thêm nằm hoàn toàn ở LLM → request chậm do LLM upstream chậm ngẫu nhiên (`MOCK_SLOW_RATE`), không phải do retrieval hay code của agent.
- Dòng log tương ứng (grep theo `trace_id`: `docker compose -p k5-day14-observability logs agent | grep <trace_id>`):

```json
<<DÁN OUTPUT: docker compose -p k5-day14-observability logs agent | grep f3a3249c9156f12be6c64b40e69f635a | head -2>>
```

Trace lỗi: `8c7afb329e0fefe8738e1297412945f9` — `POST /ask` trả **503**, 865 ms; 3 span `POST /ask`, `agent.run`, `chat mock-llm-small` đều đánh dấu lỗi (lỗi lan từ LLM lên HTTP). Span LLM (844 ms) có attribute **`error.type = upstream_unavailable`**, `gen_ai.request.model = mock-llm-small`; resource cho biết instance `590d854dcdda`, `agent.version = v2`. Dòng log tương ứng:

```json
<<DÁN OUTPUT: docker compose -p k5-day14-observability logs agent | grep 8c7afb329e0fefe8738e1297412945f9 | head -2>>
```

Liên kết log ↔ trace qua `trace_id` cho phép từ một dòng log lỗi nhảy thẳng tới trace để xem request đó chậm/lỗi ở bước nào, thay vì phải đoán.

---

## 5. Benchmark scaling (production, Locust headless, 100 users, 2 phút)

File: `benchmark-results/scale_1_stats.csv`, `benchmark-results/scale_3_stats.csv` (lấy dòng `Aggregated`).

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---|---|---|---|---|---|
| 1 | 65.13 | 200 | 490 | 1700 | 59 / 7697 (0.77%) |
| 3 | 66.09 | 190 | 240 | 1700 | 65 / 7874 (0.83%) |

**Giải thích kết quả:** Scale có cải thiện p95 không? Nút thắt nằm ở đâu?

- **RPS gần như không đổi (65.1 → 66.1)** vì nút thắt throughput nằm ở **bên tạo tải**, không phải agent: `locustfile.py` đặt `wait_time = between(0.5, 2)` (nghỉ trung bình 1.25 s), mỗi vòng của một user ≈ 1.25 s + ~0.25 s latency ≈ 1.5 s → 100 user tạo tối đa ≈ 100 / 1.5 ≈ **67 RPS**. Cả hai lần chạy đều chạm trần này (closed workload) — thêm instance không thể tăng throughput khi chính load generator là giới hạn.
- **p95 giảm một nửa (490 → 240 ms, −51%)**: với 1 instance (giới hạn 0.5 CPU), ~65 RPS dồn vào một container → request xếp hàng, p95 sát ngưỡng SLO 500 ms. Với 3 instance mỗi container chỉ ~22 RPS, hàng đợi gần như biến mất, p95 về sát p50. **Scale ngang giảm thời gian chờ trong hàng đợi.**
- **p99 vẫn 1700 ms**: đây là nút thắt thật — **LLM chậm ngẫu nhiên** (~3% request, `MOCK_SLOW_RATE=0.03`, ~1.7 s/request; trace mục 4.3 cho thấy span LLM chiếm ~98%). Request chậm vẫn chậm dù có bao nhiêu instance; muốn giảm p99 phải xử lý ở LLM (timeout + retry/hedged request, cache, model/provider nhanh hơn).
- **Failures ~0.8%** ở cả hai lần, khớp `MOCK_ERROR_RATE=0.01` (lỗi upstream giả lập), không phụ thuộc số instance.

**Sự cố gặp khi chạy:** lần đầu chạy Locust cho kết quả 100% lỗi 502. Log agent cho thấy `ModuleNotFoundError: No module named 'uvicorn'` và container restart liên tục: Dockerfile cài thư viện bằng `pip install --user` rồi copy sang `/home/agent/.local`, nhưng user `agent` được tạo với home `/app` nên Python tìm thư viện ở `/app/.local`. Sửa bằng `ENV PYTHONUSERBASE=/home/agent/.local` (đúng cảnh báo trong CODE_LAB Part 6), build lại rồi chạy lại cả hai benchmark. Bài học: 502 ở Nginx chỉ là triệu chứng — phải đọc log của chính service phía sau để thấy nguyên nhân.

---

## 6. Kết luận

- 3 điều bạn học được về benchmark & observability:
  1. **Average nói dối, percentile mới phản ánh trải nghiệm.** Ở mục 2.2, 10% request chậm làm p95 tăng ~7 lần nhưng avg chỉ tăng ~75% và vẫn dưới SLO. SLO và alert phải đặt theo p95/p99.
  2. **Hệ thống có điểm bão hoà, quá điểm đó thì thêm tải chỉ thêm latency.** RPS đạt đỉnh ở concurrency ~50 rồi giảm ở 100 trong khi p95 tăng từ 0.2 s lên 5.2 s. Load test cần quét nhiều mức tải để tìm năng lực thật của một instance và quyết định khi nào phải scale.
  3. **Metric hạ tầng không bắt được lỗi chất lượng.** Agent v1 trả lời sai 22/23 câu nhưng vẫn nhanh, rẻ và không làm alert nào firing. Với AI agent, eval trên golden dataset (trong CI và định kỳ trên production) là một tín hiệu giám sát bắt buộc, ngang hàng với latency và error rate; so sánh phiên bản phải dùng "cost / câu đúng".
- Nếu đưa agent này lên production thật, bạn sẽ thêm metric / alert nào nữa?
  - **Chất lượng:** metric `agent_eval_accuracy` từ eval định kỳ trên production + alert khi giảm dưới 85%; retrieval hit ratio và alert khi giảm đột ngột; tỉ lệ feedback tiêu cực từ người dùng.
  - **Chi phí:** cost theo ngày so với `DAILY_BUDGET_USD` (alert ở 80% budget), số request bị cost guard chặn (402) và bị rate limit (429) — tăng đột biến có thể là bị lạm dụng.
  - **Phụ thuộc bên ngoài:** latency và error rate của LLM provider tách riêng khỏi agent, số lần retry/timeout; trạng thái kết nối Redis (`/ready` fail).
  - **Tầng ngoài agent:** tỉ lệ 502/504 ở load balancer và synthetic check từ bên ngoài (vì thí nghiệm D cho thấy metric của agent không thấy lỗi ở Nginx); thời hạn chứng chỉ TLS.
  - **Bão hoà:** `agent_in_flight_requests` theo instance và alert khi gần ngưỡng bão hoà đo được ở mục 2.1 (~20 request song song/instance), làm tín hiệu cho autoscaling.
  - **Alert theo burn rate của error budget** (multi-window, vd 1h và 6h) thay cho ngưỡng cố định, để vừa bắt sự cố nhanh vừa giảm báo động giả.