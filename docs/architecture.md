# Scaling to 5 million members per tenant

**Today.** Imports run inside the request, one at a time per tenant, and recalculate every golden record. That is simple and correct in any file order, but it is too slow for 5M.

**Async ingest.** The API stores the raw file in object storage, creates an ingest run and returns 202. Workers split it into batches of about 1,000 records on a queue such as SQS. The batch key is tenant + file hash + batch number. Delivery is at least once; the existing unique keys make repeats harmless.

**Merging.** Each batch recalculates only the people it touches, found through indexed match keys (last name, birth year, phone). Locks are per match key, taken in sorted order, instead of per tenant.

**Backpressure.** Worker count is capped below the database connection limit, with a concurrency limit per tenant so one plan can't starve others. If the queue's oldest message passes a threshold, the API answers 429 with Retry-After.

**Retries and failure states.** Runs move queued → running → succeeded, partial or failed. Temporary errors retry five times with exponential backoff and jitter. Bad records go to the dead-letter table; batches that keep failing go to a dead-letter queue and raise an alert. A lease marks dead workers' batches for retry.

**Store.** Postgres gives transactions, so a merge, its gaps and an opt-out appear together, plus row-level security. It gives up easy horizontal writes: one primary takes them all, and failover means a brief outage. We accept that, because stale consent is worse than a failed lookup. Source records are partitioned by tenant and month, and old versions are archived. Lookups and the call list read the primary; only reports use replicas.
