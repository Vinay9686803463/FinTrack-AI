"""Benchmark authenticated FinTrack HTTP routes on an isolated PostgreSQL fixture.

Run from ``backend/`` with ``DEBUG=false .venv/bin/python scripts/benchmark_api.py``.
The script provisions a temporary socket-only PostgreSQL cluster, migrates and
populates a fixed-seed database with ``benchmark_database.populate``, starts a
mock-provider FastAPI app on loopback, measures real HTTP requests, and tears
down only the server and database it created.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import platform
import resource
import socket
import statistics
import sys
import threading
import time
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import UUID, uuid4

import httpx
import uvicorn
from alembic import command
from pydantic import SecretStr
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

benchmark_logger = logging.getLogger("fintrack")
benchmark_logger.handlers.clear()
benchmark_logger.addHandler(logging.NullHandler())

from app.core.config import Settings  # noqa: E402
from app.core.security import hasher  # noqa: E402
from app.main import create_app  # noqa: E402
from app.middleware import request_log  # noqa: E402
from app.models import User, UserSettings  # noqa: E402
from app.services.ai_service import AIService, MockAIProvider  # noqa: E402
from scripts.benchmark_database import OWNER_ROWS, populate  # noqa: E402
from tests.conftest import alembic_config  # noqa: E402
from tests.postgres import fresh_database, private_cluster  # noqa: E402

OWNER_ID = UUID(int=1)
ORIGIN = "http://127.0.0.1:5174"
HEADERS = {"Origin": ORIGIN, "X-FinTrack-CSRF": "1"}
PASSWORD = "Benchmark-only-credential-9D"
DEFAULT_SAMPLES = 100
WARMUPS = 4
CONCURRENCY_LEVELS = (1, 5, 10)
REQUEST_ID = contextvars.ContextVar("fintrack_benchmark_request_id", default=None)
REQUEST_METRICS: dict[str, dict[str, float | int]] = {}
METRICS_LOCK = threading.Lock()
EXCEPTION_DIAGNOSTICS: list[dict[str, object]] = []


class RequestContextMiddleware:
    """Carry a synthetic request ID into FastAPI's sync endpoint thread."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = dict(scope.get("headers", [])).get(b"x-benchmark-request-id")
        token = REQUEST_ID.set(request_id.decode("ascii") if request_id else None)
        try:
            await self.app(scope, receive, send)
        finally:
            REQUEST_ID.reset(token)


def percentile(values: list[float], percent: int) -> float:
    ordered = sorted(values)
    rank = max(1, (len(ordered) * percent + 99) // 100)
    return ordered[rank - 1]


def measure_stats(samples: list[dict[str, float | int]], elapsed: float) -> dict[str, object]:
    latencies = [float(item["latency_ms"]) for item in samples]
    sql_times = [float(item["sql_cursor_ms"]) for item in samples]
    payloads = [int(item["payload_bytes"]) for item in samples]
    query_counts = [int(item["query_count"]) for item in samples]
    errors = sum(int(item["status"] < 200 or item["status"] >= 300) for item in samples)
    statuses = Counter(str(item["status"]) for item in samples)
    rate_limited = statuses.get("429", 0)
    return {
        "samples": len(samples),
        "status_distribution": dict(sorted(statuses.items())),
        "successful_requests": len(samples) - errors,
        "expected_rate_limit_count": rate_limited,
        "unexpected_error_count": errors - rate_limited,
        "median_http_ms": round(statistics.median(latencies), 3),
        "p95_http_ms": round(percentile(latencies, 95), 3),
        "p99_http_ms": round(percentile(latencies, 99), 3) if len(samples) >= 100 else None,
        "median_sql_cursor_ms": round(statistics.median(sql_times), 3),
        "p95_sql_cursor_ms": round(percentile(sql_times, 95), 3),
        "median_query_count": int(statistics.median(query_counts)),
        "max_query_count": max(query_counts, default=0),
        "median_payload_bytes": int(statistics.median(payloads)),
        "max_payload_bytes": max(payloads, default=0),
        "errors": errors,
        "error_rate_percent": round(errors * 100 / len(samples), 3) if samples else 0,
        "throughput_requests_per_second": round(len(samples) / elapsed, 2) if elapsed else 0,
        "elapsed_seconds": round(elapsed, 3),
    }


def cpu_model() -> str | None:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        return None
    return None


def memory_mib() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2)


def prepare_auth_user(engine) -> None:
    with Session(engine) as db, db.begin():
        owner = db.get(User, OWNER_ID)
        if owner is None:
            raise RuntimeError("Synthetic benchmark owner was not created")
        owner.email = "bench-one@example.com"
        owner.password_hash = hasher.hash(PASSWORD)
        owner.is_verified = True
        settings = db.scalar(select(UserSettings).where(UserSettings.user_id == OWNER_ID))
        if settings is None:
            settings = UserSettings(user_id=OWNER_ID)
            db.add(settings)
        settings.ai_enabled = True
        settings.ai_data_consent_at = datetime.now(UTC)


def install_query_metrics(engine) -> None:
    @event.listens_for(engine, "before_cursor_execute")
    def start_query(_conn, _cursor, _statement, _parameters, context, _many):
        context._step9d_started = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def finish_query(_conn, _cursor, _statement, _parameters, context, _many):
        request_id = REQUEST_ID.get()
        if request_id is None:
            return
        elapsed_ms = (time.perf_counter() - context._step9d_started) * 1000
        with METRICS_LOCK:
            record = REQUEST_METRICS.setdefault(
                request_id, {"query_count": 0, "sql_cursor_ms": 0.0}
            )
            record["query_count"] = int(record["query_count"]) + 1
            record["sql_cursor_ms"] = float(record["sql_cursor_ms"]) + elapsed_ms


def clear_test_limiter(app) -> None:
    limiter = app.state.limiter
    if limiter.redis:
        raise RuntimeError("Benchmark must not use live Redis")
    with limiter._lock:
        limiter._windows.clear()


def run_login_benchmark(client: httpx.Client, base_url: str, app, email: str) -> dict[str, object]:
    clear_test_limiter(app)
    samples = []
    started = time.perf_counter()
    for _ in range(25):
        payload = {"email": email, "password": PASSWORD}
        request_id = uuid4().hex
        with METRICS_LOCK:
            REQUEST_METRICS[request_id] = {"query_count": 0, "sql_cursor_ms": 0.0}
        begin = time.perf_counter()
        response = client.post(
            base_url + "/auth/login",
            json=payload,
            headers={**HEADERS, "X-Benchmark-Request-ID": request_id},
        )
        elapsed_ms = (time.perf_counter() - begin) * 1000
        with METRICS_LOCK:
            db = REQUEST_METRICS.pop(request_id, {"query_count": 0, "sql_cursor_ms": 0.0})
        if response.status_code != 200:
            raise RuntimeError(
                f"Benchmark login failed: {response.status_code} {response.text[:200]}"
            )
        samples.append(
            {
                "latency_ms": elapsed_ms,
                "sql_cursor_ms": float(db["sql_cursor_ms"]),
                "query_count": int(db["query_count"]),
                "payload_bytes": len(response.content),
                "status": response.status_code,
            }
        )
    return measure_stats(samples, time.perf_counter() - started)


def main() -> None:
    original_unexpected_error = request_log.unexpected_error

    def capture_unexpected_error(request, exc):
        frames = traceback.extract_tb(exc.__traceback__)
        safe_frames = []
        for frame in frames[-12:]:
            try:
                filename = str(Path(frame.filename).resolve().relative_to(Path.cwd().resolve()))
            except ValueError:
                filename = Path(frame.filename).name
            safe_frames.append({"file": filename, "line": frame.lineno, "function": frame.name})
        diagnostic = next(
            (
                item
                for item in EXCEPTION_DIAGNOSTICS
                if item["route"] == request.url.path
                and item["exception_type"] == type(exc).__name__
                and item["missing_key"]
                == (str(exc.args[0])[:100] if isinstance(exc, KeyError) and exc.args else None)
            ),
            None,
        )
        if diagnostic is not None:
            diagnostic["occurrences"] = int(diagnostic["occurrences"]) + 1
        else:
            EXCEPTION_DIAGNOSTICS.append(
                {
                    "route": request.url.path,
                    "query_parameters": dict(request.query_params),
                    "exception_type": type(exc).__name__,
                    "missing_key": str(exc.args[0])[:100]
                    if isinstance(exc, KeyError) and exc.args
                    else None,
                    "occurrences": 1,
                    "frames": safe_frames,
                }
            )
        return original_unexpected_error(request, exc)

    request_log.unexpected_error = capture_unexpected_error
    memory_before = memory_mib()
    with (
        private_cluster() as server,
        fresh_database(server) as url,
        TemporaryDirectory(prefix="fintrack-step9d-receipts-") as receipts_dir,
    ):
        engine = create_engine(url, hide_parameters=True)
        app = None
        service = None
        server_thread = None
        server_sock = None
        try:
            with engine.connect() as conn:
                command.upgrade(alembic_config(conn), "head")
                postgresql_version = conn.exec_driver_sql("SHOW server_version").scalar_one()
            data = populate(engine)
            prepare_auth_user(engine)

            server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server_sock.bind(("127.0.0.1", 0))
            server_sock.listen(128)
            port = server_sock.getsockname()[1]
            base_url = f"http://127.0.0.1:{port}/api/v1"
            settings = Settings(
                _env_file=None,
                app_env="test",
                database_url=SecretStr(url.render_as_string(hide_password=False)),
                direct_database_url=SecretStr(url.render_as_string(hide_password=False)),
                jwt_secret_key=SecretStr("step9d-benchmark-only-" + "x" * 48),
                frontend_url=ORIGIN,
                backend_url=f"http://127.0.0.1:{port}",
                cors_origins=[ORIGIN],
                receipt_storage_dir=Path(receipts_dir),
                db_null_pool=True,
                login_limit=200,
                login_ip_limit=200,
                ai_daily_request_limit=10_000,
            )
            app = create_app(settings)
            app.state.ai = AIService(settings, provider=MockAIProvider(text="Synthetic response."))
            app.add_middleware(RequestContextMiddleware)
            _session_factory = app.state.database.session_factory
            install_query_metrics(app.state.database._engine)
            service = uvicorn.Server(
                uvicorn.Config(app, access_log=False, proxy_headers=False, log_level="error")
            )
            server_thread = Thread(
                target=service.run, kwargs={"sockets": [server_sock]}, daemon=True
            )
            server_thread.start()
            deadline = time.monotonic() + 10
            while not service.started and server_thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            if not service.started:
                raise RuntimeError("Temporary benchmark API server did not start")

            client = httpx.Client(
                base_url=base_url,
                headers=HEADERS,
                timeout=httpx.Timeout(30),
                trust_env=False,
            )
            login = client.post(
                base_url + "/auth/login",
                json={"email": "bench-one@example.com", "password": PASSWORD},
            )
            if login.status_code != 200:
                raise RuntimeError(
                    f"Could not authenticate benchmark owner ({login.status_code}): "
                    f"{login.text[:300]}"
                )
            token = login.json()["access_token"]
            client.headers["Authorization"] = f"Bearer {token}"
            conversation = client.post(base_url + "/ai/conversations", json={"title": "Benchmark"})
            if conversation.status_code != 201:
                raise RuntimeError(
                    f"Could not prepare mock AI conversation ({conversation.status_code})"
                )
            chat_id = conversation.json()["id"]

            date_window = "date_from=2026-10-01&date_to=2026-12-26&currency=INR"
            routes = {
                "dashboard_summary": ("GET", "/finance/summary?currency=INR", DEFAULT_SAMPLES),
                "analytics_dashboard": (
                    "GET",
                    "/analytics/dashboard?currency=INR",
                    DEFAULT_SAMPLES,
                ),
                "monthly_analytics": (
                    "GET",
                    "/analytics/income-expenses?period=last_6_months&currency=INR&interval=monthly",
                    DEFAULT_SAMPLES,
                ),
                "category_spending": (
                    "GET",
                    "/finance/breakdown?currency=INR&kind=EXPENSE&group_by=category",
                    DEFAULT_SAMPLES,
                ),
                "transaction_listing": (
                    "GET",
                    "/transactions?page=1&page_size=20",
                    DEFAULT_SAMPLES,
                ),
                "transaction_search_filter": (
                    "GET",
                    "/transactions?search=market%2012&date_from=2025-01-01&page_size=20",
                    DEFAULT_SAMPLES,
                ),
                "account_balances": ("GET", "/accounts", DEFAULT_SAMPLES),
                "budget_utilization": ("GET", "/budgets/summary?currency=INR", DEFAULT_SAMPLES),
                "savings_goals": ("GET", "/goals/summary?currency=INR", DEFAULT_SAMPLES),
                "financial_report_preview": (
                    "GET",
                    "/reports/preview?report=monthly&currency=INR&start_date=2026-12-01&end_date=2026-12-26",
                    30,
                ),
                "csv_export": (
                    "GET",
                    "/exports/transactions?" + date_window + "&include_transfers=false",
                    30,
                ),
                "xlsx_export": (
                    "GET",
                    "/exports-xlsx/transactions?" + date_window + "&include_transfers=false",
                    30,
                ),
                "forecasting": ("GET", "/forecast/summary?months=6&currency=INR", DEFAULT_SAMPLES),
                "anomaly_detection": ("GET", "/anomaly/user?currency=INR", 60),
                "savings_recommendations": ("GET", "/savings-recs?currency=INR", DEFAULT_SAMPLES),
                "receipt_listing": ("GET", "/receipts", DEFAULT_SAMPLES),
                "notification_retrieval": ("GET", "/notifications?page_size=20", DEFAULT_SAMPLES),
                "ai_summary_preparation_mocked": (
                    "POST",
                    "/ai/chat",
                    DEFAULT_SAMPLES,
                ),
                "authentication_session_verification": ("GET", "/auth/me", DEFAULT_SAMPLES),
            }
            selected_routes = os.getenv("FINTRACK_BENCHMARK_ROUTES")
            if selected_routes:
                requested = {name.strip() for name in selected_routes.split(",")}
                unknown = requested - routes.keys()
                if unknown:
                    raise ValueError(f"Unknown benchmark route names: {sorted(unknown)}")
                routes = {name: value for name, value in routes.items() if name in requested}

            results: dict[str, dict[str, object]] = {}
            csv_window_started = None
            for name, (method, path, samples_count) in routes.items():
                if name == "ai_summary_preparation_mocked":
                    # Keep context construction and serialization in the measured request;
                    # the provider is the deterministic in-process mock above.
                    body = {
                        "message": "Summarize my synthetic monthly spending.",
                        "conversation_id": chat_id,
                    }
                    path_for_call = path
                else:
                    body = None
                    path_for_call = path
                clear_test_limiter(app)
                for _ in range(WARMUPS):
                    request_with_body(client, method, base_url, path_for_call, token, body)
                for concurrency in CONCURRENCY_LEVELS:
                    if name == "csv_export" and concurrency > 1:
                        assert csv_window_started is not None
                        remaining = 60.1 - (time.monotonic() - csv_window_started)
                        if remaining > 0:
                            time.sleep(remaining)
                        csv_window_started = time.monotonic()
                    elif name == "csv_export":
                        csv_window_started = time.monotonic()
                    else:
                        clear_test_limiter(app)
                    started = time.perf_counter()
                    if concurrency == 1:
                        samples = [
                            request_with_body(client, method, base_url, path_for_call, token, body)
                            for _ in range(samples_count)
                        ]
                    else:

                        def perform_request(
                            _index,
                            selected_method=method,
                            selected_path=path_for_call,
                            selected_body=body,
                        ):
                            return request_with_body(
                                client,
                                selected_method,
                                base_url,
                                selected_path,
                                token,
                                selected_body,
                            )

                        with ThreadPoolExecutor(max_workers=concurrency) as pool:
                            samples = list(pool.map(perform_request, range(samples_count)))
                    elapsed = time.perf_counter() - started
                    results.setdefault(name, {})[str(concurrency)] = measure_stats(samples, elapsed)

                if name == "csv_export":
                    clear_test_limiter(app)
                    enforcement_samples = [
                        request_with_body(client, method, base_url, path_for_call, token, body)
                        for _ in range(41)
                    ]
                    distribution = Counter(str(item["status"]) for item in enforcement_samples)
                    retry_after = enforcement_samples[-1]["retry_after"]
                    if distribution != Counter({"200": 40, "429": 1}) or not retry_after:
                        raise RuntimeError(
                            "CSV limiter enforcement did not produce 40 successful requests "
                            "and one 429 response with Retry-After"
                        )
                    results[name]["rate_limit_enforcement"] = {
                        "window_seconds": 60,
                        "configured_limit": 40,
                        "status_distribution": dict(sorted(distribution.items())),
                        "retry_after_seconds": retry_after,
                    }

            login_result = run_login_benchmark(client, base_url, app, "bench-one@example.com")
            rss_after = memory_mib()
            report = {
                "runtime": {
                    "postgresql": postgresql_version,
                    "python": platform.python_version(),
                    "platform": platform.platform(),
                    "cpu_model": cpu_model(),
                    "logical_cpus": os.cpu_count(),
                    "process_max_rss_before_mib": memory_before,
                    "process_max_rss_after_mib": rss_after,
                    "process_max_rss_delta_mib": round(max(0, rss_after - memory_before), 2),
                    "api_transport": "real loopback TCP HTTP to a temporary Uvicorn server",
                    "database_pool": "SQLAlchemy NullPool, matching application default",
                    "external_integrations": (
                        "Gemini mocked; Google, SMTP and Redis not configured or called"
                    ),
                },
                "dataset": {
                    "seed": data["seed"],
                    "owners": 2,
                    "primary_owner_transactions": OWNER_ROWS,
                    "other_owner_transactions": 1200,
                    "total_transactions": data["transactions_total"],
                    "accounts": 8,
                    "currencies": ["INR", "USD"],
                    "categories": 16,
                    "tags": 2,
                    "transfers": 320,
                    "budgets": 2,
                    "goals": 2,
                    "recurring_payments": 2,
                    "receipts": 2,
                    "notifications": 200,
                },
                "method": {
                    "warmups_per_scenario": WARMUPS,
                    "sample_count_by_route": {name: values[2] for name, values in routes.items()},
                    "concurrency_levels": CONCURRENCY_LEVELS,
                    "percentile": "nearest-rank; P99 included only for 100-sample routes",
                    "http_latency": (
                        "client wall time including loopback TCP and full response body"
                    ),
                    "sql_cursor_latency": "sum of SQLAlchemy cursor execute wall times per request",
                },
                "login_sequential_25": login_result,
                "exception_diagnostics": EXCEPTION_DIAGNOSTICS,
                "routes": results,
            }
            print(json.dumps(report, indent=2, default=str))
            client.close()
        finally:
            if service is not None:
                service.should_exit = True
            if server_thread is not None:
                server_thread.join(timeout=10)
            if server_sock is not None:
                server_sock.close()
            engine.dispose()


def request_with_body(
    client: httpx.Client,
    method: str,
    base_url: str,
    path: str,
    token: str,
    body: dict | None,
) -> dict:
    request_id = uuid4().hex
    with METRICS_LOCK:
        REQUEST_METRICS[request_id] = {"query_count": 0, "sql_cursor_ms": 0.0}
    headers = {"X-Benchmark-Request-ID": request_id, "Authorization": f"Bearer {token}"}
    started = time.perf_counter()
    response = client.request(
        method,
        base_url + path,
        json=body,
        headers=headers,
    )
    latency_ms = (time.perf_counter() - started) * 1000
    with METRICS_LOCK:
        db = REQUEST_METRICS.pop(request_id, {"query_count": 0, "sql_cursor_ms": 0.0})
    return {
        "latency_ms": latency_ms,
        "sql_cursor_ms": float(db["sql_cursor_ms"]),
        "query_count": int(db["query_count"]),
        "payload_bytes": len(response.content),
        "status": response.status_code,
        "retry_after": response.headers.get("Retry-After"),
    }


if __name__ == "__main__":
    main()
