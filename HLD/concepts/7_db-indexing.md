# Database Indexing — Revision Notes

> Source: https://www.hellointerview.com/learn/system-design/core-concepts/db-indexing

---

## Why Indexes?

- Without an index, a DB must do a **full table scan** — checking every row one by one. On millions of rows, this is painfully slow.
- Indexes maintain **separate data structures** optimised for searching — pointing directly to the rows you need.
- Like using a book's table of contents vs. flipping through every page.

---

## How Indexes Work Under the Hood

### Physical Storage
- Table data lives on disk as a **heap file** — rows written in no particular order.
- A query without an index must load every **disk page** into RAM to check it. Millions of pages = millions of disk reads.
- Indexes provide a structured path → only the relevant pages are read.
- Even on SSDs, **random access is slower than sequential access** — indexes reduce random I/O.

### Cost of Indexes
- Every index uses **additional disk space** (sometimes nearly as much as the data itself).
- **Write overhead:** on every INSERT/UPDATE/DELETE, all indexes on that table must be updated → multiple disk writes per operation.
- **When indexes hurt more than help:**
  - Write-heavy, read-light tables (e.g. logging/event tables).
  - Very small tables (a few hundred rows) — sequential scan is faster than traversing the index structure.
- Avoid creating unnecessary indexes; monitor index usage regularly.

---

## Types of Indexes

### 1. B-Tree Indexes ⭐ Default choice

**Structure:**
- A self-balancing tree where each node holds an ordered array of keys + pointers.
- Nodes can have **hundreds of children** (not just 2 like binary trees) , either points to child node or Page.
- Every node is sized to fit in a single **disk page (~8 KB)** — maximises I/O efficiency 
- Makes tree Very wide and shallow , as lot of keys can fit in 8KB.

**Rules:**
- Node with `k` keys has exactly `k+1` children.
- Keys within a node are kept in sorted order.

**Why B-Trees are the default:**
1. Can Handle **equality** (`email = 'x'`) **range queries** (`age > 25`) and **order by** efficiently as keys are sorted
2. **Self-balancing** → predictable performance as data grows.

**Real-world usage:**
- **PostgreSQL:** automatically creates B-tree indexes for primary keys and UNIQUE constraints.
- **MongoDB:** uses B+ trees (data stored only in leaf nodes) for all indexes.
- **DynamoDB:** uses an LSM-style engine internally, but uses Btree for sort-keys within partitions.

B-Tree stores data in both internal and leaf nodes, whereas B+ Tree stores data only in leaf nodes and links all leaves together, making range queries and disk-based indexing more efficient.

Example

Suppose we store:

10, 20, 30, 40, 50

B-Tree
        [30]
       /    \
 [10,20]  [40,50]

Data can be found in both root and leaf nodes.

B+ Tree
        [30]
       /    \
   [10,20] [30,40,50]

Leaf nodes contain all records and are linked:

[10,20] <--> [30,40,50]
Why B+ Trees are Preferred in Databases
Faster range searches
Sequential access is easy using linked leaf nodes.
Example: find all records between 1000 and 2000.
Higher fan-out
Internal nodes store only keys.
More keys fit in a disk page.
Fewer disk I/O operations.
Uniform search path
Every search reaches a leaf.
Predictable performance.

---

### 2. LSM Trees (Log-Structured Merge Trees)

**Problem they solve:** B-trees are write-amplified — every write updates the tree in place, touching multiple pages. LSM trees are optimised for **extremely high write throughput** (e.g. time-series metrics, event ingestion).

**How LSM Trees work:**
1. Writes go to an in-memory buffer called a **MemTable** (sorted, fast).
2. When MemTable fills up, it's flushed to disk as an immutable sorted file called an **SSTable**.
3. Reads must check the MemTable + potentially many SSTables → slower reads.
4. A background **compaction** process periodically merges SSTables, removes deleted/outdated entries, and reduces read amplification.

**Write path:** Memory → WAL - Write ahead Log(crash safety) → MemTable → SSTable

**Read trade-off:** Reads must check multiple SSTables. **Bloom filters** are used to skip SSTables that definitely don't contain the key.

**Real-world usage:**
- **Cassandra**
- DynamoDB's underlying engine is LSM-style.
- Best for **append-heavy workloads**: logging, metrics, time-series, event sourcing.

---

### 3. Hash Indexes

**How they work:**
- Maintain a **hash map**: `hash(key)` → pointer to row location on disk.
- O(1) exact-match lookups — faster than B-tree for pure equality queries.

**Limitations:**
- **No range queries and order queries. Only Equality** — hashing destroys sort order. 
- **No prefix matching** — `LIKE 'foo%'` won't work.

**When to choose:**
- Only need **exact equality lookups**: `WHERE id = 123` or `WHERE session_token = 'abc'`.
- Examples: session stores, In Memory stores - Redis
- PostgreSQL supports hash indexes explicitly; many KV stores use them internally.

---

### 4. Geospatial Indexes

**The challenge:** Latitude/longitude data is 2D — a B-tree only sorts on one dimension.

#### Geohash
- Encodes a (lat, lon) pair into a **single string** by interleaving bits of latitude and longitude.
- Nearby locations share a common **prefix** — prefix search finds nearby points.
- Number of the box -> Base 32 -> Store in BTree for fast prefix search 
- Simple and widely used (Redis GEOSEARCH, PostGIS).
- **Limitation:** Edge cases at grid boundaries — two points very close can have very different geohashes.
![alt text](image-5.png)

#### Quadtree
- Recursively divides 2D space into four quadrants.
- Each node splits when it has too many points.
- For proximity searches, Navigate down the tree to find the target quadrant, check neighboring quadrants at the same level, and adjust the search radius by moving up or down tree levels as needed.
- Efficient for **non-uniform data distributions** (cities are dense; oceans are sparse).
- Used in map/location systems; cells resize dynamically.

![alt text](image-6.png)

**When to use geospatial indexes:** Any time a query involves "find X near location Y" or "find everything within this bounding box/radius" — Uber, Yelp, delivery apps.

---

### 5. Inverted Indexes

**Use case:** Full-text search — find all documents containing a word.

**How they work:**
- A map from **term → list of document IDs** (the posting list).
- `{ "coffee": [doc3, doc7, doc12], "shop": [doc3, doc9] }`
- To search "coffee shop": intersect the two posting lists → [doc3].

**Optimisations:**
- Posting lists store **term frequency** and **position** for ranking (TF-IDF, BM25).
- Compressed and sorted for fast intersection.

**Real-world usage:**
- **Elasticsearch / OpenSearch** — built entirely around inverted indexes.
- **PostgreSQL** — `GIN` (Generalised Inverted Index) for full-text search.
- Any feature requiring "search by keyword" in a system design.

---

## Index Optimisation Patterns

### Composite Indexes

A single index on **multiple columns**: `(last_name, first_name, age)`

**The order matters — left-prefix rule:**
- The index can be used for queries on `(last_name)`, `(last_name, first_name)`, or `(last_name, first_name, age)`.
- It **cannot** be used for queries on `first_name` alone or `age` alone.
- Put the **most selective / most commonly filtered column first**.
- Range condition columns should go **last** — a range on a middle column stops the index from being used for subsequent columns.

```sql
-- Good composite index for: WHERE last_name = ? AND first_name = ?
CREATE INDEX idx_name ON users (last_name, first_name);

-- Query that can use the index:
SELECT * FROM users WHERE last_name = 'Smith' AND first_name = 'John';

-- Query that CANNOT use the index:
SELECT * FROM users WHERE first_name = 'John';
```

### Covering Indexes

An index that contains **all columns needed by a query** — the DB never touches the main table.

- The query is satisfied entirely from the index → eliminates a second disk read (the "table lookup").
- Called an **Index-Only Scan** in PostgreSQL.

```sql
-- Query: SELECT email, created_at FROM users WHERE last_name = 'Smith'
-- Covering index includes all needed columns:
CREATE INDEX idx_cover ON users (last_name, email, created_at);
```

**When to use:** High-frequency read queries where the index + a few extra columns cover the entire SELECT list.

---

## Quick Reference: Index Type Selection

| Need | Index Type |
|---|---|
| General purpose (ranges, equality, sort) | **B-Tree** ⭐ |
| Extreme write throughput (metrics, logs) | **LSM Tree** |
| Pure equality lookups only | **Hash** |
| "Near me" / location queries | **Geospatial** (Geohash / Quadtree / R-Tree) |
| Full-text keyword search | **Inverted Index** |

---
