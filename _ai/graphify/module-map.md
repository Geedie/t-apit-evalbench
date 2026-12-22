# Module Map (`t-apit-evalbench`)

## Entrypoints (`pyproject.toml` -> `t-apit-eval`)
- `evalbench/cli.py`: `run`, `certify-playwright`, `audit-python`, `check-drift`, `calibrate-oes`, `compare-baseline`.

## Package Dependency Graph
- `evalbench/cli.py`
  - -> `sut/registry.py` (`order_inventory`, `petclinic`)
  - -> `generators/runner.py` -> `generators/llm_client.py` (`replay`, `ollama`, `openai`, `gemini`)
  - -> `harness/pytest_executor.py` -> `sut/app/{main,services,models,schemas,fault_flags,coverage_middleware}.py`
  - -> `harness/schemathesis_baseline.py`
  - -> `metrics/{t_apit,oracle_analyzer,ast_stability,smell_security_scanner,istqb_ai_metrics,mutation_calibration,failure_taxonomy,deepeval_adapter}.py`
  - -> `stats/{hypothesis_tests,visualizer}.py`
  - -> `evalbench/{reporting,spec_drift,py_suite_auditor,ts_playwright_certifier,baseline_gate}.py`

## Cross-Project Boundary (Read-Only Artifacts)
- **Input:** `../api-guard-qa-suite/tests/**/*.spec.ts`, `../api-guard-qa-suite/reports/qa-gates-summary.json`.
- **Output:** `reports/unified_governance_report.{json,md,sarif.json}`, `reports/baseline_regression_report.{json,md}`.
