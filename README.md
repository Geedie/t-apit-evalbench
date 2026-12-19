# T-APIT EvalBench (Dự án 01 — Python Stack)

Nền tảng đánh giá độ tin cậy đa chiều cho ca kiểm thử `REST` `API` sinh bởi `AI`/`LLM`, hiện thực hóa các khoảng trống nghiên cứu **`G1`–`G4`** và chuẩn hóa theo [`../foundation/README.md`](../foundation/README.md).

## Kiến trúc & Thành phần Chính
- **`sut/`**: Dịch vụ `Order & Inventory Microservice` (`FastAPI` + `Pydantic v2` + `SQLAlchemy` + `OpenAPI 3.1`) tích hợp 12 lỗi ngữ nghĩa có kiểm soát (`F01`–`F12`) đều trả về `HTTP 200/201` hợp lệ lược đồ.
- **`harness/`**: Cô lập môi trường thực thi lặp $k=5$ lượt (`SQLite` tạm thời cục bộ hoặc `Testcontainers` `PostgreSQL`/`Redis`), song song hóa đánh giá 12 biến thể lỗi và chạy đối chứng `Schemathesis`.
- **`metrics/`**: Tính `SCE` & $S_{\text{JSD}}$ qua `tree-sitter`, quét *API Test Smells* & bí mật tĩnh, tính `OES`, `T-APIT_abs` (cổng `CI/CD`) và `T-APIT_ent` (trọng số Shannon Entropy theo nhóm).
- **`stats/`**: Kiểm định phi tham số (*Kruskal–Wallis*, *Friedman*, *Kendall's $\tau$*), *Bootstrap CI 95%*, phân tích rủi ro đuôi `P25` và `Trusted-Tests per 1K Tokens`.

## Lệnh Chạy Trên Windows PowerShell
```powershell
.\.venv\Scripts\python.exe -m pytest -v --alluredir=reports/allure-results
.\.venv\Scripts\python.exe -m evalbench.cli run --provider replay --runs 5 --output reports --enforce-gate
```
