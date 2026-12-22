# RULES.md — Luật Chung Duy Nhất Cho Cả 3 AI (`t-apit-evalbench`)

## 1. Phân Vai & Quyền Sở Hữu Mã Nguồn
- **Claude (`CLAUDE.md`):** Điều phối + Reviewer + Core/Contract Coder. Độc quyền tạo/sửa Shared Contracts (`sut/app/schemas.py`, `sut/registry.py`, `fault_catalog/catalog.yaml`, `evalbench/reporting.py`) và ưu tiên sửa Core (`evalbench/cli.py`, `metrics/t_apit.py`, `harness/pytest_executor.py`).
- **Gemini (`GEMINI.md`) & ChatGPT/Codex (`AGENTS.md`):** Coder module song song + Reviewer chéo. **Chỉ đọc** Shared Contracts; nếu cần thay đổi contract, đề xuất trong `discuss.md` để Claude quyết định.
- **Tách repo độc lập:** Tuyệt đối không import tương đối từ `../api-guard-qa-suite`. Giao tiếp liên dự án chỉ qua artifact JSON/SARIF và CLI `certify-playwright`.

## 2. Kỷ Luật Đọc Ngữ Cảnh & Thư Mục
- **Cấm tự ý đọc `_ai/archive/`:** Các task đã `DONE` trong `_ai/archive/` chỉ để lưu trữ; AI không tự ý đọc trừ khi người dùng chỉ định rõ.
- **`references/` là Read-Only:** Chỉ đọc file trong `references/` khi `spec.md` nêu tên file cụ thể.
- **Thử nghiệm nháp:** Ghi script/log nháp vào đúng thư mục `_ai/sandbox/{claude,gemini,gpt}/` (đã `.gitignore`).
- **Tài liệu người đọc vs AI:** Tài liệu cho người đặt ở `docs/arch/`; bản đồ kiến trúc cho AI đặt ở `_ai/ARCHITECTURE.md` (< 50 dòng) và `_ai/graphify/`.

## 3. Quy Trình Giao Tiếp Theo Task (`_ai/tasks/<TASK-ID>/`)
1. `spec.md`: Chốt `Yêu cầu`, `Read Scope`, `Target Files`, `Out of Scope`, `Skills`.
2. `discuss.md`: Thảo luận giải pháp kỹ thuật (tối đa **1 lượt / AI**).
3. `HANDOFF.md`: Nhật ký bàn giao trạng thái, phạm vi đã xong và bước kế tiếp.
4. `review.md`: Kiểm chéo code theo 3 nhãn bắt buộc `[BLOCKER]`, `[WARN]`, `[NIT]`.

## 4. Bất Biến Kỹ Thuật Bắt Buộc
- **Chính sách `$0` FOSS-First:** Chỉ dùng `--provider replay` hoặc `--provider ollama` cục bộ. Không tự ý gọi API LLM trả phí hay thêm dependency thương mại.
- **Lỗi ngữ nghĩa `F01`–`F16`:** Mọi fault trong `sut/app/fault_flags.py` & `fault_catalog/catalog.yaml` phải trả về HTTP `200`/`201` hợp lệ schema Pydantic (không sập `500`).
- **Không tự sửa code LLM thô:** `msr` và `csr` trong `generators/runner.py` phải phản ánh đúng đầu ra thô.
- **Kiểm chứng trước khi xong:** Chạy `pytest`, `ruff check .`, `mypy` (trên các module typed), và `evalbench.cli check-drift --enforce-gate`.
