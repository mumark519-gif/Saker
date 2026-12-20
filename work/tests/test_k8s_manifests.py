from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "infra" / "k8s"


def _documents(name: str) -> list[dict]:
    with (K8S / name).open(encoding="utf-8") as source:
        return [item for item in yaml.safe_load_all(source) if item]


def _pod_spec(document: dict) -> dict:
    if document["kind"] == "Job":
        return document["spec"]["template"]["spec"]
    return document["spec"]["template"]["spec"]


def test_release_workloads_share_image_secret_and_hardened_identity():
    workloads = [
        _documents("falcon-api.yaml")[0],
        _documents("falcon-migrate.yaml")[0],
        *_documents("falcon-runtime.yaml"),
    ]
    images = set()
    for workload in workloads:
        pod = _pod_spec(workload)
        assert pod["automountServiceAccountToken"] is False
        assert pod["securityContext"]["runAsNonRoot"] is True
        assert pod["securityContext"]["runAsUser"] == 10001
        container = pod["containers"][0]
        images.add(container["image"])
        assert container["envFrom"] == [{"secretRef": {"name": "falcon-api-env"}}]
        assert container["securityContext"]["allowPrivilegeEscalation"] is False
        assert container["securityContext"]["capabilities"]["drop"] == ["ALL"]
        assert container["resources"]["requests"] and container["resources"]["limits"]
    assert images == {"falcon-ai:latest"}


def test_api_and_worker_share_persistent_artifact_storage():
    api = _documents("falcon-api.yaml")[0]
    worker = next(item for item in _documents("falcon-runtime.yaml") if item["metadata"]["name"] == "falcon-worker")
    for workload in (api, worker):
        pod = _pod_spec(workload)
        claims = [volume.get("persistentVolumeClaim", {}).get("claimName") for volume in pod["volumes"]]
        assert "falcon-data" in claims
        mounts = pod["containers"][0]["volumeMounts"]
        assert {"name": "falcon-data", "mountPath": "/app/data"} in mounts
    claim = _documents("falcon-storage.yaml")[0]
    assert claim["kind"] == "PersistentVolumeClaim"
    assert claim["spec"]["accessModes"] == ["ReadWriteMany"]
    assert claim["spec"]["storageClassName"] != ""


def test_runtime_roles_use_exact_container_heartbeat_probes():
    expected = {
        "falcon-worker": ("scripts.worker", "worker"),
        "falcon-scheduler": ("scripts.scheduler", "scheduler"),
    }
    for deployment in _documents("falcon-runtime.yaml"):
        name = deployment["metadata"]["name"]
        module, role = expected[name]
        assert deployment["spec"]["replicas"] == 1
        assert deployment["spec"]["strategy"]["type"] == "Recreate"
        container = _pod_spec(deployment)["containers"][0]
        assert container["command"] == ["python", "-m", module]
        assert {"name": "FALCON_RUNTIME_CONTAINER_IDENTITY", "value": "true"} in container["env"]
        command = ["python", "-m", "scripts.check_runtime_health", "--role", role, "--local-container"]
        assert container["startupProbe"]["exec"]["command"] == command
        assert container["livenessProbe"]["exec"]["command"] == command


def test_api_has_distinct_liveness_and_dependency_readiness():
    api = _documents("falcon-api.yaml")[0]
    container = _pod_spec(api)["containers"][0]
    assert container["livenessProbe"]["httpGet"]["path"] == "/system/health"
    assert container["readinessProbe"]["httpGet"]["path"] == "/system/ready"


def test_frontend_is_a_hardened_independent_release_workload():
    deployment, service = _documents("falcon-frontend.yaml")
    pod = _pod_spec(deployment)
    container = pod["containers"][0]
    assert deployment["spec"]["replicas"] >= 2
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True
    assert container["image"] == "falcon-frontend:latest"
    assert container["readinessProbe"]["httpGet"] == {"path": "/healthz", "port": 8080}
    assert container["livenessProbe"]["httpGet"] == {"path": "/healthz", "port": 8080}
    assert container["securityContext"]["allowPrivilegeEscalation"] is False
    assert container["securityContext"]["capabilities"]["drop"] == ["ALL"]
    assert container["resources"]["requests"] and container["resources"]["limits"]
    assert service["spec"]["selector"] == {"app": "falcon-frontend"}
    assert service["spec"]["ports"] == [{"port": 80, "targetPort": 8080}]


def test_frontend_proxy_enforces_spa_fallback_and_browser_policy():
    config = (ROOT / "infra" / "docker" / "nginx.frontend.conf.template").read_text(encoding="utf-8")
    assert "proxy_pass $work_api_upstream;" in config
    assert "set $work_api_upstream ${WORK_API_UPSTREAM};" in config
    assert "resolver ${NGINX_LOCAL_RESOLVERS} valid=10s ipv6=off;" in config
    assert "try_files $uri $uri/ /index.html;" in config
    assert "Content-Security-Policy" in config
    assert "frame-ancestors 'none'" in config
    assert "object-src 'none'" in config
    assert "script-src 'self'" in config
    assert "Cross-Origin-Opener-Policy" in config


def test_network_policies_default_deny_only_falcon_and_allow_required_edges():
    policies = {item["metadata"]["name"]: item for item in _documents("falcon-network-policy.yaml")}
    assert set(policies) == {
        "falcon-default-deny",
        "falcon-frontend-ingress",
        "falcon-api-ingress",
        "falcon-dns-egress",
        "falcon-frontend-api-egress",
        "falcon-runtime-datastore-egress",
        "falcon-runtime-public-provider-egress",
    }
    deny = policies["falcon-default-deny"]["spec"]
    assert deny["policyTypes"] == ["Ingress", "Egress"]
    assert "podSelector" in deny and deny.get("ingress") is None and deny.get("egress") is None
    assert set(deny["podSelector"]["matchExpressions"][0]["values"]) == {
        "falcon-frontend", "falcon-api", "falcon-worker", "falcon-scheduler", "falcon-migrate",
    }

    frontend_ingress = policies["falcon-frontend-ingress"]["spec"]["ingress"][0]
    peer = frontend_ingress["from"][0]
    assert peer["namespaceSelector"]["matchLabels"] == {
        "kubernetes.io/metadata.name": "ingress-nginx"
    }
    assert frontend_ingress["ports"] == [{"protocol": "TCP", "port": 8080}]

    api_ingress = policies["falcon-api-ingress"]["spec"]["ingress"][0]
    assert api_ingress["from"] == [{"podSelector": {"matchLabels": {"app": "falcon-frontend"}}}]
    assert api_ingress["ports"] == [{"protocol": "TCP", "port": 8000}]

    dns = policies["falcon-dns-egress"]["spec"]["egress"][0]
    assert {item["port"] for item in dns["ports"]} == {53}
    assert {item["protocol"] for item in dns["ports"]} == {"TCP", "UDP"}

    provider = policies["falcon-runtime-public-provider-egress"]["spec"]["egress"][0]
    block = provider["to"][0]["ipBlock"]
    assert block["cidr"] == "0.0.0.0/0"
    assert {"10.0.0.0/8", "127.0.0.0/8", "169.254.0.0/16", "192.168.0.0/16"} <= set(block["except"])
    assert {item["port"] for item in provider["ports"]} == {443, 465, 587}


def test_migration_job_is_selected_by_network_policy():
    migration = _documents("falcon-migrate.yaml")[0]
    assert migration["spec"]["template"]["metadata"]["labels"] == {"app": "falcon-migrate"}
