# Subscriptions and usage accounting

## Try the sandbox

Start the [account-enabled development host](accounts.md) with the existing PostgreSQL database. For an existing Phase 11 installation, stop the host, run the following from the repository root in the backend environment, and restart it.

```sh
python -m backend.accounts migrate --noinput
python -m backend --accounts --port 8765
```

Sign in at `http://127.0.0.1:8765/account/`. Open **Billing and credits**, select a monthly test plan and confirm the simulated payment in **Test checkout**. The local provider has no card fields or connection to a payment network. The numbers on these private pages are fixtures. Public pricing remains undecided.

**Open test billing portal** supports switching plans at the next paid renewal, cancellation at period end, resuming before cancellation takes effect, retrying a declined payment and ending a past-due subscription. Select **Simulate declined payment** on initial checkout to try recovery. A browser redirect or success page cannot issue credits. The account's credit ledger and subscription activity show the result of confirmed events.

Account-mode free demo jobs consume zero credits and zero paid generation slots. For metered modeling, configure the server's existing compatible or OpenAI adapter, model and input/output rates in USD per million tokens. In Blender connect the account, select **Server AI** or **Autonomous agent**, and submit the job. Rates and credentials stay on the server. Configuring a real model can incur inference costs even in the payment sandbox. The automatic acceptance suite uses a private loopback model fixture. The separate developer pairing server remains an operator-run development tool. [Provider configuration](../backend/README.md)

## Monthly periods and credits

| Private sandbox fixture | Simulated monthly receipt | Included credits | Admitted jobs |
| --- | ---: | ---: | ---: |
| sample-a | USD 8 | 640 | 10 |
| sample-b | USD 24 | 2,048 | 40 |

Each payment opens a separate UTC calendar-month period. Short months clamp the billing day to the last day of that month. On a regular renewal a January 31 anchor returns to March 31. Plan changes apply at renewal without mid-period proration. Scheduled cancellation preserves the paid period. Expiry or a failed renewal disables further paid inference, including subsequent calls in an unfinished agent task. Recovery starts a freshly paid period. After prolonged downtime, the simulator funds the current period only.

One test credit covers 1,000 combined reported input and output tokens. Accounting rounds up once per job. A one-shot job reserves 32 credits and an agent job reserves 512. Admission consumes one generation slot even if the user later cancels the job. Work rejected before admission consumes neither credits nor slots. The server bounds each call against the remaining reservation. Settlement caps the customer's debit at the original hold and returns the unused portion to the funding period. An expired period's credits cannot fund a new job.

## Provider events

The billing provider interface creates checkout and customer portal destinations, verifies signed notifications into normalized events, and reconciles provider state. The local provider creates short-lived, revision-bound browser sessions for a verified subscription owner. Supply an optional independent `AGAMA_BILLING_WEBHOOK_SECRET` of at least 32 characters. With it unset, Django derives a sandbox-only key from the account secret. Neither signing keys nor model keys enter the browser or Blender.

Sandbox events are durable before delivery. The server authenticates the original request bytes at `POST /account/billing/webhook/` using the `Agama-Signature` timestamp and HMAC-SHA256, with a five-minute freshness window. Outbox retries use a fresh delivery signature and the original event ID. Under a subscription row lock, the receiver verifies the revision, event digest and permitted state transition, then commits the receipt and monthly credit grant together. Duplicate deliveries return success. Conflicts and sequence gaps cannot advance the subscription.

The account host checks pending deliveries and due renewals every minute. For standalone maintenance:

```sh
python -m backend.accounts billing_tick
python -m backend.accounts billing_tick --decline
```

The second command simulates payment failure for currently due renewals. For a controlled failure test, stop the automatic worker before running it or use the isolated acceptance suite.

## Usage ledger and reconciliation

PostgreSQL stores the job admission and credit reservation atomically. A unique account, workflow and job ID prevents a retry from opening a second reservation. Row locks serialize admissions and settlements against the same bucket of monthly credits. Entries record changes in available and held credits for grants, reservations, captures and releases. A unique constraint prevents duplicate entries for each settlement operation.

The modeling server writes an inference record before dispatching each call, including agent retries, request review and visual review. It records token counts from the provider reply and snapshots the operator's model and rates on the reservation. The client cannot choose a price, generation count, owner or token total. Known usage is charged even if the returned geometry plan is rejected. On restart the server closes interrupted runs, settles known usage and returns unused holds. Missing measurements or ambiguous network outcomes retain the hold for review. A verified non-billable provider failure releases it.

A billing monitor can see outstanding call IDs in **Cost and margin report**. An operator can reconcile a call against an independently obtained usage receipt. Supply zero counts only after confirming no charge. The reference must contain no customer prompt or credential.

```sh
python -m backend.accounts support_role grant <verified-email> --billing
python -m backend.accounts reconcile_usage <call-id> --inputs <count> --outputs <count> --evidence <receipt-reference>
python -m backend.accounts support_role remove <verified-email> --billing
```

Ordinary accounts see their own billing activity. The support role for aggregate job counts does not grant billing access. The billing monitor can read the cost report but cannot adjust credits through the website. Account deletion removes the sandbox subscription, provider events and usage history. Real financial record retention requires a separate business and legal decision.

## Cost and margin reports

Open `/account/billing/report/` with the billing monitor permission. The overall report shows simulated receipts, measured-token cost at the configured rates, unresolved calls, gross contribution and percentage. Outstanding measurements suppress final portfolio margin. Per-job contribution allocates the fraction of the monthly test receipt corresponding to charged credits. Unused subscription revenue stays outside the per-job allocation. These operational estimates exclude infrastructure, payment fees, refunds, taxes and other operating costs.

The reproducible fixture below uses USD 1 per million input tokens and USD 2 per million output tokens. All three jobs use sample-a. The rows describe test measurements.

| Job | Input / output tokens | Credits charged | Estimated cost (USD) | Allocated receipt (USD) | Contribution (USD) | Margin |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| One-shot, including duplicate submission | 1,100 / 300 | 2 | 0.00170 | 0.02500 | 0.02330 | 93.20% |
| Two agent calls, then cancellation | 2,200 / 600 | 3 | 0.00340 | 0.03750 | 0.03410 | 90.93% |
| Missing receipt, then operator reconciliation | 400 / 20 | 1 | 0.00044 | 0.01250 | 0.01206 | 96.48% |

## Reproduce the tests

```sh
python scripts/check_memory.py --billing --pg-bin /path/to/postgres/bin
python scripts/check_memory.py --accounts --billing --pg-bin /path/to/postgres/bin --blender /path/to/blender
```

The first command uses a disposable PostgreSQL cluster, independent connections, actual HTTP requests, two accounts and synthetic model-provider responses. It covers monthly renewal, failure and recovery, plan changes, end-of-period cancellation, webhook authentication and replay, subscription ownership, concurrent holds, generation limits, restart recovery and report arithmetic. The second also verifies a metered job from the installed Blender ZIP. For browser checkout and portal controls, build the account-enabled site and set `AGAMA_TEST_ACCOUNT_BROWSER` as described in the [account guide](accounts.md).

## Before live billing

The payment provider, commercial plans and prices remain owner decisions. Confirm the business registration country, intended markets, supported payouts and currencies, tax and invoicing responsibilities, cancellation and refund terms, dispute handling and retention requirements before selecting a vendor. Its approved adapter must use vendor-hosted checkout and portal pages, the vendor's signature verification and authoritative invoice reconciliation. Validate those flows in the vendor's own test environment before considering live credentials or public deployment.
