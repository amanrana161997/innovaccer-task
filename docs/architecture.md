# Scaling to 5 million records per tenant

**Today.** An import runs inside the request and recalculates every golden record. Simple and correct, but will be slow for 5M.

**How it scales.** Three changes: split imports into batches, add workers to run them in parallel, and recalculate only the people each batch touches. 5M records is 5,000 batches of 1,000. Assuming 2 seconds each, 20 workers finish in under 10 minutes.

**Queue.** The API stores the file in object storage, creates a run and returns 202. Workers take batches from a queue such as SQS.

**Merging.** A batch finds possible matches through indexed keys (last name, birth year, phone). It locks those keys in sorted order, not the whole tenant, so workers rarely wait.

**Backpressure.** Workers are capped below the database connection limit, and per tenant so one plan can't starve others. If the oldest message waits too long, the API answers 429 with Retry-After.

**Idempotency.** The batch key is tenant + file hash + batch number. A batch may arrive twice; unique keys on records and claims make the repeat harmless.

**Retries and failure states.** Runs move queued → running → succeeded, partial or failed. Temporary errors retry five times with exponential backoff and jitter. Bad records go to a dead-letter table, and failing batches to a dead-letter queue with an alert. If a worker dies, its lease expires and the batch is retried.

**Store.** Postgres saves a merge, its gaps and an opt-out together, and isolates tenants with row-level security. It gives up easy write scaling: one primary takes every write, and failover means a short outage. We accept that because stale consent is worse than a failed lookup. Source records are partitioned by tenant and snapshot month. Lookups use the primary; reports use replicas.
