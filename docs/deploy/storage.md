# Object storage for production

FilmBill keeps documents, pictures and PDFs in an **S3-compatible object
store**. It speaks the S3 protocol through `boto3` and does not care whose
server answers. Under the project's rule that everything FilmBill uses is open
source or self-built (SCOPE D273, `docs/licences.md`), the default is a
**self-hosted store**. AWS S3 still works and is optional.

| Store | Licence | Status here |
|-------|---------|-------------|
| **Garage** (default) | AGPL-3.0 | Tested with the API's own storage code, see below. |
| SeaweedFS | Apache-2.0 | Not tested. Same protocol, so it should work. |
| AWS S3 | Proprietary service | Works (`S3_STORAGE=s3`). Optional. |
| `pgsty/minio` fork | AGPL-3.0 | Used by the dev stack and the LAN test instance only. |

## Settings (the API reads these)

| Variable | Self-hosted store | AWS S3 |
|----------|-------------------|--------|
| `S3_STORAGE` | anything except `s3` (for example `garage`) | `s3` |
| `S3_ENDPOINT` | address the API container reaches, for example `http://garage:3900` | not used |
| `S3_PUBLIC_ENDPOINT` | address a browser reaches (https), needed for presigned links | not used |
| `S3_BUCKET` | `filmbill` | your bucket |
| `S3_ACCESS_KEY`, `S3_SECRET_KEY` | the key you create below | an IAM key |
| `S3_REGION` | `us-east-1` (must match the store's region) | the bucket's region |

The API creates the bucket at startup if the key is allowed to
(`ensure_bucket_exists`). Nothing is world-readable: every browser read goes
through the API.

## Garage, single node

`docker-compose.prod.yml` does not run a store yet. This is what to add next to
the other services, and the exact bootstrap that was run to test it. **Where:**
the server shell, in the folder with `docker-compose.prod.yml`.

`garage.toml` (next to the compose file; replace the secrets):

```
metadata_dir = "/var/lib/garage/meta"
data_dir = "/var/lib/garage/data"
db_engine = "lmdb"
replication_factor = 1

rpc_bind_addr = "0.0.0.0:3901"
rpc_public_addr = "127.0.0.1:3901"
rpc_secret = "<64 hex characters, from: openssl rand -hex 32>"

[s3_api]
s3_region = "us-east-1"
api_bind_addr = "0.0.0.0:3900"

[admin]
api_bind_addr = "0.0.0.0:3903"
admin_token = "<from: openssl rand -base64 32>"
```

Compose service (the image has no shell, so the healthcheck is left to the
bootstrap below):

```
  garage:
    image: dxflrs/garage:v2.6.0
    container_name: filmbill_garage
    volumes:
      - ./garage.toml:/etc/garage.toml:ro
      - garagemeta:/var/lib/garage/meta
      - garagedata:/var/lib/garage/data
    restart: unless-stopped
```

(and `garagemeta:` and `garagedata:` under `volumes:`). No published port: the
API reaches it as `http://garage:3900` on the compose network. For
`S3_PUBLIC_ENDPOINT`, put it behind the same reverse proxy as the API.

One-time bootstrap, after `up -d garage`:

```
docker exec filmbill_garage /garage status
```

Copy the node ID (first column), then:

```
docker exec filmbill_garage /garage layout assign -z dc1 -c 100G <node-id>
docker exec filmbill_garage /garage layout apply --version 1
docker exec filmbill_garage /garage key create filmbill-app
docker exec filmbill_garage /garage bucket create filmbill
docker exec filmbill_garage /garage bucket allow --read --write --owner filmbill --key filmbill-app
```

`key create` prints the **Key ID** and **Secret key**: those are
`S3_ACCESS_KEY` and `S3_SECRET_KEY`. `-c 100G` is the space Garage may use.

**What was tested (run and observed, 2026-12-10):** Garage v2.6.0, one node, the
API's `s3_service`: `ensure_bucket_exists`, `check_storage`, `put_object`,
`head_object_size`, a presigned GET fetched over HTTP (200, correct
`Content-Type` and `Content-Disposition`), `delete_object`.
That test found one real problem, fixed in the same change: presigned links were
signed with the legacy Version 2 scheme, which Garage refuses. They are now
Version 4, which MinIO also accepted when checked.

**Not tested:** the prod compose wiring above end to end, more than one node,
backups and restore of the Garage volumes, a browser reaching a presigned link
through a proxy, and SeaweedFS. Back up the two Garage volumes the way the
database is backed up; the documents live only there.

## Moving existing files

The dev and LAN test instance use the MinIO fork. To move its files to another
store, copy the bucket with any S3 client that can talk to both (for example
`rclone copy`, MIT) and point `S3_ENDPOINT`, the key and the bucket at the new
store. Not tried here.
