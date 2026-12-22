# TASK-01-tia-mapper — Spec (`t-apit-evalbench`, Wave 7 `E24`)

## Yêu cầu
Xây dựng module Test Impact Analysis (`evalbench/tia_mapper.py`) kết hợp phân tích AST và `EndpointCoverageTracker` để sinh ánh xạ `endpoint -> [test_files]` (`reports/impact-map.json`) và thêm lệnh CLI `select-tests --diff-openapi <old> <new>` / `--changed-routes`.

## Read Scope
- `_ai/RULES.md`, `_ai/ARCHITECTURE.md`
- `evalbench/spec_drift.py`, `evalbench/cli.py`, `metrics/failure_taxonomy.py`

## Target Files
- `evalbench/tia_mapper.py` (tạo mới)
- `evalbench/cli.py` (chỉ thêm subcommand `select-tests` — cần phối hợp Claude)
- `tests/test_wave7_tia.py` (tạo mới)

## Out of Scope
- Không sửa `sut/app/schemas.py`, `fault_catalog/catalog.yaml`, hoặc `api-guard-qa-suite/`.

## Skills
- [`_ai/skills/verify-and-gate.md`](../../skills/verify-and-gate.md)
- [`_ai/skills/code-review.md`](../../skills/code-review.md)
