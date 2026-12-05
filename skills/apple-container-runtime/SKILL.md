---
name: apple-container-runtime
description: Run, build and debug containers with Apple's `container` runtime on macOS instead of Docker. Use when the task involves docker or container commands on a Mac, `docker run` flags such as --privileged or --network host, a container that exits or is OOM-killed with empty logs, `--memory` sizing, or when `docker` may or may not be pointed at Apple container.
compatibility: macOS 26+ on Apple silicon with apple/container installed. Commands are for the `container` CLI and optionally socktainer.
metadata:
  repo: emdzej/apple-container-guide
  verified-with: "container 1.4.1, socktainer 1.2.1"
---

# Apple container: runtime basics

Apple container boots **one lightweight VM per container**, each with its own kernel. That one fact
explains almost every difference from Docker Desktop. Detect first, translate commands, never emit the
impossible flags, size memory, and read the boot log before blaming the image.

## 1. Detect the runtime before assuming one

```bash
docker context show
docker context inspect "$(docker context show)" --format '{{.Endpoints.docker.Host}}'
echo "DOCKER_HOST=${DOCKER_HOST:-unset}"
container system status 2>/dev/null | head -3
```

| Endpoint contains | Runtime |
|---|---|
| `socktainer` | Apple container (through the Docker API shim) |
| `.docker/run/docker.sock` | Docker Desktop |
| `colima` / `orbstack` / `podman` | that runtime |

`DOCKER_HOST` **overrides the context**; check it before concluding the context is wrong. If `container
system status` succeeds, Apple container is available no matter what `docker` points at.

Two ways to drive it, pick one per task and say which:

- **Path A, the `container` CLI.** No extra daemon. One-off containers, builds, `logs --boot`, `system df`, `machine`.
- **Path B, `docker` via socktainer** (`docker context use socktainer`). When the project already uses
  `docker` / `docker compose`, a Makefile or a Docker-API test suite. Default to B for Compose and Testcontainers.

Do not write a docker-to-container wrapper script: the flags differ enough that partial translation changes meaning.

## 2. Command translation

| docker | container |
|---|---|
| `run`, `exec`, `logs`, `build` | same verb: `container run`, `container exec`, `container logs`, `container build` |
| `ps` | `container ls` (`-a`, `-q`, `--format json`) |
| `images`, `pull`, `push`, `rmi` | `container image ls`, `pull`, `push`, `rm` |
| `login` | `container registry login` |
| `volume ls`, `network ls` | `container volume ls`, `container network ls` |
| `system df`, `info` | `container system df`, `container system status` |
| `system prune` | `container prune && container image prune && container network prune` |
| `restart X` | `container stop X && container start X` |
| `buildx build --platform a,b` | `container build --arch arm64 --arch amd64` |

No equivalent, do not emit or retry with variations: `pause`, `unpause`, `commit`, `diff`, `top`,
`search`, `update`.

## 3. Flags that are impossible

No shared kernel or network namespace exists, so no release will add these. Do not retry them.

| Flag | Instead |
|---|---|
| `--network host` | `--publish`, or a `--localhost` DNS domain for host access |
| `--privileged` | explicit `--cap-add` (through socktainer it silently becomes `--cap-add=ALL`, not equivalent) |
| `--pid`, `--ipc`, `--uts`, `--userns` | redesign, or use a fallback runtime |
| `--device`, `--gpus` | run natively or remotely |
| `--ip`, `--add-host`, `--network none` | service names via DNS; compose front ends write /etc/hosts; `container network create --internal` |
| `--restart` | only socktainer honours it, and only while socktainer runs |
| `-v ...:cached` / `:delegated` / `:z` / `:Z` | plain `-v src:dst[:ro]` |

Same spelling, different behaviour:

- `--memory` is a **hard VM reservation at boot**, default **1 GiB**. Too low means the process is OOM-killed
  in the guest with **nothing in `container logs`**. `--memory 0` maps to 1 GiB.
- `--cpus` takes whole vCPUs; 1.5 becomes 1. CPU shares, period and quota are ignored.
- `--platform`: `linux/arm64` native or `linux/amd64` under Rosetta, nothing else.

**Always set `--memory` for databases and JVMs** (postgres, mysql, mongo, elasticsearch, kafka, any JVM).
Budget the whole stack: memory is reserved per container, so six services at 1 GiB reserve 6 GiB.

```bash
container run -d --name db --memory 2g --cpus 2 \
  -e POSTGRES_PASSWORD=devonly -e PGDATA=/var/lib/postgresql/data/pgdata \
  -v pgdata:/var/lib/postgresql/data -p 127.0.0.1:5432:5432 docker.io/library/postgres:17-alpine
```

## 4. Diagnose a container that dies, in this order

```bash
container logs --boot <name>     # kernel/init failures and OOM before the process wrote anything
container logs -n 100 <name>
container inspect <name>         # .status.state, .status.networks[0].ipv4Address
container stats --no-stream      # actual vs reserved memory
```

Do not conclude "the image is broken" until `logs --boot` has been read. The usual answer is too little `--memory`.

If client and daemon disagree (`container system status` shows different `client.version` and `server.version`,
or plugins "not found" though installed), there are **two installs** (the .pkg in /usr/local and Homebrew).
That is the most common broken state; keep one, and see the repository's `scripts/doctor.sh`.

## 5. Networking facts that change code

- Every container has a **real routable IP**, reachable from the host without `--publish`:
  `container inspect X | jq -r '.[0].status.networks[0].ipv4Address'`.
- A published port needs the VM to boot first (about a second). Retry in a loop after `run -d`, never a bare `sleep 1`.
- Bare hostnames do not resolve. With a `[dns] domain` set use `<name>.<domain>`; on custom networks neither works.
- Compose service discovery needs socktainer, which runs its own DNS (`<service>` and `<service>.<project>`).
- No `host.docker.internal`; create it: `sudo container system dns create host.container.internal --localhost 203.0.113.113`.

## 6. Builder size

The default builder (2 CPUs, 2 GiB) is too small for real builds:

```bash
container builder stop && container builder delete
container builder start --cpus 8 --memory 32g
```

## 7. When to stop and switch runtime

If the task truly needs `--privileged` with devices, `--network host`, `--pid host`, Docker-in-Docker or a GPU,
**say so and switch** (Colima is the usual choice: `./scripts/switch-runtime.sh colima`). Report which runtime
you used and why. Do not silently fall back or spend turns approximating a feature that does not exist.

## 8. Verify before reporting success

```bash
container ls -a                       # running, or exited?
container logs --boot <name>
curl -sf http://127.0.0.1:<port>/
container stats --no-stream <name>
```

A container in `stopped` state is not a working deployment.

## Mistakes, ranked

1. `--privileged` or `--network host`, then retrying variations.
2. No `--memory`, then misreading the silent OOM as a broken image.
3. Reading `container logs` but not `container logs --boot`.
4. Assuming `docker` reaches Apple container without checking the context.
5. `curl` straight after `run -d` with no retry.

Full guide: https://github.com/emdzej/apple-container-guide
