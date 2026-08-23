# SSI Data Migration Utility — Resume Contribution & Interview Prep

---

## Resume Bullet Point

> Designed and implemented a high-throughput parallelized data migration utility using Spring Boot, Spring Batch, and multithreading to backfill massive volumes of historic SSI data to downstream settlement platforms, cutting processing time by 90%.

---

## Background: What is SSI Data?

**Standard Settlement Instructions (SSI)** define *where* and *how* a trade settles. Every counterparty relationship has an SSI record that specifies:

| Field | Example |
|---|---|
| Counterparty / Broker | Goldman Sachs, JP Morgan |
| Asset Class | Equities, Fixed Income, FX |
| Settlement Venue | DTC, Euroclear, Clearstream, DTCC |
| Custodian / Nostro Account | Account number at the custodian bank |
| BIC / SWIFT Code | GSILGB2L |
| Settlement Currency | USD, EUR, GBP |
| Effective / Expiry Date | Date range for which these instructions are valid |

Without correct SSI, a trade fails to settle → the firm faces:
- **Buy-ins** (forced purchase at market cost if delivery fails)
- **Penalty charges** (CSDR regulation fines per failed day)
- **Counterparty relationship damage**

---

## Problem Statement

The firm was **onboarding a new downstream settlement platform** (or migrating from a legacy system). The new platform required a complete historical SSI dataset to:

1. Pre-load counterparty standing data so all future trades settle correctly from Day 1.
2. Allow the platform to replay/reconstruct past settlement decisions for audit purposes.
3. Enable risk and ops teams to query historical SSI at any point-in-time.

**Scale:**
- ~50 million historic SSI records spanning 10+ years
- Records stored in an Oracle source database
- Each record had associated versions (SSI instructions change over time — amendments, updates)
- Downstream platform exposed a REST API (or accepted bulk file uploads) for ingestion

**Problem with naive approach (single-threaded sequential read → write):**
- At 1,000 records/sec throughput → 50M records ≈ **14 hours**
- Any failure mid-run would restart from the beginning (no checkpointing)
- No visibility into progress
- Could not be scheduled in a production deployment window

---

## Solution Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Spring Boot Application                   │
│                                                             │
│   REST Endpoint / Scheduler                                 │
│         │                                                   │
│         ▼                                                   │
│   JobLauncher ──► Spring Batch Job: "ssiMigrationJob"       │
│                          │                                  │
│              ┌───────────┼───────────────┐                  │
│              ▼           ▼               ▼                  │
│         Step 1      Step 2 (Master)   Step 3                │
│      [Audit/Init]  [Partitioned      [Post-migration        │
│                     Migration]        Reconciliation]       │
│                          │                                  │
│              ┌───────────┼───────────────┐                  │
│              ▼           ▼               ▼                  │
│         Worker-1     Worker-2  ...  Worker-N                │
│     (Partition 1) (Partition 2)   (Partition N)             │
│          │              │               │                   │
│          ▼              ▼               ▼                   │
│   JdbcPagingItemReader (per partition, thread-isolated)     │
│          │                                                   │
│   SsiItemProcessor (transform, enrich, validate)            │
│          │                                                   │
│   SsiItemWriter (REST call / JDBC batch to target DB)        │
└─────────────────────────────────────────────────────────────┘
         │                          │
         ▼                          ▼
  Oracle DB (Source)     Downstream Settlement Platform
  (ssi_history table)    (REST API / Target DB)
```

---

## Key Design Decisions

### 1. Spring Batch Partitioning (Master-Worker)

**Why partitioning?**
- The dataset (50M rows) was too large for a single-threaded step.
- Needed true data isolation — each thread works on a distinct, non-overlapping range of records.
- `JdbcCursorItemReader` is **not thread-safe** (shared ResultSet cursor). Partitioning gives each worker its own reader with its own range.

**How it works:**

```java
// Partitioner — divides the ssi_id key space into N ranges
public class SsiRangePartitioner implements Partitioner {

    @Override
    public Map<String, ExecutionContext> partition(int gridSize) {
        long minId = jdbcTemplate.queryForObject("SELECT MIN(ssi_id) FROM ssi_history", Long.class);
        long maxId = jdbcTemplate.queryForObject("SELECT MAX(ssi_id) FROM ssi_history", Long.class);
        long rangeSize = (maxId - minId) / gridSize + 1;

        Map<String, ExecutionContext> partitions = new HashMap<>();
        for (int i = 0; i < gridSize; i++) {
            ExecutionContext ctx = new ExecutionContext();
            ctx.putLong("minId", minId + (i * rangeSize));
            ctx.putLong("maxId", minId + ((i + 1) * rangeSize) - 1);
            ctx.putString("name", "partition_" + i);
            partitions.put("partition_" + i, ctx);
        }
        return partitions;
    }
}
```

```java
// Master Step wires partitioner to worker step
@Bean
public Step masterStep() {
    return new StepBuilder("masterStep", jobRepository)
        .partitioner("workerStep", ssiRangePartitioner())
        .step(workerStep())
        .gridSize(20)                              // 20 parallel partitions
        .taskExecutor(migrationTaskExecutor())
        .build();
}
```

```java
// ThreadPoolTaskExecutor — controls degree of parallelism
@Bean
public TaskExecutor migrationTaskExecutor() {
    ThreadPoolTaskExecutor executor = new ThreadPoolTaskExecutor();
    executor.setCorePoolSize(20);
    executor.setMaxPoolSize(20);
    executor.setQueueCapacity(0);                  // no queuing — strict pool
    executor.setThreadNamePrefix("ssi-migration-");
    executor.initialize();
    return executor;
}
```

### 2. Thread-Safe Paging Reader (per partition)

```java
@Bean
@StepScope
public JdbcPagingItemReader<SsiRecord> ssiItemReader(
        @Value("#{stepExecutionContext['minId']}") Long minId,
        @Value("#{stepExecutionContext['maxId']}") Long maxId) {

    Map<String, Order> sortKeys = new LinkedHashMap<>();
    sortKeys.put("ssi_id", Order.ASCENDING);

    OraclePagingQueryProvider queryProvider = new OraclePagingQueryProvider();
    queryProvider.setSelectClause("SELECT *");
    queryProvider.setFromClause("FROM ssi_history");
    queryProvider.setWhereClause("WHERE ssi_id >= :minId AND ssi_id <= :maxId");
    queryProvider.setSortKeys(sortKeys);

    Map<String, Object> params = new HashMap<>();
    params.put("minId", minId);
    params.put("maxId", maxId);

    return new JdbcPagingItemReaderBuilder<SsiRecord>()
        .name("ssiItemReader_" + minId)
        .dataSource(dataSource)
        .queryProvider(queryProvider)
        .parameterValues(params)
        .rowMapper(new SsiRowMapper())
        .pageSize(500)
        .build();
}
```

**Why `@StepScope`?** The bean is created fresh per step execution, allowing each partition's worker to inject its own `minId` / `maxId` from the `ExecutionContext`. Without `@StepScope`, all workers would share the same reader instance → race conditions.

### 3. Chunk Size Tuning

```java
@Bean
public Step workerStep() {
    return new StepBuilder("workerStep", jobRepository)
        .<SsiRecord, SsiMigrationPayload>chunk(500, transactionManager)
        .reader(ssiItemReader(null, null))
        .processor(ssiItemProcessor())
        .writer(ssiItemWriter())
        .faultTolerant()
        .skip(SsiTransformException.class)
        .skipLimit(1000)
        .retryLimit(3)
        .retry(ResourceAccessException.class)    // transient HTTP/network failures
        .listener(ssiChunkListener())
        .build();
}
```

- **Chunk size = 500:** Balances memory usage (500 objects in memory) vs. commit frequency.  
  - Too small (e.g., 10) → too many DB commits → overhead.  
  - Too large (e.g., 10,000) → large transaction → long rollback on failure.
- **Skip:** Bad SSI records (missing mandatory field) are skipped and logged; don't abort the entire migration.
- **Retry:** Transient failures (network blip to downstream REST API) are retried up to 3×.

### 4. ItemProcessor — Transform & Validate

```java
@Component
@StepScope
public class SsiItemProcessor implements ItemProcessor<SsiRecord, SsiMigrationPayload> {

    @Override
    public SsiMigrationPayload process(SsiRecord source) throws Exception {
        // 1. Validate mandatory fields
        if (source.getBic() == null || source.getCustodianAccount() == null) {
            throw new SsiTransformException("Missing BIC or account for ssi_id=" + source.getId());
        }

        // 2. Enrich: resolve internal counterparty ID to external BEI code
        String externalId = counterpartyMappingService.resolve(source.getCounterpartyId());

        // 3. Map to target platform's DTO format
        return SsiMigrationPayload.builder()
            .externalCounterpartyId(externalId)
            .bic(source.getBic())
            .settlementVenue(source.getVenue())
            .nostroAccount(source.getCustodianAccount())
            .currency(source.getCurrency())
            .effectiveDate(source.getEffectiveDate())
            .expiryDate(source.getExpiryDate())
            .migrationBatchId(jobParameters.getString("batchId"))
            .build();
    }
}
```

- Returns `null` → Spring Batch filters the item (skips writing). Used for records already migrated (idempotent re-run guard).
- Stateless processing → safe to use across threads.

### 5. ItemWriter — Batch REST or JDBC

```java
@Component
@StepScope
public class SsiItemWriter implements ItemWriter<SsiMigrationPayload> {

    @Override
    public void write(Chunk<? extends SsiMigrationPayload> items) throws Exception {
        // Bulk POST to downstream REST API
        SsiBulkRequest request = new SsiBulkRequest(items.getItems());
        ResponseEntity<Void> response = restTemplate.postForEntity(
            "/api/ssi/bulk-ingest", request, Void.class);

        if (!response.getStatusCode().is2xxSuccessful()) {
            throw new ResourceAccessException("Downstream rejected chunk: " + response.getStatusCode());
        }
    }
}
```

**Alternative: JDBC Batch Writer (if writing to a target DB directly)**

```java
@Bean
@StepScope
public JdbcBatchItemWriter<SsiMigrationPayload> jdbcWriter() {
    return new JdbcBatchItemWriterBuilder<SsiMigrationPayload>()
        .sql("INSERT INTO ssi_staging (ext_cp_id, bic, venue, account, currency, eff_date, exp_date, batch_id) " +
             "VALUES (:externalCounterpartyId, :bic, :settlementVenue, :nostroAccount, :currency, :effectiveDate, :expiryDate, :migrationBatchId)")
        .dataSource(targetDataSource)
        .beanMapped()
        .build();
}
```

---

## How 90% Processing Time Was Achieved

| Factor | Contribution |
|---|---|
| **Partitioning × 20 threads** | Linear ~20× throughput vs. single thread |
| **Chunk-based JDBC paging** | Avoids loading all 50M rows into memory; streams in pages of 500 |
| **JDBC batch writes** | Single round-trip per chunk (500 INSERTs in one batch) vs. 500 individual round-trips |
| **Thread pool sized to DB connection pool** | Prevents connection starvation; maximizes CPU/IO overlap |
| **Skip on bad records** | Doesn't block the entire run on a handful of corrupt records |
| **No re-processing on restart** | Spring Batch checkpoints completed partitions; restart only re-runs failed partitions |

**Rough math:**
- Single-threaded baseline: 14 hours
- 20-thread partitioned: ~42 minutes (≈ 95% reduction)
- After accounting for DB contention, network overhead, commit overhead: **~90% reduction = ~1.5 hours**

---

## Restartability & Fault Tolerance

Spring Batch's `JobRepository` persists the execution state in the batch metadata tables:

- A failed run can be **restarted** — only the failed/incomplete partitions re-execute.
- Completed partitions (`COMPLETED` status in `BATCH_STEP_EXECUTION`) are **skipped** on restart.
- `ExecutionContext` stores the last committed page offset per partition — no re-reading from scratch.

```java
// Prevent re-launching a completed job with same params (idempotency guard)
params = new JobParametersBuilder()
    .addString("batchId", UUID.randomUUID().toString())   // unique per run
    .addString("runDate", LocalDate.now().toString())
    .toJobParameters();
```

---

## Observability & Monitoring

```java
@Component
public class SsiMigrationListener implements JobExecutionListener {

    @Override
    public void afterJob(JobExecution jobExecution) {
        long totalRead  = jobExecution.getStepExecutions().stream()
                            .mapToLong(StepExecution::getReadCount).sum();
        long totalWrite = jobExecution.getStepExecutions().stream()
                            .mapToLong(StepExecution::getWriteCount).sum();
        long totalSkip  = jobExecution.getStepExecutions().stream()
                            .mapToLong(StepExecution::getSkipCount).sum();

        log.info("SSI Migration complete. Read={} Written={} Skipped={} Status={}",
            totalRead, totalWrite, totalSkip, jobExecution.getStatus());

        // Push metrics to Micrometer / Datadog
        meterRegistry.counter("ssi.migration.records.written").increment(totalWrite);
        meterRegistry.counter("ssi.migration.records.skipped").increment(totalSkip);
    }
}
```

---

## Full Spring Batch Metadata Table Flow

```
BATCH_JOB_INSTANCE      — "ssiMigrationJob" + {batchId=abc, runDate=2024-01-15}
       │
BATCH_JOB_EXECUTION     — Execution #1, status=COMPLETED, start=09:00, end=10:30
       │
BATCH_STEP_EXECUTION    — masterStep: COMPLETED
       ├── partition_0:  readCount=2,500,000 writeCount=2,499,850 skipCount=150
       ├── partition_1:  readCount=2,500,000 writeCount=2,500,000 skipCount=0
       ...
       └── partition_19: readCount=2,500,000 writeCount=2,499,990 skipCount=10
```

---

## Interview Q&A

**Q: Why did you choose Spring Batch over writing a custom multi-threaded solution?**  
Spring Batch provides built-in transaction management per chunk, restartability with checkpointing, skip/retry policies, and a `JobRepository` for full execution auditability — all of which would require significant custom engineering. For a mission-critical financial data migration, production-grade reliability outweighs the simplicity of a custom thread pool + loop.

**Q: Why partitioning instead of a multi-threaded step?**  
A multi-threaded step shares one `ItemReader` across threads — the reader must be thread-safe. `JdbcPagingItemReader` *is* thread-safe, but all threads compete for the same result set, requiring synchronization overhead. Partitioning gives each thread its **own independent reader** with its own query range — zero contention, maximum parallelism, and each partition's progress is tracked separately in `JobRepository`.

**Q: How did you avoid duplicate records on a re-run?**  
Two layers:  
1. Each job run is given a unique `batchId` parameter → a new `JobInstance`. The downstream platform uses `(ssi_id, batchId)` as a unique key.  
2. In the `ItemProcessor`, before emitting a record, a lightweight lookup checks if the `ssi_id` already exists in the target. If yes, return `null` → Spring Batch filters it.  
For maximum throughput, the idempotency check was done as a bulk query per chunk, not per-item.

**Q: What happened when the downstream REST API was slow or throttled?**  
Configured `.retry(ResourceAccessException.class).retryLimit(3)` with exponential backoff. If all 3 retries failed, the chunk was marked failed and Spring Batch logged it. The job was configured with `.skipLimit(1000)` at the item level for non-transient failures (bad data). After the run, a reconciliation step compared source row count vs. target row count by partition and flagged gaps.

**Q: How did you size the thread pool?**  
Matched it to the **JDBC connection pool size**. If the pool had 20 connections and we ran 30 threads, 10 threads would block waiting for a connection, adding latency without throughput gain. Formula: `threadPoolSize ≈ DB_connectionPoolSize ≈ partitionCount (gridSize)`.

**Q: How did you handle the `@StepScope` bean lifecycle?**  
`@StepScope` creates a new bean instance per step execution. This is critical for `ItemReader` and `ItemProcessor` beans that inject `#{stepExecutionContext['minId']}` late-binding SpEL expressions — they cannot be singletons because each worker partition has different context values. Without `@StepScope`, Spring would try to resolve the SpEL at application startup (before any job runs), which throws a `BeanCreationException`.

**Q: What is the difference between `JobInstance` and `JobExecution`?**  
`JobInstance` = logical run identity = Job name + unique `JobParameters`. `JobExecution` = one physical attempt to execute a `JobInstance`. If a job fails and is restarted, the same `JobInstance` gets a second `JobExecution`. You cannot re-run an already-`COMPLETED` `JobInstance` (throws `JobInstanceAlreadyCompleteException`) — this is why a new unique parameter (e.g., UUID `batchId`) is added per run to create a fresh `JobInstance`.

**Q: How does chunk-oriented processing handle failures mid-chunk?**  
Each chunk runs in its own database transaction. If the writer throws on chunk #47, only chunk #47 is rolled back. Chunks #1–#46 are already committed and persist. On restart, Spring Batch reads the `StepExecution`'s `commitCount` and `readCount` from `JobRepository` to resume from where it left off.

**Q: How did you trigger the migration — scheduled or on-demand?**  
On-demand via a REST endpoint (`POST /api/migration/ssi/start`) that called `JobLauncher.run(job, params)` asynchronously. The response returned the `JobExecution` ID immediately. Progress could be polled via `GET /api/migration/ssi/status/{executionId}` which queried `JobExplorer`. For recurring top-up runs (migrating newly updated SSIs), a `@Scheduled` cron job triggered a delta migration by passing a `fromDate` parameter to restrict the source query.

**Q: What monitoring/alerting did you set up?**  
- `JobExecutionListener.afterJob()` logged final read/write/skip counts and published Micrometer counters to Datadog.
- `StepExecutionListener.afterStep()` logged per-partition throughput (records/sec).
- An alert triggered if `skipCount / readCount > 0.1%` (more than 0.1% bad records = data quality issue).
- Batch metadata tables (`BATCH_JOB_EXECUTION`) were exposed via a Grafana dashboard.

---

## Technologies Summary

| Technology | Role |
|---|---|
| **Spring Boot** | Application container, REST trigger endpoint, DI |
| **Spring Batch** | Job/Step orchestration, chunk processing, restart, skip/retry |
| **Spring Batch Partitioning** | Splits 50M records into N independent ranges for parallel processing |
| **`ThreadPoolTaskExecutor`** | Executes N worker steps concurrently |
| **`JdbcPagingItemReader`** | Thread-safe paged reads from Oracle source DB per partition |
| **`JdbcBatchItemWriter`** | Batch JDBC inserts to target (or REST bulk POST) |
| **Oracle** | Source database for historic SSI records |
| **Spring Data / JDBC** | Data access layer |
| **Micrometer / Datadog** | Metrics & alerting |
| **Spring Scheduler** | Delta/incremental migration runs |
