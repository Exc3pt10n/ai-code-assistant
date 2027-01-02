/** One booking; times are minutes since midnight. */
export interface Booking {
  id: number;
  start: number;
  end: number;
  title: string;
}

/** A free time slot. */
export interface Slot {
  start: number;
  end: number;
}

export class OverlapError extends Error {}

export class RoomCalendar {
  // book, move, cancel, bookings, freeSlots
}
