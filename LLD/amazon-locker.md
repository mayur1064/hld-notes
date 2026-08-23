# Amazon Locker — LLD Revision Notes

> Source: https://www.hellointerview.com/learn/low-level-design/problem-breakdowns/amazon-locker  
> Difficulty: Easy | Asked at: Amazon

---

## What is Amazon Locker?

A self-service package pickup system. A delivery driver deposits a package into an available compartment, the system generates an access token, and the customer uses that code to retrieve their package.

---

## Step 1 — Requirements (5 min)

### Clarifying Questions to Ask

| Question | Key Insight Gained |
|---|---|
| "What sizes are available? Can a small package go in a large compartment?" | Strict size matching — no fallback. Reject deposit if no exact size available. |
| "What's in scope — full delivery flow or just locker operations?" | Just the locker. Delivery routing and driver assignment are out of scope. |
| "How does the customer get their code? Do we send SMS/email?" | Return the code only. Notification is downstream — not our problem. |
| "What happens after too many wrong code attempts?" | No lockout logic. Just validate and return error if wrong. |
| "Can a customer have multiple packages? Are tokens unique per package?" | One token per package. A customer can have multiple packages, each in its own compartment with its own code. |
| "How long do codes last? What happens to uncollected packages?" | Codes expire after 7 days. Expired codes are rejected. Package stays in compartment until staff manually removes it. |
| "What if all compartments of a given size are full?" | Return an error. No queueing, no reservations. |

### Final Requirements

```
Core operations:
1. Carrier deposits a package by specifying size (small, medium, large)
   - System assigns an available compartment of matching size
   - Opens compartment and returns access token, or error if no space

2. Upon successful deposit, an access token is generated and returned
   - One access token per package

3. User retrieves package by entering access token
   - System validates code and opens compartment
   - Throws specific error if code is invalid or expired

4. Access tokens expire after 7 days
   - Expired codes are rejected
   - Package stays in compartment until staff removes it

5. Staff can open all expired compartments to manually handle packages
   - System opens all compartments with expired tokens
   - Staff physically removes packages and returns them to sender

6. Invalid access tokens are rejected with clear error messages
   - Wrong code, already used, or expired → specific feedback

Out of scope:
- How the package gets to the locker (delivery logistics)
- How the access token reaches the customer (SMS/email)
- Lockout after failed access token attempts
- UI/rendering layer
- Multiple locker stations
- Payment or pricing
```

> **Interview tip:** Calling out what you're NOT building (lockout logic, notification system) shows you're thinking ahead without over-engineering.

---

## Step 2 — Core Entities (5 min)

### Entity Decision Reasoning

| Candidate | Keep as Entity? | Reasoning |
|---|---|---|
| **Package** | No | Packages are external to our system. We only care about size — pass it as a parameter, not a class. |
| **Compartment** | Yes | A real physical container with ID, size, and occupancy state. |
| **Locker** | Yes | The orchestrator. Finds available compartments, generates tokens, handles deposit and pickup. |
| **AccessToken** | Yes | Not just a string. It has an expiration timestamp and maps to a compartment. It's a bearer token representing the right to open a specific compartment. |

### Final Entity Set

| Entity | Responsibility |
|---|---|
| `Locker` | Orchestrator. Owns all compartments and the token lookup map. Handles deposit and pickup operations. |
| `AccessToken` | Bearer token. Holds code, expiration timestamp, and reference to the compartment it unlocks. Enforces expiry. |
| `Compartment` | Physical locker slot. Has an ID, size, and tracks own occupancy state. |

> **Key principle:** Not every noun in requirements deserves to be an entity. Ask: does it have its own behavior and state, or is it just a field/parameter?

---

## Step 3 — Class Design (10–15 min)

### Locker

**State derivation from requirements:**

| Requirement | State needed |
|---|---|
| "System assigns an available compartment of matching size" | `compartments: Compartment[]` |
| "User retrieves package by entering access token" | `accessTokenMapping: Map<string, AccessToken>` |

```
class Locker:
    - compartments: Compartment[]
    - accessTokenMapping: Map<string, AccessToken>

    + Locker(compartments)
    + depositPackage(size) -> string | error
    + pickup(tokenCode) -> void | error
    + openExpiredCompartments() -> void
```

**Design decisions:**
- `depositPackage` returns only the token code — the driver sees which door physically opens; they don't need the compartment number.
- `pickup` returns void — the door opens in front of the customer; no data needs returning.
- Occupancy state lives on `Compartment` (physical state is intrinsic to the entity), not as a separate set in `Locker`.

### AccessToken

**State derivation from requirements:**

| Requirement | State needed |
|---|---|
| "An access token is generated and returned" | `code: string` |
| "Access tokens expire after 7 days" | `expiration: timestamp` |
| "System validates code and opens compartment" | `compartment: Compartment` |

```
class AccessToken:
    - code: string
    - expiration: timestamp
    - compartment: Compartment

    + AccessToken(code, expiration, compartment)
    + isExpired() -> boolean
    + getCompartment() -> Compartment
    + getCode() -> string
```

### Compartment

```
class Compartment:
    - size: Size
    - occupied: boolean

    + Compartment(size)
    + getSize() -> Size
    + isOccupied() -> boolean
    + markOccupied() -> void
    + markFree() -> void
    + open() -> void
```

### Size Enum

```
enum Size:
    SMALL
    MEDIUM
    LARGE
```

> **Design principle — Information Expert:** The class that owns the data should also be the one that uses it. `AccessToken` enforces expiry because it owns the expiration timestamp. `Compartment` manages its own physical state because it represents a physical entity.

---

## Step 4 — Implementation (10 min)

### `depositPackage(size)`

**Core logic:**
1. Find an available compartment of the requested size
2. Open it (hardware unlock)
3. Mark it as occupied
4. Generate an access token
5. Store token in lookup map
6. Return token code

**Edge cases:**
- No compartment of that size available → throw error
- Invalid size parameter → handled by `getAvailableCompartment` returning null

```
depositPackage(size)
    compartment = getAvailableCompartment(size)
    if compartment == null
        throw Error("No available compartment of size " + size)

    compartment.open()
    compartment.markOccupied()
    accessToken = generateAccessToken(compartment)
    accessTokenMapping[accessToken.getCode()] = accessToken

    return accessToken.getCode()
```

> `compartment.open()` triggers the physical unlock. Hardware auto-closes and locks after ~30 seconds.

### `pickup(tokenCode)`

**Core logic:**
1. Look up the access token by code
2. Validate (check expiry)
3. If valid: open compartment and clean up state
4. If invalid: throw specific error

**Edge cases:**
- Token doesn't exist
- Token exists but is expired
- Token code is null or empty

```
pickup(tokenCode)
    if tokenCode == null || tokenCode.isEmpty()
        throw Error("Invalid access token code")

    accessToken = accessTokenMapping[tokenCode]
    if accessToken == null
        throw Error("Invalid access token code")

    if accessToken.isExpired()
        throw Error("Access token has expired")

    compartment = accessToken.getCompartment()
    compartment.open()
    clearDeposit(accessToken)
```

> **Note:** "Invalid access token code" is used for both never-existed codes AND already-used codes (token is removed after pickup, so a reused code looks like a random unknown code). Expired codes get their own distinct message because that's actionable.

### `generateAccessToken(compartment)`

```
generateAccessToken(compartment)
    code = generateRandomCode()   // 6-digit number, UUID, etc.
    expiration = now() + 7.days()
    return AccessToken(code, expiration, compartment)
```

> In production, use a cryptographically secure random generator.

### `clearDeposit(accessToken)`

```
clearDeposit(accessToken)
    compartment = accessToken.getCompartment()
    compartment.markFree()
    accessTokenMapping.remove(accessToken.getCode())
```

> Both steps must execute together. Missing one causes inconsistent state (compartment appearing occupied when free, or a stale token in the map).

### `openExpiredCompartments()`

```
openExpiredCompartments()
    for tokenCode, accessToken in accessTokenMapping
        if accessToken.isExpired()
            compartment = accessToken.getCompartment()
            compartment.open()
```

> Does NOT call `clearDeposit` — compartments remain occupied until staff physically remove packages. Cleanup (freeing compartment, removing expired token) is a separate out-of-scope step.

### `isExpired()`

```
isExpired()
    return now() >= expiration
```

### State Verification Trace

**Initial state:** Compartments A (SMALL), B (MEDIUM), C (LARGE), all unoccupied. Token map empty.

**Deposit medium package:**
```
getAvailableCompartment(MEDIUM) → B (size matches, not occupied)
B.open()
B.markOccupied() → B.occupied = true
generateAccessToken(B) → AccessToken("ABC123", now+7days, B)
accessTokenMapping["ABC123"] = accessToken

Result: "ABC123"
State: B.occupied=true, map={"ABC123" → token}
```

**Successful pickup:**
```
accessTokenMapping["ABC123"] → found
isExpired() → false
B.open()
clearDeposit:
  B.markFree() → B.occupied = false
  accessTokenMapping.remove("ABC123")

Result: void (door opened)
State: B.occupied=false, map={}
```

**Expired pickup (8 days later):**
```
accessTokenMapping["ABC123"] → found
isExpired() → true
throw Error("Access token has expired")

Result: Error thrown, no door opened
State: B.occupied=true, map={"ABC123" → expired token}
```

---

## Step 5 — Extensibility (5 min, senior/mid-level)

### 1. Size Fallback

> "If all medium compartments are full, allow smaller packages to use larger compartments."

Change `getAvailableCompartment` to iterate from the requested size up through larger sizes:

```
getAvailableCompartment(requestedSize)
    sizesInOrder = [SMALL, MEDIUM, LARGE]
    startIndex = sizesInOrder.indexOf(requestedSize)

    for i from startIndex to sizesInOrder.length
        size = sizesInOrder[i]
        for c in compartments
            if c.getSize() == size && !c.isOccupied()
                return c

    return null
```

> Never fall back to a smaller size — the package won't fit.

### 2. Broken / Under Maintenance Compartments

> "Some compartments may be broken or offline."

Replace the `occupied: boolean` with a `status: CompartmentStatus` enum:

```
enum CompartmentStatus:
    AVAILABLE
    OCCUPIED
    OUT_OF_SERVICE

class Compartment:
    - size: Size
    - status: CompartmentStatus

    + isAvailable() -> boolean   // status == AVAILABLE
    + markOccupied()
    + markAvailable()
    + markOutOfService()
    + markInService()
```

Update allocation check:
```
getAvailableCompartment(size)
    for compartment in compartments
        if compartment.size == size and compartment.isAvailable()
            return compartment
    return null
```

### 3. Two-Phase Deposit (Verify Package is Actually Deposited)

> "What if the driver opens a compartment but walks away without depositing?"

Split `depositPackage` into `reserveCompartment` + `confirmDeposit`:

```
class Locker:
    + reserveCompartment(size) -> reservationId
    + confirmDeposit(reservationId) -> tokenCode
    + cancelReservation(reservationId) -> void

enum CompartmentStatus:
    AVAILABLE
    RESERVED
    OCCUPIED
    OUT_OF_SERVICE
```

```
reserveCompartment(size)
    compartment = getAvailableCompartment(size)
    if compartment == null → throw Error
    compartment.markReserved()
    compartment.open()
    reservationId = generateReservationId()
    reservationMapping[reservationId] = compartment
    return reservationId

confirmDeposit(reservationId)
    compartment = reservationMapping[reservationId]
    if compartment == null → throw Error
    compartment.markOccupied()
    accessToken = generateAccessToken(compartment)
    accessTokenMapping[accessToken.getCode()] = accessToken
    reservationMapping.remove(reservationId)
    return accessToken.getCode()
```

> **Tradeoff:** Adds complexity (RESERVED state, reservation map, timeout/auto-cancel logic). Single-phase is cleaner for interview scope; two-phase is necessary in production if physical package presence must be guaranteed.

---


## Key Design Principles Applied

| Principle | Application |
|---|---|
| **Information Expert** | `AccessToken` owns expiry logic because it holds the expiration timestamp. `Compartment` manages occupancy because it represents a physical entity. |
| **Separation of Concerns** | `Locker` orchestrates workflows. `AccessToken` enforces access control. `Compartment` manages physical state. |
| **Iterative Design** | Entity design is refined as you implement. Start with obvious entities, adjust when something feels awkward. |
