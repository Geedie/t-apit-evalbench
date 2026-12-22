# AGENTS.md — T-APIT EvalBench (Dự án 01 — Python Stack)

> **3-AI Collaboration Entry (ChatGPT / Codex — Coder + Reviewer):**
> Đọc [`_ai/RULES.md`](./_ai/RULES.md), [`_ai/ARCHITECTURE.md`](./_ai/ARCHITECTURE.md), [`_ai/TASKS.md`](./_ai/TASKS.md), và [`_ai/skills/INDEX.md`](./_ai/skills/INDEX.md) trước khi sửa mã. Chỉ đọc các file trong `Read Scope` của `_ai/tasks/<TASK-ID>/spec.md`, không tự sửa Shared Contracts (chỉ đọc), ghi file nháp vào `_ai/sandbox/gpt/`, và review chéo trong `review.md` bằng `[BLOCKER]`/`[WARN]`/`[NIT]`.

Nền tảng đánh giá độ tin cậy đa chiều (`T-APIT_abs`, `T-APIT_ent`, `OES`, `SCE`, `S_JSD`, `P25`) cho bộ kiểm thử REST API sinh bởi AI/LLM (khoảng trống nghiên cứu `G1`–`G4`).

## 1. Tech Stack & Cấu Trúc Thư Mục
- **Runtime:** Python `>=3.11` (CI dùng `3.12`), quản lý qua `pyproject.toml`.
- **Thư viện chính:** `FastAPI`, `Pydantic v2`, `SQLAlchemy`, `pytest`, `Schemathesis`, `tree-sitter` (+ Python/TypeScript grammars), `coverage.py`, `scipy`, `numpy`, `matplotlib`, `allure-pytest`, `pyjwt`.
- **Cấu trúc module:**
  - `sut/app/`: Order & Inventory microservice (`main.py`, `services.py`, `models.py`, `schemas.py`, `database.py`, `fault_flags.py`, `coverage_middleware.py`).
  - `sut/external_petclinic/`: SUT phụ (`PetClinic`) kiểm chứng khả năng tổng quát hóa.
  - `sut/tests/`: Bộ kiểm thử viết tay đối chuẩn (`test_human_baseline.py`).
  - `fault_catalog/catalog.yaml`: Danh mục 12 lỗi ngữ nghĩa có kiểm soát (`F01`–`F12`).
  - `generators/`: Prompt templates Jinja2 (`prompts/*.j2`), `llm_client.py` (`replay`, `ollama`, `gemini`, `openai`), `runner.py`.
  - `harness/`: `pytest_executor.py`, `container_env.py`, `schemathesis_baseline.py`.
  - `metrics/`: `t_apit.py`, `oracle_analyzer.py`, `ast_stability.py`, `smell_security_scanner.py`, `istqb_ai_metrics.py`, `deepeval_adapter.py`.
  - `stats/`: `hypothesis_tests.py`, `visualizer.py`.
  - `evalbench/`: `cli.py` (entrypoint `t-apit-eval`), `ts_playwright_certifier.py`.
  - `tests/`: Bộ kiểm thử đơn vị và E2E cho chính EvalBench.

## 2. Lệnh Thiết Lập & Kiểm Chứng (Windows PowerShell)
```powershell
# Cài đặt editable (tùy chọn .[docker], .[eval], .[mutation])
.\.venv\Scripts\python.exe -m pip install -e .

# Chạy toàn bộ test suite (testpaths = ["tests", "sut/tests"])
.\.venv\Scripts\python.exe -m pytest -v --alluredir=reports/allure-results

# Chạy benchmark tái lập (offline replay) và ép Quality Gate
.\.venv\Scripts\python.exe -m evalbench.cli run --provider replay --runs 5 --output reports --enforce-gate

# Chứng nhận bộ Playwright TypeScript bên ngoài
.\.venv\Scripts\python.exe -m evalbench.cli certify-playwright --suite-dir ..\api-guard-qa-suite\tests --gates-summary ..\api-guard-qa-suite\reports\qa-gates-summary.json --output ..\reports
```

## 3. Bất Biến & Quy Ước Bắt Buộc
1. **Lỗi ngữ nghĩa `F01`–`F12` phải hợp lệ OpenAPI:** Mọi lỗi tiêm vào `sut/app/fault_flags.py` & `fault_catalog/catalog.yaml` bắt buộc phải trả về `HTTP 200/201` đúng schema Pydantic (không được làm sập server `500` hay sai schema), để chứng minh schema fuzzing (`Schemathesis`) không bắt được lỗi logic nghiệp vụ.
2. **Không tự động sửa code LLM trong `generators/runner.py`:** `msr` (Markdown Syntax Rate) và `csr` (Compilation Success Rate) phải phản ánh đúng đầu ra thô của mô hình.
3. **Ngưỡng Quality Gate (`metrics/t_apit.py` -> `evaluate_quality_gate`):**
   - `t_apit_abs >= 0.75`
   - `d_so (oes) >= 0.80`
   - `nfr >= 0.99`
   - `empty_tests == 0`, `tautological_oracles == 0`, `hardcoded_secrets == 0`
4. **Công thức trọng số mặc định (`DEFAULT_DOMAIN_WEIGHTS`):** `D_EV=0.20`, `D_ST=0.20`, `D_SO=0.30`, `D_SC=0.15`, `D_HY=0.15`.
5. **Chính sách Non-Profit / Zero-Cost (`$0`):** Mặc định chỉ chạy `--provider replay` (offline) hoặc `--provider ollama` (cục bộ miễn phí). Không tự ý chạy `--provider openai|gemini` hay thêm dependency trả phí trừ khi người dùng yêu cầu rõ.

## 4. Lưu Ý Kỹ Thuật & Trạng Thái Cải Tiến
- `harness/pytest_executor.py` & `sut/app/coverage_middleware.py`: Chế độ `subprocess` đã đo đầy đủ `coverage.py` + `EndpointCoverageTracker` sidecar (`EVALBENCH_OC_OUT`), hỗ trợ hàm 0 tham số / `async def` và tự fallback sang `subprocess` khi gặp fixture phức tạp (`E1`, `E2` `[DONE]`).
- `generators/llm_client.py` & `generators/runner.py`: Đã thêm `_post_with_retry` (`429`/`5xx`), parse an toàn Gemini/OpenAI, hỗ trợ `--temperature` và mở rộng bảng giá (`E3` `[DONE]`).
- `evalbench/cli.py`: Đã thêm `--executor-mode`, `--strategies`, `--temperature`, `--nfr-repetitions` (mặc định bằng `runs`), `--invariants-config` (`E4` `[DONE]`).
- `evalbench/ts_playwright_certifier.py`: Đã loại bỏ node `comment` trước khi kiểm tra `invariants` và tách riêng `d_so` khỏi `d_sc` (`E5` `[DONE]`).
- `metrics/smell_security_scanner.py` & `pyproject.toml`: Đã hỗ trợ `ast.AsyncFunctionDef` và bổ sung `dev` (`ruff`, `mypy`) (`E6`, `E7` `[DONE]`).
