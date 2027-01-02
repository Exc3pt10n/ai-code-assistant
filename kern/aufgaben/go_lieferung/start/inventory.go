package shop

import "errors"

// Errors of the inventory and the shop.
var (
	ErrQuantity  = errors.New("quantity must be at least 1")
	ErrStock     = errors.New("not enough in stock")
	ErrUnknown   = errors.New("unknown order")
	ErrCancelled = errors.New("order is cancelled")
)

// Inventory is the stock per article.
type Inventory struct {
	stock map[string]int
}

func NewInventory() *Inventory { return &Inventory{stock: map[string]int{}} }

func (i *Inventory) Available(sku string) int { return i.stock[sku] }

func (i *Inventory) Add(sku string, quantity int) error {
	if quantity < 1 {
		return ErrQuantity
	}
	i.stock[sku] += quantity
	return nil
}

func (i *Inventory) Remove(sku string, quantity int) error {
	if quantity < 1 {
		return ErrQuantity
	}
	if quantity > i.stock[sku] {
		return ErrStock
	}
	i.stock[sku] -= quantity
	return nil
}
