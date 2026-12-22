# TASK-02-semver-drift — Spec (`t-apit-evalbench`, Wave 7 `E25`)

## Yêu cầu
Nâng cấp `evalbench/spec_drift.py` để phân loại thay đổi giữa 2 phiên bản OpenAPI thành `BREAKING` (xóa endpoint/field response, thêm `required` field vào request, thu hẹp `enum`) và `NON-BREAKING` (thêm endpoint/optional field).

## Read Scope
- `_ai/RULES.md`, `_ai/ARCHITECTURE.md`
- `evalbench/spec_drift.py`, `sut/openapi_snapshots/`

## Target Files
- `evalbench/spec_drift.py`
- `tests/test_wave4_maintenance_security.py` (hoặc `tests/test_wave7_semver_drift.py`)

## Out of Scope
- Không sửa `sut/app/schemas.py` hay `api-guard-qa-suite/`.

## Skills
- [`_ai/skills/verify-and-gate.md`](../../skills/verify-and-gate.md)
- [`_ai/skills/code-review.md`](../../skills/code-review.md)
