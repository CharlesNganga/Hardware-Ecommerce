"""Session cart: product id -> quantity. No tables; the cart lives in the session.

Quantities are capped by what is available and by MAX_QUANTITY_PER_LINE (the cap
limits abuse of the 15-minute checkout hold planned for Phase 3). Nothing here
changes stock: stock only goes down when staff complete an order.
"""

from dataclasses import dataclass
from decimal import Decimal

from catalog.models import Product

SESSION_KEY = "cart"
MAX_QUANTITY_PER_LINE = 50

ADDED, LIMITED, UNAVAILABLE = "added", "limited", "unavailable"


@dataclass
class CartLine:
    product: Product
    quantity: int
    problem: str  # "", "out" (nothing available) or "short" (less available than asked)

    @property
    def line_total(self):
        return self.product.price * self.quantity


class Cart:
    def __init__(self, session):
        self.session = session
        stored = session.get(SESSION_KEY, {})
        self._items = {int(pk): int(qty) for pk, qty in stored.items() if int(qty) > 0}
        self.removed_count = 0

    def _save(self):
        self.session[SESSION_KEY] = {str(pk): qty for pk, qty in self._items.items()}
        self.session.modified = True

    @staticmethod
    def _allowed(product):
        return min(product.available_quantity, MAX_QUANTITY_PER_LINE)

    @property
    def count(self):
        return sum(self._items.values())

    def add(self, product, quantity=1):
        """Add to what is already in the cart. Returns ADDED, LIMITED or UNAVAILABLE."""
        if not product.is_active or product.available_quantity <= 0:
            return UNAVAILABLE
        wanted = self._items.get(product.pk, 0) + quantity
        allowed = self._allowed(product)
        self._items[product.pk] = min(wanted, allowed)
        self._save()
        return LIMITED if wanted > allowed else ADDED

    def set_quantity(self, product, quantity):
        """Set the exact quantity (0 removes). Returns LIMITED if it had to be lowered."""
        if quantity <= 0:
            self.remove(product.pk)
            return ADDED
        allowed = self._allowed(product)
        self._items[product.pk] = min(quantity, max(allowed, 1))
        self._save()
        return LIMITED if quantity > allowed else ADDED

    def remove(self, product_id):
        if self._items.pop(product_id, None) is not None:
            self._save()

    def lines(self):
        """Current lines. Products that are gone or switched off are dropped and counted."""
        products = Product.objects.filter(pk__in=self._items, is_active=True).select_related(
            "category", "brand"
        )
        by_id = {p.pk: p for p in products}
        lines = []
        for pk, quantity in list(self._items.items()):
            product = by_id.get(pk)
            if product is None:
                del self._items[pk]
                self.removed_count += 1
                continue
            available = product.available_quantity
            problem = "out" if available <= 0 else "short" if quantity > available else ""
            lines.append(CartLine(product, quantity, problem))
        if self.removed_count:
            self._save()
        return lines

    @staticmethod
    def subtotal(lines):
        return sum((line.line_total for line in lines), Decimal("0"))

    @staticmethod
    def can_checkout(lines):
        return bool(lines) and not any(line.problem for line in lines)
