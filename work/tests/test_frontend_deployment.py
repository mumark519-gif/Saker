from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCKER = ROOT / "infra" / "docker"


def test_frontend_image_builds_locked_assets_and_uses_unprivileged_runtime():
    dockerfile = (DOCKER / "Dockerfile.frontend").read_text(encoding="utf-8")
    assert "FROM node:24-alpine AS build" in dockerfile
    assert "RUN npm ci" in dockerfile
    assert "RUN npm run build" in dockerfile
    assert "ARG VITE_API_URL=/api/v1" in dockerfile
    assert "FROM nginxinc/nginx-unprivileged:" in dockerfile
    assert "COPY --from=build /build/dist /usr/share/nginx/html" in dockerfile
    assert "HEALTHCHECK" in dockerfile and "/healthz" in dockerfile


def test_compose_exposes_frontend_and_requires_explicit_production_origin(monkeypatch):
    # Compose interpolation is tested separately by CI. Parse with a safe
    # placeholder so this source contract never depends on developer secrets.
    monkeypatch.setenv("POSTGRES_PASSWORD", "source-contract-only")
    monkeypatch.setenv("SECRET_KEY", "source-contract-only-not-runtime")
    monkeypatch.setenv("CORS_ORIGINS", "https://falcon.invalid")
    source = (DOCKER / "docker-compose.yml").read_text(encoding="utf-8")
    assert source.count("CORS_ORIGINS: ${CORS_ORIGINS:?") == 4
    compose = yaml.safe_load(source)
    frontend = compose["services"]["falcon-frontend"]
    assert frontend["build"]["dockerfile"] == "infra/docker/Dockerfile.frontend"
    assert frontend["depends_on"] == {"falcon-api": {"condition": "service_healthy"}}
    assert frontend["ports"] == ["8080:8080"]
    assert "/healthz" in frontend["healthcheck"]["test"][-1]


def test_nginx_serves_same_origin_api_and_strict_browser_headers():
    config = (DOCKER / "nginx.frontend.conf.template").read_text(encoding="utf-8")
    assert "location /api/" in config
    assert "proxy_pass $work_api_upstream;" in config
    assert "set $work_api_upstream ${WORK_API_UPSTREAM};" in config
    assert "resolver ${NGINX_LOCAL_RESOLVERS} valid=10s ipv6=off;" in config
    dockerfile = (DOCKER / "Dockerfile.frontend").read_text(encoding="utf-8")
    assert "WORK_API_UPSTREAM=http://falcon-api:8000" in dockerfile
    assert "NGINX_ENTRYPOINT_LOCAL_RESOLVERS=1" in dockerfile
    assert "proxy_buffering off;" in config
    assert "try_files $uri $uri/ /index.html;" in config
    assert "default-src 'self'" in config
    assert "script-src 'self'" in config
    # Google's tag for counting ad sign-ups, and nothing broader than Google's own hosts.
    assert "https://www.googletagmanager.com" in config
    script_src = config.split("script-src", 1)[1].split(";", 1)[0].split()
    assert all(src == "'self'" or src.startswith("https://www.google") or src == "https://googleads.g.doubleclick.net"
               for src in script_src)
    assert "frame-ancestors 'none'" in config
    assert "object-src 'none'" in config
    assert "'unsafe-eval'" not in config

