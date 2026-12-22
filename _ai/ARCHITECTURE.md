# ARCHITECTURE.md — Bản Đồ Kiến Trúc Cho AI (`t-apit-evalbench`)

Nền tảng đánh giá độ tin cậy đa chiều (`T-APIT_abs`, `T-APIT_geom`, `OES`, `S_JSD`, `P25`) cho bộ kiểm thử REST API sinh bởi AI/LLM (`Python 3.12+`, `FastAPI`, `pytest`, `tree-sitter`, `scipy`).

- **Chi tiết đồ thị phụ thuộc & luồng dữ liệu:** Xem [`_ai/graphify/module-map.md`](./graphify/module-map.md).
- **Tài liệu kiến trúc cho người đọc:** Xem [`docs/arch/overview.md`](../docs/arch/overview.md).

## Phân Tầng Quyền Sở Hữu (Mapping vào cấu trúc Python hiện hữu)

| Tầng | Quyền sửa | Đường dẫn trong repo |
| :--- | :--- | :--- |
| **Shared Contracts** | Chỉ `Claude` tạo/sửa; `Gemini`/`Codex` chỉ đọc | `sut/app/schemas.py`, `sut/registry.py`, `fault_catalog/catalog.yaml`, `evalbench/reporting.py` |
| **Core** | Ưu tiên `Claude` | `evalbench/cli.py`, `metrics/t_apit.py`, `harness/pytest_executor.py`, `sut/app/main.py` |
| **Parallel Modules** | Chia song song (`Claude` / `Gemini` / `Codex`) | `evalbench/{baseline_gate,spec_drift,py_suite_auditor,ts_playwright_certifier}.py`, `metrics/*`, `generators/*`, `stats/*` |
| **Tests** | Theo `Target Files` trong `spec.md` | `tests/*.py`, `sut/tests/*.py` |

## Luồng Xử Lý Khép Kín
1. `generators/runner.py` sinh test từ `sut/registry.py` (`replay`/`ollama`).
2. `harness/pytest_executor.py` thực thi trên `S0` + `F01`–`F16` (`inprocess`/`subprocess` + `coverage.py`).
3. `metrics/*` tính `D_EV`, `D_ST`, `D_SO (OES)`, `D_SC`, `D_HY` -> `T-APIT` & Quality Gate.
4. `evalbench/cli.py` xuất JSON/MD/SARIF/PNG (`reporting.py`, `visualizer.py`) và chạy `compare-baseline`.
