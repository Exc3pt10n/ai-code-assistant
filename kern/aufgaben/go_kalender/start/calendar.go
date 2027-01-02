package calendar

import "errors"

// Errors returned by Book and Move.
var (
	ErrInvalid = errors.New("invalid time")
	ErrOverlap = errors.New("time is already booked")
)

// Booking is one booking; times are minutes since midnight.
type Booking struct {
	ID, Start, End int
	Title          string
}

// Slot is a free time slot.
type Slot struct {
	Start, End int
}

// Calendar holds the bookings of one room for one day. The zero value must be usable.
type Calendar struct{}

func (c *Calendar) Book(start, end int, title string) (int, error) { return 0, nil }

func (c *Calendar) Move(id, start, end int) (bool, error) { return false, nil }

func (c *Calendar) Cancel(id int) bool { return false }

func (c *Calendar) Bookings() []Booking { return nil }

func (c *Calendar) FreeSlots(from, to, minLength int) []Slot { return nil }
