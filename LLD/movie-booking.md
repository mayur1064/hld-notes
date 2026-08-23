![alt text](image-13.png)

![alt text](image-14.png) ![alt text](image-15.png)

# Implementation 

## Booking System

1. `searchMovies(title)`
   - Get Movie Id
   - Use `showTimeMyMovieId` Index

2. `getShowtimesAtTheater(theater)`
   - Return the showtimes > `now()`

3. `book(showtimeId, seatIds)`
   - Get Showtime (Use `showTimesById` Index)
   - Mark All Seats Occupied
   - If success -> Create Reservation, add to index and return

4. `cancelReservation(reservationId)`
   - Use `reservationsById` Index
   - Mark All Seats Free
   - Delete from Index

5. Concurrency options
   1. Make `book()` and `cancel()` synchronized (Coarse Grained)
   2. Locking at `ShowTime` level
   3. Locking at `Seat` level (High Throughput)

---

## Showtime

1. `isAvailable(seatId)`
2. `markOccupied(seat)`
3. `free(seat)`

# Extensibility 

## Dynamically adding and removing showtimes, movies, and theaters

1. `addShowTime(theatre, showTime)` -> Add Showtime to Theatre.
   - Update `ShowTimeById`, `ShowTImeByMovieId` Index
   - For thread safety, lock at `BookingSystem` level

2. `removeShowTime(theatre, showTime)`
   - Don't allow if any active reservations. Cancel Reservations first
   - Remove from theatre and Indexes
   - `CleanUpMovie` if last showTime for it

---

## Temporary seat holds during checkout?

- New status - `HOLD` for Seat, along with `HOLD_TIME`
- 2 phase booking
  - `reserve()` - Changes the status to `HOLD` with `HOLD_TIME`. Not shown as available
  - `confirm(reservationId)` -> Changes the Seat status to `RESERVED`. Called after payment processing
    - Check if the seat is on `HOLD` or not again
- Background Thread which runs periodically and changes the Seats with `HOLD` STATUS > 10 mins to `AVAILABLE`