# Kiến Trúc Tổng Quan — `T-APIT EvalBench`

Tài liệu này dành cho kỹ sư/người đọc nắm toàn cảnh hệ thống đánh giá độ tin cậy bộ kiểm thử REST API sinh bởi AI/LLM.

```mermaid
flowchart LR
    SPEC["SUT OpenAPI + Registry (order_inventory / petclinic)"] --> GEN["Generators (replay / ollama / LLM)"]
    GEN --> EXEC["Harness: pytest_executor (inprocess / subprocess + coverage)"]
    EXEC --> FAULT["S0 Clean + Semantic Faults F01-F16"]
    FAULT --> METRICS["Metrics: T-APIT_abs/geom/penalized, OES, S_JSD, P25, Mutation"]
    METRICS --> GATE["Quality Gate & Baseline Regression Gate"]
    GATE --> OUT["Reports: JSON / Markdown / SARIF 2.1.0 / Charts"]
```

## Thành phần chính
- **SUT & Fault Catalog (`sut/`, `fault_catalog/`):** 2 microservice mẫu (`order_inventory` với 16 lỗi ngữ nghĩa `F01`–`F16`, và `external_petclinic`) dùng để đo khả năng phát hiện lỗi logic nghiệp vụ thực sự.
- **Generators & Harness (`generators/`, `harness/`):** Tái lập hoặc gọi Ollama cục bộ (`$0`), thực thi cô lập qua `subprocess` với biến môi trường allowlist, thu thập `coverage.py` và `EndpointCoverageTracker`.
- **Metrics & Statistics (`metrics/`, `stats/`):** Đo 5 chiều chất lượng (`D_EV`, `D_ST`, `D_SO`, `D_SC`, `D_HY`), kiểm định thống kê (`Kruskal-Wallis`, `Friedman`, `Kendall tau`), hiệu chuẩn đột biến (`mutation_calibration.py`) và Pareto frontier.
- **Cross-Project & PR Governance (`evalbench/`):** Chứng nhận bộ Playwright TS (`ts_playwright_certifier.py`), audit bộ pytest ngoài (`py_suite_auditor.py`), kiểm tra drift (`spec_drift.py`), và chặn tụt điểm PR (`baseline_gate.py`).
