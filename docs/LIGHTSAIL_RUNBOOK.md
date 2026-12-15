# Mumbai release runbook

## Provision only the approved instance

1. In **Lightsail → Instances**, select **Create instance**. Change the region to **Asia Pacific (Mumbai)**, then select **Linux/Unix → OS Only → Ubuntu 24.04 LTS**. Use the public IPv4 or dual-stack **$12/month, 2 GB Linux** bundle. Keep automatic snapshots off. Use the default Mumbai SSH key or upload a public-only deployment key. Name the host `guardian-mumbai` and create it.
2. In **Networking → Create static IP**, select Mumbai, choose `guardian-mumbai`, name the address `guardian-mumbai-ip`, then create and attach it. Leave the address attached.
3. On the instance's **Networking** page, open TCP 80 and 443 to judges. Restrict TCP 22 to your current admin CIDR, with Lightsail browser SSH retained as a recovery path. Leave TCP 8443 closed. Do not add a load balancer, database, disk, registry subscription or backup plan without approval.
4. Point the judge DNS hostname's A record at the attached IPv4. Use only an existing approved hostname. No AAAA record is required. Install Docker Engine and the Compose plugin on the host, then verify `docker compose version`. Use the browser SSH console for initial setup or use the Mumbai SSH key with a local agent.

Sources: [Create a Lightsail instance](https://docs.aws.amazon.com/lightsail/latest/userguide/getting-started-with-amazon-lightsail.html), [attach static IP](https://docs.aws.amazon.com/lightsail/latest/userguide/lightsail-create-static-ip.html), [firewall](https://docs.aws.amazon.com/lightsail/latest/userguide/understanding-firewall-and-port-mappings-in-amazon-lightsail.html).

## Transfer and start the release

For a checked GitHub release, download the Linux image archive, Compose archive, image-tag file and SHA256SUMS and verify them with `sha256sum -c SHA256SUMS`. The release runner uses synthetic data and checks that the proxy keeps public account routes closed. Alternatively build the image on an AMD64 machine or cross-build locally with `docker buildx build --platform linux/amd64 --load -f infra/Dockerfile.render -t guardian:<revision>-amd64 .`. Run checks on the source first. Save the image with `docker image save guardian:<revision>-amd64 | gzip > guardian-image.tar.gz` and record its SHA-256. Transfer the archive and `infra/lightsail/` files by SSH/SCP. Verify the checksum on the server and load with `gzip -dc guardian-image.tar.gz | docker image load`. The Lightsail host pulls only the small stock Caddy and nginx proxy images. It does not run project builds.

Use `/opt/guardian` as the release directory. Set `GUARDIAN_IMAGE` and `GUARDIAN_PUBLIC_HOST` in its `.env` using the example. Create `state/public`, `state/presenter`, `state/edge-data`, `state/edge-config` and `recordings` with restrictive permissions. Assign the two app directories with `sudo chown 10001:10001 state/public state/presenter` and `sudo chmod 0700 state/public state/presenter`. Both app containers run as UID/GID 10001. Their separate files remain isolated by the separate bind mounts. Transfer the authorized `delta-5m.json.gz` and `delta-event-days.json` via SCP and keep them in the read-only recording mount. Allow UID 10001 to read this mount by assigning group 10001 to the archive directory and files and granting that group read and directory traversal permissions. Copy the presenter example to `.env.presenter` with mode 0600. Generate the independent presenter token on the server. Leave the two Delta credential fields blank until the outgoing address is verified. The public container never loads this file.

Run `docker compose config --quiet`, then `docker compose up -d`. The same image serves two isolated workspaces. Docker restarts exited processes. The application health checks report liveness separately, and bounded logs rotate at 10 MB with three files. Application containers each have 768 MiB memory and 0.85 CPU caps. Proxy caps total 144 MiB. The combined configured memory caps are 1,680 MiB. Confirm total host memory pressure from `free -m`, `docker stats --no-stream` and `docker inspect --format '{{.State.OOMKilled}}' <container>` under load. A cap alone does not prove the host has adequate headroom.

## Presenter ingress and outbound IP

Open the private HTTPS listener with `ssh -L 8443:127.0.0.1:8443 ubuntu@<static-ip>` and navigate to `https://localhost:8443/?market=connected`. Its TLS certificate is locally issued by the deployment's Caddy CA. Transfer only the public root certificate from `state/edge-data/caddy/pki/authorities/local/root.crt` over SSH and approve it for the presenter browser/profile. Keep the CA private key on the host. Neither port 8443 nor the private proxy is internet-published. The SSH key authenticates ingress. A separate **Demo access token** authenticates private API calls and nginx rate-limits bursts.

On the instance, compare `curl -4fsS https://checkip.amazonaws.com/` with the attached static IPv4. Probe from the actual presenter container before trusting host egress.

```sh
docker compose exec -T presenter .venv/bin/python -c \
  "import urllib.request; print(urllib.request.urlopen('https://checkip.amazonaws.com/', timeout=8).read().decode().strip())"
```

Add the verified IPv4 to the **Delta India Demo account** key whitelist. Enter the key and secret directly into the server's protected `.env.presenter` file. Run `docker compose up -d --force-recreate presenter` and check **Verify testnet access**, then **Refresh account and market**. Confirm signed balances, positions, and active orders while writes are off. Treat a mismatch or whitelist rejection as a blocker. The cloud configuration pins testnet and leaves the write setting off even when credentials are present.

## Acceptance before sharing the judge URL

- From an independent network, check HTTPS, absence of private routes, advancing BTC/ETH/SOL/XRP quotes, public paper markets, strategy pages, risk preview and all six recorded scenarios. The public proxy returns 404 for `/api/delta-demo/*`.
- Use the private tunnel and verified CA to show signed account reads. Confirm a missing presenter token returns 401. Check that the firewall rejects direct connections to 8443.
- Observe both containers for at least 15 minutes. Include a concurrent measured scenario experiment and risk preview, check total host memory and confirm both containers remain healthy and free of restarts and OOM events. Restart once to verify paper ledgers and the execution journal survive. Never replay an unresolved order. Only a separately approved testnet round trip can establish cloud write verification.
- Capture sanitized evidence outside Git. Keep writers off for the handoff. Verify the actual Render fallback version and data availability before sharing that URL.

## Rollback

Keep the last known-good image archive and compose files until judging ends. Before a release, archive the public database consistently and preserve the presenter order journal. Back up the private SQLite files with SQLite's backup API or stop the presenter before copying the whole state directory, including any SQLite WAL. Keep archive permissions restrictive and store it off-host. Do not restore an old order journal over a newer one.

If the release fails, keep writes off and stop deployment changes. Switch `GUARDIAN_IMAGE` in the local compose `.env` to the previous verified tag, run `docker compose up -d --force-recreate`, and re-run the health checks, route isolation and signed-read tests. If a schema rollback is incompatible, keep the newest private journal offline for reconciliation before selecting any backup. Leave the attached IP in place. Use the existing Render URL as a temporary public fallback only after verifying its actual availability and version. Never forward execution to Render.
