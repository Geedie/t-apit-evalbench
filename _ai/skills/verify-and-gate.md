# Skill: Verify & Gate (`t-apit-evalbench`)

## Mục tiêu
Đảm bảo mọi thay đổi trong `t-apit-evalbench` vượt qua kiểm thử đơn vị, kiểm tra tĩnh, kiểm tra drift và benchmark tái lập ở chế độ `$0`.

## Lệnh kiểm chứng (Windows PowerShell)
```powershell
cd t-apit-evalbench
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy evalbench/spec_drift.py evalbench/baseline_gate.py sut/app/main.py
.\.venv\Scripts\python.exe -m evalbench.cli check-drift --sut order_inventory --enforce-gate --output reports
.\.venv\Scripts\python.exe -m evalbench.cli audit-python --suite-dir sut/tests --output reports --enforce-gate --sarif
.\.venv\Scripts\python.exe -m evalbench.cli run --provider replay --runs 5 --output reports --enforce-gate
```
