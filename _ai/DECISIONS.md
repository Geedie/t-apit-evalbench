# DECISIONS.md — Nhật Ký Quyết Định Kỹ Thuật (`t-apit-evalbench`)

| ID | Ngày | Quyết định | Lý do & Hệ quả |
| :--- | :--- | :--- | :--- |
| **ADR-001** | 2026-12 | Mọi semantic fault (`F01`–`F16`) phải hợp lệ schema OpenAPI/Pydantic | Chứng minh schema fuzzing (`Schemathesis`) không bắt được lỗi logic nghiệp vụ; giữ `HTTP 200/201` khi tiêm lỗi. |
| **ADR-002** | 2026-12 | Mô hình tổng hợp phi bù trừ (`T-APIT_geom`, `T-APIT_penalized`) & chính sách `$0` | Ngăn lách điểm khi một chiều bằng `0`; mặc định chạy `replay` hoặc `ollama` cục bộ không tốn phí API. |
| **ADR-003** | 2026-12 | Tách repo độc lập, giao tiếp qua JSON/SARIF 2.1.0 | `certify-playwright` và `audit-python` đọc artifact độc lập để `split-repos.ps1` hoạt động sạch. |
| **ADR-004** | 2026-12 | Zero-Regression PR Baseline Gate (`compare-baseline`, `--changed-files`) | Cho phép áp dụng lên legacy repo bằng cách chặn tụt điểm so với `main` và chỉ quét file thay đổi trên PR. |
