package shop

// Shop holds the orders and the inventory.
type Shop struct {
	Inventory *Inventory
	orders    []*Order
}

func NewShop(inventory *Inventory) *Shop { return &Shop{Inventory: inventory} }

func (s *Shop) AddOrder(order *Order) { s.orders = append(s.orders, order) }

// Orders returns all orders in the order in which they were created.
func (s *Shop) Orders() []*Order { return append([]*Order{}, s.orders...) }

func (s *Shop) find(orderID string) *Order {
	for _, o := range s.orders {
		if o.ID == orderID {
			return o
		}
	}
	return nil
}

// Ship ships the complete order. It returns false if something is missing.
func (s *Shop) Ship(orderID string) (bool, error) {
	order := s.find(orderID)
	if order == nil {
		return false, ErrUnknown
	}
	if order.Shipped {
		return false, nil
	}
	for _, line := range order.Lines {
		if s.Inventory.Available(line.SKU) < line.Quantity {
			return false, nil
		}
	}
	for _, line := range order.Lines {
		if err := s.Inventory.Remove(line.SKU, line.Quantity); err != nil {
			return false, err
		}
	}
	order.Shipped = true
	return true, nil
}
