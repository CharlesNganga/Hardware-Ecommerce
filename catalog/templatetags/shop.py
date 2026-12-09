from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def kes(value):
    """Format a price as KES 1,250 (or KES 1,250.50 when it has cents)."""
    amount = Decimal(value)
    if amount == amount.to_integral_value():
        return f"KES {amount:,.0f}"
    return f"KES {amount:,.2f}"
