package shop

// Line is one line of an order.
type Line struct {
	SKU       string
	Quantity  int
	UnitCents int
}

// Order is a customer order.
type Order struct {
	ID    string
	Lines []*Line
	Shipped bool
}
