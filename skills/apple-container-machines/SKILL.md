---
name: apple-container-machines
description: Use `container machine`, Apple's persistent Linux VMs, instead of a throwaway container. Use when a Mac task needs a Linux shell, a Linux-only tool or build, systemd/systemctl, a filesystem that survives restarts, or a Lima/Colima/Multipass replacement, and when scripting machine create/run fails with "Operation not supported by device".
compatibility: macOS 26+ on Apple silicon with apple/container installed.
metadata:
  repo: emdzej/apple-container-guide
  verified-with: "container 1.4.1"
---

# Apple container: machines

A **machine** is a persistent general-purpose Linux VM, not a container. Choose it when the task is a Linux
shell, a Linux-only tool, a build against source already on disk, or a real service with systemd.

```bash
container machine create ubuntu:24.04 --name dev --cpus 4 --memory 8G
container machine run -n dev                       # a shell, as you
container machine run -n dev -- <command> <args...>
container machine stop dev && container machine delete dev
container machine list | inspect
```

Unlike a container: it boots the image's **init system**, its filesystem **persists across stops**, it runs as
the **host user** (not root), the Mac home is mounted at `/Users/<user>`, the working directory carries through,
and `SSH_AUTH_SOCK` is forwarded. Memory defaults to **half of host RAM**, so set `--memory`.

## Three rules when scripting

1. **Wait for readiness after `create`.** `create` returns, and `list` says `running`, about 4 s before
   `run` works; until then it fails with `Operation not supported by device`. The same window follows a `stop`.
   ```bash
   until container machine run -n dev -- true >/dev/null 2>&1; do sleep 1; done
   ```
2. **Never pass a multi-word string to `sh -c`.** It is word-split before reaching the guest and silently does
   nothing. Pass separate words, or pipe the script:
   ```bash
   container machine run -n dev -- make -C /Users/me/proj test
   printf 'apk add git\n' | container machine run -n dev -i -- sh
   ```
3. **Never hardcode the machine IP**; it changes across restarts: `container machine inspect dev | jq -r '.[0].ipAddress'`.

Two home paths exist and differ: the host home at `/Users/<user>`, the guest's own `$HOME` at `/home/<user>`.
Alpine gives busybox init; use a systemd-capable image such as `ubuntu:24.04` for `systemctl`.

Full detail: docs/13-machines.md in https://github.com/emdzej/apple-container-guide
