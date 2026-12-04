# Accounts and Blender authorization

## Start a private development host

Use one worker on the same workstation as Blender and its browser. Install Python 3.11+ and the server requirements in a virtual environment. Use a dedicated PostgreSQL database and ordinary login with schema creation privileges. The existing experience tables and the account database share this database so deletion can run in one transaction. [Database preparation](experience-memory.md)

| Server environment | Purpose |
| --- | --- |
| `AGAMA_DATABASE_URL` | PostgreSQL connection URI for the ordinary service role. Libpq password files are supported. |
| `AGAMA_ACCOUNT_SECRET` | Random persistent Django signing secret, at least 50 characters. Generate with Python's `secrets.token_urlsafe(64)` and store in a private secret store. Keep its value across restarts. |
| `AGAMA_SMTP_HOST`, `AGAMA_SMTP_PORT` | Approved SMTP server with STARTTLS and certificate validation. Port defaults to 587. |
| `AGAMA_SMTP_USER`, `AGAMA_SMTP_PASSWORD`, `AGAMA_MAIL_FROM` | SMTP credentials and approved sender for confirmation and recovery emails. |
| `AGAMA_PROVIDER` | Use `demo` to try the full flow without a paid model. Existing provider settings apply to real modeling requests. |

From the repository root, with these variables set:

```sh
python -m pip install -r backend/requirements.txt
python -m backend.experience
python -m backend.accounts migrate --noinput
python -m backend.accounts setup_devices
python -m backend --accounts --port 8765
```

Open `http://127.0.0.1:8765/account/`. For the marketing homepage on this origin, set `AGAMA_ACCOUNTS_ENABLED=1` in the website build environment and run `pnpm install --frozen-lockfile` and `pnpm build` in `web/`. The Python host serves the resulting `web/out/` tree. No web build is required to use the dashboard or connect Blender. The public Download page links to an older pinned source revision. Build the extension from this checkout for account support. [Extension installation](../README.md#build-and-install)

## Sign in and connect Blender

1. Choose **Create account**, enter your email and a password of at least 12 characters, open the verification email, and confirm the address. Use **Forgot your password?** on the login page for recovery.
2. In Blender enable **Allow Online Access**, open **N → Agama AI**, select **Server demo** and enter the same local port. Leave **Development pairing** off and click **Connect account**.
3. In the browser, sign in, enter the short code displayed in Blender, check the code and scope, and allow the device. The extension polls in a separate process. Its one-hour access token stays in memory. Reconnect after expiry or restarting Blender.
4. Submit a prompt with **Send and Generate**. Open **Your account** to review job history, available token counts, elapsed time and estimated provider cost. The demo model produces a fixed editable fixture. Unknown usage appears as a dash.
5. **Sessions** lists browser sessions and can sign out other sessions. Signing out ends the current browser session. Revoke individual Blender connections in **Connected devices** or use **Disconnect** in Blender. If the server was unreachable during disconnect, revoke from the dashboard. Password recovery and password changes revoke device grants and tokens.

## Access and data lifecycle

The server accepts only the fixed Blender public client and the modeling scope through its device flow. Successful exchange consumes a code transactionally. The server stores a checksum of the access token. A browser session authorizes account forms and a valid device token authorizes modeling requests. No password or refresh token enters Blender. Client-supplied owner identifiers cannot grant access. [Device flow specification](https://www.rfc-editor.org/rfc/rfc8628) · [Django OAuth Toolkit](https://django-oauth-toolkit.readthedocs.io/en/latest/) · [Browser sessions](https://docs.allauth.org/en/latest/usersessions/introduction.html)

The local address, Host and origin are checked. Account POSTs are limited to 90 per minute per service and 16 KiB. Allauth applies additional limits to login, signup, recovery and verification. Modeling admission and request budgets also apply. Account pages use CSRF protection for browser mutations, HttpOnly cookies, no-store responses and a restrictive content policy. Only the numeric loopback origin is supported. Public hosting requires reviewed HTTPS, secure cookies, distributed limits, mail operations, backups and their retention policy.

Job history contains identifiers, time, outcome and measured usage. It excludes prompts, device secrets, images and meshes. Optional experience capture has separate consent. Reusing an admitted job identifier cannot create a second history entry. Tasks left open on a server restart appear as interrupted. History is operational metering and contains estimates where provider rates were configured. Paid jobs also use the transactional subscription ledger. [Billing and credits](billing.md)

All signed-up accounts start with access to their own workspace. An operator with shell access can grant or remove read-only aggregate job counts. The support view at `/account/service/` has no private job details or account-management actions.

```sh
python -m backend.accounts support_role grant <verified-email>
python -m backend.accounts support_role remove <verified-email>
```

**Delete account** requires a current password and explicit confirmation. It removes the account, verified addresses, browser sessions, connected devices, private job history, experience and skill records from the live database and stops active jobs. Local Blender files remain editable. Mail already delivered, operator-managed backups and any data already sent to a configured model provider have separate lifecycles. Run Django's `clearsessions` and the toolkit's `cleartokens` management commands periodically to reclaim expired database rows.

## Reproduce verification

```sh
python scripts/check_memory.py --accounts --pg-bin /path/to/postgres/bin --blender /path/to/blender
```

The suite creates a temporary password-protected PostgreSQL cluster, issues actual verification and recovery messages to an in-memory mailbox, exercises two HTTP browser sessions, approves the installed extension, generates a real demo mesh and tests consent, roles, session termination, retry accounting, revocation and erasure. It uses no SMTP credentials or paid model. Verify delivery separately with the intended mail provider. The automation replaces the operating system's browser launch with a test browser session. To drive the homepage login and approval in real Chromium, build the account-enabled site as above, set `AGAMA_TEST_ACCOUNT_BROWSER=chrome` (or `msedge` for installed Edge), then run the same command.

The Blender ZIP contains the standard-library device client. Django (BSD-3-Clause), django-allauth (MIT), Django OAuth Toolkit (BSD-2-Clause) and OAuthLib (BSD-3-Clause) are server dependencies. Preserve their license texts, notices and those of transitive packages when redistributing a backend bundle.
