# 11 — Testcontainers

Testcontainers speaks the Docker Engine API, so it runs on Apple container
through **socktainer**. It works well — Postgres, Redis, Kafka, MySQL,
LocalStack, Elasticsearch all come up — but there is one **mandatory** change and
a handful of caveats that produce confusing failures if you don't know them
upfront.

> **TL;DR**
> ```bash
> ./scripts/socktainer-service.sh start
> export DOCKER_HOST="unix://$HOME/.socktainer/container.sock"
> export TESTCONTAINERS_RYUK_DISABLED=true
> ```
> Then run your suite as normal. Both variables are required, not optional.

## Why socktainer, and not the platform directly

Testcontainers has no Apple container backend. It constructs Docker Engine API
calls — `POST /containers/create`, `/containers/{id}/start`, port inspection,
log streaming — and socktainer answers them on Apple container's behalf.
`container` alone cannot serve those calls; there is no Docker API on the XPC
interface.

So the chain is:

```
your test  ->  Testcontainers client  ->  Docker Engine API (v1.51, partial)
           ->  socktainer  ->  XPC  ->  container-apiserver  ->  one VM per container
```

## Setup

### 1. Start socktainer

```bash
./scripts/socktainer-service.sh start
```

This installs a LaunchAgent so it survives logout and reboot. Don't use
`brew services start socktainer` — it sets `HOME` to a Homebrew directory, which
puts the socket somewhere your tools won't find and writes the Docker context
where your CLI never looks. The script header explains it; so does
[05 — Docker compatibility](05-docker-compat.md#dont-use-brew-services-start-socktainer).

Verify:

```bash
./scripts/socktainer-service.sh status
docker --context socktainer ps
```

### 2. Set `DOCKER_HOST`

Most Testcontainers clients read `DOCKER_HOST` and **ignore Docker contexts
entirely**. Selecting the `socktainer` context is not enough on its own.

```bash
export DOCKER_HOST="unix://$HOME/.socktainer/container.sock"
```

There's a ready-made snippet:

```bash
source examples/06-testcontainers/env.sh
```

> Setting `DOCKER_HOST` permanently in your shell profile is a trap for
> everything *else*: it silently overrides whatever Docker context you select, so
> `docker context use desktop-linux` appears to do nothing. Scope it to your test
> command or your build tool, not your profile. `dwhich` warns when it's set.

### 3. Disable Ryuk — mandatory

```bash
export TESTCONTAINERS_RYUK_DISABLED=true
```

**Why.** Ryuk is Testcontainers' reaper sidecar: it starts first, your test
session connects to it, and when the connection drops Ryuk deletes everything
labelled with that session. It works by **bind-mounting the Docker socket into
itself**.

socktainer does relay a `/var/run/docker.sock` bind mount to its own API, but
Ryuk's reaping protocol isn't supported. Leave it enabled and your suite hangs
during container startup or fails with a `Can not connect to Ryuk` style error
before a single test runs.

**The cost.** Nothing cleans up after a crashed or killed test run. Leftover
containers accumulate and hold reserved memory. Add explicit teardown — see
[Cleaning up without Ryuk](#cleaning-up-without-ryuk).

## Per-language configuration

All equivalent; pick whatever fits your build.

### Java / Kotlin

Environment variables work, and are the least surprising in CI:

```bash
DOCKER_HOST="unix://$HOME/.socktainer/container.sock" \
TESTCONTAINERS_RYUK_DISABLED=true \
./gradlew test
```

Or `~/.testcontainers.properties` — note that **`$HOME` is not expanded** in this
file, so write the literal path:

```properties
docker.host=unix:///Users/YOU/.socktainer/container.sock
testcontainers.reuse.enable=false
```

Or JVM system properties, which is the cleanest option for a shared build file:

```groovy
// build.gradle.kts / build.gradle
tasks.test {
    systemProperty("docker.host", "unix://${System.getProperty("user.home")}/.socktainer/container.sock")
    environment("TESTCONTAINERS_RYUK_DISABLED", "true")
}
```

```xml
<!-- maven-surefire-plugin -->
<configuration>
  <environmentVariables>
    <DOCKER_HOST>unix:///Users/YOU/.socktainer/container.sock</DOCKER_HOST>
    <TESTCONTAINERS_RYUK_DISABLED>true</TESTCONTAINERS_RYUK_DISABLED>
  </environmentVariables>
</configuration>
```

Sizing a container's memory (see [the memory caveat](#1-memory-is-a-hard-reservation)):

```java
var postgres = new PostgreSQLContainer<>("postgres:17-alpine")
    .withCreateContainerCmdModifier(cmd -> cmd.getHostConfig()
        .withMemory(2L * 1024 * 1024 * 1024));   // 2 GiB
```

### Node / TypeScript

```bash
DOCKER_HOST="unix://$HOME/.socktainer/container.sock" \
TESTCONTAINERS_RYUK_DISABLED=true \
npm test
```

Or in the test setup, before any container is created:

```ts
process.env.DOCKER_HOST = `unix://${process.env.HOME}/.socktainer/container.sock`;
process.env.TESTCONTAINERS_RYUK_DISABLED = "true";
```

```ts
import { GenericContainer } from "testcontainers";

const redis = await new GenericContainer("redis:alpine")
  .withExposedPorts(6379)
  .withResourcesQuota({ memory: 0.5 })   // GiB — see the CPU caveat below
  .start();

// Always use the mapped port. Never hard-code one.
const url = `redis://${redis.getHost()}:${redis.getMappedPort(6379)}`;
```

### Go

`testcontainers-go` reads `~/.testcontainers.properties` as well as the
environment:

```bash
export DOCKER_HOST="unix://$HOME/.socktainer/container.sock"
export TESTCONTAINERS_RYUK_DISABLED=true
go test ./...
```

```go
req := testcontainers.ContainerRequest{
    Image:        "postgres:17-alpine",
    ExposedPorts: []string{"5432/tcp"},
    Env:          map[string]string{
        "POSTGRES_PASSWORD": "devonly",
        // Keep PGDATA off the volume root: ext4 volumes contain /lost+found.
        "PGDATA":            "/var/lib/postgresql/data/pgdata",
    },
    WaitingFor: wait.ForListeningPort("5432/tcp").WithStartupTimeout(2 * time.Minute),
}
```

Note the generous startup timeout — every container boots a kernel here.

### Python

```bash
export DOCKER_HOST="unix://$HOME/.socktainer/container.sock"
export TESTCONTAINERS_RYUK_DISABLED=true
pytest
```

Or in `conftest.py`, before importing `testcontainers`:

```python
import os
from pathlib import Path

os.environ["DOCKER_HOST"] = f"unix://{Path.home()}/.socktainer/container.sock"
os.environ["TESTCONTAINERS_RYUK_DISABLED"] = "true"
```

### .NET

Same two environment variables; `Testcontainers` reads `DOCKER_HOST` and
`TESTCONTAINERS_RYUK_DISABLED`. Or explicitly:

```csharp
var container = new ContainerBuilder()
    .WithImage("postgres:17-alpine")
    .WithDockerEndpoint($"unix://{Environment.GetFolderPath(
        Environment.SpecialFolder.UserProfile)}/.socktainer/container.sock")
    .WithPortBinding(5432, true)
    .Build();
```

## The caveats that actually bite

### 1. Memory is a hard reservation

The most common failure, and the least obvious. `--memory` here is **RAM
allocated to the container's VM at boot**, not an elastic cgroup limit. The
default is **1 GiB**. A Postgres or JVM container that was comfortable on Docker
Desktop gets OOM-killed inside the guest, and the process dies with nothing
useful in the container logs.

```bash
container logs --boot <name>     # the guest-side death is here, not in normal logs
cres                             # what each container VM actually reserved
```

Set it explicitly per container (examples above per language). There is no
"unlimited" — Docker's `--memory 0` maps to the 1 GiB default, not host RAM.

Then budget the whole suite: memory is reserved **per container**, not shared.
Six containers at 1 GiB each reserve 6 GiB the moment they're up. A suite that
starts containers in parallel across test classes can reserve more than your Mac
has, at which point macOS swaps and everything crawls.

### 2. `--cpus` is whole cores

Fractions are floored to the nearest whole core, minimum 1. `withCpuCount(0.5)`
gets 1 vCPU. `cpu_shares`, `cpu_period` and `cpu_quota` have no effect at all.
Tests that assert on CPU throttling behaviour won't reproduce.

### 3. Postgres and `/lost+found`

Every Apple container named volume is ext4, and ext4 always has a `/lost+found`
directory. `initdb` refuses a non-empty data directory.

socktainer **removes it automatically** when a Postgres container is created, so
this usually just works. It only breaks if you opted out with
`SOCKTAINER_CLEAN_VOLUMES=false` or the volume label
`socktainer.clean-volumes=false`. Don't.

For other databases with the same check (MySQL, MongoDB, Elasticsearch), point
the data directory at a subdirectory: `PGDATA=/var/lib/postgresql/data/pgdata`
and equivalents.

### 4. Startup is slower, so raise your timeouts

Every container boots its own microVM. First run per image also fetches the
guest kernel and init image. Expect ~1–3 s per container instead of ~100 ms, and
much more on a cold image.

Warm the images once before the suite:

```bash
container image pull postgres:17-alpine
container image pull redis:alpine
container image pull confluentinc/cp-kafka:latest
```

And raise startup timeouts rather than fighting flaky waits:

```java
.withStartupTimeout(Duration.ofMinutes(2))
```

### 5. No static IPs — use the mapped port

`--ip` and per-container IPAM config can't be honoured; the address allocator
rotates. Always use `getHost()` + `getMappedPort()` (or your language's
equivalent) and never a hard-coded address or fixed host port.

Fixed host ports (`withFixedExposedPort`) do work, but they collide with anything
else already on that port — including Docker Desktop if it's still running.

### 6. `/.dockerenv` doesn't exist

Docker's daemon fabricates that file inside every container. Apple container
doesn't. Code (yours or a library's) that probes `/.dockerenv` to answer "am I
inside a container" will decide it isn't. Detect it another way — an environment
variable you set, or `/proc/1/cgroup`.

This also affects filesystems exported with `docker export`.

### 7. Docker-in-Docker and `--privileged` won't work properly

There is no privileged mode on this platform. socktainer maps `--privileged` to
`--cap-add=ALL`, which unblocks some uses (buildx's `docker-container` driver
rbind-mounting its build context) but grants no device access and doesn't touch
seccomp or AppArmor.

Suites that start a `docker:dind` container, or Testcontainers modules that need
a nested daemon, are the ones to keep on Docker Desktop or Colima.

### 8. Container reuse is unreliable without Ryuk

`testcontainers.reuse.enable=true` depends on bookkeeping that assumes a reaper
is present. Leave reuse off:

```properties
testcontainers.reuse.enable=false
```

Caveats 9–12 were found running a Keycloak extension suite (Java, JUnit 5) on
Testcontainers 2.0.5 and testcontainers-keycloak 4.2.1, with socktainer 1.2.1.

### 9. Image pulls through the Docker API fail

`docker pull` through socktainer works, but **docker-java** — the client inside
Testcontainers for Java — rejects the pull and the container never starts:

```text
ContainerFetchException: Can't get Docker image: RemoteDockerImage(imageName=...)
  Caused by: DockerClientException: Could not pull image: Image digest: sha256:...
```

socktainer's pull progress stream ends without the final `Status: Downloaded
newer image` / `Status: Image is up to date` line docker-java waits for, so a
pull that actually succeeded is reported as a failure.

Fix: pre-pull with the native CLI, which the default pull policy then finds:

```bash
container image pull quay.io/keycloak/keycloak:26.6
```

Watch for libraries that set a **time-based** pull policy.
testcontainers-keycloak hardcodes `PullPolicy.ageBased(Duration.ofHours(24))`,
so any image built more than a day ago is re-pulled on every run and fails even
after pre-pulling. Override it:

```java
keycloak.withImagePullPolicy(PullPolicy.defaultPolicy()); // pull if missing
```

The same applies to sidecars Testcontainers pulls on its own, such as
`testcontainers/sshd` behind host access (see caveat 11).

### 10. Files can't be copied into a container before it starts

Anything that copies files into a created-but-not-started container fails:

```text
NotFoundException: Status 404: {"message":"Rootfs not found for container: <id>"}
  at ...CopyArchiveToContainerCmdImpl.exec
  at org.testcontainers.containers.ContainerState.copyFileToContainer
```

That covers `withCopyFileToContainer`, `withCopyToContainer`, `MountableFile`,
and wrappers built on them — for example testcontainers-keycloak's
`withProviderClassesFrom` and `withRealmImportFile`. socktainer serves
`PUT /containers/{id}/archive` only once the container's VM is running.

Fix: bind-mount a **directory** instead.

```java
container.withFileSystemBind(Path.of("build/providers").toAbsolutePath().toString(),
        "/opt/keycloak/providers", BindMode.READ_ONLY);
```

Mount a directory that holds exactly what the container should see. A directory
bind replaces the whole target, and build output folders often hold more than
you think: `build/libs` next to the runtime jar also has the `-sources.jar`,
which carries the same resources. Keycloak then aborts at startup with Liquibase
`Found 2 files with the path 'META-INF/...changelog.xml'`. Copy the one jar into
a staging directory and mount that.

### 11. `withAccessToHost` / `exposeHostPorts` can't resolve the host

Testcontainers reaches services on the host (MockServer, GreenMail, a stub
server in the test JVM) through `host.testcontainers.internal`, an `/etc/hosts`
entry it injects with `--add-host`, tunnelled through an sshd sidecar. Apple
container has no `--add-host`, so the name never resolves:

```text
java.net.UnknownHostException: host.testcontainers.internal: System error
```

You don't need the tunnel. Containers here reach the Mac **directly** at the
`vmnet` gateway:

```bash
container network inspect default     # "ipv4Gateway": "192.168.64.1"
```

So on this platform:

1. Point the container at the gateway address instead of
   `host.testcontainers.internal`.
2. Skip `withAccessToHost(true)` and `Testcontainers.exposeHostPorts(...)`.
3. Make the host-side server listen on the gateway interface or `0.0.0.0` —
   **not loopback**. MockServer binds all interfaces by default; GreenMail's
   `ServerSetupTest` binds `127.0.0.1`, so use
   `ServerSetupTest.SMTP.createCopy("192.168.64.1")`. Binding to the gateway
   rather than `0.0.0.0` keeps the test server off your LAN.

This needs no `sudo`, unlike the `--localhost` DNS domain in
[06 — Networking](06-networking.md), and it doesn't touch iCloud Private Relay.

### 12. JVM heap percentages tuned for Docker Desktop starve the JVM

Caveat 1 has a JVM-specific trap. Some libraries size the heap as a
**percentage** of container memory, with values chosen for Docker Desktop, where
the JVM sees the whole shared VM. testcontainers-keycloak sets
`-XX:InitialRAMPercentage=1 -XX:MaxRAMPercentage=5`: about 800 MB of a 16 GB
Docker VM, but about **100 MB** of a 2 GiB Apple container VM. The server dies
during startup:

```text
Terminating due to java.lang.OutOfMemoryError: Java heap space
IllegalStateException: Wait strategy failed. Container is dead
```

Testcontainers removes the dead container, so its logs are gone. Reproduce with
`container run` to see them. Fix: raise the percentage and the VM memory
together:

```java
keycloak.withRamPercentage(25, 70)
        .withCreateContainerCmdModifier(cmd -> cmd.getHostConfig()
            .withMemory(2L * 1024 * 1024 * 1024));
```

Setting `JAVA_OPTS_KC_HEAP` with `withEnv` doesn't help: the library overwrites
it in `configure()`.

### Keeping one suite working on both runtimes

Caveats 9–12 need code changes, so gate them on the runtime rather than forking
the suite. A socktainer `DOCKER_HOST` is a reliable signal:

```java
static final boolean APPLE_CONTAINER =
    Optional.ofNullable(System.getenv("DOCKER_HOST")).orElse("").contains("socktainer");
```

Put the workarounds in one subclass (for example `class TestKeycloakContainer
extends KeycloakContainer`). Override `configure()`, `start()`,
`withAccessToHost` and the copy helpers. Tests then change only their
constructor call, and Docker Desktop keeps the stock behaviour. Pair it with an
opt-in build switch:

```groovy
tasks.named("test") {
    // ./gradlew test -PappleContainer
    if (project.hasProperty("appleContainer")) {
        environment "DOCKER_HOST", "unix://${System.getProperty("user.home")}/.socktainer/container.sock"
        environment "TESTCONTAINERS_RYUK_DISABLED", "true"
    }
}
```

## Cleaning up without Ryuk

Add this to your test teardown, a `make` target, or a git hook — whatever you'll
actually run.

```bash
# containers Testcontainers created (it labels them)
docker --context socktainer ps -aq \
  --filter "label=org.testcontainers=true" | xargs -r docker --context socktainer rm -f

# volumes it left behind
docker --context socktainer volume ls -q \
  --filter "label=org.testcontainers=true" | xargs -r docker --context socktainer volume rm
```

Blunter, via the platform CLI — useful when the labels were normalised or you
just want a clean slate:

```bash
container stop --all
container prune
container volume prune     # destroys volume contents, no undo
```

Nuclear, and the fastest way to reclaim reserved memory:

```bash
container system stop && container system start
```

Recommended Gradle wiring:

```kotlin
tasks.register<Exec>("reapTestcontainers") {
    commandLine("bash", "-c",
        "docker --context socktainer ps -aq --filter label=org.testcontainers=true " +
        "| xargs -r docker --context socktainer rm -f")
    isIgnoreExitValue = true
}
tasks.test { finalizedBy("reapTestcontainers") }
```

## Verifying your setup

```bash
# 1. socktainer is answering
./scripts/socktainer-service.sh status

# 2. the Docker API works and sees Apple container
docker --context socktainer ps

# 3. a container starts, publishes a port and is reachable
docker --context socktainer run -d --name tc-probe -p 127.0.0.1:55432:5432 \
  -e POSTGRES_PASSWORD=devonly --memory 1g postgres:17-alpine
sleep 15
docker --context socktainer exec tc-probe pg_isready
docker --context socktainer rm -f tc-probe
```

If all three pass, Testcontainers will work. If step 3 fails, it's the platform,
not Testcontainers — start at [10 — Troubleshooting](10-troubleshooting.md).

## Symptom table

| Symptom | Cause | Fix |
|---|---|---|
| Hangs before any test runs; `Can not connect to Ryuk` | Ryuk enabled | `TESTCONTAINERS_RYUK_DISABLED=true` |
| `Could not find a valid Docker environment` | `DOCKER_HOST` unset, or socktainer down | `source examples/06-testcontainers/env.sh` |
| Every docker call hangs ~30 s then fails | stale socket from a crashed socktainer | `rm -f ~/.socktainer/container.sock && ./scripts/socktainer-service.sh start` |
| Container exits immediately, logs empty | OOM inside the guest VM | raise `--memory`; check `container logs --boot` |
| `initdb: directory exists but is not empty` | ext4 `/lost+found` | don't disable `SOCKTAINER_CLEAN_VOLUMES`; or set `PGDATA` to a subdir |
| Flaky wait strategies / startup timeouts | a kernel boots per container | raise timeouts; pre-pull images |
| Works, then fails after many runs; `EHOSTUNREACH` | `vmnet` state degraded | `container system stop && container system start`, restart socktainer (`cnetreset`) |
| Leftover containers after a crashed run | Ryuk disabled | run the reaper snippet above |
| Assertion on `/.dockerenv` fails | not created here | detect containers differently |
| Mysterious XPC errors | client/daemon version skew | `./scripts/doctor.sh` |
| `Could not pull image: Image digest: sha256:...` | docker-java can't parse socktainer's pull stream (caveat 9) | `container image pull <image>`; use `PullPolicy.defaultPolicy()` |
| Re-pull fails every run despite pre-pulling | library sets an age-based pull policy (caveat 9) | override with `withImagePullPolicy(PullPolicy.defaultPolicy())` |
| `Status 404: Rootfs not found for container` | copy into a not-yet-started container (caveat 10) | bind-mount a staging directory instead |
| `UnknownHostException: host.testcontainers.internal` | no `--add-host` (caveat 11) | use the `vmnet` gateway address; bind host servers off loopback |
| JVM container dies at startup: `OutOfMemoryError: Java heap space` | heap % tuned for Docker Desktop (caveat 12) | raise `MaxRAMPercentage` and `--memory` |

## Should you use it here?

| Your suite | Verdict |
|---|---|
| Postgres / MySQL / Redis / Kafka / LocalStack / Elasticsearch | **Yes.** Works, and you get Docker Desktop's idle RAM back. |
| Many containers started in parallel | **Careful.** Memory is reserved per container; budget it or you'll swap. |
| Depends on Ryuk semantics for cleanup | **Workable**, with your own teardown. |
| Tests that copy files into containers, or call back to the host | **Yes, with changes** — see caveats 10 and 11. |
| Docker-in-Docker, `--privileged` with devices, tight CPU limits | **No.** Keep Docker Desktop or Colima for this project. |

You don't have to decide globally. `duse desktop` before a problematic suite,
`duse apple` afterwards — or scope `DOCKER_HOST` per project so different repos
use different runtimes.

## See also

- [examples/06-testcontainers](../examples/06-testcontainers/README.md) — the
  `env.sh` helper and a condensed version of this page
- [05 — Docker compatibility](05-docker-compat.md) — what socktainer does and
  doesn't implement
- [socktainer's own Testcontainers tutorial](https://socktainer.github.io/tutorial/testcontainers)
