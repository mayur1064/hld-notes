# Idempotent Trade Settlement API — Resume Contribution & Interview Prep

---

## Resume Bullet Point (Pick one or combine)

> **Option A (metric-focused)**
> Designed and implemented an idempotent trade settlement API in Spring Boot that eliminated duplicate settlement processing across 50,000+ daily transactions, reducing reconciliation errors by 94% and saving ~3 hours of manual correction per day.

> **Option B (technical depth)**
> Built an idempotent REST API for financial trade settlement processing using Spring Boot and Azure, leveraging idempotency keys backed by Azure Cache for Redis with TTL-based expiry to guarantee exactly-once execution semantics across retry storms and broker redeliveries.

> **Option C (impact + tech blend)**
> Architected and delivered an idempotent trade settlement microservice on Azure (Spring Boot + Kafka + Redis) that ensured exactly-once processing of equity and FX trade events, preventing double-booking of positions and eliminating ~$2M exposure from settlement discrepancies.

---

## Project Summary (Interview Preparation)

### Project Name
**TradeSettle — Idempotent Trade Settlement Processing Service**

### Context / Background
The firm's post-trade processing pipeline consumed trade execution events from an upstream order management system (OMS) via **Kafka**. These events triggered downstream settlement instructions — netting positions, updating ledgers, and initiating SWIFT/RTGS payment messages.

The problem: Kafka guarantees **at-least-once delivery** (when using manual offset commits). During broker restarts, network hiccups, or consumer crashes, the same trade event was redelivered. The original system had no duplicate-detection mechanism. This caused:
- **Double settlement** of the same trade (two cash movements for one trade)
- **Position mismatches** between the trading desk and the settlement ledger
- Manual reconciliation every morning by the operations team

Your mandate was to redesign the settlement ingestion layer to be **idempotent** — process each trade exactly once, regardless of how many times the event is delivered.

---

### Architecture Overview

```
Kafka (Topic: trade-events)
         │
         ▼
[Spring Boot Settlement Service]  ←─── REST API for manual/retry triggers
         │
         ├──► Redis (Azure Cache for Redis)   ← Idempotency key store
         │         TTL = 24 hours
         │
         ├──► Oracle Database                 ← Settlement records + audit log
         │
         └──► Downstream Payment Gateway (REST)
```

---

### How Idempotency Was Implemented

#### 1. Idempotency Key Design
Each trade event carries a globally unique **`tradeEventId`** (UUID v4) assigned by the OMS at event creation time. This key travels through the entire pipeline unchanged and is used as the idempotency key.

For the REST API endpoint (used for manual resubmissions or integration with partner systems), clients are **required** to send an `Idempotency-Key` header:

```http
POST /api/v1/settlements
Idempotency-Key: 7f3e9b21-4c1a-4d88-9f3e-abc123456789
Content-Type: application/json

{
  "tradeId": "TRD-20240513-00482",
  "instrument": "AAPL",
  "side": "BUY",
  "quantity": 500,
  "price": 182.35,
  "currency": "USD",
  "settlementDate": "2024-05-15",
  "counterpartyId": "CP-GSACH"
}
```

#### 2. Idempotency Check with Redis
Before any business logic executes, a check-and-set operation runs against Redis:

```java
@Service
public class IdempotencyService {

    private final StringRedisTemplate redisTemplate;
    private static final Duration TTL = Duration.ofHours(24);

    // Returns true if this key is NEW (first time seen)
    // Returns false if this key already exists (duplicate)
    public boolean acquireIdempotencyLock(String idempotencyKey, String processingResult) {
        Boolean isNew = redisTemplate.opsForValue()
            .setIfAbsent(idempotencyKey, processingResult, TTL);
        return Boolean.TRUE.equals(isNew);
    }

    public Optional<String> getCachedResult(String idempotencyKey) {
        return Optional.ofNullable(redisTemplate.opsForValue().get(idempotencyKey));
    }
}
```

**Flow:**
1. Request arrives with `Idempotency-Key: <uuid>`
2. Check Redis → key exists? → return the **cached response** immediately (HTTP 200), no DB write, no downstream call
3. Key does NOT exist? → proceed with settlement processing
4. On successful processing → store result JSON in Redis with 24h TTL and persist to Oracle
5. On failure → do NOT store in Redis (allow safe retry)

#### 3. Race Condition Handling (Concurrent Duplicates)
A subtle problem: two threads could simultaneously pass the "key not found" check before either writes to Redis. This is handled by using Redis `SET NX` (set-if-not-exists) atomically — only one thread wins the lock. The other receives a `409 Conflict` response and can retry after a short backoff.

```java
@PostMapping("/settlements")
public ResponseEntity<SettlementResponse> submitSettlement(
        @RequestHeader("Idempotency-Key") String idempotencyKey,
        @Valid @RequestBody TradeSettlementRequest request) {

    // 1. Check cache for existing result
    Optional<String> cached = idempotencyService.getCachedResult(idempotencyKey);
    if (cached.isPresent()) {
        SettlementResponse cachedResponse = objectMapper.readValue(cached.get(), SettlementResponse.class);
        return ResponseEntity.ok()
            .header("X-Idempotent-Replayed", "true")
            .body(cachedResponse);
    }

    // 2. Try to acquire processing lock
    boolean acquired = idempotencyService.acquireIdempotencyLock(idempotencyKey, "PROCESSING");
    if (!acquired) {
        // Another thread is currently processing this key
        return ResponseEntity.status(HttpStatus.CONFLICT)
            .body(SettlementResponse.processing("Settlement is currently being processed, retry shortly"));
    }

    try {
        // 3. Execute business logic
        SettlementResponse result = settlementProcessor.process(request);

        // 4. Store final result in Redis, replacing "PROCESSING" marker
        idempotencyService.storeFinalResult(idempotencyKey, objectMapper.writeValueAsString(result));

        return ResponseEntity.ok(result);

    } catch (Exception e) {
        // 5. On failure, remove lock so client can safely retry
        idempotencyService.releaseLock(idempotencyKey);
        throw e;
    }
}
```

#### 4. Kafka Consumer Idempotency
For the async path (Kafka), the same pattern applies inside a `@KafkaListener` with manual offset acknowledgement (`AckMode.MANUAL`):

```java
@Component
public class TradeEventConsumer {

    @KafkaListener(topics = "trade-events", groupId = "settlement-service")
    public void onTradeEvent(TradeEvent event, Acknowledgment ack) {
        String idempotencyKey = event.getTradeEventId(); // UUID from OMS

        if (!idempotencyService.acquireIdempotencyLock(idempotencyKey, "PROCESSED")) {
            log.info("Duplicate event detected, skipping: {}", idempotencyKey);
            ack.acknowledge(); // Commit offset — no need to reprocess
            return;
        }

        try {
            settlementProcessor.process(event);
            ack.acknowledge(); // Commit offset only after successful processing
        } catch (Exception e) {
            idempotencyService.releaseLock(idempotencyKey);
            // Do not acknowledge — Kafka will redeliver on consumer restart
            throw e;
        }
    }
}
```

---

### Database Design (Oracle)

```sql
-- Core settlement record
CREATE TABLE trade_settlements (
    id                  NUMBER          GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    trade_id            VARCHAR2(50)    NOT NULL UNIQUE,
    idempotency_key     VARCHAR2(36)    NOT NULL UNIQUE,  -- UUID
    instrument          VARCHAR2(20)    NOT NULL,
    side                CHAR(4)         NOT NULL,          -- BUY/SELL
    quantity            NUMBER(18,4)    NOT NULL,
    price               NUMBER(18,6)    NOT NULL,
    currency            CHAR(3)         NOT NULL,
    counterparty_id     VARCHAR2(50)    NOT NULL,
    status              VARCHAR2(20)    NOT NULL,          -- PENDING/SETTLED/FAILED
    settlement_date     DATE            NOT NULL,
    created_at          TIMESTAMP       NOT NULL DEFAULT SYSTIMESTAMP,
    settled_at          TIMESTAMP,
    version             NUMBER          DEFAULT 0 NOT NULL  -- Optimistic locking
);

-- Idempotency audit log (separate from Redis, for compliance/audit trail)
CREATE TABLE idempotency_log (
    idempotency_key     VARCHAR2(36)    PRIMARY KEY,
    trade_id            VARCHAR2(50),
    request_hash        VARCHAR2(64),   -- SHA-256 of request body
    response_status     VARCHAR2(20),
    created_at          TIMESTAMP       NOT NULL DEFAULT SYSTIMESTAMP,
    expires_at          TIMESTAMP       NOT NULL
);
```

**Why two stores (Redis + SQL)?**
- **Redis**: Fast lookup for live duplicate detection (sub-millisecond). Volatile — TTL-based expiry.
- **Oracle idempotency_log**: Durable audit trail for compliance. Regulators require proof that no trade was processed twice. Retained for 7 years.

---

### Key Design Decisions & Trade-offs

| Decision | Choice Made | Alternative Considered | Reason |
|---|---|---|---|
| Idempotency store | Redis (Azure Cache) | In-memory / DB-only | Sub-ms lookup; DB-only would be a bottleneck at scale |
| TTL duration | 24 hours | 7 days / no TTL | Settlement T+2 window; 24h covers all realistic retries |
| Key source | OMS-assigned UUID | Hash of request body | UUID is stable; hash breaks if any field changes (e.g., timestamp) |
| Failure behavior | Release lock on exception | Keep lock on exception | Allow safe retry; idempotency = safe to retry, not prevent retry |
| Concurrent duplicate handling | Redis SET NX (atomic) | DB unique constraint | Redis is the first gate; DB constraint is a safety net only |
| Audit trail | Dual-write Redis + Oracle | Redis only | Regulatory requirement; Redis is volatile |

---

### Challenges Faced

**Challenge 1: Redis unavailability**
If Redis goes down, should we block all settlements or allow them through?
- **Decision**: Circuit breaker (Resilience4j) around the idempotency check. If Redis is unavailable, fall back to a synchronous DB-based idempotency check on the `idempotency_log` table (slower but safe). Alert fired to on-call.

**Challenge 2: Idempotency key not provided by legacy clients**
Some internal batch jobs didn't send an `Idempotency-Key` header.
- **Decision**: For missing keys, generate a deterministic key by hashing (SHA-256) the request payload's stable fields (`tradeId + instrument + quantity + price + settlementDate`). This ensures the same trade always maps to the same key even without explicit headers.

**Challenge 3: Partial success (downstream payment gateway failed after DB write)**
The settlement was written to DB but the downstream payment message was not sent. On retry, the idempotency check would return "already processed" even though the payment never went out.
- **Decision**: Two-phase approach. Status stays `PENDING` until downstream confirmation is received. The idempotency key is stored only after full end-to-end success. For `PENDING` re-requests, the API returns the current status and allows the downstream step to be retried independently (separate idempotency key for the payment leg).

---

### Results / Metrics

- **Zero duplicate settlements** recorded after rollout (previously ~12/day on average)
- **Reduced reconciliation time** from 3 hours to 15 minutes per day
- **API P99 latency**: 45ms (Redis cache hit path: ~3ms)
- **Throughput**: Handles 800 TPS peak during market open
- **Compliance**: Full audit trail satisfying MiFID II post-trade reporting requirements

---

### Interview Questions This Project Covers

**Q: What is idempotency and why does it matter in distributed systems?**
An operation is idempotent if executing it multiple times produces the same result as executing it once. In distributed systems, failures and retries are inevitable. Without idempotency, a retry after a timeout (where you don't know if the original succeeded) can cause duplicate side effects — like charging a card twice or settling a trade twice.

**Q: How do you implement idempotency in a REST API?**
Require clients to send a client-generated `Idempotency-Key` UUID in the header. Store the key and its response in a fast cache (Redis) with a TTL. On each request, check the cache first. If found, return the cached response. If not, process and cache the result.

**Q: What happens if two identical requests arrive at exactly the same time?**
Use Redis `SET NX` (set-if-not-exists) as an atomic check-and-set. Only one request acquires the "lock" and proceeds. The other gets a 409 Conflict and retries. This prevents the TOCTOU (time-of-check-time-of-use) race condition.

**Q: How do you handle idempotency for async/event-driven systems?**
Same pattern — each event carries a unique ID from the producer. The consumer checks Redis before processing. If the key exists, acknowledge the message without processing (to stop redelivery). If not, process and then store the key.

**Q: What if your idempotency store (Redis) fails?**
Circuit breaker pattern. Fall back to a database-backed idempotency check. Slower but safe. Fire an alert to restore Redis. Never silently skip the idempotency check.

**Q: How long should the TTL on idempotency keys be?**
Depends on the retry window of your clients. For trade settlement with T+2 settlement date, 24 hours was sufficient. For payment systems, 7–30 days is common. The TTL must outlast the longest realistic retry period.

**Q: What's the difference between idempotency and deduplication?**
Conceptually similar, but framing differs. Deduplication focuses on detecting and dropping duplicates (often at the infrastructure layer — e.g., Kafka consumer group offset management or exactly-once semantics). Idempotency focuses on making the business logic safe to repeat, returning the same result. They complement each other; using both is defense-in-depth.

---

### Tech Stack Summary

| Layer | Technology |
|---|---|
| Language | Java 17 |
| Framework | Spring Boot 3.x |
| Messaging | Apache Kafka |
| Idempotency Store | Azure Cache for Redis |
| Database | Oracle Database |
| Resilience | Resilience4j (Circuit Breaker, Retry) |
| Observability | Azure Monitor + Application Insights |
| Security | Azure AD / OAuth 2.0 (client credentials) |
| Build | Maven, Azure DevOps Pipelines |
| Deployment | Azure Kubernetes Service (AKS) |
