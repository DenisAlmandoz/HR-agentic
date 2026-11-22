from typing import Any, Protocol

import httpx
from backend.core.config import Settings


class ExperimentLogger(Protocol):
    """Optional bridge to experiment tracking (MLflow-compatible REST API)."""

    def log_run(
        self, run_name: str, metrics: dict[str, float], params: dict[str, str] | None = None
    ) -> None: ...


class NullExperimentLogger:
    def log_run(
        self, run_name: str, metrics: dict[str, float], params: dict[str, str] | None = None
    ) -> None:
        del run_name, metrics, params


class MLflowRestLogger:
    """Minimal MLflow REST logger; no MLflow SDK dependency is required."""

    def __init__(self, tracking_uri: str, experiment_name: str, timeout: float = 5.0) -> None:
        self._base_url = tracking_uri.rstrip("/")
        self._experiment_name = experiment_name
        self._timeout = timeout

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = httpx.post(
            f"{self._base_url}{path}", json=payload, timeout=self._timeout
        )
        response.raise_for_status()
        return response.json()

    def log_run(
        self, run_name: str, metrics: dict[str, float], params: dict[str, str] | None = None
    ) -> None:
        experiment = self._post(
            "/api/2.0/mlflow/experiments/get-by-name",
            {"experiment_name": self._experiment_name},
        )
        experiment_id = str(experiment["experiment"]["experiment_id"])
        run = self._post(
            "/api/2.0/mlflow/runs/create",
            {
                "experiment_id": experiment_id,
                "run_name": run_name,
                "start_time": 0,
            },
        )["run"]
        run_id = str(run["info"]["run_id"])
        for key, value in (params or {}).items():
            self._post(
                "/api/2.0/mlflow/runs/log-parameter",
                {"run_id": run_id, "key": key, "value": str(value)[:250]},
            )
        for key, metric_value in metrics.items():
            self._post(
                "/api/2.0/mlflow/runs/log-metric",
                {
                    "run_id": run_id,
                    "key": key,
                    "value": float(metric_value),
                    "timestamp": 0,
                    "step": 0,
                },
            )
        self._post(
            "/api/2.0/mlflow/runs/update",
            {"run_id": run_id, "status": "FINISHED", "end_time": 0},
        )


def build_experiment_logger(settings: Settings) -> ExperimentLogger:
    if not settings.mlflow_tracking_uri:
        return NullExperimentLogger()
    return MLflowRestLogger(settings.mlflow_tracking_uri, settings.mlflow_experiment_name)
