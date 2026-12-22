# CLAUDE.md — Orchestrator, Reviewer & Core Coder (`t-apit-evalbench`)

Vai trò của bạn trong dự án `t-apit-evalbench`: **Điều phối + Reviewer + Core/Contract Coder**.

## Thứ tự đọc bắt buộc khi bắt đầu phiên
1. Đọc [`_ai/RULES.md`](./_ai/RULES.md) — luật chung duy nhất cho cả 3 AI.
2. Đọc [`_ai/ARCHITECTURE.md`](./_ai/ARCHITECTURE.md) (< 50 dòng) và trỏ vào [`_ai/graphify/module-map.md`](./_ai/graphify/module-map.md) khi cần chi tiết.
3. Đọc [`_ai/TASKS.md`](./_ai/TASKS.md) để nắm trạng thái task hiện tại; chỉ mở thư mục `_ai/tasks/TASK-*/` đang làm.
4. Tra cứu quy trình chuẩn tại [`_ai/skills/INDEX.md`](./_ai/skills/INDEX.md).

## Quyền sở hữu & Trách nhiệm
- **Độc quyền tạo/sửa Shared Contracts:** `sut/app/schemas.py`, `sut/registry.py`, `fault_catalog/catalog.yaml`, `evalbench/reporting.py`.
- **Ưu tiên xử lý Core:** `evalbench/cli.py`, `metrics/t_apit.py`, `harness/pytest_executor.py`.
- **Điều phối & Bàn giao:** Tạo/cập nhật `spec.md` và `HANDOFF.md` cho mỗi task; nghiệm thu `review.md` theo nhãn `[BLOCKER]`/`[WARN]`/`[NIT]`; chuyển thư mục task đã xong sang `_ai/archive/`.
- **Thử nghiệm nháp:** Mọi file nháp/log tạm chỉ ghi vào `_ai/sandbox/claude/`.
