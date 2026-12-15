# Guardian V7.1 · Connected Demo

## Deployment modes

| Configuration | Public Sandbox | Private Connected Demo |
|---|---|---|
| Guardian mode | `GUARDIAN_MODE=replay` | `GUARDIAN_MODE=testnet` |
| Market UI | `GUARDIAN_MARKET_EXPERIENCE=true` | `GUARDIAN_MARKET_EXPERIENCE=true` |
| Public flag | `GUARDIAN_PUBLIC_DEPLOYMENT=true` | `GUARDIAN_PUBLIC_DEPLOYMENT=false` |
| Delta credentials | Leave blank | Dedicated India demo key and secret in `DELTA_API_KEY` and `DELTA_API_SECRET` |
| Browser access | Open sandbox | HTTPS behind private access controls, plus a separate random `DELTA_DEMO_ACCESS_TOKEN` |
| Exchange writes | Private routes are absent | `DELTA_DEMO_ORDERS=false` for read rehearsal. Enable only for an approved testnet session |
| Data | Synthetic scenarios; no restricted recordings or production feed | India testnet quotes and positions; keep any separately permitted production data in its own environment |

Configure the private secrets only on the backend. Enter the demo access token in the browser when using Connected Demo. It is separate from the exchange API key and only held in page memory. Serve the private app on a dedicated HTTPS origin with ingress controls and no shared HTTP caching. Set a strong token, restrict access and apply an IP allowlist at the exchange where required. Keep the signed account, screenshots, server logs and the private SQLite directory out of public deployment bundles.

The app fixes the exchange origin to the documented India testnet host. A production hostname cannot be configured through the app. A successful GET verifies only the permissions exercised by that request. Verify write permissions and IP whitelisting by using an authorized demo key on the actual private host, and keep the organizer confirmation separately. See [Delta India API documentation](https://docs.delta.exchange/).

## End-to-end operator flow

1. Open **Connected Demo**. Enter the private access token and select **Verify testnet access**. Inspect which signed requests Delta acknowledged.
2. Select **Refresh account and market**. Review Delta-reported balances, current positions, product IDs, tick sizes, contract multipliers and mark timestamps. Use a dedicated account with no unsupported instruments or unrelated orders.
3. Choose **Manual**, a built-in **Marketplace** rule, or a saved **custom** rule by published ID and version. Strategy rules check the latest finalized five-minute testnet candle plus a contiguous warm-up. For the long-only strategies, a buy needs a flat account position and a sell needs an existing long and reduce-only. The workflow is operator-triggered and supports one net exchange position per contract. Existing paper bots continue to run on their own ledger.
4. Configure the order and select **Calculate Guardian decision**. Compare the requested quantity and any smaller eligible size. Server loss and concentration ceilings apply even when the proposed limits are looser.
5. Explicitly approve an eligible quantity while the 60-second quote is valid. Guardian re-reads positions, active orders and fresh marks and recomputes the decision before issuing the original tick-aligned limit. A changed position, eligible quantity, or kill switch blocks the approval. A working testnet limit may remain open until it fills or is cancelled.
6. Select **Reconcile order and position**. The app reads the order by client ID, checks exchange fills, and compares the reported signed position with the initial position plus cumulative filled contracts. It displays recalculated expected shortfall only after a matching position comes back. Use **Cancel testnet order** if an order remains active and you want to withdraw it.
7. Preserve the review, order lookup, fill and reconciled risk evidence on the private host. A timed-out or ambiguous placement is stored as unconfirmed. Resolve it using the same client ID. Do not rotate the key, delete the journal, or submit a replacement from outside Guardian while that state is unresolved.

## Risk and execution boundaries

- Eligible products are BTCUSD and ETHUSD linear USD-settled perpetuals. Guardian blocks approvals when the account has unrelated open orders or other detected positions. The strategy signal uses the account's net position to decide if it is long or flat.
- Connected risk uses signed exchange positions and fresh testnet marks, plus shared **modeled** return and stress scenarios. It does not represent exchange margin, a guaranteed maximum loss, or liquidation forecasts. The budget input is a policy ceiling. The Gate tests 75%, 50% and 25% when the full request fails.
- Reduce-only orders use the exchange reduce-only flag. Evaluation removes the closed quantity from the current net position and refuses reversals. Explicit review and approval remain required.
- A separate SQLite journal persists the approved client order ID before submission. Persist it across restarts. The Gate permits one unresolved submitted order per key. Reconciliation compares cumulative exchange order state and the real-time position. It also displays matching fills from the latest product fill page when available. The exchange remains the authority on fills and positions.
- The app does not assume production market observations belong to the testnet account. There is no synthetic fallback for missing testnet quote or account data.

## Verification status

Public read probes reached Delta India testnet and confirmed operational BTCUSD/ETHUSD contracts with USD settlement, size-limit metadata, and fresh marks with bid and ask. Signed request construction, authorization, resize, one-time approval, uncertain responses, rejection, partial fills, cancellation, reduce-only and position matching are tested with controlled responses. Those test fixtures are not exchange evidence.

Dedicated demo credentials were absent from the verification environment. Therefore authenticated account retrieval, exchange-confirmed fills, write permissions and IP allowlisting remain unverified against the real account. No order was sent during verification. The organizer decisions on testnet eligibility and public market-data redistribution are pending. The public and private configuration examples do not grant access or publication permission.
