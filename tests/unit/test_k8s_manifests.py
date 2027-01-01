"""Validação estrutural dos manifestos Kubernetes em deploy/k8s/ (ADR-003)."""

from __future__ import annotations

from pathlib import Path

K8S_DIR = Path("deploy/k8s")
ARQUIVOS_ESPERADOS = (
    "00-namespace.yaml",
    "01-configmap.yaml",
    "02-secret.example.yaml",
    "03-postgres.yaml",
    "04-flyway-job.yaml",
    "05-api.yaml",
    "06-ui.yaml",
    "07-etl-cronjob.yaml",
    "kustomization.yaml",
    "README.md",
)


def test_manifestos_k8s_existem_e_cumprem_requisitos_plataforma() -> None:
    for nome in ARQUIVOS_ESPERADOS:
        assert (K8S_DIR / nome).is_file(), f"Manifesto ausente: {nome}"

    api_yaml = (K8S_DIR / "05-api.yaml").read_text(encoding="utf-8")
    assert "namespace: providentia" in api_yaml
    assert "path: /healthz" in api_yaml
    assert "path: /readyz" in api_yaml
    assert "runAsNonRoot: true" in api_yaml

    ui_yaml = (K8S_DIR / "06-ui.yaml").read_text(encoding="utf-8")
    assert "path: /_stcore/health" in ui_yaml
    assert "runAsNonRoot: true" in ui_yaml

    postgres_yaml = (K8S_DIR / "03-postgres.yaml").read_text(encoding="utf-8")
    assert "kind: StatefulSet" in postgres_yaml
    assert "pg_isready" in postgres_yaml
    assert "volumeClaimTemplates:" in postgres_yaml

    flyway_yaml = (K8S_DIR / "04-flyway-job.yaml").read_text(encoding="utf-8")
    assert "kind: Job" in flyway_yaml
    assert "flyway/flyway:11-alpine" in flyway_yaml

    cronjob_yaml = (K8S_DIR / "07-etl-cronjob.yaml").read_text(encoding="utf-8")
    assert "kind: CronJob" in cronjob_yaml
    assert 'args: ["--job", "diario"]' in cronjob_yaml
    assert 'args: ["--job", "fundamentalista"]' in cronjob_yaml

    secret_yaml = (K8S_DIR / "02-secret.example.yaml").read_text(encoding="utf-8")
    assert "CHANGE_ME_STRONG_PASSWORD" in secret_yaml
    assert "providentia_dev" not in secret_yaml
