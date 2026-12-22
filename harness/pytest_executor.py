"""Fast in-process (and optional subprocess) executor with real middleware & coverage.py metrics."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import coverage
from fastapi.testclient import TestClient

from harness.container_env import isolated_db_environment
from sut.app.database import reset_and_seed_db
from sut.app.fault_flags import ALL_FAULT_IDS, fault_switchboard
from sut.registry import SUTTarget, get_sut_target


class _UnsupportedInProcessSignature(Exception):
    """Raised when a generated test requires pytest fixtures or parameters not supported in-process."""


@dataclass(frozen=True)
class ExecutionRunOutcome:
    passed: bool
    passed_count: int
    failed_count: int
    error_count: int
    raw_returncode: int


@dataclass(frozen=True)
class BenchmarkExecutionResult:
    raw_pass_rate_s0: float
    nfr: float
    passed_clean_s0: bool
    killed_fault_ids: list[str]
    operation_coverage: float
    oc_2xx: float
    oc_4xx: float
    line_coverage: float
    branch_coverage: float
    d_sc: float
    s0_error_types: tuple[str, ...] = ()


def _load_test_functions(test_file: Path):
    module_name = f"eval_cand_{abs(hash(str(test_file)))}"
    spec = importlib.util.spec_from_file_location(module_name, str(test_file))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load test module {test_file}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    funcs = [
        getattr(module, name)
        for name in dir(module)
        if name.startswith("test_") and callable(getattr(module, name))
    ]
    for name in dir(module):
        if not name.startswith("Test"):
            continue
        cls = getattr(module, name)
        if inspect.isclass(cls):
            for m_name in dir(cls):
                if m_name.startswith("test_") and callable(getattr(cls, m_name)):
                    def _bound(client, _cls=cls, _m_name=m_name):
                        inst = _cls()
                        method = getattr(inst, _m_name)
                        return _invoke_test_fn(method, client)
                    funcs.append(_bound)
    return funcs


def _extract_line_branch_coverage(
    cov: coverage.Coverage,
    file_markers: tuple[str, ...] = ("services.py", "main.py"),
) -> tuple[float, float]:
    """Computes (line_coverage, branch_coverage) over target SUT source files."""
    lc = 0.0
    bc = 0.0
    data = cov.get_data()
    total_stmts = 0
    covered_stmts = 0
    total_arcs = 0
    covered_arcs = 0
    for filename in data.measured_files():
        if not any(marker in filename for marker in file_markers):
            continue
        try:
            analysis = cov._analyze(filename)
            stmts = analysis.statements
            missing = analysis.missing
            total_stmts += len(stmts)
            covered_stmts += max(0, len(stmts) - len(missing))
            if hasattr(analysis, "arc_possibilities"):
                arcs = analysis.arc_possibilities()
                m_arcs = analysis.missing_branch_arcs()
                n_missing_arcs = sum(len(v) for v in m_arcs.values())
                total_arcs += len(arcs)
                covered_arcs += max(0, len(arcs) - n_missing_arcs)
        except Exception:
            continue
    if total_stmts > 0:
        lc = round(covered_stmts / total_stmts, 4)
    if total_arcs > 0:
        bc = round(covered_arcs / total_arcs, 4)
    else:
        bc = lc
    return lc, bc


def _invoke_test_fn(fn, client: TestClient) -> None:
    params = list(inspect.signature(fn).parameters.values())
    if len(params) == 0:
        coro_or_none = fn()
    elif len(params) == 1 or "client" in inspect.signature(fn).parameters:
        if len(params) > 1:
            raise _UnsupportedInProcessSignature()
        coro_or_none = fn(client)
    else:
        raise _UnsupportedInProcessSignature()
    if inspect.iscoroutine(coro_or_none):
        asyncio.run(coro_or_none)


def _resolve_coverage_source(coverage_source: str) -> str:
    """Resolves coverage source to the actually imported package directory (supports wheel & editable installs)."""
    mod_name = coverage_source.strip("/").replace("/", ".")
    if mod_name:
        try:
            mod = importlib.import_module(mod_name)
            mod_file = getattr(mod, "__file__", None)
            if mod_file:
                return str(Path(mod_file).resolve().parent)
        except Exception:
            pass
    return str(Path(__file__).resolve().parents[1] / coverage_source)


def _run_inprocess_once(
    test_file: Path,
    *,
    fault_id: str | None,
    measure_cov: bool = False,
    target: SUTTarget | None = None,
    error_sink: list[str] | None = None,
) -> tuple[bool, dict[str, float], float, float]:
    """Runs all test_* functions in-process against a clean isolated SUT."""
    sut_target = target or get_sut_target("order_inventory")
    cov: coverage.Coverage | None = None
    if measure_cov:
        resolved_source = _resolve_coverage_source(sut_target.coverage_source)
        cov = coverage.Coverage(branch=True, source=[resolved_source], data_file=None)
        cov.start()

    all_passed = True
    executed = 0
    tracker = None
    oc_summary = {"oc_2xx": 0.0, "oc_4xx": 0.0, "oc_combined": 0.0}
    try:
        app = sut_target.create_app_fn(fault_id)
        tracker = app.state.coverage_tracker
        tracker.reset()
        funcs = _load_test_functions(test_file)
        if not funcs:
            all_passed = False
        if sut_target.needs_db_reset:
            with isolated_db_environment(), fault_switchboard.activate(fault_id):
                client = TestClient(app)
                for fn in funcs:
                    reset_and_seed_db()
                    executed += 1
                    try:
                        _invoke_test_fn(fn, client)
                    except _UnsupportedInProcessSignature:
                        raise
                    except Exception as exc:
                        all_passed = False
                        if error_sink is not None:
                            error_sink.append(type(exc).__name__)
        else:
            for fn in funcs:
                fn_app = sut_target.create_app_fn(fault_id)
                fn_tracker = fn_app.state.coverage_tracker
                fn_tracker.reset()
                client = TestClient(fn_app)
                executed += 1
                try:
                    _invoke_test_fn(fn, client)
                except _UnsupportedInProcessSignature:
                    raise
                except Exception as exc:
                    all_passed = False
                    if error_sink is not None:
                        error_sink.append(type(exc).__name__)
                finally:
                    for key in getattr(fn_tracker, "hit_2xx", set()):
                        tracker.hit_2xx.add(key)
                    for key in getattr(fn_tracker, "hit_4xx", set()):
                        tracker.hit_4xx.add(key)
    except _UnsupportedInProcessSignature:
        raise
    except Exception as exc:
        all_passed = False
        if error_sink is not None:
            error_sink.append(type(exc).__name__)
    finally:
        if cov is not None:
            cov.stop()

    if tracker is not None:
        oc_summary = tracker.summary()
    lc, bc = (0.0, 0.0)
    if cov is not None and executed > 0:
        lc, bc = _extract_line_branch_coverage(cov, sut_target.coverage_file_markers)

    return (all_passed and executed > 0), oc_summary, lc, bc


_SANDBOX_ENV_ALLOWLIST = (
    "PATH",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "TEMP",
    "TMP",
    "TMPDIR",
    "HOME",
    "USERPROFILE",
    "LANG",
    "LC_ALL",
    "PYTHONUTF8",
    "SUT_TEST_USER",
    "SUT_TEST_PASS",
)


def _build_sandbox_env(
    *,
    project_root: str,
    db_path: str,
    fault_id: str | None,
    oc_out_file: str | None,
) -> dict[str, str]:
    env: dict[str, str] = {}
    for key in _SANDBOX_ENV_ALLOWLIST:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val

    external_db_url = os.environ.get("EVALBENCH_DATABASE_URL", "")
    db_mode = os.environ.get("EVALBENCH_DB_MODE", "sqlite").strip().lower()
    if external_db_url and (db_mode == "testcontainers" or not external_db_url.startswith("sqlite")):
        env["EVALBENCH_DATABASE_URL"] = external_db_url
    else:
        env["EVALBENCH_DATABASE_URL"] = f"sqlite:///{db_path}"

    if fault_id:
        env["EVALBENCH_ACTIVE_FAULT"] = fault_id
    env["PYTHONPATH"] = project_root
    if oc_out_file:
        env["EVALBENCH_OC_OUT"] = oc_out_file
    return env


def _generate_conftest_source(sut_name: str) -> str:
    if sut_name == "petclinic":
        return """from __future__ import annotations
import os
import pytest
from fastapi.testclient import TestClient
from sut.external_petclinic.app import create_petclinic_app

@pytest.fixture()
def client() -> TestClient:
    app = create_petclinic_app(active_fault=os.getenv("EVALBENCH_ACTIVE_FAULT"))
    return TestClient(app)
"""
    return """from __future__ import annotations
import os
import pytest
from fastapi.testclient import TestClient
from sut.app.database import reset_and_seed_db
from sut.app.main import create_app

@pytest.fixture()
def client() -> TestClient:
    app = create_app()
    reset_and_seed_db()
    return TestClient(app)

@pytest.fixture()
def auth_headers(client: TestClient) -> dict[str, str]:
    u = os.getenv("SUT_TEST_USER", "alice")
    p = os.getenv("SUT_TEST_PASS", "alice-pass")
    resp = client.post("/auth/token", json={"username": u, "password": p})
    tok = resp.json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}
"""


def _run_pytest_subprocess(
    test_file: Path,
    *,
    fault_id: str | None,
    db_path: str,
    measure_cov: bool = False,
    cov_data_file: str | None = None,
    oc_out_file: str | None = None,
    coverage_source: str = "sut/app",
    timeout_seconds: int = 60,
    work_dir: Path | None = None,
) -> ExecutionRunOutcome:
    project_root = str(Path(__file__).resolve().parents[1])
    env = _build_sandbox_env(
        project_root=project_root,
        db_path=db_path,
        fault_id=fault_id,
        oc_out_file=oc_out_file if (measure_cov and cov_data_file and oc_out_file) else None,
    )

    if measure_cov and cov_data_file and oc_out_file:
        abs_cov_source = _resolve_coverage_source(coverage_source)
        cmd = [
            sys.executable,
            "-m",
            "coverage",
            "run",
            "--branch",
            f"--source={abs_cov_source}",
            f"--data-file={cov_data_file}",
            "-m",
            "pytest",
            str(test_file),
            "-q",
            "--tb=no",
        ]
    else:
        cmd = [sys.executable, "-m", "pytest", str(test_file), "-q", "--tb=no"]

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(work_dir or test_file.parent),
            env=env,
            capture_output=True,
            text=True,
            timeout=max(1, timeout_seconds),
        )
    except subprocess.TimeoutExpired:
        return ExecutionRunOutcome(
            passed=False,
            passed_count=0,
            failed_count=0,
            error_count=1,
            raw_returncode=124,
        )

    output = proc.stdout + "\n" + proc.stderr
    m_pass = re.search(r"(\d+)\s+passed", output)
    m_fail = re.search(r"(\d+)\s+failed", output)
    m_err = re.search(r"(\d+)\s+error", output)
    passed_cnt = int(m_pass.group(1)) if m_pass else 0
    failed_cnt = int(m_fail.group(1)) if m_fail else 0
    error_cnt = int(m_err.group(1)) if m_err else 0

    return ExecutionRunOutcome(
        passed=(proc.returncode == 0 and passed_cnt > 0),
        passed_count=passed_cnt,
        failed_count=failed_cnt,
        error_count=error_cnt,
        raw_returncode=proc.returncode,
    )


def _compute_nfr(s0_outcomes: list[bool]) -> float:
    if not s0_outcomes:
        return 0.0
    pass_count = sum(1 for x in s0_outcomes if x)
    if pass_count == 0:
        return 0.0
    consistent = all(x == s0_outcomes[0] for x in s0_outcomes)
    if consistent:
        return 1.0
    return 1.0 - (min(pass_count, len(s0_outcomes) - pass_count) / len(s0_outcomes))


def execute_suite_against_benchmark(
    test_code: str,
    *,
    repetitions: int = 5,
    fault_ids: tuple[str, ...] = ALL_FAULT_IDS,
    executor_mode: Literal["inprocess", "subprocess"] = "inprocess",
    sut_name: str = "order_inventory",
    timeout_seconds: int = 60,
) -> BenchmarkExecutionResult:
    """Executes test_code k times on clean S_0 and across target semantic faults."""
    sut_target = get_sut_target(sut_name)
    with tempfile.TemporaryDirectory(prefix="eval_run_") as tmpdir:
        tmp_path = Path(tmpdir)
        (tmp_path / "conftest.py").write_text(
            _generate_conftest_source(sut_name), encoding="utf-8"
        )
        test_file = tmp_path / "test_candidate.py"
        test_file.write_text(test_code, encoding="utf-8")

        if executor_mode == "inprocess":
            try:
                s0_outcomes: list[bool] = []
                s0_errors: list[str] = []
                oc_summary = {"oc_2xx": 0.0, "oc_4xx": 0.0, "oc_combined": 0.0}
                lc = 0.0
                bc = 0.0
                for idx in range(repetitions):
                    passed, oc_rep, rep_lc, rep_bc = _run_inprocess_once(
                        test_file,
                        fault_id=None,
                        measure_cov=(idx == 0),
                        target=sut_target,
                        error_sink=s0_errors if idx == 0 else None,
                    )
                    s0_outcomes.append(passed)
                    if idx == 0:
                        oc_summary = oc_rep
                        lc = rep_lc
                        bc = rep_bc

                raw_pass_rate_s0 = sum(1 for x in s0_outcomes if x) / max(1, len(s0_outcomes))
                nfr = _compute_nfr(s0_outcomes)
                passed_clean_s0 = all(s0_outcomes)

                killed_faults: list[str] = []
                if passed_clean_s0 and fault_ids:
                    for fid in fault_ids:
                        passed_f, _, _, _ = _run_inprocess_once(
                            test_file, fault_id=fid, measure_cov=False, target=sut_target
                        )
                        if not passed_f:
                            killed_faults.append(fid)

                oc_val = oc_summary["oc_combined"]
                wb_val = round((lc + bc) / 2.0, 4)
                d_sc = round(0.5 * oc_val + 0.5 * wb_val, 4)
                return BenchmarkExecutionResult(
                    raw_pass_rate_s0=round(raw_pass_rate_s0, 4),
                    nfr=round(nfr, 4),
                    passed_clean_s0=passed_clean_s0,
                    killed_fault_ids=killed_faults,
                    operation_coverage=oc_val,
                    oc_2xx=oc_summary["oc_2xx"],
                    oc_4xx=oc_summary["oc_4xx"],
                    line_coverage=lc,
                    branch_coverage=bc,
                    d_sc=d_sc,
                    s0_error_types=tuple(sorted(set(s0_errors))),
                )
            except _UnsupportedInProcessSignature:
                pass  # Automatically fall back to full pytest subprocess runner

        # Subprocess sandboxed mode (with coverage.py & endpoint coverage sidecar)
        s0_outcomes = []
        cov_data_file = os.path.join(tmpdir, ".coverage_s0")
        oc_out_file = os.path.join(tmpdir, "oc_s0.json")
        for idx in range(repetitions):
            db_path = os.path.join(tmpdir, f"s0_run_{idx}.db")
            outcome = _run_pytest_subprocess(
                test_file,
                fault_id=None,
                db_path=db_path,
                measure_cov=(idx == 0),
                cov_data_file=cov_data_file,
                oc_out_file=oc_out_file,
                coverage_source=sut_target.coverage_source,
                timeout_seconds=timeout_seconds,
                work_dir=tmp_path,
            )
            s0_outcomes.append(outcome.passed)

        oc_summary = {"oc_2xx": 0.0, "oc_4xx": 0.0, "oc_combined": 0.0}
        if Path(oc_out_file).exists():
            oc_summary = json.loads(Path(oc_out_file).read_text(encoding="utf-8"))

        lc, bc = (0.0, 0.0)
        if Path(cov_data_file).exists():
            cov = coverage.Coverage(data_file=cov_data_file)
            cov.load()
            lc, bc = _extract_line_branch_coverage(cov, sut_target.coverage_file_markers)

        raw_pass_rate_s0 = sum(1 for x in s0_outcomes if x) / max(1, len(s0_outcomes))
        nfr = _compute_nfr(s0_outcomes)
        passed_clean_s0 = all(s0_outcomes)

        killed_faults = []
        if passed_clean_s0 and fault_ids:
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures = {
                    pool.submit(
                        _run_pytest_subprocess,
                        test_file,
                        fault_id=fid,
                        db_path=os.path.join(tmpdir, f"fault_{fid}.db"),
                        coverage_source=sut_target.coverage_source,
                        timeout_seconds=timeout_seconds,
                        work_dir=tmp_path,
                    ): fid
                    for fid in fault_ids
                }
                for fut in as_completed(futures):
                    fid = futures[fut]
                    outcome = fut.result()
                    if outcome.failed_count > 0 or outcome.raw_returncode != 0:
                        killed_faults.append(fid)
            killed_faults.sort()

        oc_val = float(oc_summary.get("oc_combined", 0.0))
        wb_val = round((lc + bc) / 2.0, 4)
        d_sc = round(0.5 * oc_val + 0.5 * wb_val, 4)
        return BenchmarkExecutionResult(
            raw_pass_rate_s0=round(raw_pass_rate_s0, 4),
            nfr=round(nfr, 4),
            passed_clean_s0=passed_clean_s0,
            killed_fault_ids=killed_faults,
            operation_coverage=oc_val,
            oc_2xx=float(oc_summary.get("oc_2xx", 0.0)),
            oc_4xx=float(oc_summary.get("oc_4xx", 0.0)),
            line_coverage=lc,
            branch_coverage=bc,
            d_sc=d_sc,
        )
