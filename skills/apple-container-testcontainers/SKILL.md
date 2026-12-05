---
name: apple-container-testcontainers
description: Make Testcontainers suites (Java, Kotlin, Node, Go, Python, .NET) work against Apple's `container` runtime through socktainer. Use when tests hang before starting, Ryuk fails, there is an image-pull error with a digest, "Rootfs not found for container", host.testcontainers.internal does not resolve, or a JVM container hits OutOfMemoryError on a Mac using Apple container.
compatibility: macOS 26+, Apple container plus socktainer running, any Testcontainers client.
metadata:
  repo: emdzej/apple-container-guide
  verified-with: "container 1.4.1, socktainer 1.2.1"
---

# Apple container: Testcontainers

Testcontainers speaks the Docker API, so route it through **socktainer**, not the platform directly.

## Required setup (both are mandatory)

```bash
# socktainer running (guide repo): ./scripts/socktainer-service.sh start
export DOCKER_HOST="unix://$HOME/.socktainer/container.sock"
export TESTCONTAINERS_RYUK_DISABLED=true
```

Most clients read `DOCKER_HOST` and **ignore Docker contexts**. Ryuk reaps by bind-mounting the Docker socket
into itself, which socktainer relays but cannot honour; leave it enabled and the suite hangs before any test runs.

## Consequences of Ryuk being off

Nothing cleans up after a crashed run. Add teardown:

```bash
docker --context socktainer ps -aq --filter label=org.testcontainers=true \
  | xargs -r docker --context socktainer rm -f
```

Container reuse is unreliable without Ryuk. Also raise startup timeouts (a kernel boots per container), always
set container memory (hard reservation, default 1 GiB), use the mapped port rather than a static IP, and note
`/.dockerenv` does not exist. Docker-in-Docker and `--privileged` do not work properly.

## Errors, each with a known fix (do not retry blindly)

| Error | Fix |
|---|---|
| `Could not pull image: Image digest: sha256:...` | `container image pull <image>` first; force `PullPolicy.defaultPolicy()` if a library uses an age-based policy |
| `Status 404: Rootfs not found for container` | pre-start file copies are unsupported; bind-mount a directory instead |
| `UnknownHostException: host.testcontainers.internal` | no `--add-host`; reach the host at the `vmnet` gateway (`container network inspect default`) and keep the host server off loopback |
| `OutOfMemoryError: Java heap space` in a JVM container | heap percentage tuned for Docker Desktop; raise `MaxRAMPercentage` and the container memory |
| Postgres `initdb` fails on a volume | `/lost+found`; set `PGDATA` to a subdirectory |

## Verify the setup

```bash
./scripts/socktainer-service.sh status          # from the guide repo
docker --context socktainer ps                  # the Docker API sees Apple container
docker --context socktainer run -d --name tc-probe -p 127.0.0.1:55432:5432 \
  -e POSTGRES_PASSWORD=devonly --memory 1g postgres:17-alpine
until docker --context socktainer exec tc-probe pg_isready; do sleep 2; done
docker --context socktainer rm -f tc-probe
```

Per-language configuration (Java, Node, Go, Python, .NET), a symptom table and the 12 caveats are in
docs/11-testcontainers.md of https://github.com/emdzej/apple-container-guide
