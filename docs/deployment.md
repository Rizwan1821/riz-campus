# Self-hosting and recovery

Start with the README on a dedicated Linux host. Keep the installation code and lab image build context read-only to the portal. The web and worker must share the same Arena database. Run them as supervised foreground processes with automatic restart. Use an absolute database path in both commands. Use one stable scope per daemon.

The quick start uses the operator's account for both processes. That configuration is suitable for a trusted local demonstration. On a permanent installation isolate the portal OS account from the Docker group and socket. Run a separate worker with access to a dedicated Docker daemon. Set fixed, administrator-controlled working directories and executable search paths for both services. Share only the database directory between these accounts. For example, provision a dedicated group containing only the web and worker accounts. Create a setgid state directory owned by that group with mode 2770. Create the database as the web account, set its group to the shared group and set its mode to 0660. On both processes pass the explicit `--group-state` flag so SQLite can create group-accessible journal files. For the portal this flag precedes the subcommand. Leave the recovery archives owner-only. Use a rootless worker daemon with functioning cgroup limits where practical. Test a launch, close and restart under the actual service identities. Never point the installation at a shared directory writable by learners.

The server binds to IPv4 loopback and checks the Host header. Use an SSH tunnel when the range runs on another trusted machine. From your workstation run the following using your own SSH account and hostname, then open the local address in the README.

```sh
ssh -N -L 8783:127.0.0.1:8783 your-account@your-host
```

The HTTP cookie is HttpOnly and SameSite Strict with an eight-hour server-side expiry. The supported HTTP endpoint is loopback. TLS reverse proxying and direct multi-tenant internet hosting need deployment-specific changes and testing. Both service accounts need synchronized clocks. The worker-offline banner reflects the last successful reconciliation.

## Updating the lab image

Build from the reviewed lab directory. The Python Alpine base is pinned to a registry manifest digest. The worker takes the local image ID and uses Docker's never-pull setting. Updating the base requires rebuilding, reviewing changes and passing the real Docker isolation test. Finish active labs before switching worker images. The service uses Docker's default seccomp profile and a working cgroup controller. Keep the engine and kernel patched. Consult the [Docker run reference](https://docs.docker.com/engine/containers/run/) and [none network documentation](https://docs.docker.com/engine/network/drivers/none/).

## Backup and disaster recovery

The snapshot contains password hashes, account names, progress and a signing secret. Place the live directory and backup destination on encrypted volumes with restricted access. Snapshot files themselves are plaintext SQLite.

```sh
python -m arena.recovery backup private/arena.sqlite3 /protected/backups/arena-shift-01.sqlite3
python -m arena.recovery restore /protected/backups/arena-shift-01.sqlite3 /protected/recovery/arena-restored.sqlite3
```

Create the parent directories first. Both commands require an unused destination on a filesystem supporting hard links. The backup uses SQLite's online snapshot API and checks database identity, integrity and foreign keys. Restore rotates the cookie key, invalidates logins and closes old lab sessions while preserving accounts and completed exercises. Stop the old web process and worker before a cutover. Verify the restored progress under a disposable path. Start both processes on the restored database with the original trusted image and installation scope so the worker reconciles any old containers. Restore earlier passwords carefully and use `python run.py --db PATH password NAME` to rotate them. Set your own backup retention and test it. Retain private Campus data separately.
