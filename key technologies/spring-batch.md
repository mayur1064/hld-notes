# Spring Batch — Interview Notes

---

## 1. What is Spring Batch?

Spring Batch is a **lightweight, comprehensive batch framework** built on top of Spring. It provides reusable functions for processing large volumes of records, including:
- Logging/tracing
- Transaction management
- Job processing statistics
- Job restart, skip, and retry

**Key use cases:** ETL pipelines, data migration, report generation, bulk data processing.

---

## 2. Core Architecture

```
JobLauncher
    └── Job
          ├── Step 1 (Chunk-oriented)
          │     ├── ItemReader
          │     ├── ItemProcessor
          │     └── ItemWriter
          └── Step 2 (Tasklet)
                └── Tasklet
```

### Key Components

| Component | Description |
|---|---|
| `Job` | Top-level unit of work, contains one or more Steps |
| `Step` | Independent phase of a Job (chunk or tasklet) |
| `JobLauncher` | Interface to launch a Job with given parameters |
| `JobRepository` | Persistence mechanism for Job/Step metadata |
| `ItemReader` | Reads one item at a time from a data source |
| `ItemProcessor` | Transforms/filters one item at a time |
| `ItemWriter` | Writes a chunk (list) of items to a destination |

---

## 3. Job & Step

### Job
- Defined as a bean using `JobBuilder` (or `@Bean` + `Job` interface).
- A `JobInstance` = Job + unique `JobParameters`.
- A `JobExecution` = one attempt to run a `JobInstance` (can be multiple if it fails and restarts).

```java
@Bean
public Job myJob(Step step1, Step step2) {
    return new JobBuilder("myJob", jobRepository)
        .start(step1)
        .next(step2)
        .build();
}
```

### Step
- A `StepExecution` holds the runtime state (read count, write count, commit count, etc.).
- Two types: **Chunk-oriented** and **Tasklet**.

---

## 4. Chunk-Oriented Processing

The most common processing model.

```
Read → Process → [Accumulate in chunk] → Write (when chunk size reached)
```

- **Commit interval (chunk size):** Number of items processed before a transaction commits.
- Each chunk runs in its own transaction. If a chunk fails, only that chunk is rolled back.

```java
@Bean
public Step chunkStep() {
    return new StepBuilder("chunkStep", jobRepository)
        .<InputType, OutputType>chunk(100, transactionManager)
        .reader(itemReader())
        .processor(itemProcessor())
        .writer(itemWriter())
        .build();
}
```

**Flow:**
1. `ItemReader.read()` called repeatedly until `null` (end of data) or chunk size reached.
2. `ItemProcessor.process()` called for each item (return `null` to filter/skip).
3. `ItemWriter.write(Chunk<OutputType>)` called once per chunk.

---

## 5. Tasklet Step

Used for non-chunk work: file deletion, stored procedure calls, sending emails, etc.

```java
@Bean
public Step taskletStep() {
    return new StepBuilder("taskletStep", jobRepository)
        .tasklet((contribution, chunkContext) -> {
            // do work
            return RepeatStatus.FINISHED;
        }, transactionManager)
        .build();
}
```

`RepeatStatus.CONTINUABLE` causes the Tasklet to be called again; `FINISHED` ends the step.

---

## 6. JobParameters

- Parameters passed at launch time that make a `JobInstance` unique.
- Primitive types supported: `String`, `Long`, `Double`, `Date`.
- Access inside a Step via `@Value("#{jobParameters['key']}")` or `ChunkContext`.

```java
JobParameters params = new JobParametersBuilder()
    .addString("fileName", "input.csv")
    .addLong("timestamp", System.currentTimeMillis())
    .toJobParameters();
jobLauncher.run(myJob, params);
```

> Same `Job` + same `JobParameters` = same `JobInstance`. Re-launching the same `JobInstance` after completion throws `JobInstanceAlreadyCompleteException` unless you increment a parameter.

---

## 7. JobRepository & Metadata

- Stores metadata in a relational database (6 main tables).
- Key tables:

| Table | Purpose |
|---|---|
| `BATCH_JOB_INSTANCE` | Job name + identifying parameters |
| `BATCH_JOB_EXECUTION` | Each execution attempt (status, start/end time) |
| `BATCH_JOB_EXECUTION_PARAMS` | Parameters for each execution |
| `BATCH_STEP_EXECUTION` | Step-level metrics per execution |
| `BATCH_JOB_EXECUTION_CONTEXT` | Serialized job-level `ExecutionContext` |
| `BATCH_STEP_EXECUTION_CONTEXT` | Serialized step-level `ExecutionContext` |

- `ExecutionContext` is a key-value store used to persist state for restart/recovery.

---

## 8. Listeners

Intercept lifecycle events without modifying business logic.

| Listener Interface | Callback Methods |
|---|---|
| `JobExecutionListener` | `beforeJob`, `afterJob` |
| `StepExecutionListener` | `beforeStep`, `afterStep` |
| `ChunkListener` | `beforeChunk`, `afterChunk`, `afterChunkError` |
| `ItemReadListener` | `beforeRead`, `afterRead`, `onReadError` |
| `ItemProcessListener` | `beforeProcess`, `afterProcess`, `onProcessError` |
| `ItemWriteListener` | `beforeWrite`, `afterWrite`, `onWriteError` |

Annotations `@BeforeJob`, `@AfterJob`, etc. can be used on POJO listeners registered via `.listener(myBean)`.

---

## 9. Skip Logic

Skip specific exceptions without failing the entire step.

```java
.<Input, Output>chunk(100, transactionManager)
    .reader(reader())
    .writer(writer())
    .faultTolerant()
    .skip(FlatFileParseException.class)
    .skipLimit(10)   // max 10 skips before step fails
    .build();
```

- `SkipListener` callbacks: `onSkipInRead`, `onSkipInProcess`, `onSkipInWrite`.
- `noSkip(RuntimeException.class)` excludes certain exceptions from skip policy.

---

## 10. Retry Logic

Retry a failed item before skipping or failing.

```java
.faultTolerant()
.retry(DeadlockLoserDataAccessException.class)
.retryLimit(3)
.build();
```

- Retry is item-scoped; the chunk is re-scanned from scratch in retry mode.
- Can combine skip + retry.

---

## 11. Flow Control

### Conditional Step Flow

```java
new JobBuilder("job", jobRepository)
    .start(stepA())
        .on("FAILED").to(stepB())    // if stepA fails, go to stepB
        .on("*").to(stepC())         // otherwise go to stepC
    .end()
    .build();
```

Exit statuses: `COMPLETED`, `FAILED`, `STOPPED`, `UNKNOWN`, or custom strings.

### Flow / Split (Parallel Steps)

```java
Flow flow1 = new FlowBuilder<Flow>("flow1").start(step1()).build();
Flow flow2 = new FlowBuilder<Flow>("flow2").start(step2()).build();

new JobBuilder("job", jobRepository)
    .start(flow1)
    .split(new SimpleAsyncTaskExecutor())
    .add(flow2)
    .end()
    .build();
```

### JobStep (Nested Jobs)

A `Step` that launches another `Job`. Useful for modular pipelines.

---

## 12. Parallel Processing Strategies

### 1. Multi-threaded Step
All threads share the same `Step` state; `ItemReader` must be **thread-safe**.

```java
.taskExecutor(new SimpleAsyncTaskExecutor())
.throttleLimit(4)
```

### 2. Parallel Steps (Split)
Independent `Flow`s run simultaneously (see above).

### 3. Partitioning
Master step divides data into partitions; worker steps process each partition (local or remote).

```java
new StepBuilder("masterStep", jobRepository)
    .partitioner("workerStep", partitioner())   // defines partitions
    .step(workerStep())
    .gridSize(10)                                // 10 partitions
    .taskExecutor(taskExecutor())
    .build();
```

`Partitioner` returns a `Map<String, ExecutionContext>` — one entry per partition.

### 4. Remote Chunking
Master reads items and sends them via messaging (e.g., Kafka/JMS) to remote workers for processing/writing.

---

## 13. Common ItemReader Implementations

| Class | Source |
|---|---|
| `FlatFileItemReader` | CSV / delimited / fixed-width files |
| `StaxEventItemReader` | XML |
| `JsonItemReader` | JSON array |
| `JdbcCursorItemReader` | JDBC ResultSet cursor |
| `JdbcPagingItemReader` | JDBC with pagination (thread-safe) |
| `JpaPagingItemReader` | JPA with pagination |
| `MongoItemReader` | MongoDB |
| `KafkaItemReader` | Apache Kafka |

---

## 14. Common ItemWriter Implementations

| Class | Destination |
|---|---|
| `FlatFileItemWriter` | CSV / text file |
| `StaxEventItemWriter` | XML |
| `JdbcBatchItemWriter` | JDBC batch insert/update |
| `JpaItemWriter` | JPA `EntityManager.merge()` |
| `MongoItemWriter` | MongoDB |
| `KafkaItemWriter` | Kafka topic |
| `CompositeItemWriter` | Delegates to multiple writers |
| `ClassifierCompositeItemWriter` | Routes items to different writers |

---

## 15. Restartability

- A failed `JobExecution` can be restarted — Spring Batch resumes from the last successful checkpoint (commit).
- `ExecutionContext` is used to save/restore state (e.g., last read line number in a file).
- `Job.isRestartable()` — set to `false` to prevent restarts.
- `step.allowStartIfComplete(true)` — allows a completed step to re-run on restart.
- `startLimit(n)` — max number of times a step can be started.

---

## 16. Spring Batch vs Spring Integration

| | Spring Batch | Spring Integration |
|---|---|---|
| Focus | Bulk data processing | Event-driven messaging |
| Trigger | Scheduled / on-demand | Message/event arrival |
| Data | Large batches of records | Individual messages |
| Use case | ETL, reports | Routing, transformation pipelines |

They are **complementary** — Spring Integration can trigger Spring Batch jobs.

---

## 17. Important Interview Questions

**Q: What is the difference between `JobInstance` and `JobExecution`?**  
`JobInstance` = logical run (Job + unique parameters). `JobExecution` = one physical attempt to run a `JobInstance`. Multiple executions can exist for one instance (retries after failure).

**Q: How does chunk-oriented processing handle transactions?**  
Each chunk runs in its own transaction. On failure, only the current chunk is rolled back; previously committed chunks are unaffected.

**Q: How do you make a step restartable after a failure mid-file?**  
Save the current line/offset in `StepExecutionContext`. On restart, Spring Batch restores the context and the reader can seek to the saved position.

**Q: What is the difference between skip and retry?**  
- **Retry**: attempt to process the same item again (N times) before giving up.  
- **Skip**: mark the item as bad and continue with the next item, not counting it as a failure.

**Q: How do you run steps in parallel?**  
Use `Job.split()` with a `TaskExecutor` to run multiple `Flow`s concurrently.

**Q: What makes `JdbcCursorItemReader` not thread-safe?**  
It holds an open JDBC `ResultSet` cursor; concurrent calls to `read()` would corrupt cursor state. Use `JdbcPagingItemReader` for multi-threaded steps.

**Q: What is `ExecutionContext` used for?**  
A serializable key-value store persisted in `JobRepository`. Used to checkpoint state (e.g., records read) so jobs/steps can resume after failure.

**Q: How do you pass data between steps?**  
Use `JobExecutionContext` — promote data from `StepExecutionContext` to `JobExecutionContext` via `ExecutionContextPromotionListener`.

**Q: What is partitioning and when would you use it?**  
Partitioning splits a dataset into independent chunks processed by parallel worker steps. Ideal for large datasets where each partition is independent (e.g., processing by date range or ID range).

**Q: Difference between `@EnableBatchProcessing` and manual config?**  
`@EnableBatchProcessing` (Spring Batch 4) auto-configures `JobRepository`, `JobLauncher`, `JobExplorer`, etc. In Spring Batch 5 + Spring Boot 3, auto-configuration is provided by Spring Boot and `@EnableBatchProcessing` opts out of the auto-config.

---

## 18. Spring Batch 5 Changes (Spring Boot 3+)

- Requires **Java 17+**.
- `JobBuilder` and `StepBuilder` now require `JobRepository` as constructor arg.
- `chunk()` now requires `PlatformTransactionManager` as second arg.
- `@EnableBatchProcessing` now **disables** Spring Boot auto-configuration (opt-out pattern).
- `JobParametersIncrementer` and `JobParametersValidator` moved.
- `ItemWriter` `write()` signature changed: now accepts `Chunk<T>` instead of `List<T>`.

---

## 19. Quick-Reference Cheat Sheet

```
Job
 ├─ has many Steps
 ├─ identified by JobParameters → JobInstance
 └─ each run → JobExecution

Step (Chunk)
 ├─ ItemReader  → reads one item, returns null at end
 ├─ ItemProcessor → transforms item, return null to filter
 └─ ItemWriter  → receives List/Chunk of items per commit

Fault Tolerance
 ├─ .faultTolerant()
 ├─ .skip(Ex.class).skipLimit(n)
 └─ .retry(Ex.class).retryLimit(n)

Restart
 ├─ ExecutionContext saves checkpoints
 └─ JobRepository persists all metadata
```
