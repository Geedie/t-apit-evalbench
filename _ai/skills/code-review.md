# Skill: 3-AI Cross Code Review (`t-apit-evalbench`)

## Định dạng bắt buộc trong `_ai/tasks/<TASK-ID>/review.md`
Mỗi nhận xét phải gắn đúng 1 trong 3 nhãn:
- `[BLOCKER]`: Lỗi logic, phá vỡ hợp đồng/schema, vi phạm bất biến `F01`–`F16`, lộ secret, phá vỡ tách repo độc lập, hoặc thiếu test cho logic mới. Bắt buộc sửa trước khi merge.
- `[WARN]`: Thiếu edge case, hiệu năng kém, thiếu type hint trên module public, hoặc cảnh báo khả năng bảo trì.
- `[NIT]`: Đề xuất đặt tên, format, docstring nhỏ (không chặn merge).

## Checklist chuyên biệt `t-apit-evalbench`
1. Có giữ nguyên chính sách `$0` (chỉ mặc định `replay` / `ollama`)?
2. Có giữ nguyên `msr`/`csr` phản ánh đầu ra LLM thô (không tự sửa code sinh trong `generators/runner.py`)?
3. Có giữ nguyên tách repo độc lập (không import tương đối từ `api-guard-qa-suite`)?
4. Có tuân thủ `Target Files` và không tự ý sửa Shared Contracts khi chưa được Claude phê duyệt?
