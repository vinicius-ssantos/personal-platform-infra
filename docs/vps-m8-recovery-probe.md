# M8 isolated Redis recovery probe

This probe qualifies the VPS local-PV + Redis RDB backup/restore mechanics with
synthetic data only. It is isolated from `m8-gateway-redis` and must never mount
or copy its data. The test cannot establish off-host disaster recovery or
portability of real OAuth sessions.

## Storage context

The VPS currently has no StorageClass. Existing local volumes use static PVs on
`srv2278915`, `Retain`, and node-local paths under `/var/lib/platform-data`.
The M8 probe therefore declares two explicit 512 MiB static PV/PVC pairs: a
source volume and a separate backup volume. Both remain on the VPS's same local
filesystem and failure domain. The VPS read-only check on 2026-12-19 showed
187 GiB free on `/`; the two probe volumes reserve 1 GiB total. Re-check free
space immediately before applying.

## Safe runtime procedure

1. Render `k8s/overlays/m8-recovery-probe` and run server-side dry-run.
2. Create only the two dedicated empty host directories with owner UID/GID 999
   and mode 0700. Do not touch any existing volume path.
3. Apply this overlay. The Redis probe Pods bind only to loopback, have no
   Service, have deny-all ingress/egress, use no Kubernetes API token, and have
   low explicit resource requests/limits.
4. In the source Pod, write a unique synthetic key, issue `SAVE`, copy only
   `/data/dump.rdb` to `/backup/dump.rdb`, and compare SHA-256 values. Do not
   use production keys, credentials, or OAuth/session records.
5. Confirm the restore Pod loads the backup PVC read-only and returns the
   synthetic value. Restart the source Deployment and confirm the source PVC
   retains its synthetic value. Record only statuses, result marker, and hashes.
6. Keep both claims and PVs with reclaim policy `Retain` until the evidence is
   reviewed; deleting claims does not safely erase retained local data.

This proves a local isolated RDB round trip, not restoration of the active
Gateway's Redis, availability after VPS loss, or a production recovery SLO.
The active Gateway uses a separate in-memory Redis and remains untouched.

## Prepared live OAuth-state capture

The isolated Redis test does not capture Gateway data. A separate bounded helper
[`scripts/vps-m8-redis-backup.py`](../scripts/vps-m8-redis-backup.py) now
validates the exact Gateway Redis Deployment and its Secret reference, writes
an RDB to a mode-0600 file in the Redis container's verified writable `/dev/shm`
tmpfs, removes it with a shell trap, caps the snapshot at 16 MiB, encrypts in
process memory to the pinned public recovery fingerprint,
then uses the existing M6 R2 transport and writer lock to upload one unique
ciphertext object with a verified GET. It has no code path that prints or stores
plaintext, reads Secret values on the host, or exports bearer data. The R2
environment is supplied only to the transient root systemd unit from the
existing root-only environment file. The installed GPG home is checked to
contain no private keys; the recipient fingerprint is pinned in the helper.

The helper has not yet been run against the live Gateway Redis. A synthetic
RDB transfer through `/dev/shm` was tested against the isolated recovery Redis
and only its byte count was emitted. Direct `redis-cli --rdb /dev/stdout` was
rejected because Redis CLI returned non-zero after writing to a pipe; no object
was created by that attempt. A local metadata-only check found the
recovery private key is not imported in the Windows GPG home. The key remains
in the operator's local vault, outside Git and the VPS. To complete the real
round trip, the operator must import it into a temporary WSL GPG home using the
existing local `RECOVERY.md` procedure; no key or `.env` value should be sent
here. The encrypted R2 object can then be downloaded and restored into an
isolated, network-denied Redis target using that temporary home. This is needed
to verify the actual OAuth revocation state survives backup and restore.
