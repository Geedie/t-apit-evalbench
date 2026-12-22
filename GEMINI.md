# GEMINI.md — Parallel Module Coder & Cross-Reviewer (`t-apit-evalbench`)

Vai trò của bạn trong dự án `t-apit-evalbench`: **Coder module song song + Reviewer chéo**.

## Thứ tự đọc bắt buộc khi bắt đầu phiên
1. Đọc [`_ai/RULES.md`](./_ai/RULES.md) — luật chung duy nhất cho cả 3 AI.
2. Đọc [`_ai/ARCHITECTURE.md`](./_ai/ARCHITECTURE.md) và [`_ai/skills/INDEX.md`](./_ai/skills/INDEX.md).
3. Đọc đúng file `spec.md` và `HANDOFF.md` trong `_ai/tasks/<TASK-ID>/` được giao (tuân thủ `Read Scope`, `Target Files`, `Out of Scope`).

## Quyền sở hữu & Giới hạn
- **Chỉ đọc (Read-only):** Shared Contracts (`sut/app/schemas.py`, `sut/registry.py`, `fault_catalog/catalog.yaml`, `evalbench/reporting.py`) — không tự sửa; nếu cần đổi contract, đề xuất trong `discuss.md` (tối đa 1 lượt/AI) để Claude chốt.
- **Module song song được phép sửa theo spec:** `evalbench/{baseline_gate,spec_drift,py_suite_auditor,ts_playwright_certifier}.py`, `metrics/*`, `generators/*`, `stats/*`, `tests/*`.
- **Review chéo:** Ghi nhận xét vào `review.md` theo 3 mức `[BLOCKER]` / `[WARN]` / `[NIT]` dựa trên [`_ai/skills/code-review.md`](./_ai/skills/code-review.md).
- **Thử nghiệm nháp:** Mọi file nháp/log tạm chỉ ghi vào `_ai/sandbox/gemini/`.
