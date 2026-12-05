---
name: apple-container-compose-storage
description: Compose files, volumes and image moves on Apple's `container` runtime. Use when running `docker compose` or `container-compose` on a Mac with Apple container, when Postgres fails with lost+found, a non-root image cannot write its volume, named volumes or bind mounts behave oddly, or `container image load` / `docker save` fail.
compatibility: macOS 26+, Apple container with socktainer (docker compose) or container-compose.
metadata:
  repo: emdzej/apple-container-guide
  verified-with: "container 1.4.1, socktainer 1.2.1, container-compose 1.2.0"
---

# Apple container: Compose, storage, images

Companion to `apple-container-runtime`. Memory is a hard per-container reservation (default 1 GiB), so size
every service.

## Compose

Prefer **`docker compose` through socktainer** (`docker context use socktainer`): it provides service DNS.
If you must use `container-compose`, these are hard constraints:

1. **List-form `command:` and `entrypoint:` always.** A string form is passed as one argv element and the
   container exits with `No such file or directory`.
   ```yaml
   command: ["sh", "-c", "until pg_isready -h db; do sleep 1; done; exec myapp"]
   ```
2. **Always set a project `name:`.** One global hostname namespace; two stacks with a `db` service collide.
3. **Set `mem_limit` on every service.** Unset means 1 GiB reserved.
4. `container-compose down` only **stops**; containers and volumes remain. Follow with `container rm`.
5. It ignores `cpus:`, `restart:` and healthcheck-gated `depends_on`, and has only `up`, `down`, `build`, `version`.

Lint a file before porting: `./scripts/compose-check.sh path/to/compose.yaml` (from the guide repo).

## Storage

- **Databases go on named volumes, never bind mounts.** The bind-mount penalty is larger than on Docker Desktop.
- **ext4 volumes always contain `/lost+found`**, and `initdb` refuses a non-empty directory. Set `PGDATA` to a
  subdirectory (works everywhere), or clear it: `container run --rm -v vol:/v alpine rm -rf /v/lost+found`.
  socktainer strips it for Postgres images; the `container` CLI does not.
- **New named volumes are empty and root-owned.** Nothing is copied from the image on first mount, neither
  content nor ownership. A non-root image (Keycloak uid 1000 and many others) cannot write its data directory:
  chown once before first start using the service's own image as root. In Compose use a one-shot init service
  with `depends_on: condition: service_completed_successfully`.
- **Anonymous volumes (`-v /path`) are not removed by `--rm`.** Name every volume so it can be found and cleaned.
- Put `node_modules` and package caches on named volumes, source on a bind mount.

## Images

- `container image load` wants an **OCI** archive; `docker save` emits a **Docker** archive. Not interchangeable.
- Docker to Apple container: `docker --context desktop-linux save X | docker --context socktainer load`.
- `docker save` of a registry-pulled image fails with `ContentStore missing blob data`; re-pull on the target.
- Prefer `container image pull` over tarballs whenever the image is in a registry.
- Multi-arch: `container build --arch arm64 --arch amd64 -t tag .` (amd64 runs under Rosetta; slower, some binaries fail).

## Disk

`container system df` shows usage; `container prune && container image prune && container network prune`
reclaims it. The guide repo's `scripts/cleanup.sh` does the safe set (add `--aggressive` for unused images and the builder cache).

Full guide: https://github.com/emdzej/apple-container-guide
