# LLD Delivery Framework — Revision Notes

> Source: https://www.hellointerview.com/learn/low-level-design/in-a-hurry/delivery


## The Framework at a Glance

| Step | Phase | Time |
|------|-------|------|
| 1 | Requirements | ~5 min |
| 2 | Entities & Relationships | ~3 min |
| 3 | Class Design | ~10–15 min |
| 4 | Implementation | ~10 min |
| 5 | Extensibility | ~5 min *(if time/level allows)* |

---

## Quick Reference Checklist

- [ ] **Requirements**: Primary Capabilities , Error conditions , Scope 
- [ ] **Entities**: Key Nouns , Does it have its own state and rules , Relationships, Orchestrator
- [ ] **Class Design**: Derive state from requirements (top-down), derive behavior from requirements, apply "Tell, Don't Ask" encapsulation
- [ ] **Implementation**: Choose key methods. Happy path ->  Edge cases
- [ ] **Verification**: Trace a concrete scenario, fix any bugs found
- [ ] **Extensibility**: Point to clean boundaries, stay high-level, don't rewrite code

## Step 1 — Requirements (~5 minutes)



- **Primary capabilities** — What operations must the system support?
- **Error handling** — How should the system respond to invalid inputs or actions?
- **Scope boundaries** — What is in scope (core logic, business rules) vs. explicitly out (UI, storage, networking, concurrency, extensibility)?


---

## Step 2 — Entities & Relationships (~3 minutes)


### Identify Entities
Scan requirements and pull out meaningful nouns. Apply this filter:
- If something **maintains changing state or enforces rules** → its own entity
- If it's just **information attached to something else** → a field on another class

This prevents ballooning into too many micro-objects.

### Define Relationships
Ask:
- Which entity is the **orchestrator** — driving the main workflow?
- Which entities **own durable state**?
- How do they **depend** on each other? (has-a, uses, contains)
- Where should specific **rules** logically live?

### How to Represent on the Whiteboard


### Example (Tic Tac Toe)
```
Entities:
- Game
- Board
- Player

Relationships:
- Game -> Board
- Game -> Player (2x)
```

---

## Step 3 — Class Design (~10–15 minutes)

### Goal
Turn each entity into an outline of an actual class: what it **stores** (state) and what it **does** (behavior).

Work **top-down**: start with the orchestrator, then move to supporting entities.

---

### 3a. Define State

For each entity, go back to requirements and ask:
- Which requirements does this entity own?
- What information must it keep in memory to satisfy those responsibilities?

Build a mental table: **Requirement → What this class must track**

**Example — Game state:**

| Requirement | State needed |
|---|---|
| Two players alternate placing X and O on a 3x3 grid | two players, whose turn it is, the Board |
| The game ends when a player wins or the board is full | game state (IN_PROGRESS, WON, DRAW), winner (if any) |

```
Game – State:
- board: Board
- playerX: Player
- playerO: Player
- currentPlayer: Player
- state: GameState (IN_PROGRESS, WON, DRAW)
- winner: Player? (null if no winner)
```

---

### 3b. Define Behavior

For each class, ask: what operations does the outside world need, and which requirements do those satisfy? Aim for a **small, focused API** where each method corresponds to a real action or question from the problem.

**Example — Game behavior:**

| Need | Method |
|---|---|
| Players need to make moves | `makeMove(player, row, col) -> bool` |
| Ask whose turn it is | `getCurrentPlayer() -> Player` |
| Check game state | `getGameState() -> GameState` |
| See who won | `getWinner() -> Player?` |
| Inspect the board | `getBoard() -> Board` |

---

### Key Principle: Encapsulation / "Tell, Don't Ask"

> Objects should manage their own state and expose behavior, not expose getters for callers to make decisions.

- **Data-specific rules** (e.g. "is this cell already occupied?") → belong in the entity that owns that data
- **Workflow/lifecycle rules** (e.g. "can this operation run right now?") → belong in the orchestrator

This keeps APIs small and makes the design predictable — when something breaks, you know exactly which class to check.

---

### Final Class Outline Example

```
class Game:
  - board: Board
  - playerX: Player
  - playerO: Player
  - currentPlayer: Player
  - state: GameState (IN_PROGRESS, WON, DRAW)
  - winner: Player? (null if no winner)

  + makeMove(player, row, col) -> bool
  + getCurrentPlayer() -> Player
  + getGameState() -> GameState
  + getWinner() -> Player?
  + getBoard() -> Board
```
---

### On UML Diagrams
- UML is outdated and rarely used in production.
- If an interviewer asks for UML, ask if simplified class notation is acceptable — in most cases it will be.

---

## Step 4 — Implementation (~10 minutes)

Before writing, **ask the interviewer what they prefer** — most want pseudo-code for key methods; some want near-complete code in a specific language; others just want a verbal walkthrough.

### Decide key methods. For Each Method 

**1. Happy Path first**
Walk through the method linearly: inputs received → sequence of steps → internal calls to other classes → what is returned / how state changes. Make the structure and purpose clear before edge cases.

**2. Edge Cases after**
Enumerate failure modes: invalid inputs, illegal operations, out-of-range values, calls that violate current system state. This demonstrates production-code thinking.

### Example — `makeMove` pseudo-code

```
makeMove(player, row, col)
    if state != IN_PROGRESS
        return false
    if player != currentPlayer
        return false
    if !board.canPlace(row, col)
        return false

    board.placeMark(row, col, player.mark)

    if board.checkWin(row, col, player.mark)
        state = WON
        winner = player
    else if board.isFull()
        state = DRAW
    else
        currentPlayer = (player == playerX) ? playerO : playerX

    return true
```

### On Design Patterns
Introduce a pattern only when it's clearly needed.Don't over engineer

---

### Step 4b — Verification: Walk Through a Scenario

After implementing, take **1–2 minutes** to trace through a concrete, non-trivial example. Many interviewers explicitly evaluate verification ability.

Show:
- Initial state
- What happens on each operation
- How state changes at each step
- Edge cases or state transitions (e.g. in-progress → completed)

**Example trace (Tic Tac Toe):**
```
Initial: board empty, currentPlayer = X
makeMove(X, 0, 0) → board[0][0] = X, currentPlayer = O
makeMove(O, 1, 1) → board[1][1] = O, currentPlayer = X
...
```

If you find a bug during the walkthrough, **fix it on the spot** — that's a positive signal.

---

## Step 5 — Extensibility (~5 minutes, if time and level allow)

Show that your design can **evolve cleanly** when the interviewer proposes a twist, without requiring major restructuring.


### How to respond
Stay **high-level**. Point to the parts of your design that make the change clean. Prefer demonstrating instead of re-writing the code

### Example
> "How would you add undo functionality?"

Response:
> "All state transitions flow through a single action method — `makeMove` in this case. To add undo, I'd introduce a command history stack. Each successful action records the previous state before modifying anything. An `undo()` method pops the stack, reverts to that state, and the rest of the system doesn't need to change."

This works because state mutations are isolated. The rest of the design stays intact.

---


