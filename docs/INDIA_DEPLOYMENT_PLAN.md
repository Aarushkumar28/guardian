# Guardian V7.2 India deployment plan

## Verified local baseline

Two separately approved India testnet IOC orders each filled one ETHUSD contract. Guardian reconciled the entry to one long contract and the reduce-only exit to a flat account. Signed account reads also confirmed zero active orders and zero open positions. Signed order history over the rehearsal interval contained only the two approved orders. The protected local evidence logs preserve the exact terms and exchange results. No credentials or private account data belong in the deployment source bundle.

An order preview on the authenticated long position used a non-binding cap of 10 contracts in a read-only probe. Projected shortfall plus modeled costs was approximately $1.5078 after adding one contract and $2.2655 after adding two. A $1.8866 loss limit resized two requested contracts to one solely because of tail risk. A $0.7425 loss limit blocked the addition. The actual local execution cap remained one contract.

## Hosting choice

| | Complete application in AWS Mumbai | Render judge site plus Mumbai execution |
|---|---|---|
| Services | One Mumbai Lightsail instance, with two isolated Guardian containers and one reverse proxy | Existing Render public app plus a separate, presenter-only Guardian execution service in Mumbai |
| Routing | Judge browser to Mumbai. Private execution service to Delta through the same attached Indian static IPv4 | Judge browser to Render Singapore. Presenter goes directly to the Mumbai execution service. Delta-authenticated traffic never traverses Render |
| Storage | Separate persistent directories for public paper data and private testnet records. Mount authorized historical archives read-only | Render stores the public recording secret files and paper data. Mumbai stores its own private SQLite order journal |
| Published monthly baseline | About **$12** for a Linux Lightsail Mumbai bundle with 2 GB memory and public IPv4. Attached static IPv4 is included | About **$7** for a 1 GB Mumbai Lightsail instance plus Render. With a $7 Render Starter service and a 1 GB disk, about **$14.25** total |
| Reliability | Avoids Render free-tier cold starts. A single VM is a shared failure domain. One deployment and rollback path | Preserves Render as an independent public surface. Free Render can cold-start and loses paper data on restarts. Paid Render adds persistence and recurring cost |
| Latency and verification | Keeps both workflows in Mumbai. Measure public page and Delta API timings after launch | The presenter-to-Mumbai execution path can be just as direct. Crossing from Render to Mumbai would add a hop and a trust boundary, so use separate URLs |

Estimates exclude tax, DNS registration, snapshots and overages. Provision the cited sizes only after checking startup memory and performance with four symbols and all recorded scenarios. The 1 GB Mumbai estimate assumes an execution-oriented instance. If it needs 2 GB, the paid split baseline becomes about **$19.25/month**. See [Lightsail pricing](https://aws.amazon.com/lightsail/pricing/), [attached static IP pricing](https://aws.amazon.com/lightsail/faq/) and [Render pricing](https://render.com/pricing). Render requires a paid service for [persistent disks](https://render.com/docs/disks) and publishes its [free service limitations](https://render.com/docs/free).

**Recommendation:** Run the complete app on one 2 GB Lightsail Mumbai instance for the hackathon. Give judges one same-origin public URL and keep the Connected Demo behind presenter access. Keep the existing Render service as a fallback only after checking that it serves a usable release. The local rehearsal validated the testnet account and adapter. Mumbai egress, host performance, and judge accessibility still need verification on the deployed infrastructure.

## Mumbai deployment checklist

1. Build one known V7.2 commit that includes the verified order-ID and IOC fixes. Use the clean source lineage and inspect the Docker context for recordings, SQLite files and secrets. Use the same React bundle for the public and private services.
2. Provision a Linux Lightsail instance in Mumbai with public IPv4. Attach a Lightsail static IPv4 before adding it to Delta's whitelist. Confirm from the actual execution container that the signed balance, position and order reads work with order writes disabled. A static address alone does not establish Delta approval or credentials.
3. Run two containers with separate mounts and credentials. Configure the **public** container as authorized Live Market default in paper mode, with no exchange secrets. Mount the six recorded scenarios through the existing private archive path. Configure the **private** container as India testnet only with separately stored demo credentials, a persistent order journal, and writes off by default.
4. Serve the public container with TLS. Bind private execution to localhost and use a presenter SSH tunnel or a private HTTPS host with access controls. Use separate credentials and cookies for ingress and application auth. Keep ports for the private backend off the internet. Keep the existing testnet host pinning, one-contract rehearsal limit, human approval, read-before-retry, reconciliation and kill switch.
5. Run smoke checks from an unauthenticated device and from the private host. Confirm four quotes, clocks and source labels, live-paper Marketplace and custom bot workflow, all six historical scenarios, ON/OFF, and a 404 on public authenticated routes. Verify restart and journal recovery with a disposable paper ledger and keep a rollback image. Measure quote freshness and API timing under the intended judging conditions before recording.
6. For the hosted execution rehearsal, verify private signed reads, then obtain fresh approval for each bounded testnet write. Verify the actual exchange IDs and fills, reconcile the account flat, restore read-only and save sanitized evidence. Share only the public URL and the authorized demo recording with the judges.

For the split fallback, retain Render as the public-only surface and run the same private container on Mumbai. Keep the presenter view on a separate secured URL or tunnel. The judge site stays usable without credentials or a cross-region execution proxy. Supply the authorized recording archive to Render through its secret-file mechanism and verify the hosted branch before treating the link as ready. [Render secret files](https://render.com/docs/configure-environment-variables)
