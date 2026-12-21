# Production operations and recovery runbook

This runbook covers the deployed Render service, PostgreSQL database, private Cloudflare R2 media bucket, legacy Supabase fallback, and Brevo email delivery.

It is an operator checklist, not proof that backups or provider settings are already enabled. Record the actual dashboard settings and last successful restore drill before describing the service as recoverable.

## 1. Before an incident

Record these values in the team's password manager or another access-controlled location. Never commit credentials or paste them into issues.

- Render web service name and production URL.
- Render PostgreSQL instance name and connection details.
- Cloudflare account, R2 bucket name, and whether object versioning is enabled.
- Supabase project and legacy bucket details while fallback objects remain.
- Brevo sender identity, API key owner, and IP allowlist policy.
- GitHub Actions workflow URLs and repository secret owners.

At least two maintainers should know how to reach the hosting and storage dashboards.

## 2. PostgreSQL backups

In the Render dashboard, open the production PostgreSQL instance and inspect its backup/PITR availability for the current plan.

1. Confirm whether automated backups or point-in-time recovery are included and enabled.
2. Record the actual retention window and recovery-point objective shown by Render.
3. If the plan does not provide suitable automated backups, schedule an encrypted `pg_dump` to storage outside the database provider. Do not store dumps in the public repository or the same database.
4. Restrict backup access to maintainers. Encrypt exports at rest and in transit.
5. Record the latest successful backup timestamp and alert on missed backup jobs.

Do not assume a free-tier database has a particular retention period. Verify the current plan and dashboard.

## 3. Media object protection

The application writes new uploads to private Cloudflare R2 and can read legacy objects from Supabase.

- Confirm the R2 bucket is private and public access is disabled.
- Inspect R2 object versioning / lifecycle settings and enable an appropriate recovery policy if supported by the account and cost budget.
- Do not apply an automatic deletion lifecycle to active capsule media.
- Keep the Supabase fallback available until the migration inventory confirms no live records reference legacy objects.
- Export or replicate media objects to an independently controlled location if the required recovery objective cannot be met by provider features alone.
- Never test restore by overwriting production object keys.

## 4. Restore drill (staging only)

Perform this drill at least quarterly and after major storage or schema changes.

1. Create an isolated staging database. Do not restore over production.
2. Restore a recent encrypted PostgreSQL backup into staging.
3. Apply no migrations until the restored schema and migration state have been inspected.
4. Deploy the matching application commit and verify Django checks.
5. Restore a small, approved sample of media objects to an isolated private bucket.
6. Verify representative capsule rows, ownership relations, file references, and authenticated media reads.
7. Confirm scheduled notifications are disabled in staging or pointed at a mail sink. Never send test messages to real capsule recipients.
8. Record duration, missing records/objects, and corrective actions.

A backup is not considered verified until a restore has succeeded.

## 5. Brevo delivery and HTTP 403

The production smoke workflow runs from GitHub-hosted infrastructure. Its output explicitly skips Brevo API authentication because the Brevo IP allowlist may only permit Render egress. A successful GitHub Actions smoke run therefore does not prove that Brevo accepts requests from the Render service.

For a delivery incident:

1. Inspect the Brevo transactional email logs for the exact timestamp and API response.
2. Compare the request source with the current Brevo authorized-IP policy. Do not whitelist broad cloud-provider ranges or unknown addresses.
3. Verify the API key is active and has the required transactional-email permissions. Rotate it if exposure is suspected.
4. Verify the sender identity/domain is authorized in Brevo.
5. Run a controlled test from the actual Render runtime using an operator-approved test mailbox. Do not print the API key or recipient data in logs.
6. Confirm the message appears in Brevo logs and reaches the test inbox. A successful API response alone is not proof of inbox delivery.
7. Check the notification outbox for pending events and retry state. Do not manually mark failed notifications as sent.

## 6. Incident response

### Database unavailable
- Check Render service and database status.
- Use the read-only production smoke workflow to distinguish public HTTP health from database connectivity.
- Do not restart repeatedly or run migrations against an unhealthy database.
- Escalate to provider recovery or restore only after identifying the recovery point.

### Media unavailable
- Check R2 access and bucket health first.
- Check Supabase fallback only for legacy objects.
- Preserve pending media-deletion records. Do not clear the cleanup queue to make health checks green.
- Avoid deleting or migrating objects during an incident until the database-to-object inventory is understood.

### Notifications delayed
- Inspect the GitHub Actions scheduled workflow and command output.
- Inspect outbox status, attempts, next retry time, and last error class.
- Resolve provider authentication/network issues before forcing retries.
- Never replay a batch by manually resetting sent records.

## 7. Release checklist

Before a production release:

- [ ] CI is green on the exact commit being deployed.
- [ ] Production migration plan is reviewed.
- [ ] Latest database backup timestamp is recorded.
- [ ] Media bucket privacy and access are verified.
- [ ] Brevo sender and API credentials are healthy from the production runtime.
- [ ] Scheduled notification and media cleanup workflows are enabled.
- [ ] Read-only production smoke workflow passes.
- [ ] No secrets or personal data appear in logs.

## 8. Evidence log

For each backup/restore drill, record:

| Field | Value |
|---|---|
| Date and operator | |
| Database backup timestamp | |
| Backup retention confirmed in provider dashboard | |
| Staging restore completed | |
| Media sample restore completed | |
| Notification sending disabled in staging | |
| Duration and issues | |
| Follow-up actions | |

Do not mark a control complete until there is current evidence from the provider dashboard or a successful drill.
