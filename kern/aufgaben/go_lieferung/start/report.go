package shop

import "strings"

// OpenValueCents is the value of all orders that have not been shipped.
func OpenValueCents(s *Shop) int {
	sum := 0
	for _, order := range s.Orders() {
		if !order.Shipped {
			for _, line := range order.Lines {
				sum += line.Quantity * line.UnitCents
			}
		}
	}
	return sum
}

// Summary returns one line per order.
func Summary(s *Shop) []string {
	out := []string{}
	for _, order := range s.Orders() {
		state := "open"
		if order.Shipped {
			state = "shipped"
		}
		out = append(out, order.ID+": "+state)
	}
	return out
}

// CSV exports all orders.
func CSV(s *Shop) string {
	var out strings.Builder
	out.WriteString("id;shipped\n")
	for _, order := range s.Orders() {
		shipped := "no"
		if order.Shipped {
			shipped = "yes"
		}
		out.WriteString(order.ID + ";" + shipped + "\n")
	}
	return out.String()
}
