# Online Auction System Design — Revision Notes

> **Source:** [Hello Interview — Design an Online Auction Platform Like eBay](https://www.hellointerview.com/learn/system-design/problem-breakdowns/online-auction)  
> **Author:** Evan King | Updated: Feb 15, 2026 | Difficulty: Medium  
> **Asked at:** Meta, Adobe, TikTok, Apexx Global  
> **Patterns:** Dealing with Contention, Real-time Updates

---

## 1. Problem Overview

🛍️ An online auction service lets users list items for sale while others compete by placing increasingly higher bids until the auction ends. The highest bidder wins.

---

## 2. Functional Requirements

### Core (In Scope)
| # | Requirement |
|---|-------------|
| 1 | Users can **post an item** for auction with starting price & end date |
| 2 | Users can **bid** on an item — accepted only if **higher than current highest bid** |
| 3 | Users can **view an auction** including the current highest bid |

### Below the Line (Out of Scope)
- Search, filter, sort items
- View auction bid history

---

## 3. Non-Functional Requirements

### Core
| # | Requirement |
|---|-------------|
| 1 | **Strong consistency** for bids — all users see the same highest bid |
| 2 | **Fault tolerant & durable** — no dropped bids |
| 3 | **Real-time display** of current highest bid |
| 4 | **Scale** to 10M concurrent auctions |

### Below the Line
- Observability/monitoring, security, CI/CD

> 💡 **Always ask the interviewer about expected scale early** — it informs architectural decisions.

---

## 4. Core Entities

| Entity | Description |
|--------|-------------|
| **Auction** | Starting price, end date, linked item |
| **Item** | Name, description, image |
| **Bid** | Amount, user, auction reference |
| **User** | Can create auctions or place bids |

> 💡 Item can be embedded in Auction or normalized. Key is to **explain your reasoning** (normalized = reusable items, independent updates, easier search/categories).

---

## 5. API Design

```
POST /auctions              → Auction & Item
Body: { item, startDate, endDate, startingPrice }

POST /auctions/:id/bids     → Bid
Body: { amount }

GET  /auctions/:id          → Auction & Item (incl. current highest bid)
```

---

## 6. High-Level Design

### Architecture Components
![alt text](image-1.png)

![alt text](image.png)

### Why Separate Bidding Service?
1. **Independent Scaling** — ~100× more bids than auction creations
2. **Isolation of Concerns** — complex bid logic (validation, race conditions, real-time)
3. **Performance Optimization** — optimize bidding for high-throughput writes, auctions for reads

---

## 7. Deep Dive 1: Strong Consistency for Bids 🔥

### The Race Condition Problem

```
Current highest bid: $10
User A bids $100 → reads $10 → writes $100 ✅
User B bids $20  → reads $10 (stale!) → writes $20 ✅ (SHOULD HAVE BEEN REJECTED)
```

**Result:** Both bids accepted. Two users think they're the highest bidder.

---

### ✅ Good Solution: Cache Max Bid Externally (Redis + Lua)

**Approach:** Store the max bid in Redis (single-threaded → natural serialization). Use a Lua script for atomic compare-and-set.

```lua
-- Atomic compare-and-set
local current_max = tonumber(redis.call('GET', auction_key) or '0')
local proposed = tonumber(ARGV[1])
if proposed > current_max then
    redis.call('SET', auction_key, proposed)
    return true
else
    return false
end
```

**Flow:** Read cache → Update cache (atomic) → Write bid to DB

**Why Redis MULTI/EXEC alone won't work:** Can't read a value and conditionally write based on it within the same transaction.

**Challenges:**
- **Cache-DB consistency:** No clean way to make Redis and RDBMS transactionally consistent (no 2PC).
- **Mitigation options:**
  1. Accept Redis as source of truth during auction; write to DB async
  2. Optimistic concurrency: update cache first → write DB → rollback cache on DB failure
  3. Write DB first → update cache → invalidate cache on failure

---

### 🏆 Great Solution: Cache Max Bid in Database (Optimistic Concurrency Control)

**Approach:** Store `max_bid` column directly on the Auction table. Use OCC to avoid locks entirely.

**Flow:**
1. Read auction row → get current `max_bid` (the "version")
2. Validate new bid > max_bid
3. Attempt update with version check:

```sql
UPDATE auctions
SET max_bid = :new_bid
WHERE id = :auction_id AND max_bid = :original_max_bid;
```

4. If 0 rows updated → conflict → **retry from step 1**
5. If 1 row updated → success → write bid record

**Why OCC works here:** Bid conflicts are **relatively rare** (most bids don't happen simultaneously on the same auction). The cost of occasional retries is minimal.

> 🔑 We lock **only 1 row** for a **short duration** — respects both locking principles.

---


## 8. Deep Dive 2: Fault Tolerance & Durability

**Problem:** Dropping a bid is catastrophic for platform trust.

**Solution:** Introduce a **durable message queue (Kafka)** — write bids to Kafka immediately.

### Why Kafka?

| Property | Benefit |
|----------|---------|
| **Durable Storage** | Bid persisted on disk even if Bid Service crashes |
| **Buffering** | Absorbs load spikes (e.g., final minutes of popular auction) |
| **Partitioning by auctionId** | All bids for same auction → same partition → ordered processing |

### Flow:
```
User → API Gateway → Kafka Producer → Kafka (persisted)
                                         ↓
                                   Bid Service (consumer, at own pace)
                                         ↓
                                   Database (if valid)
```

- Kafka acknowledges write → tell user "bid received"
- Bid Service failure → bid stays in Kafka → retry
- **Latency trade-off:** ~2-10ms added, worth it for durability

---

## 9. Deep Dive 3: Real-Time Bid Updates

### Why Polling Fails
- **Too slow** — hot auctions need sub-second updates
- **Inefficient** — DB hit every few seconds, max bid rarely changes

---

### ✅ Good Solution: Long Polling

**Approach:** Server holds connection open until max bid changes or timeout (30-60s).

```javascript
async function pollMaxBid(auctionId) {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 30000);
    try {
        const response = await fetch(`/api/auctions/${auctionId}/max-bid`, {
            signal: controller.signal
        });
        clearTimeout(timeoutId);
        if (response.ok) {
            const { maxBid } = await response.json();
            updateUI(maxBid);
        }
    } catch (error) { /* timeout or network error */ }
    pollMaxBid(auctionId); // Immediately restart
}
```

**Challenges:**
- Open connections consume server resources
- **Thundering herd** — all clients reconnect simultaneously after update
- Timeout-to-reconnect gap → small delay window
- Scaling requires coordination across servers (Redis/Kafka)

---

### 🏆 Great Solution: Server-Sent Events (SSE)

**Approach:** Unidirectional server→client push channel. Browser maintains one persistent connection.

**Client (trivial):**
```javascript
const eventSource = new EventSource(`/api/auctions/${auctionId}/bid-stream`);
eventSource.onmessage = (event) => {
    const { maxBid } = JSON.parse(event.data);
    updateUI(maxBid);
};
```

**Server:**
```typescript
class AuctionEventManager {
    private connections: Map<string, Set<Response>> = new Map();

    addConnection(auctionId: string, connection: Response) {
        if (!this.connections.has(auctionId))
            this.connections.set(auctionId, new Set());
        this.connections.get(auctionId).add(connection);
    }

    broadcastNewBid(auctionId: string, maxBid: number) {
        const connections = this.connections.get(auctionId);
        if (connections) {
            const event = `data: ${JSON.stringify({ maxBid })}\n\n`;
            connections.forEach(response => response.write(event));
        }
    }
}
```

> 💡 SSE vs WebSockets: SSE is lighter-weight, simpler, and sufficient for unidirectional updates. Use WebSockets only if bidirectional communication is needed.

**Challenge — Cross-Server Coordination:**  
Server A gets a bid, but users watching same auction are connected to Server B. Server A doesn't know about Server B's connections.

→ **Solved in Deep Dive 4 with Pub/Sub.**

---

## 10. Deep Dive 4: Scaling to 10M Concurrent Auctions

### Throughput Math
- 10M auctions × 100 bids / auction ÷ 7 days = **~1,400 bids/sec average**
- Peak: **~15,000 bids/sec** (10×)

### Component-by-Component Analysis

| Component | Scaling Strategy |
|-----------|-----------------|
| **Kafka** | Partition by `auctionId` → natural parallelism. Modest partitions handle 15K/sec. |
| **Bid Service** | Stateless → horizontal scaling + auto-scaling (CPU/memory based) |
| **Auction Service** | Stateless → horizontal scaling + auto-scaling |
| **Database** | **Shard by `auctionId`** — 15K writes/sec exceeds single Postgres. No scatter-gather issues since all reads/writes for one auction hit same shard. |
| **Storage** | ~25 TB/year (520M auctions × ~51KB each). Manageable with modern SSDs + hot replication. |
| **SSE (Pub/Sub)** | **Redis Pub/Sub or Kafka** to broadcast bids across all Bid Service instances. |

### Pub/Sub Flow for SSE at Scale:
```
Server A receives bid → Publishes to Pub/Sub
                          ↓
All Bid Service instances subscribed → receive message
                          ↓
If auction matches a connected client → push via SSE
```

---

## 13. Key Takeaways

1. **Don't store just `maxBidPrice`** — always maintain a full bids table for audit trails.
2. **Separate Bidding Service** from Auction Service — different scaling & consistency needs.
3. **The consistency problem** is the heart of this design. The "Great Solution" = **OCC with `max_bid` on the Auction row**, checked via `WHERE max_bid = :original_max_bid`.
4. **Kafka** solves durability + ordering + load buffering. Partition by `auctionId`.
5. **SSE + Pub/Sub** is the elegant real-time solution. SSE for client push, Pub/Sub for cross-server coordination.
6. **Shard by `auctionId`** — cleanly scopes all operations to a single shard.
7. **OCC > Pessimistic Locking** here because bid conflicts are rare, making retries cheap.
8. **Always ask about scale upfront** — 10M concurrent auctions drives the entire scaling discussion.

---

## Quick Reference: Solutions Progression

```
Consistency:
  Row Locking (❌) → Redis Cache + Lua (✅) → DB max_bid + OCC (🏆)

Real-time:
  Polling (❌) → Long Polling (✅) → SSE + Pub/Sub (🏆)

Durability:
  Direct DB write (❌) → Kafka Message Queue (🏆)

Scaling:
  Monolith (❌) → Shard by auctionId + Auto-scale + Pub/Sub (🏆)
```
