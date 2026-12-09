from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from catalog.models import Product

from .cart import LIMITED, UNAVAILABLE, Cart

LIMITED_MESSAGE = "We do not have that many. Your cart now has the most we can supply."


def parse_quantity(value):
    try:
        quantity = int(value)
    except (TypeError, ValueError):
        return None
    return quantity if quantity >= 0 else None


def redirect_after(request, default="orders:cart"):
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect(default)


def cart_detail(request):
    cart = Cart(request.session)
    lines = cart.lines()
    if cart.removed_count:
        messages.warning(
            request, "Some items are no longer available and were removed from your cart."
        )
    context = {
        "lines": lines,
        "subtotal": cart.subtotal(lines),
    }
    return render(request, "orders/cart.html", context)


@require_POST
def cart_add(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    quantity = parse_quantity(request.POST.get("quantity", "1"))
    if not quantity:
        messages.error(request, "Enter a quantity of 1 or more.")
        return redirect_after(request)
    result = Cart(request.session).add(product, quantity)
    if result == UNAVAILABLE:
        messages.error(request, f"{product.name} is out of stock.")
    elif result == LIMITED:
        messages.warning(request, LIMITED_MESSAGE)
    else:
        messages.success(request, f"Added {product.name} to your cart.")
    return redirect_after(request)


@require_POST
def cart_update(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    quantity = parse_quantity(request.POST.get("quantity"))
    if quantity is None:
        messages.error(request, "Enter a quantity of 0 or more.")
        return redirect("orders:cart")
    result = Cart(request.session).set_quantity(product, quantity)
    if result == LIMITED:
        messages.warning(request, LIMITED_MESSAGE)
    return redirect("orders:cart")


@require_POST
def cart_remove(request, product_id):
    Cart(request.session).remove(product_id)
    return redirect("orders:cart")
