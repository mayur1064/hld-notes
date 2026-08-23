# BookMyShow — Movie Ticket Booking (LLD Revision Notes)

> Source: https://www.hellointerview.com/learn/low-level-design/problem-breakdowns/bookmyshow  
> Difficulty: Medium

---

## 1. Problem Statement

Design a movie ticket booking system (like BookMyShow / Fandango) that lets users:
- Search for movies by title
- Browse theaters and showtimes
- Select specific seats from a seat map
- Reserve and cancel tickets

---

## 2. Clarifying Questions & Decisions

| Question | Answer | Design Impact |
|---|---|---|
| Full-text search or simple matching? | Simple title matching | Linear scan is fine; no Elasticsearch needed |
| Seat selection: user picks or auto-assign? | User picks specific seats | Need per-seat availability tracking |
| Multiple theaters / screens? | Yes, multiple theaters, each with multiple screens | Two entry points: search by movie OR browse by theater |
| Standardized seat layout? | Yes — rows A–Z, seats 0–20 every screen | No per-screen config; one constant layout |
| Cancel / reschedule? | Cancel only; user rebooks if needed | Simple reservation model |
| Seat types / pricing? | No — all seats identical, payment out of scope | No pricing tiers, no payment state machine |
| Concurrency? | Exactly one booking succeeds per seat | **Core requirement** — needs locking/atomic ops |

---

## 3. Final Requirements

### In Scope
1. Search movies by title
2. Browse movies playing at a given theater
3. Theaters have multiple screens; all screens share the same seat layout (rows A–Z, seats 0–20)
4. View available seats for a showtime and select specific ones
5. Book multiple seats in a single reservation; returns a confirmation ID
6. Concurrent booking of the same seat → exactly one succeeds
7. Cancel a reservation by confirmation ID, releasing the seats

### Out of Scope
- Payment processing (assume always succeeds)
- Variable seat layouts or seat types
- Rescheduling (cancel + rebook instead)
- UI / seat map rendering

---

## 4. Core Entities

```
Movie
  - id: str
  - title: str
  - duration_minutes: int
  - genre: str

Theater
  - id: str
  - name: str
  - location: str
  - screens: List[Screen]

Screen
  - id: str
  - theater_id: str
  - showtimes: List[Showtime]

Showtime
  - id: str
  - movie_id: str
  - screen_id: str
  - start_time: datetime
  - seats: Dict[str, SeatStatus]   # key = "A3", "B12", etc.

Reservation
  - confirmation_id: str
  - user_id: str
  - showtime_id: str
  - seats: List[str]
  - status: CONFIRMED | CANCELLED

BookingSystem  (orchestrator / service layer)
```

### Seat Key Convention
Seat keys are formatted as `{row}{col}` — e.g., `"A0"`, `"Z20"`.  
Total seats per screen = 26 rows × 21 seats = **546 seats**.

### SeatStatus Enum
```
AVAILABLE
BOOKED
HELD         # optional: for temporary holds during checkout
```

---

## 5. Class Design

### `Movie`
```python
class Movie:
    def __init__(self, id, title, duration_minutes, genre):
        self.id = id
        self.title = title
        self.duration_minutes = duration_minutes
        self.genre = genre
```

### `Seat` (value object / enum key)
No separate class needed — seats are addressed by string key (`"A3"`).  
Status is tracked in `Showtime.seats` dict.

### `Showtime`
```python
class Showtime:
    def __init__(self, id, movie_id, screen_id, start_time):
        self.id = id
        self.movie_id = movie_id
        self.screen_id = screen_id
        self.start_time = start_time
        self.seats: Dict[str, SeatStatus] = self._init_seats()
        self._lock = threading.Lock()     # per-showtime lock for concurrency

    def _init_seats(self):
        return {
            f"{row}{col}": SeatStatus.AVAILABLE
            for row in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
            for col in range(21)
        }

    def get_available_seats(self) -> List[str]:
        return [k for k, v in self.seats.items() if v == SeatStatus.AVAILABLE]

    def book_seats(self, seat_ids: List[str]) -> bool:
        with self._lock:
            # Check all seats are available (atomic check-then-act)
            if not all(self.seats.get(s) == SeatStatus.AVAILABLE for s in seat_ids):
                return False
            for s in seat_ids:
                self.seats[s] = SeatStatus.BOOKED
            return True

    def release_seats(self, seat_ids: List[str]):
        with self._lock:
            for s in seat_ids:
                self.seats[s] = SeatStatus.AVAILABLE
```

### `Screen`
```python
class Screen:
    def __init__(self, id, theater_id):
        self.id = id
        self.theater_id = theater_id
        self.showtimes: Dict[str, Showtime] = {}

    def add_showtime(self, showtime: Showtime):
        self.showtimes[showtime.id] = showtime
```

### `Theater`
```python
class Theater:
    def __init__(self, id, name, location):
        self.id = id
        self.name = name
        self.location = location
        self.screens: Dict[str, Screen] = {}

    def add_screen(self, screen: Screen):
        self.screens[screen.id] = screen

    def get_showtimes_for_movie(self, movie_id: str) -> List[Showtime]:
        result = []
        for screen in self.screens.values():
            for showtime in screen.showtimes.values():
                if showtime.movie_id == movie_id:
                    result.append(showtime)
        return result
```

### `Reservation`
```python
class Reservation:
    def __init__(self, confirmation_id, user_id, showtime_id, seats):
        self.confirmation_id = confirmation_id
        self.user_id = user_id
        self.showtime_id = showtime_id
        self.seats = seats
        self.status = ReservationStatus.CONFIRMED
```

### `BookingSystem` (orchestrator)
```python
class BookingSystem:
    def __init__(self):
        self.movies: Dict[str, Movie] = {}
        self.theaters: Dict[str, Theater] = {}
        self.showtimes: Dict[str, Showtime] = {}       # flat index for fast lookup
        self.reservations: Dict[str, Reservation] = {}

    # --- Search ---
    def search_movies(self, query: str) -> List[Movie]:
        return [m for m in self.movies.values() if query.lower() in m.title.lower()]

    def get_showtimes_at_theater(self, theater_id, movie_id) -> List[Showtime]:
        return self.theaters[theater_id].get_showtimes_for_movie(movie_id)

    def get_available_seats(self, showtime_id: str) -> List[str]:
        return self.showtimes[showtime_id].get_available_seats()

    # --- Booking ---
    def book_seats(self, user_id, showtime_id, seat_ids) -> Optional[str]:
        showtime = self.showtimes[showtime_id]
        if not showtime.book_seats(seat_ids):
            return None   # conflict — another booking won the race
        confirmation_id = str(uuid.uuid4())
        reservation = Reservation(confirmation_id, user_id, showtime_id, seat_ids)
        self.reservations[confirmation_id] = reservation
        return confirmation_id

    # --- Cancellation ---
    def cancel_reservation(self, confirmation_id: str) -> bool:
        reservation = self.reservations.get(confirmation_id)
        if not reservation or reservation.status == ReservationStatus.CANCELLED:
            return False
        self.showtimes[reservation.showtime_id].release_seats(reservation.seats)
        reservation.status = ReservationStatus.CANCELLED
        return True
```

---

## 6. Concurrency — The Critical Path

### The Problem
Two users attempt to book seat `"C5"` for the same showtime simultaneously.

### Solution: Per-Showtime Lock + Atomic Check-Then-Act
```
Thread A                          Thread B
  acquire lock  ─────────────────── (blocked, waiting)
  check "C5" == AVAILABLE ✓
  set "C5" = BOOKED
  release lock  ─────────────────── acquire lock
                                    check "C5" == AVAILABLE ✗
                                    release lock → return False
```

Key points:
- Lock is **per `Showtime` object**, not a global lock — limits contention
- The check-and-mark happens **inside the lock** (no TOCTOU race)
- For multiple seats, **all seats are checked first**, then all are marked (atomic batch)
- If any seat is unavailable, the entire booking fails — **no partial bookings**

### Database-Level Equivalent (for production/distributed)
- Use **optimistic locking** (version field / CAS) or **SELECT FOR UPDATE**
- Each seat row has a `status` + `version`; booking does a conditional update
- Alternative: use a **Redis SETNX** per seat key for distributed lock

---

## 7. Key Algorithms

### Search Movies (O(n))
Linear scan — acceptable for hundreds of movies in memory.

```python
[m for m in self.movies.values() if query.lower() in m.title.lower()]
```

### Book Seats (O(k) where k = seats requested)
1. Acquire showtime lock
2. Verify all `k` seats are `AVAILABLE`
3. Mark all `k` seats as `BOOKED`
4. Release lock
5. Create and store `Reservation`

### Cancel Reservation (O(k))
1. Look up reservation by confirmation ID
2. Call `release_seats` on showtime (under lock)
3. Mark reservation as `CANCELLED`

---

## 8. Test Cases

### Test 1: Successful Booking
```
- Book seats ["A1", "A2"] for showtime X → returns confirmation_id
- get_available_seats(X) → "A1", "A2" not in result
```

### Test 2: Concurrent Booking — Exactly One Succeeds
```
- Thread A and Thread B both try to book ["C5"] for the same showtime
- One returns confirmation_id, the other returns None
- "C5" appears BOOKED exactly once
```

### Test 3: Cancellation Releases Seats
```
- Book ["B3"] → confirmation_id
- Cancel confirmation_id → True
- get_available_seats() → "B3" is available again
```

### Test 4: Partial Booking Fails Atomically
```
- Book ["D1"] → success (BOOKED)
- Attempt to book ["D1", "D2"] → fails (D1 already taken)
- "D2" remains AVAILABLE (not partially booked)
```

---

## 9. Extensibility

### Adding / Removing Showtimes, Movies, Theaters Dynamically
- Add `add_movie()`, `remove_movie()`, `add_showtime()`, `remove_showtime()` to `BookingSystem`
- `remove_showtime` must cancel existing reservations and notify users (event/callback)
- Use `RWLock` for the top-level indexes (many readers, rare writes)

### Temporary Seat Holds During Checkout
Problem: user is in checkout but hasn't confirmed — seat should be reserved temporarily.

Solution: add `HELD` status + expiry timestamp per seat
```python
class SeatHold:
    seat_id: str
    user_id: str
    expires_at: datetime
```
- On hold: set status to `HELD`, store expiry
- Background thread (or lazy check on `book_seats`) releases expired holds
- On confirm: transition `HELD → BOOKED`
- On abandon/timeout: transition `HELD → AVAILABLE`

### Different Seat Types / Pricing
- Replace `SeatStatus` with a `Seat` class: `{ id, type: STANDARD|VIP|ACCESSIBLE, price, status }`
- `Showtime.seats` becomes `Dict[str, Seat]`

### Distributed / High-Scale Version
| Component | In-Memory | Distributed |
|---|---|---|
| Seat state | `Dict` in `Showtime` | Redis Hash per showtime |
| Seat locking | `threading.Lock` | Redis `SETNX` / Redlock |
| Reservations | In-memory dict | Relational DB (Postgres) |
| Search | Linear scan | Elasticsearch / DB LIKE |

---

## 10. What's Expected at Each Interview Level

| Level | Expectations |
|---|---|
| **Junior** | Define core entities and relationships; basic class structure; identify that concurrency is a problem |
| **Mid-level** | Correct lock placement with atomic check-then-act; handle partial booking failure; clean API design on `BookingSystem` |
| **Senior** | Per-showtime granular locking (not global); discuss distributed alternatives (Redis, optimistic locking); address seat holds, extensibility trade-offs, and failure modes |

---

## 11. Quick-Reference Cheat Sheet

```
Entities:   Movie → Showtime ← Screen ← Theater
                         ↓
                    Reservation (has many Seats)

Lock:       Per-Showtime threading.Lock
            Check ALL seats inside lock → mark ALL seats inside lock

Key APIs:
  search_movies(query)                     → List[Movie]
  get_showtimes_at_theater(t_id, m_id)     → List[Showtime]
  get_available_seats(showtime_id)         → List[str]
  book_seats(user_id, showtime_id, seats)  → confirmation_id | None
  cancel_reservation(confirmation_id)      → bool

Seat key format:  "{ROW}{COL}"  e.g. "A0", "Z20"
Total seats/screen: 26 × 21 = 546
```
