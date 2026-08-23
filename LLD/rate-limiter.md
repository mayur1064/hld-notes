# Rate Limiter — In-Memory API Rate Limiter (LLD Revision Notes)

> Source: https://www.hellointerview.com/learn/low-level-design/problem-breakdowns/rate-limiter  
> Author: Evan King | Published: Dec 17, 2025  
> Difficulty: **Hard**

---

## 1. Problem Statement

Build an **in-memory rate limiter** for an API gateway. The system receives configuration at startup that defines rate-limiting rules per endpoint. Each endpoint can use a different algorithm. When a request arrives with a `clientId` and `endpoint`, the rate limiter checks if that client has exceeded their quota and returns a structured result.

**Example input config for one endpoint:**
```json
{
  "endpoint": "/search",
  "algorithm": "TokenBucket",
  "algoConfig": {
    "capacity": 1000,
    "refillRatePerSecond": 10
  }
}
```
This allows bursts up to 1000 requests, refilling at 10 req/s.

---

## 2. Clarifying Questions & Decisions

| Question | Answer | Design Impact |
|---|---|---|
| Different parameter sets for different algorithms? | Yes — `algoConfig` always exists but internals vary | Heterogeneous config; use polymorphism per algorithm |
| What info comes with each request? | `clientId: string` + `endpoint: string` | Minimal input — simple method signature |
| What does the check return? | `(allowed, remaining, retryAfterMs)` | Need a structured result object, not just boolean |
| Missing endpoint config? | Fall back to a **default** config | Don't reject — use sensible defaults |
| Concurrency / thread safety? | Skip initially; revisit if time permits | Start single-threaded, discuss `synchronized`/`ConcurrentHashMap` later |
| Distributed or single-process? | **Single process, in-memory** | Huge simplification — no Redis, no network coordination |
| Dynamic config updates? | **Loaded once at startup** | No hot-reload needed |

---

## 3. Final Requirements

### In Scope
1. Configuration provided at startup (loaded once)
2. System receives requests with `(clientId: string, endpoint: string)`
3. Each endpoint config specifies:
   - **Algorithm** (e.g., `"TokenBucket"`, `"SlidingWindowLog"`, `"FixedWindow"`)
   - **Algorithm-specific parameters** (e.g., `capacity`, `refillRatePerSecond`)
4. Enforce rate limits by checking `clientId` against the endpoint's config
5. Return structured result: `{ allowed: boolean, remaining: int, retryAfterMs: long | null }`
6. If endpoint has no configuration → use a **default limit**

### Out of Scope
- Distributed rate limiting (Redis, coordination across nodes)
- Dynamic configuration updates / hot-reload
- Metrics and monitoring
- Config validation beyond basic checks

---

## 4. Core Entities

```
EndpointConfig
  - endpoint: String
  - algorithm: String
  - algoConfig: Map<String, Object>   // heterogeneous per algorithm

RateLimitResult
  - allowed: boolean
  - remaining: int
  - retryAfterMs: Long | null         // null when allowed=true

ClientState (per-client, per-endpoint tracking)
  - tokens / windowStart / requestLog  // varies by algorithm
  - lastAccessTime: long
```

**Key design insight:** The nouns "client", "endpoint", "configuration", and "result" all appear in the requirements. But `ClientState` is an *internal* entity — it emerges when you ask "what state does each algorithm need to track per client?"

---

## 5. Class Design

### Interface: `Limiter`

```java
public interface Limiter {
    /**
     * Check if a request from the given clientId should be allowed.
     * Returns a structured result with allow/deny, remaining quota, and retry hint.
     */
    RateLimitResult allowRequest(String clientId);
}
```

This is the **Strategy interface**. Every rate-limiting algorithm implements this.

### Class: `RateLimitResult`

```java
public class RateLimitResult {
    private final boolean allowed;
    private final int remaining;
    private final Long retryAfterMs;   // null if allowed

    // Constructor + getters

    public static RateLimitResult allowed(int remaining) {
        return new RateLimitResult(true, remaining, null);
    }

    public static RateLimitResult denied(int remaining, long retryAfterMs) {
        return new RateLimitResult(false, remaining, retryAfterMs);
    }
}
```

**Static factory methods** make the calling code more readable than `new RateLimitResult(true, ...)`.

### Class: `LimiterFactory`

```java
public class LimiterFactory {
    public static Limiter createLimiter(EndpointConfig config) {
        return switch (config.getAlgorithm()) {
            case "TokenBucket" -> new TokenBucketLimiter(config.getAlgoConfig());
            case "FixedWindow"  -> new FixedWindowLimiter(config.getAlgoConfig());
            case "SlidingWindowLog" -> new SlidingWindowLogLimiter(config.getAlgoConfig());
            default -> throw new IllegalArgumentException("Unknown algorithm: " + config.getAlgorithm());
        };
    }
}
```

**Pattern:** Factory + Strategy. The factory decouples config parsing from algorithm construction. Adding a new algorithm means adding one `case` branch and one new `Limiter` implementation.

### Class: `RateLimiter` (Orchestrator)

```java
public class RateLimiter {
    // endpoint -> Limiter instance (one per endpoint config)
    private final Map<String, Limiter> endpointLimiters;
    private final Limiter defaultLimiter;

    public RateLimiter(Map<String, EndpointConfig> configs) {
        this.endpointLimiters = new HashMap<>();
        for (var entry : configs.entrySet()) {
            endpointLimiters.put(entry.getKey(), LimiterFactory.createLimiter(entry.getValue()));
        }
        this.defaultLimiter = LimiterFactory.createLimiter(getDefaultConfig());
    }

    public RateLimitResult allowRequest(String clientId, String endpoint) {
        Limiter limiter = endpointLimiters.getOrDefault(endpoint, defaultLimiter);
        return limiter.allowRequest(clientId);
    }
}
```

**Key design points:**
- `RateLimiter` is the **orchestrator** — it owns the mapping of endpoint → limiter
- One `Limiter` instance per endpoint (not per client), because the *algorithm* is per-endpoint
- Each `Limiter` internally maintains per-client state (`Map<String, ClientState>`)
- Default limiter handles unknown endpoints gracefully

### UML-ish Summary

```
┌─────────────────────┐
│    RateLimiter       │  (orchestrator)
│  - endpointLimiters  │
│  - defaultLimiter    │
│  + allowRequest()    │
└─────────┬───────────┘
          │ uses
          ▼
┌─────────────────────┐
│   <<interface>>      │
│      Limiter         │  (strategy)
│  + allowRequest()    │
└─────────┬───────────┘
          │ implements
    ┌─────┼─────┬──────────────┐
    ▼     ▼     ▼              ▼
┌──────┐ ┌────┐ ┌───────────┐ ┌─────────┐
│Token │ │Fixed│ │Sliding    │ │Sliding  │
│Bucket│ │Win..│ │WindowLog  │ │Window   │
│Limiter│      │ │Limiter    │ │Counter  │
└──────┘ └────┘ └───────────┘ └─────────┘

┌─────────────────────┐
│  RateLimitResult    │  (value object)
│  + allowed: boolean │
│  + remaining: int   │
│  + retryAfterMs: Long│
└─────────────────────┘
```

---

## 6. Implementation — Token Bucket Algorithm

The **Token Bucket** is the most common algorithm asked in LLD interviews. Here's how it works:

### Concept
- A bucket holds up to `capacity` tokens
- Tokens are refilled at `refillRatePerSecond` tokens/second
- Each request consumes **1 token**
- If a token is available → allowed; if bucket empty → denied
- This allows **bursts** (up to capacity) while enforcing a **sustained rate**

### Key State Per Client

```java
class ClientBucketState {
    double tokens;         // current token count
    long lastRefillTimeMs; // last time we refilled
}
```

### Core Algorithm

```java
public class TokenBucketLimiter implements Limiter {
    private final int capacity;
    private final double refillRatePerSecond;
    private final Map<String, ClientBucketState> clientStates;

    public TokenBucketLimiter(Map<String, Object> algoConfig) {
        this.capacity = (int) algoConfig.get("capacity");
        this.refillRatePerSecond = (double) algoConfig.get("refillRatePerSecond");
        this.clientStates = new HashMap<>();
    }

    @Override
    public RateLimitResult allowRequest(String clientId) {
        long now = System.currentTimeMillis();
        ClientBucketState state = clientStates.computeIfAbsent(clientId,
            k -> new ClientBucketState(capacity, now));  // start full

        // 1. Refill tokens based on elapsed time
        long elapsedMs = now - state.lastRefillTimeMs;
        double tokensToAdd = (elapsedMs / 1000.0) * refillRatePerSecond;
        state.tokens = Math.min(capacity, state.tokens + tokensToAdd);
        state.lastRefillTimeMs = now;

        // 2. Check if a token is available
        if (state.tokens >= 1.0) {
            state.tokens -= 1.0;
            return RateLimitResult.allowed((int) state.tokens);
        } else {
            // Time until next token: tokens needed / refill rate
            double tokensNeeded = 1.0 - state.tokens;
            long retryAfterMs = (long) ((tokensNeeded / refillRatePerSecond) * 1000);
            return RateLimitResult.denied((int) state.tokens, retryAfterMs);
        }
    }
}
```

### Edge Cases Handled
- **First request from a client:** Bucket starts full (`tokens = capacity`), timestamp = now
- **Long idle period:** `Math.min(capacity, ...)` prevents overfilling beyond capacity
- **Fractional tokens:** Using `double` for smooth refill; only whole tokens consumed
- **Retry calculation:** `tokensNeeded / refillRate * 1000` gives ms until next token available

---

## 7. Other Common Algorithms (Brief)

| Algorithm | How It Works | Best For |
|---|---|---|
| **Fixed Window** | Count requests in fixed time buckets (e.g., 1-min windows). Reset counter at window boundary. | Simple, but allows **boundary bursts** (2x limit at window edges) |
| **Sliding Window Log** | Store timestamp of every request. On each check, evict timestamps older than the window. Count remaining. | Precise, but **memory-heavy** (stores all timestamps) |
| **Sliding Window Counter** | Hybrid: use previous + current window counters, weighted by overlap %. `count = prevCount * (1 - overlap%) + currCount` | Good precision with **constant memory** |
| **Token Bucket** | Refill tokens at steady rate; bucket has max capacity. Each request consumes 1 token. | Allows **bursts**, smooth rate limiting |
| **Leaky Bucket** | Requests enter a queue (bucket); processed at a fixed rate. Overflow = rejected. | **Constant outflow rate**, no bursts |

---

## 8. Extensibility — Common Follow-Up Questions

### 1. "How would you add a new rate limiting algorithm?"

> **Answer:** Create a new class implementing `Limiter` and add a `case` branch in `LimiterFactory`. The `RateLimiter` orchestrator doesn't change at all — this is the **Open/Closed Principle** in action. The Strategy pattern makes extension trivial.

### 2. "How would you handle dynamic configuration updates?"

> **Answer:** Add a `updateConfig(String endpoint, EndpointConfig newConfig)` method to `RateLimiter`. It creates a new `Limiter` via the factory and replaces the old one atomically. Caveat: switching algorithms means old per-client state is lost (acceptable tradeoff). For thread safety, use `volatile` or `AtomicReference` on the limiter reference.

### 3. "How would you handle thread safety for concurrent requests?"

> **Answer:** Three approaches, escalating in sophistication:
> - **Simple:** `synchronized` on the `allowRequest` method — correct but bottlenecked
> - **Better:** `ConcurrentHashMap` for `clientStates` + `synchronized` block only on the individual `ClientBucketState` — finer grained
> - **Best:** Use atomic operations (e.g., `AtomicLong` for token count with CAS loops) — lock-free, but more complex to get right

### 4. "How would you handle memory growth from tracking many clients?"

> **Answer:**
> - **TTL-based eviction:** Periodically (or on each request) scan and remove client states that haven't been accessed in N minutes
> - **LRU eviction:** Cap the map size; evict least-recently-used entries
> - **Scheduled cleanup:** A background thread runs every few minutes to purge stale entries
> - Tradeoff: evicting a client's state means they get a "fresh" bucket on next request (could be exploited)

---

## 9. What is Expected at Each Level

| Level | Expectations |
|---|---|
| **Junior (L3/L4)** | Get the Token Bucket algorithm working. Handle basic edge cases (first request, refill calculation). Basic class structure. |
| **Mid-level (L4/L5)** | Clean Strategy pattern with `Limiter` interface + factory. Handle multiple algorithms. Discuss thread safety tradeoffs. Good `RateLimitResult` design. |
| **Senior (L5/L6)** | All of mid-level, plus: discuss memory eviction strategies, dynamic config updates, tradeoffs between algorithms, clean separation of concerns, and proactively mention extensibility before being asked. |

---

## 10. Key Takeaways

1. **Strategy + Factory** is the go-to pattern for any problem with interchangeable algorithms (rate limiters, payment gateways, notification channels, etc.)
2. **Start single-threaded.** Interviewers often say "don't worry about concurrency" to see if you can build a clean foundation first. Circle back to it in extensibility.
3. **Value objects > primitives.** `RateLimitResult` with static factory methods (`allowed()`, `denied()`) is much more readable than returning `boolean` or `int`.
4. **Token Bucket is the most-likely algorithm** for LLD rate limiter questions — know the refill formula: `tokens = min(capacity, tokens + elapsed * rate)`
5. **The orchestrator (`RateLimiter`) should be thin.** All algorithm-specific logic lives in the `Limiter` implementations. The orchestrator just routes.
6. **Always discuss memory** in extensibility — tracking per-client state grows unboundedly. TTL eviction is the simplest answer.
7. **Default fallback** for missing config is a key requirement — don't crash, don't reject; use sensible defaults.

---

## 11. Quick Recall — Token Bucket Formula

```
tokens = min(capacity, tokens + (now - lastRefillMs) / 1000.0 * refillRatePerSecond)

if tokens >= 1:
    tokens -= 1 → ALLOWED, remaining = (int) tokens
else:
    retryAfterMs = ((1 - tokens) / refillRatePerSecond) * 1000 → DENIED
```
