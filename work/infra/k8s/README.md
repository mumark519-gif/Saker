# Saker Work Kubernetes release templates

These manifests define the production frontend, API, one canonical Work worker,
one scheduler, the per-release migration job, and the shared artifact claim.
They are templates: replace every `falcon-ai:latest` reference with the same
immutable API image digest, replace `falcon-frontend:latest` with its immutable
frontend image digest, and replace `falcon-rwx` with a managed `ReadWriteMany` storage class.
Do not use node-local storage for a multi-node deployment.

Create `falcon-api-env` from a secret manager, not a checked-in YAML file. It
must include production-safe `APP_ENV`, `SECRET_KEY`, `DATABASE_URL`,
`RATE_LIMIT_REDIS_URL`, explicit `CORS_ORIGINS`, and the provider configuration
needed by the enabled capabilities. The API, migration, worker, and scheduler
intentionally consume the same secret revision.

Release order:

1. Provision PostgreSQL, Redis, object/shared storage, TLS ingress, monitoring,
   a NetworkPolicy-enforcing CNI, backups, and the `falcon-api-env` Secret.
2. Review `falcon-network-policy.yaml` against the actual cluster. Its ingress
   peer expects namespace `ingress-nginx` and controller label
   `app.kubernetes.io/component=controller`. Its datastore rules expect local
   pods labelled `app.kubernetes.io/name=postgresql` and `redis`. For managed
   datastores, add a separate environment-owned policy with only their approved
   destination CIDRs and ports before applying the default deny; never open
   PostgreSQL or Redis to `0.0.0.0/0`.
3. Apply `falcon-network-policy.yaml` and prove DNS, datastore and ingress-controller
   connectivity with non-secret probes. Stop if the CNI does not enforce it.
4. Apply `falcon-storage.yaml` and wait for the claim to bind.
5. Create a uniquely named copy of `falcon-migrate.yaml`; wait for successful
   completion before rolling out any workload.
6. Apply `falcon-api.yaml`, `falcon-runtime.yaml`, and `falcon-frontend.yaml`.
7. Route TLS ingress to `falcon-frontend`; it serves the SPA and proxies `/api/`
   to `falcon-api`. Preserve its security headers and add HSTS at the HTTPS ingress.
8. Verify `/api/system/ready` through the public origin, then verify the exact worker and scheduler pods with
   `python -m scripts.check_runtime_health --role ROLE --local-container`.
9. Submit a controlled Work Run and verify its artifact remains downloadable
   after an API pod replacement before admitting production traffic.

The default-deny policy selects only the five Falcon `app` labels. Public ingress
can reach only frontend port 8080; frontend can reach only API port 8000 and DNS.
API/worker/scheduler can reach public IPv4 HTTPS and SMTP submission while the
policy excludes private, loopback, link-local/metadata and reserved ranges.
Migration can reach only DNS and the approved datastore peers. IPv6 providers,
private provider endpoints, managed databases/Redis, alternate CoreDNS labels,
service meshes and sandbox services need explicit environment-owned additions.
Validate effective policy with the deployed CNI; YAML parsing is not enforcement evidence.

Worker and scheduler use database-backed, pod-specific heartbeat probes. A
passing heartbeat proves process liveness, not successful task execution. Both
runtime deployments use `Recreate` and one replica to avoid overlapping a
release transition; database leases still remain the execution authority.

The PVC is required because API downloads and worker-created artifacts must see
the same bytes. For larger multi-region deployments, replace this filesystem
contract with the application's supported object-store implementation and test
restore, consistency, and access control before increasing replicas.

The application templates disable service-account token mounts, run as UID/GID 10001,
drop Linux capabilities, disallow privilege escalation, and set resource
bounds. Falcon-scoped default-deny and narrow connection policies are included,
but cluster admission policy, image signature verification, namespace
isolation, environment-specific managed-service egress, DNS/TLS, autoscaling, disruption budgets,
observability, and live backup/restore acceptance remain operator-owned release
gates; these files alone are not proof of a production deployment.
The frontend uses the unprivileged Nginx runtime UID/GID 101, drops capabilities,
uses writable `emptyDir` mounts only for runtime cache/state, and exposes `/healthz`.
