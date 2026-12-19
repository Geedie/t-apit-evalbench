"""Runtime FastAPI middleware tracking executed OpenAPI endpoints (2xx / 4xx / 5xx)."""

from __future__ import annotations

import atexit
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

_REGISTERED_TRACKERS: list[EndpointCoverageTracker] = []
_ATEXIT_REGISTERED = False


def _flush_registered_trackers() -> None:
    out_path = os.getenv("EVALBENCH_OC_OUT")
    if not out_path or not _REGISTERED_TRACKERS:
        return
    target_ops: set[tuple[str, str]] = set()
    hit_2xx: set[tuple[str, str]] = set()
    hit_4xx: set[tuple[str, str]] = set()
    hit_5xx: set[tuple[str, str]] = set()
    for t in _REGISTERED_TRACKERS:
        target_ops |= t.target_operations
        with t._lock:
            hit_2xx |= t.hit_2xx
            hit_4xx |= t.hit_4xx
            hit_5xx |= t.hit_5xx
    total = max(1, len(target_ops))
    summary = {
        "oc_2xx": round(len(hit_2xx) / total, 4),
        "oc_4xx": round(len(hit_4xx) / total, 4),
        "oc_combined": round(len(hit_2xx | hit_4xx) / total, 4),
        "unique_5xx_ops": float(len(hit_5xx)),
    }
    Path(out_path).write_text(json.dumps(summary), encoding="utf-8")


@dataclass
class EndpointCoverageTracker:
    """Thread-safe tracker of actually executed HTTP routes and status classes."""

    target_operations: set[tuple[str, str]]
    hit_2xx: set[tuple[str, str]] = field(default_factory=set)
    hit_4xx: set[tuple[str, str]] = field(default_factory=set)
    hit_5xx: set[tuple[str, str]] = field(default_factory=set)
    _lock: Lock = field(default_factory=Lock)

    def __post_init__(self) -> None:
        global _ATEXIT_REGISTERED
        if os.getenv("EVALBENCH_OC_OUT"):
            _REGISTERED_TRACKERS.append(self)
            if not _ATEXIT_REGISTERED:
                atexit.register(_flush_registered_trackers)
                _ATEXIT_REGISTERED = True

    def reset(self) -> None:
        with self._lock:
            self.hit_2xx.clear()
            self.hit_4xx.clear()
            self.hit_5xx.clear()

    def record(self, method: str, route_path: str, status_code: int) -> None:
        key = (method.upper(), route_path)
        if key not in self.target_operations:
            return
        with self._lock:
            if 200 <= status_code < 300:
                self.hit_2xx.add(key)
            elif 400 <= status_code < 500:
                self.hit_4xx.add(key)
            elif status_code >= 500:
                self.hit_5xx.add(key)

    def summary(self) -> dict[str, float]:
        total = max(1, len(self.target_operations))
        with self._lock:
            union_hits = self.hit_2xx | self.hit_4xx
            return {
                "oc_2xx": round(len(self.hit_2xx) / total, 4),
                "oc_4xx": round(len(self.hit_4xx) / total, 4),
                "oc_combined": round(len(union_hits) / total, 4),
                "unique_5xx_ops": float(len(self.hit_5xx)),
            }


class CoverageTrackingMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, tracker: EndpointCoverageTracker) -> None:
        super().__init__(app)
        self.tracker = tracker

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        self.tracker.record(request.method, route_path, response.status_code)
        return response
