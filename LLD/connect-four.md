# Connect Four — LLD Revision Notes

> Source: https://www.hellointerview.com/learn/low-level-design/problem-breakdowns/connect-four  
> Difficulty: Easy | Asked at: Amazon, Microsoft

---

## 1. Problem Statement

> "Build the object-oriented design for a two-player Connect Four game. Players take turns dropping discs into a 7-column, 6-row board. The first to align four of their own discs vertically, horizontally, or diagonally wins."

---

## 2. Clarifying Questions (5 min)

Cover four areas: **core actions**, **error handling**, **scope/boundaries**, **future extensions**.

| Question | Answer |
|---|---|
| How do players interact? | Choose a column (0–6); disc falls to lowest available row |
| How does the game end? | Four in a row (H/V/D) = win; board full = draw |
| What happens on invalid column (full)? | Return false / raise error. Don't corrupt game state |
| What if a player moves out of turn? | Reject it clearly |
| One game or multiple concurrent games? | Just one game |
| Backend logic only, or UI too? | Backend only |
| Move history / undo needed? | No |
| Is board size configurable? | Always 7 × 6 |

---

## 3. Final Requirements

```
Requirements:
1. Two players take turns dropping discs into a 7-column, 6-row board
2. A disc falls to the lowest available row in the chosen column
3. The game ends when:
   - A player gets four discs in a row (vertical, horizontal, or diagonal) → they win
   - The board is full with no winner → draw
4. Invalid moves must be rejected clearly:
   - Dropping into a full column
   - Moving out of turn
   - Moving after the game is over

Out of scope:
- UI support
- Concurrent games
- Move history / Undo
- Board size configuration
```

---

## 4. Core Entities & Responsibilities

| Entity | Responsibility |
|---|---|
| **Game** | Orchestrator. Holds the Board and both Players. Tracks whose turn it is, manages `GameState`, enforces turn-based rules. On each move: validates, delegates placement to Board, checks win, switches turns. |
| **Board** | Owns the 7×6 grid. Handles disc placement, column-full checks, finding landing row, win detection. Does **not** know about turns or who is winning. |
| **Player** | Pure data holder. Stores `name` and `DiscColor`. No game logic. |

**Design principle**: Each class has a single, clear job. Don't put everything in one giant class.

---

## 5. Class Design (10–15 min)

### Enums

```
enum GameState:
    IN_PROGRESS
    WON
    DRAW

enum DiscColor:
    RED
    YELLOW
```

> **Key decision**: Use a `GameState` enum instead of boolean flags (`isWon`, `isDraw`). Booleans can result in impossible combinations (e.g., both true), are hard to extend, and make switch/match logic messier.

---

### Game

Derive state from requirements:

| Requirement | State needed |
|---|---|
| "Two players take turns…" | `player1`, `player2`, `currentPlayer`, `board` |
| "The game ends when…" | `state: GameState` |
| "A player gets four in a row" | `winner: Player?` (nullable — no winner in a draw) |

```
class Game:
    - board: Board
    - player1: Player
    - player2: Player
    - currentPlayer: Player
    - state: GameState        // IN_PROGRESS, WON, DRAW
    - winner: Player?         // null if in progress or draw

    + Game(player1, player2)
    + makeMove(player, column) -> bool
    + getCurrentPlayer() -> Player
    + getGameState() -> GameState
    + getWinner() -> Player?
    + getBoard() -> Board
```

**Constructor**:
```
Game(player1, player2)
    board = Board()
    this.player1 = player1
    this.player2 = player2
    currentPlayer = player1    // player1 goes first
    state = IN_PROGRESS
    winner = null
```

> `makeMove` is the **only method that mutates state**. Everything else is read-only.

---

### Board

Derive state from requirements:

| Requirement | State needed |
|---|---|
| "7-column, 6-row board" | `rows = 6`, `cols = 7` |
| "Disc falls to lowest row" | `grid: DiscColor?[rows][cols]` |
| "Board is full → draw" | Ability to check empty cells |
| "Four in a row" | Grid data to scan contiguous discs |

> Store `DiscColor` in the grid (not `Player`) — simpler type, easier to test in isolation without mocking Player objects.

```
class Board:
    - rows: int = 6
    - cols: int = 7
    - grid: DiscColor?[rows][cols]

    + Board()
    + getRows() -> int
    + getCols() -> int
    + canPlace(column) -> bool
    + placeDisc(column, color) -> int      // returns row where disc lands; -1 on failure
    + isFull() -> bool
    + checkWin(row, column, color) -> bool
    + getCell(row, column) -> DiscColor?
```

---

### Player

```
class Player:
    - name: string
    - color: DiscColor

    + Player(name, color)
    + getName() -> string
    + getColor() -> DiscColor
```

> `name` lets `Game` compare players to validate turn order. `color` links discs on the grid to the correct player.

---

## 6. Implementation (10 min)

### Game — `makeMove`

**Pattern**: validate all edge cases before touching state.

**Edge cases to reject first:**
- Game is already over (`state != IN_PROGRESS`)
- Wrong player's turn (`player != currentPlayer`)
- Invalid column or full column (delegated to Board — returns `-1`)

```
makeMove(player, column)
    if state != IN_PROGRESS
        return false
    if player != currentPlayer
        return false

    row = board.placeDisc(column, player.getColor())
    if row == -1
        return false

    if board.checkWin(row, column, player.getColor())
        state = WON
        winner = player
    else if board.isFull()
        state = DRAW
    else
        currentPlayer = (player == player1) ? player2 : player1   // switch turn
    return true
```

> `Game` does **not** check column bounds or fullness — that is `Board`'s responsibility. Separation of concerns: `Game` enforces game rules; `Board` enforces grid rules.

**Alternatives worth mentioning:**
- Throw exceptions instead of returning `false` — valid in some languages; ask interviewer preference.
- `makeMove` uses `currentPlayer` implicitly instead of taking `player` as argument — simpler, but taking it explicitly is useful in networked settings where moves arrive tagged with a player.

---

### Board — `placeDisc`

**Core logic**: scan from bottom row up to find first empty cell in the column.

**Edge cases:**
- Column index out of bounds → return `-1`
- Column is full → return `-1`

```
placeDisc(column, color)
    if column < 0 || column >= cols
        return -1
    if !canPlace(column)
        return -1

    for row = rows - 1 down to 0
        if grid[row][column] == null
            grid[row][column] = color
            return row
    return -1
```

> Returning the `row` lets `Game` pass `(row, column, color)` directly into `checkWin` without re-scanning.

> Optimization to mention: keep a `heights[cols]` array tracking the next free row per column. For 7×6 the simple loop is fine.

---

### Board — `checkWin`

**Core logic**: define 4 direction vectors; for each, count matching discs in both directions from the placed disc.

**Edge cases:**
- `(row, column)` out of bounds → `false`
- Cell at `(row, column)` doesn't match `color` → `false`

```
checkWin(row, col, color)
    if row < 0 || row >= rows || col < 0 || col >= cols
        return false
    if grid[row][col] != color
        return false

    directions = [[0,1], [1,0], [1,1], [-1,1]]
    for dr, dc in directions:
        count = 1
        count += countInDirection(row, col, dr, dc, color)    // forward
        count += countInDirection(row, col, -dr, -dc, color)  // backward
        if count >= 4
            return true
    return false

countInDirection(row, col, dr, dc, color)
    count = 0
    r = row + dr
    c = col + dc
    while inBounds(r, c) && grid[r][c] == color
        count++
        r += dr
        c += dc
    return count
```

> **Key design decision**: Use a single **directional vector approach** with `(dr, dc)` pairs rather than four separate methods or separate checker classes. Avoids over-engineering, covers all directions uniformly.

---

### Board — Helper Methods

```
canPlace(column)
    if column < 0 || column >= cols
        return false
    return grid[0][column] == null    // top row empty means column has space

isFull()
    for c = 0 to cols - 1
        if canPlace(c)
            return false
    return true

inBounds(row, col)
    return row >= 0 && row < rows && col >= 0 && col < cols
```

---

### Player

No interesting implementation — just getters for `name` and `color`. Skip unless interviewer asks.

---

## 7. Complete Java Implementation

```java
// DiscColor.java
public enum DiscColor {
    RED, YELLOW
}

// GameState.java
public enum GameState {
    IN_PROGRESS, WON, DRAW
}

// Player.java
public class Player {
    private final String name;
    private final DiscColor color;

    public Player(String name, DiscColor color) {
        this.name = name;
        this.color = color;
    }

    public String getName() { return name; }
    public DiscColor getColor() { return color; }
}

// Board.java
public class Board {
    private static final int ROWS = 6;
    private static final int COLS = 7;
    private final DiscColor[][] grid;

    public Board() {
        grid = new DiscColor[ROWS][COLS]; // null = empty
    }

    public int getRows() { return ROWS; }
    public int getCols() { return COLS; }

    public boolean canPlace(int column) {
        if (column < 0 || column >= COLS) return false;
        return grid[0][column] == null; // top row empty means space available
    }

    public int placeDisc(int column, DiscColor color) {
        if (column < 0 || column >= COLS) return -1;
        if (!canPlace(column)) return -1;
        for (int row = ROWS - 1; row >= 0; row--) {
            if (grid[row][column] == null) {
                grid[row][column] = color;
                return row;
            }
        }
        return -1;
    }

    public boolean isFull() {
        for (int c = 0; c < COLS; c++) {
            if (canPlace(c)) return false;
        }
        return true;
    }

    public boolean checkWin(int row, int col, DiscColor color) {
        if (!inBounds(row, col)) return false;
        if (grid[row][col] != color) return false;
        int[][] directions = {{0, 1}, {1, 0}, {1, 1}, {-1, 1}};
        for (int[] dir : directions) {
            int count = 1
                + countInDirection(row, col, dir[0], dir[1], color)
                + countInDirection(row, col, -dir[0], -dir[1], color);
            if (count >= 4) return true;
        }
        return false;
    }

    private int countInDirection(int row, int col, int dr, int dc, DiscColor color) {
        int count = 0;
        int r = row + dr, c = col + dc;
        while (inBounds(r, c) && grid[r][c] == color) {
            count++;
            r += dr;
            c += dc;
        }
        return count;
    }

    private boolean inBounds(int row, int col) {
        return row >= 0 && row < ROWS && col >= 0 && col < COLS;
    }

    public DiscColor getCell(int row, int col) {
        return grid[row][col];
    }
}

// Game.java
public class Game {
    private final Board board;
    private final Player player1;
    private final Player player2;
    private Player currentPlayer;
    private GameState state;
    private Player winner;

    public Game(Player player1, Player player2) {
        this.board = new Board();
        this.player1 = player1;
        this.player2 = player2;
        this.currentPlayer = player1; // player1 goes first
        this.state = GameState.IN_PROGRESS;
        this.winner = null;
    }

    public boolean makeMove(Player player, int column) {
        if (state != GameState.IN_PROGRESS) return false;
        if (player != currentPlayer) return false;

        int row = board.placeDisc(column, player.getColor());
        if (row == -1) return false;

        if (board.checkWin(row, column, player.getColor())) {
            state = GameState.WON;
            winner = player;
        } else if (board.isFull()) {
            state = GameState.DRAW;
        } else {
            currentPlayer = (currentPlayer == player1) ? player2 : player1;
        }
        return true;
    }

    public Player getCurrentPlayer() { return currentPlayer; }
    public GameState getGameState() { return state; }
    public Player getWinner() { return winner; }
    public Board getBoard() { return board; }
}
```

---


## 9. Extensibility Follow-ups

### 9.1 Configurable Board Size

> "Today I fix the board at 6×7. If we needed configurable sizes, I'd make `rows` and `cols` constructor parameters on `Board`. All placement and win logic already works for arbitrary dimensions since it uses `rows`, `cols`, and `inBounds`. `Game` doesn't need to change."

---

### 9.2 Undo / Move History

All moves flow through `Game.makeMove` — already a single choke point.

```
class Move:
    - player: Player
    - row: int
    - col: int

// Add to Game:
- moveHistory: Stack<Move>

// In makeMove, after successful placement:
moveHistory.push(Move(player, row, column))

// Add to Board:
+ clearCell(row, col)
    grid[row][col] = null

// Undo:
undoLastMove()
    if moveHistory.isEmpty()
        return false
    last = moveHistory.pop()
    board.clearCell(last.row, last.col)
    currentPlayer = last.player
    state = IN_PROGRESS    // simplest version — resets state
    winner = null
    return true
```

> A production version would recompute win state more cleverly, but resetting to `IN_PROGRESS` is sufficient for an interview.

---

### 9.3 Computer Opponent (Bot)

> "Game and Board don't need to change. A bot just chooses a column. From Game's perspective, a bot move is just another call to `makeMove(currentPlayer, column)`."

```
class BotEngine:
    + chooseMove(game) -> int

chooseMove(game)
    board = game.getBoard()
    for col = 0 to board.getCols() - 1
        if board.canPlace(col)
            return col
    return -1

// Game loop:
game = Game(humanPlayer, botPlayer)
bot = BotEngine()

while game.getGameState() == IN_PROGRESS
    current = game.getCurrentPlayer()
    if current == humanPlayer
        column = /* read from input */
    else
        column = bot.chooseMove(game)
    game.makeMove(current, column)
```

> **Preferred over** making `Player` an interface with `HumanPlayer`/`BotPlayer` subclasses. A human player doesn't "do" anything — they're just data. Keeping `Player` as simple data and separating identity from decision-making is cleaner.

---