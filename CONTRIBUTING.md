# Hướng Dẫn Đóng Góp (`t-apit-evalbench`)

Cảm ơn bạn đã đóng góp cho **`t-apit-evalbench`** — nền tảng đánh giá độ tin cậy đa chiều (`T-APIT_abs`, `T-APIT_ent`, `OES`, `SCE`, `S_JSD`, `P25`) cho bộ kiểm thử REST API sinh bởi AI/LLM.

## 1. Thiết Lập Môi Trường Cục Bộ
Yêu cầu **Python 3.11+** (CI dùng `3.12`):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Tùy chọn mở rộng: `.[mutation]` (cài `mutmut`) hoặc `.[docker]` (cài `testcontainers`, `psycopg`, `redis`).

## 2. Lệnh Kiểm Chứng Bắt Buộc
```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m evalbench.cli run --provider replay --runs 5 --output reports --enforce-gate
```

## 3. Bất Biến & Quy Ước
- **Lỗi ngữ nghĩa `F01`–`F12`:** Mọi lỗi tiêm vào `sut/app/fault_flags.py` và `fault_catalog/catalog.yaml` phải trả về `HTTP 200/201` hợp lệ schema Pydantic (không làm sập server `500`).
- **Tính trung thực của metric:** Không tự động sửa mã LLM thô trong `generators/runner.py` trước khi đo `msr` và `csr`.
- **Chính sách `$0`:** Mặc định chỉ chạy `--provider replay` (offline) hoặc `--provider ollama` (cục bộ miễn phí) trong test và CI.

## 4. Giấy Phép
Mọi đóng góp được phát hành theo **MIT License** (`LICENSE`).
