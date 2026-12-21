# T-APIT EvalBench

[![CI](https://github.com/Geedie/t-apit-evalbench/actions/workflows/evalbench-ci.yml/badge.svg)](https://github.com/Geedie/t-apit-evalbench/actions/workflows/evalbench-ci.yml)
[![GitHub Pages](https://img.shields.io/badge/Reports-GitHub%20Pages-0969da)](https://geedie.github.io/t-apit-evalbench/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)

Nền tảng đánh giá độ tin cậy đa chiều (`T-APIT_abs`, `T-APIT_ent`, `OES`, `SCE`, `S_JSD`, `P25`) cho bộ kiểm thử REST API sinh bởi AI/LLM, đồng thời cung cấp CLI kiểm định chất lượng tĩnh cho bất kỳ bộ kiểm thử **pytest** hoặc **Playwright TypeScript** nào. Chuẩn hóa theo các đề cương **ISTQB® CT-AI v2.0 GA**, **CT-GenAI v1.1**, **CTAL-AT v2.0 GA** và **CTAL-ATT v1.1**.

- **Cổng báo cáo trực tuyến (Allure HTML & Charts):** https://geedie.github.io/t-apit-evalbench/
- **Báo cáo Allure HTML trực tiếp:** https://geedie.github.io/t-apit-evalbench/allure/

---

## 1. Cài Đặt Nhanh

```bash
# Cài trực tiếp từ source (khuyên dùng)
pip install .

# Hoặc cài trực tiếp từ GitHub vào một dự án khác
pip install git+https://github.com/Geedie/t-apit-evalbench.git
```

Hoặc chạy qua **Docker** (`$0` offline replay):
```bash
docker build -t t-apit-evalbench .
docker run --rm -v "${PWD}/reports:/reports" t-apit-evalbench
```

---

## 2. Ba Chế Độ Ứng Dụng Thực Tế (`t-apit-eval` CLI)

### 1) Kiểm định nhanh bất kỳ bộ `pytest` API nào (`audit-python`)
Quét smells (`empty_tests`, `status_only_tests`, `tautological_oracles`, `assertion_roulette`), bí mật tĩnh (`JWT`/`Bearer`/keys), tính nhất quán AST (`SCE`/`S_JSD`), và áp Quality Gate:
```bash
t-apit-eval audit-python --suite-dir path/to/tests --output reports --enforce-gate
```

### 2) Chứng nhận bộ `Playwright TypeScript` (`certify-playwright`)
Phân tích tĩnh AST TypeScript của các file `*.spec.ts`, kiểm tra bất biến bảo mật/quan sát (`BOLA`, `BOPLA`, `BFLA`, `traceparent`, `Zod`, `MCP HITL`), và hợp nhất kết quả runtime gates:
```bash
t-apit-eval certify-playwright --suite-dir path/to/playwright/tests --output reports
```

### 3) Chạy Benchmark Đánh Giá Độ Tin Cậy AI (`run`)
Đánh giá 16 lỗi ngữ nghĩa có kiểm soát (`F01`–`F16`, gồm lỗi đồng thời & metamorphic, đều trả về `HTTP 200/201` hợp lệ OpenAPI) đối chứng với `Schemathesis`:
```bash
# Offline tái lập ($0)
t-apit-eval run --provider replay --runs 5 --output reports --enforce-gate

# Chạy với SLM cục bộ qua Ollama ($0)
t-apit-eval run --provider ollama --models qwen2.5-coder:7b --executor-mode subprocess --runs 10 --output reports
```

---

## 3. Ngưỡng Quality Gate Mặc Định
- `t_apit_abs >= 0.75` (trọng số: `D_EV=0.20`, `D_ST=0.20`, `D_SO=0.30`, `D_SC=0.15`, `D_HY=0.15`)
- `d_so (OES) >= 0.80`
- `nfr >= 0.99`
- `empty_tests == 0`, `tautological_oracles == 0`, `hardcoded_secrets == 0`

## 4. Kiến Trúc Mô-đun
- `sut/`: FastAPI Order & Inventory Microservice + 16 lỗi ngữ nghĩa (`F01`–`F16`) & SUT ngoại suy `external_petclinic`.
- `generators/`: Prompt Jinja2 (`zero_shot`, `few_shot`, `coc`, `combined`) & client (`replay`, `ollama`, `gemini`, `openai`).
- `harness/`: Thực thi cô lập (`inprocess`/`subprocess` + `coverage.py` + `EndpointCoverageTracker`) & `Schemathesis` baseline.
- `metrics/` & `stats/`: `T-APIT_abs`, `T-APIT_ent`, `T-APIT_geom`/`T-APIT_penalized`, `OES`, `mutation_calibration`, `failure_taxonomy`, `tree-sitter` `SCE`/`S_JSD`, kiểm định phi tham số (*Kruskal–Wallis*, *Friedman*, *Kendall's τ*), Pareto frontier, và 4 biểu đồ.
