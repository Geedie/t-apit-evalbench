"""Isolated fault switchboard for controlled semantic fault injection (F01..F16)."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator

ALL_FAULT_IDS: tuple[str, ...] = tuple(f"F{i:02d}" for i in range(1, 17))


class FaultSwitchboard:
    """Manages active semantic fault state (at most one fault active per evaluation run)."""

    def __init__(self) -> None:
        self._override: str | None = None

    @property
    def active_fault(self) -> str | None:
        if self._override is not None:
            return self._override or None
        env_val = os.getenv("EVALBENCH_ACTIVE_FAULT", "").strip().upper()
        return env_val if env_val in ALL_FAULT_IDS else None

    def set_fault(self, fault_id: str | None) -> None:
        if fault_id is not None and fault_id not in ALL_FAULT_IDS:
            raise ValueError(f"Unknown fault ID: {fault_id!r}. Expected one of {ALL_FAULT_IDS}.")
        self._override = fault_id if fault_id is not None else ""

    def is_active(self, fault_id: str) -> bool:
        return self.active_fault == fault_id

    @contextmanager
    def activate(self, fault_id: str | None) -> Iterator[None]:
        prev = self._override
        self.set_fault(fault_id)
        try:
            yield
        finally:
            self._override = prev


fault_switchboard = FaultSwitchboard()
