# System Design Interview — Delivery Framework

> **Source:** [HelloInterview — Delivery Framework](https://www.hellointerview.com/learn/system-design/in-a-hurry/delivery)
>
> A structured approach to delivering a working system design in 35–45 minutes. Built by FAANG managers & staff engineers.

---

## 🧭 Overall Structure

The #1 reason mid-level candidates fail: **not delivering a working system** (often labelled "time management"). The fix isn't working faster — it's focusing on the right things in the right order.

| Step | Time | Goal |
|------|------|------|
| Requirements | ~5 min | Clarify what to build |
| Core Entities | ~2 min | Define the data nouns |
| API / System Interface | ~5 min | Define the contract |
| *(Optional) Data Flow* | ~5 min | For data-processing systems |
| High-Level Design | ~10–15 min | Draw boxes & arrows, satisfy functional reqs |
| Deep Dives | ~10 min | Harden the design, satisfy non-functional reqs |

---

## 1. Requirements (~5 minutes)

### 1.1 Functional Requirements

*"Users/Clients should be able to..."* — Core features of the system.

- Discuss with the interviewer like a PM/client conversation.
- **Prioritize the top 3.** Long lists hurt you; FAANG interviewers evaluate focus.
- Examples (Twitter):
  - Users should be able to post tweets
  - Users should be able to follow other users
  - Users should be able to see tweets from users they follow

> ⚠️ **Keep requirements targeted.** You'll be judged on ability to focus on what matters.

### 1.2 Non-functional Requirements (NFRs)

*"The system should be..."* — System quality attributes. Pick the **top 3–5** most relevant.

**Checklist — FCC + SLEDS:**

| Letter | Meaning | Key Question |
|--------|---------|-------------|
| **F** | Fault Tolerance | Redundancy, failover, recovery? |
| **C** | CAP Theorem | Prioritize consistency or availability? |
| **C** | Compliance | Legal/regulatory requirements? (GDPR, etc.) |
| **S** | Scalability | Bursty traffic? Read vs write ratio? |
| **L** | Latency | Which parts need to be fast? (Quantify: `<200ms`) |
| **E** | Environment | Mobile? Low bandwidth? Battery constraints? |
| **D** | Durability | Is data loss acceptable? (Banking ❌ vs Social ✅) |
| **S** | Security | Data protection, access control, auth |

> 📝 **Popular mnemonics:** "SCALE-FDC", "Cats Eat Sweet Lemons, Drinking Sugar-Free Coffee", "Can Every System Last Despite Security Faults & Compliance?"

**Quantify where possible** — "low latency search < 500ms" beats "the system should be fast".

### 1.3 Capacity Estimation (Do only when necessary)

> 💡 **Skip upfront math** unless it *directly influences* your design. "It's a lot" adds no signal.

**Do estimation when:**
- It changes architectural choices (e.g., single min-heap vs. sharded TopK)
- Data size dictates partitioning strategy
- Read/write ratio drives caching decisions

---

## 2. Core Entities (~2 minutes)

Identify the **nouns/resources** central to your system. This is a *first draft* — iterate as you design.

- **Who are the actors?** Are they overlapping?
- **What nouns/resources satisfy the functional requirements?**

**Twitter example:** `User`, `Tweet`, `Follow`

> 🎯 **Name things well.** Some interviewers treat this as a proxy for naming skill (one of the hardest problems in CS).

---

## 3. API / System Interface (~5 minutes)

Define the contract between the system and its users. Maps to functional requirements.

### Protocol choice:

| Protocol | When to Use |
|----------|-------------|
| **REST** | Default choice. CRUD on resources with HTTP verbs. |
| **GraphQL** | Diverse clients with different data needs. |
| **gRPC/RPC** | Internal service-to-service, performance-critical. |
| **WebSockets/SSE** | Real-time features (design core REST API first). |

> 🎯 **Default to REST** unless you have a concrete reason otherwise.

### REST conventions:
- **Plural resource names:** `/v1/tweets`, `/v1/follows`
- **Current user from auth token**, never from request body or path
- Follow each endpoint through the design

**Twitter example:**
```
POST   /v1/tweets          { text: string }
GET    /v1/tweets/{id}     → Tweet
POST   /v1/follows         { followee_id: string }
GET    /v1/feed            → Tweet[]
```

---

## 4. [Optional] Data Flow (~5 minutes)

For **data-processing systems** only (e.g., web crawlers, ETL pipelines). Skip for CRUD-heavy designs.

Describe the sequence of actions the system performs on inputs → outputs.

**Web crawler example:**
1. Fetch seed URLs
2. Parse HTML
3. Extract URLs
4. Store data
5. Repeat

---

## 5. High-Level Design (~10–15 minutes)

Draw **boxes and arrows** representing components and their interactions.

### Strategy:
- **Go endpoint by endpoint** through your API, building up the design sequentially.
- When you hit the DB/persistence layer → **document relevant columns/fields** next to the DB visually (skip obvious ones like `name`, `email`).
- **Note complexity for later** — verbal callout + written note, then move on. Don't deep-dive yet.
- **Explain data flow** and state changes with each request.

### Key mindset:
> 🎯 **Primary goal: satisfy functional requirements first.** Layer complexity (caches, queues, sharding) in Deep Dives to meet NFRs.

> ⚠️ Don't over-engineer early. A simple working design beats a half-finished complex one.

---

## 6. Deep Dives (~10 minutes)

Now harden the design:

- ✅ Ensure it meets **all non-functional requirements**
- ✅ Address **edge cases**
- ✅ Identify and fix **bottlenecks**
- ✅ Respond to **interviewer probes**

### Seniority expectation:
| Level | Expectation |
|-------|-------------|
| **Junior/Mid** | Interviewer points out issues; you fix them |
| **Senior+** | You proactively identify issues and lead discussion |

### Common deep-dive topics:
- **Scaling:** Horizontal scaling, caching, DB sharding
- **Latency:** Fan-out-on-read vs. fan-out-on-write, CDNs, caching strategies
- **Reliability:** Replication, failover, leader election
- **Observability:** Metrics, monitoring, alerting (often overlooked!)

> 🗣️ **Balance proactivity with collaboration.** Don't talk over the interviewer — they have specific signals to collect.

---

## 🔑 Key Takeaways

1. **Follow the structure** — it keeps you from getting stuck and ensures you deliver a working system.
2. **Prioritize ruthlessly** — top 3 functional requirements, top 3–5 NFRs.
3. **Simple first, complex later** — satisfy functional reqs in HLD, then harden in Deep Dives.
4. **Quantify NFRs** — "feeds < 200ms" beats "low latency."
5. **One endpoint at a time** — build your HLD sequentially through the API.
6. **Name things well** — entity naming matters.
7. **Don't skip observability** — metrics & monitoring belong in deep dives.
8. **If the interviewer steers you into a deep dive early** — follow their lead. Answer their questions thoroughly, then return to complete the HLD. Convincing them you can design is more important than finishing the diagram.

---

## 📋 Quick Reference: NFR Mnemonics

| Mnemonic | Breakdown |
|----------|-----------|
| **FCC + SLEDS** | Fault Tolerance, CAP, Compliance + Scalability, Latency, Environment, Durability, Security |
| **SCALE-FDC** | Scalability, CAP, Latency, Environment, Fault Tolerance, Durability, Compliance |
| **Can Every System Last Despite Security Faults & Compliance?** | CAP, Environment, Scalability, Latency, Durability, Security, Fault Tolerance, Compliance |
