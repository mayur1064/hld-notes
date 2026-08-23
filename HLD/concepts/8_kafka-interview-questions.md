# 40 Apache Kafka Interview Questions — Notes

> Source: [Medium — meet2sudhakar](https://medium.com/@meet2sudhakar/40-apache-kafka-interview-questions-every-experienced-java-developer-must-know-in-2026-c700d254c36a)
> 
> **Key takeaway:** Interviewers want production stories, not textbook definitions.

---

## 🧱 Section 1: Kafka Fundamentals

### Q1. What is Apache Kafka?

A **distributed, fault-tolerant, high-throughput event streaming platform** (originated at LinkedIn).

- Producers **append** events, consumers **read** at their own pace.
- Kafka retains events for a configurable duration — acts as a **commit log that never forgets**.
- Decouples services: producers and consumers don't need to know about each other.

---

### Q2. Why is Kafka used in Microservices?

| Benefit | Description |
|---|---|
| **Async communication** | Producer doesn't wait for consumer |
| **Event-driven** | Services react to events, not polling |
| **Resilience** | Messages persist if consumer is down |
| **Independent scaling** | Add/remove consumers without touching producers |
| **Audit trail** | Every event persists and is replayable |

> REST = temporal coupling (both services must be up). Kafka eliminates that.

---

### Q3. What are Topics and Partitions?

- **Topic** — Named category/feed; like a DB table but append-only.
- **Partition** — Splits a topic for parallelism; each is an ordered, immutable sequence.

```
Topic: orders
├── Partition 0 → Broker 1
├── Partition 1 → Broker 2
└── Partition 2 → Broker 3
```

| Property | Implication |
|---|---|
| 6 partitions → max 6 parallel consumers (per group) | Upper bound for consumer parallelism |
| Same key → same partition | Ordering guarantee per key |
| Partitions spread across brokers | Load balancing |

---

### Q4. What is an Offset?

A **unique sequential integer** per message within a partition — Kafka's position tracker.

- Offsets are **per-partition**, not global.
- Consumers **commit** offsets to track progress.
- Replay = reset offset to an earlier position.

> Unlike traditional queues, messages aren't deleted on consumption — the offset is just a pointer.

---

### Q5. What is a Consumer Group?

A set of consumers that **jointly consume** a topic. Kafka distributes partitions among group members.

```
Topic (4 partitions) + Consumer Group (2 consumers):
  Consumer A → Partition 0, Partition 1
  Consumer B → Partition 2, Partition 3
```

- Each partition → **exactly one consumer** in a group.
- **Multiple groups** can independently read the same topic (fan-out).
- More consumers than partitions → idle consumers.

> This is Kafka's **core scalability primitive**.

---

## ⚙️ Section 2: Internals

### Q6. How Does Kafka Maintain Message Ordering?

**Ordering is guaranteed only within a single partition**, not across partitions.

| Strategy | How |
|---|---|
| **Message key** | Route related messages to same partition (e.g., `customerId`) |
| **Single partition** | Global ordering but no parallelism (throughput trade-off) |

> In practice: use entity ID as key (e.g., `orderId`) — business ordering is scoped to an entity anyway.

---

### Q7. What is Replication Factor?

Number of copies of each partition across brokers.

**Replication Factor = 3:**
- 1 **Leader** replica (handles ALL reads/writes)
- 2 **Follower** replicas (passively replicate)

> 🎯 **Production rule:** `replication.factor ≥ 3`

---

### Q8. Leader vs Follower Replicas

| Capability | Leader | Follower |
|---|---|---|
| Producer writes | ✅ | ❌ |
| Consumer reads | ✅ | ❌ |
| Replicates data | N/A (source) | ✅ From leader |
| Failover | Already active | Elected as new leader |

> All traffic goes through the leader. Followers exist solely for **fault tolerance**.

---

### Q9. What is ISR (In-Sync Replica)?

**ISR** = set of replicas fully caught up with the leader.

- Replica drops out if lag exceeds `replica.lag.time.max.ms`.
- `acks=all` waits for ALL ISR members → durability guarantee.
- **ISR shrinking to 1 = unprotected** (only leader remains).
- ⚠️ Monitor ISR shrinkage — early warning of broker stress.

---

### Q10. What Happens if a Kafka Broker Goes Down?

```
1. Controller detects failure (ZooKeeper/KRaft heartbeat timeout)
2. New leader elected from ISR for each affected partition
3. Producers & consumers auto-reconnect to new leader
4. Failed broker's partitions reassigned
```

> If `min.insync.replicas=2` and ISR drops below, producers with `acks=all` get `NotEnoughReplicasException` — **by design** to prevent data loss.

---

## 📤 Section 3: Producer Deep Dive

### Q11. What is Producer Acknowledgement (acks)?

Controls how many broker acknowledgements the producer waits for before considering a write successful.

> **Trade-off knob:** Durability vs. Latency

---

### Q12. acks=0 vs acks=1 vs acks=all

| acks | Behavior | Risk | Use Case |
|---|---|---|---|
| `0` | Fire-and-forget, no wait | **Data loss possible** | Metrics, logs |
| `1` | Leader ack only | Loss if leader crashes before replication | Moderate durability |
| `all` / `-1` | All ISR replicas must ack | Lowest (highest latency) | **Financial txns, critical events** |

> 🏆 **Gold standard:** `acks=all` + `min.insync.replicas=2`

---

### Q13. What is an Idempotent Producer?

Ensures **exactly-once delivery at the broker level** — duplicates from retries are silently discarded.

```java
props.put(ProducerConfig.ENABLE_IDEMPOTENCE_CONFIG, true);
```

**Mechanism:**
- Kafka assigns a **PID** (Producer ID) + **sequence number** per partition.
- Duplicate sequence number → broker discards silently.

> Prerequisite for **Exactly Once Semantics (EOS)**.

---

### Q14. How Does Kafka Handle Duplicate Messages?

**Three-layer defense:**

| Layer | Mechanism |
|---|---|
| **1. Idempotent Producer** | Broker-level dedup during retries |
| **2. Transactional API** | Atomic writes across partitions/topics |
| **3. Idempotent Consumer** | Track processed IDs in Redis/DB |

> 🎯 **Golden rule:** Always design consumers to be idempotent — assume duplicates will happen.

---

## 📥 Section 4: Consumer Mechanics

### Q15. What is Consumer Rebalancing?

Redistribution of partitions among consumers in a group.

**Triggers:**
- Consumer joins/leaves
- Consumer crashes / heartbeat timeout
- Partitions added

> ⚠️ **"Stop the world" event** — all consumption pauses during rebalance. Causes lag spikes.

**Mitigation:** Use **static group membership** (`group.instance.id`) to avoid rebalances on temporary restarts.

session.timeout.ms=45000
group.instance.id=consumer-1

If the consumer comes back within 45 seconds:

No rebalance.
Same partitions are reassigned to it.

If it does not return within 45 seconds:

Kafka assumes it has failed permanently.A rebalance is triggered.Other consumers take over its partitions.

---

### Q16. What Happens When a New Consumer Joins?

```
1. New consumer → JoinGroup request → Group Coordinator
2. Coordinator triggers rebalance
3. One consumer elected as group leader
4. Leader assigns partitions (RangeAssignor / RoundRobin / StickyAssignor)
5. Assignment sent via SyncGroup response
6. Consumption resumes
```

> 🏆 **StickyAssignor** preferred — minimizes partition movement during rebalances.

---

### Q17. What is Auto Offset Reset?

`auto.offset.reset` controls where a consumer starts when **no committed offset exists** (new group or expired offsets).

| Value | Behavior |
|---|---|
| `earliest` | From the very beginning |
| `latest` | New messages only |
| `none` | Throw exception |

---

### Q18. earliest vs latest Offset Reset

```
Messages: [msg1, msg2, msg3, msg4] ← msg5 arrives now

earliest → starts at msg1 (reads ALL history)
latest   → starts at msg5 (only future)
```

| Use `earliest` for | Use `latest` for |
|---|---|
| Event sourcing, replay | Real-time feeds (history irrelevant) |

---

## 🔁 Section 5: Failure Handling & Retry

### Q19. What is a Dead Letter Queue (DLQ)?

A **separate Kafka topic** for messages that repeatedly fail processing.

```
orders-topic → Consumer → ❌ Fails 3 times → orders-topic.DLQ
```

**Benefits:**
- **Visibility** — see what failed + store exception details
- **Non-blocking** — bad messages don't halt healthy ones
- **Reprocessing** — fix the bug, replay from DLQ

> Spring Kafka: `DeadLetterPublishingRecoverer` with `@KafkaListener` handles this out of the box.

---

### Q20. How Do You Retry Failed Kafka Messages?

```java
@Bean
public DefaultErrorHandler errorHandler(KafkaTemplate<?, ?> template) {
    var recoverer = new DeadLetterPublishingRecoverer(template);
    var backoff = new ExponentialBackOffWithMaxRetries(3);
    backoff.setInitialInterval(1000L);
    backoff.setMultiplier(2.0);
    return new DefaultErrorHandler(recoverer, backoff);
}
```

**Retry patterns (escalation):**

| Pattern | When |
|---|---|
| Immediate retry | Transient errors (network blip) |
| Exponential backoff | Downstream service issues |
| Retry topic (`orders-retry-1`, `orders-retry-2`) | Delayed retries |
| DLQ | All retries exhausted |

> 🚫 **Never retry indefinitely** — always set max retries + DLQ.

---

### Q21. How Do You Improve Kafka Consumer Performance?

| Lever | Config | Impact |
|---|---|---|
| **Fetch size** | `fetch.min.bytes`, `fetch.max.wait.ms` | Batch more per poll |
| **Concurrency** | `concurrency` in `@KafkaListener` | Multiple threads per consumer |
| **Partition count** | More partitions | More parallel consumers |
| **Processing** | Async/reactive | Don't block poll loop |
| **Commit** | Manual batch commits | Fewer broker round trips |

```java
@KafkaListener(topics = "orders", concurrency = "4")
public void consume(ConsumerRecord<String, Order> record) { ... }
```

---

### Q22. What is Consumer Lag?

**Lag = Latest Offset − Committed Offset**

```
Latest Offset:  10,000
Consumer Offset:  9,500
Lag:               500 messages behind
```

> ⚠️ High lag = consumer can't keep up → **always configure alerts**.

---

### Q23. How Do You Debug Kafka Lag?

```
1. Measure lag → kafka-consumer-groups.sh --describe or Grafana
2. Identify slow partition → lag is usually uneven
3. Check consumer logs → GC pauses? Slow DB calls in onMessage()?
4. Check max.poll.records → too high → long processing → rebalance
5. Scale consumers → add instances up to partition count
6. Profile processing logic → N+1 query? Blocking HTTP call?
```

---

## 🗄️ Section 6: Storage & Retention

### Q24. What is Kafka Retention Policy?

Kafka retains based on **configuration**, NOT consumption.

| Config | Type |
|---|---|
| `log.retention.hours` | Time-based (default: 7 days) |
| `log.retention.bytes` | Size-based per partition |
| Both | Whichever limit is hit first |

> Enables **message replay** — re-read history by resetting offset.

---

### Q25. Log Compaction vs Retention

| | Time/Size Retention | Log Compaction |
|---|---|---|
| **Deletes based on** | Age or size | Duplicate keys |
| **Keeps** | Last N days of all messages | Latest value per key |
| **Use case** | Event logs, audit trails | Current state (changelog) |
| **Analogy** | Rolling log file | Key-value store |

> Log compaction ideal for **event sourcing / CDC** — you care about latest state per entity.

---

## 🔒 Section 7: Reliability & Guarantees

### Q26. How Does Kafka Achieve Fault Tolerance?

| Mechanism | Purpose |
|---|---|
| **Replication** | N copies of every partition across brokers |
| **Leader election** | Auto-failover on broker death |
| **ISR tracking** | Only caught-up replicas can become leader |
| **Durable storage** | Messages written to disk (not just memory) |
| **Producer retries + idempotence** | No loss on transient failures |
| **Consumer offset management** | Resume from last commit after restart |

> A single broker failure is **transparent** with proper configuration.

---

### Q27. How Does Partitioning Improve Scalability?

Partitioning = Kafka's **horizontal scaling** mechanism.

- **Write parallelism** — multiple producers → different partitions simultaneously
- **Read parallelism** — each partition → one consumer thread (per group)
- **Distribution** — partitions spread across brokers, no single bottleneck

```
Effective throughput ≈ Single-partition throughput × Number of partitions

Example: 12 partitions × 50 MB/s = ~600 MB/s aggregate
```

---

### Q28. What is KafkaTemplate? (Spring Boot)

Spring Kafka's high-level producer abstraction — wraps native `KafkaProducer`, integrates with Spring transactions.

```java
@Autowired
private KafkaTemplate<String, OrderEvent> kafkaTemplate;

public void publishOrder(Order order) {
    kafkaTemplate.send("orders", order.getId(), new OrderEvent(order))
        .whenComplete((result, ex) -> {
            if (ex != null) log.error("Failed to send", ex);
            else log.info("Sent to partition {}", result.getRecordMetadata().partition());
        });
}
```

---

### Q29. What is @KafkaListener? (Spring Boot)

Consumer-side annotation — registers a method as a Kafka message handler.

```java
@KafkaListener(
    topics = "orders",
    groupId = "order-service",
    containerFactory = "kafkaListenerContainerFactory")
public void handleOrder(ConsumerRecord<String, OrderEvent> record) {
    log.info("Processing order {} from partition {}", record.key(), record.partition());
    orderService.process(record.value());
}
```

Supports: batch listening, manual offset ack, error handling via container factory.

---

### Q30. How Do You Handle Consumer Exceptions in Spring Boot?

```java
@Bean
public ConcurrentKafkaListenerContainerFactory<String, Object> factory(
        ConsumerFactory<String, Object> cf,
        KafkaTemplate<String, Object> template) {
    var factory = new ConcurrentKafkaListenerContainerFactory<String, Object>();
    factory.setConsumerFactory(cf);

    var recoverer = new DeadLetterPublishingRecoverer(template);
    var backoff = new ExponentialBackOffWithMaxRetries(3);
    backoff.setInitialInterval(500L);
    backoff.setMultiplier(2.0);

    factory.setCommonErrorHandler(new DefaultErrorHandler(recoverer, backoff));
    return factory;
}
```

**Key decisions:**

| Error Type | Action |
|---|---|
| **Retriable** (network, DB timeout) | Retry with backoff → DLQ |
| **Non-retriable** (deserialization, validation) | Straight to DLQ — don't retry |
| **All** | Include exception metadata in DLQ headers |

---

### Q31. What is Exactly Once Semantics (EOS)?

Guarantees each message is processed **exactly once** — no duplicates, no losses.

**Three components:**

| Component | Role |
|---|---|
| Idempotent Producer | Broker-level dedup |
| Kafka Transactions | Atomic multi-partition writes |
| Atomic read-process-write | Consumer offset + output committed together |

```java
producer.initTransactions();
producer.beginTransaction();
producer.send(new ProducerRecord<>("output-topic", result));
producer.sendOffsetsToTransaction(offsets, consumerGroupMetadata);
producer.commitTransaction();
```

> ⚠️ EOS adds ~10–20% latency. Use only for **financial systems, billing**.

---

### Q32. At Most Once vs At Least Once vs Exactly Once

| Semantic | How | Risk | Use Case |
|---|---|---|---|
| **At Most Once** | Commit offset BEFORE processing | Message loss on crash | Metrics, telemetry |
| **At Least Once** | Commit offset AFTER processing | Duplicates possible | Most business events (with idempotent consumer) |
| **Exactly Once** | Transactional API | Performance cost | Payments, inventory, billing |

> 🎯 **90% of systems** use At Least Once + idempotent consumers — simpler and fast enough.

---

## 🌊 Section 8: Kafka Streams

### Q33. What is Kafka Streams?

A **client-side Java library** for stream processing — **no separate cluster needed**.

```java
StreamsBuilder builder = new StreamsBuilder();
builder.stream("orders")
    .filter((key, order) -> order.getAmount() > 1000)
    .to("high-value-orders");
```

**Features:** stateful operations, windowing, joins, aggregations, fault-tolerant state stores (RocksDB + Kafka changelog).

---

### Q34. Kafka Streams vs Spark Streaming

| | Kafka Streams | Spark Streaming |
|---|---|---|
| **Processing** | Record-by-record (true streaming) | Micro-batch |
| **Deployment** | Embedded in your app | Separate cluster |
| **Latency** | Milliseconds | Seconds |
| **Complexity** | Low (just a library) | High (cluster management) |
| **State** | Local RocksDB + Kafka | Spark RDD/DataFrame |
| **Best for** | Per-service lightweight processing | Heavy analytics, ML pipelines |

> Choose Kafka Streams when you want stream processing **without cluster overhead**.

---

## 🚨 Section 9: Production Scenarios

### Q35. Common Production Issues

| Issue | Root Cause | Fix |
|---|---|---|
| **High consumer lag** | Slow processing, under-partitioned | Add consumers, optimize code |
| **Frequent rebalances** | Short `session.timeout.ms`, slow processing | Tune timeouts, static membership |
| **`NotEnoughReplicasException`** | ISR < `min.insync.replicas` | Fix unhealthy brokers |
| **Broker OOM** | Retention too high, heap misconfigured | Tune retention, increase memory |
| **Deserialization errors** | Schema drift (producer vs consumer) | Schema Registry (Avro/Protobuf) |
| **Uneven partition load** | Poor key → hot partition | Redistribute keys, custom partitioner |

---

### Q36. How Do You Monitor Kafka in Production?

**Essential metrics:**

| Layer | Key Metrics |
|---|---|
| **Consumer** | `records-lag-max`, `records-consumed-rate`, `commit-rate` |
| **Producer** | `record-error-rate`, `request-latency-avg` |
| **Broker** | `UnderReplicatedPartitions` (must be 0), `ISR shrink/expand`, `BytesIn/BytesOut`, `ActiveControllerCount` (must be 1) |

**Stack:** JMX → Prometheus JMX Exporter → Grafana

**Non-negotiable alerts:**

| Alert | Threshold |
|---|---|
| `UnderReplicatedPartitions > 0` | Immediate |
| Consumer lag > threshold | N minutes |
| `ActiveControllerCount != 1` | Immediate |

---

### Q37. What Happens If Partition Count is Increased?

Increasing partitions is **one-way & irreversible**.

| What changes | What stays |
|---|---|
| New messages spread across more partitions | Historical messages stay in old partitions |
| Message ordering by key **breaks** (same key → different partition) | |
| Consumers rebalance | |

> **Best practice:** Design partition count upfront. If scaling needed → create new topic with correct count + migrate.

---

### Q38. Can Kafka Guarantee Cross-Partition Ordering?

**No.** Ordering is only within a single partition.

**Options for global ordering:**

| Approach | Trade-off |
|---|---|
| Single partition | No parallelism / poor throughput |
| App-level ordering (sequence # + reorder buffer) | Added complexity |
| Rethink design | True global ordering needs are rare; per-entity usually suffices |

---

### Q39. What is the Ideal Partition Strategy?

| Guideline | Detail |
|---|---|
| **Partition count** | `max(throughput / per-partition-throughput, consumer count)`. Start with 3× broker count. |
| **Key selection** | High-cardinality keys (NOT booleans or low-cardinality enums) |
| **Replication factor** | Minimum 3 in production |
| **Over-partition slightly** | Easier to scale consumers; **can't reduce later** |
| **Don't overdo it** | 10,000+ partitions/broker → GC pressure (file handles + memory) |

---

### Q40. How Does Kafka Work Internally? (End-to-End)

```
PRODUCER:
  → Serializes message
  → Determines partition (key hash / round-robin / custom)
  → Batches in RecordAccumulator
  → Sender thread flushes to Leader Broker

BROKER (Leader):
  → Writes to partition log (segment files on disk)
  → Follower brokers pull & replicate
  → Returns ack (based on acks config)

CONSUMER:
  → Polls broker (fetch request with offset)
  → Broker returns batch of records
  → Consumer processes ← May reorder across partitions!
  → Commits offset (auto or manual)
```

**Storage internals:**
- Each partition = series of **segment files** (1 GB default)
- Messages appended **sequentially** → **O(1) write**
- **Zero-copy** transfer (`sendfile` syscall) → disk → network buffer directly
- **Index files** map offsets → file positions → **O(log n)** random access

> Sequential I/O design = **millions of msgs/sec on commodity hardware**.

---

## 🎯 Interview Prep Summary

| Category | Must-Know |
|---|---|
| **Internals** | ISR, leader election, segment files, zero-copy |
| **Reliability** | acks settings, idempotent producer, EOS transactions |
| **Failure Handling** | DLQ, retry patterns, rebalance mitigation |
| **Spring Boot** | KafkaTemplate, @KafkaListener, DefaultErrorHandler |
| **Production** | Monitoring metrics, lag debugging, partition strategy |
| **Scaling** | Partition design, consumer concurrency, throughput math |

> **Winning formula:** "We had X problem in production. I traced it to Y root cause and fixed it by Z." — Production stories > memorized definitions.
