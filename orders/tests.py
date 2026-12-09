from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils.text import slugify

from catalog.models import Category, Product

from .cart import MAX_QUANTITY_PER_LINE, Cart


def make_product(name, **kwargs):
    category, _ = Category.objects.get_or_create(name="Tools", defaults={"slug": "tools"})
    defaults = {"slug": slugify(name), "price": Decimal("100.00"), "stock_on_hand": 10}
    defaults.update(kwargs)
    return Product.objects.create(category=category, name=name, **defaults)


class CartTestCase(TestCase):
    def add(self, product, quantity=1, **extra):
        return self.client.post(
            reverse("orders:cart_add", args=[product.pk]), {"quantity": quantity, **extra}
        )

    def session_cart(self):
        return self.client.session.get("cart", {})


class AddToCartTests(CartTestCase):
    def test_add_puts_product_in_session_and_redirects_to_cart(self):
        product = make_product("Hammer")
        response = self.add(product, 2)
        self.assertRedirects(response, reverse("orders:cart"))
        self.assertEqual(self.session_cart(), {str(product.pk): 2})

    def test_adding_again_increases_quantity(self):
        product = make_product("Hammer")
        self.add(product, 2)
        self.add(product, 3)
        self.assertEqual(self.session_cart(), {str(product.pk): 5})

    def test_quantity_is_capped_by_available_stock(self):
        product = make_product("Cement", stock_on_hand=3)
        response = self.add(product, 5, next="/products/")
        self.assertEqual(self.session_cart(), {str(product.pk): 3})
        follow = self.client.get(response["Location"])
        self.assertContains(follow, "We do not have that many")

    def test_quantity_is_capped_per_line(self):
        product = make_product("Nails", stock_on_hand=5000)
        self.add(product, MAX_QUANTITY_PER_LINE + 10)
        self.assertEqual(self.session_cart(), {str(product.pk): MAX_QUANTITY_PER_LINE})

    def test_out_of_stock_cannot_be_added(self):
        product = make_product("Padlock", stock_on_hand=0)
        response = self.add(product)
        self.assertEqual(self.session_cart(), {})
        self.assertContains(self.client.get(response["Location"]), "is out of stock")

    def test_inactive_product_cannot_be_added(self):
        product = make_product("Old", is_active=False)
        self.add(product)
        self.assertEqual(self.session_cart(), {})

    def test_invalid_quantities_are_rejected(self):
        product = make_product("Hammer")
        for bad in ("0", "-2", "abc", ""):
            with self.subTest(quantity=bad):
                self.add(product, bad)
                self.assertEqual(self.session_cart(), {})

    def test_unknown_product_is_404(self):
        self.assertEqual(self.client.post("/cart/add/9999/", {"quantity": 1}).status_code, 404)

    def test_get_is_not_allowed(self):
        product = make_product("Hammer")
        response = self.client.get(reverse("orders:cart_add", args=[product.pk]))
        self.assertEqual(response.status_code, 405)

    def test_next_redirects_back_to_the_page(self):
        product = make_product("Hammer")
        response = self.add(product, next="/products/?page=2")
        self.assertRedirects(response, "/products/?page=2", fetch_redirect_response=False)

    def test_external_next_is_ignored(self):
        product = make_product("Hammer")
        response = self.add(product, next="https://evil.example/")
        self.assertRedirects(response, reverse("orders:cart"))

    def test_adding_never_changes_stock(self):
        product = make_product("Hammer", stock_on_hand=10)
        self.add(product, 4)
        product.refresh_from_db()
        self.assertEqual(product.stock_on_hand, 10)

    def test_carts_are_per_session(self):
        product = make_product("Hammer")
        self.add(product, 2)
        other = self.client_class()
        self.assertContains(other.get(reverse("orders:cart")), "Your cart is empty")


class UpdateAndRemoveTests(CartTestCase):
    def setUp(self):
        self.product = make_product("Hammer", stock_on_hand=10)
        self.add(self.product, 2)

    def update(self, quantity):
        return self.client.post(
            reverse("orders:cart_update", args=[self.product.pk]), {"quantity": quantity}
        )

    def test_update_sets_exact_quantity(self):
        self.update(7)
        self.assertEqual(self.session_cart(), {str(self.product.pk): 7})

    def test_update_to_zero_removes(self):
        self.update(0)
        self.assertEqual(self.session_cart(), {})

    def test_update_above_stock_is_lowered_with_a_warning(self):
        response = self.update(50)
        self.assertEqual(self.session_cart(), {str(self.product.pk): 10})
        self.assertContains(self.client.get(response["Location"]), "most we can supply")

    def test_update_rejects_garbage(self):
        self.update("abc")
        self.assertEqual(self.session_cart(), {str(self.product.pk): 2})

    def test_remove(self):
        self.client.post(reverse("orders:cart_remove", args=[self.product.pk]))
        self.assertEqual(self.session_cart(), {})

    def test_removing_something_not_in_cart_is_harmless(self):
        response = self.client.post(reverse("orders:cart_remove", args=[424242]))
        self.assertEqual(response.status_code, 302)


class CartMoneyTests(CartTestCase):
    def test_line_totals_and_subtotal_are_exact_decimals(self):
        a = make_product("Rope", price=Decimal("850.50"))
        b = make_product("Tape", price=Decimal("100.25"))
        self.add(a, 3)
        self.add(b, 2)
        cart = Cart(self.client.session)
        lines = cart.lines()
        self.assertEqual(
            [line.line_total for line in lines], [Decimal("2551.50"), Decimal("200.50")]
        )
        subtotal = cart.subtotal(lines)
        self.assertEqual(subtotal, Decimal("2752.00"))
        self.assertIsInstance(subtotal, Decimal)

    def test_cart_page_shows_formatted_totals(self):
        a = make_product("Rope", price=Decimal("850.50"))
        self.add(a, 3)
        response = self.client.get(reverse("orders:cart"))
        self.assertContains(response, "KES 2,551.50")
        self.assertContains(response, "Subtotal")

    def test_empty_cart_subtotal_is_zero(self):
        self.assertEqual(Cart(self.client.session).subtotal([]), Decimal("0"))


class CartPageTests(CartTestCase):
    def test_empty_cart_page(self):
        response = self.client.get(reverse("orders:cart"))
        self.assertContains(response, "Your cart is empty")

    def test_page_lists_lines(self):
        product = make_product("Hammer")
        self.add(product, 2)
        response = self.client.get(reverse("orders:cart"))
        self.assertContains(response, "Hammer")
        self.assertContains(response, "Your cart (2 items)")

    def test_inactive_items_are_removed_with_a_message(self):
        product = make_product("Hammer")
        self.add(product)
        Product.objects.filter(pk=product.pk).update(is_active=False)
        response = self.client.get(reverse("orders:cart"))
        self.assertContains(response, "no longer available")
        self.assertEqual(self.session_cart(), {})

    def test_stock_drop_flags_the_line_and_blocks_checkout(self):
        product = make_product("Hammer", stock_on_hand=10)
        self.add(product, 5)
        Product.objects.filter(pk=product.pk).update(stock_on_hand=2)
        response = self.client.get(reverse("orders:cart"))
        self.assertContains(response, "less stock than you asked for")
        cart = Cart(self.client.session)
        self.assertFalse(cart.can_checkout(cart.lines()))

    def test_sold_out_line_is_flagged(self):
        product = make_product("Hammer", stock_on_hand=10)
        self.add(product)
        Product.objects.filter(pk=product.pk).update(stock_on_hand=0)
        self.assertContains(self.client.get(reverse("orders:cart")), "Out of stock. Remove it")

    def test_can_checkout_when_all_lines_ok(self):
        self.add(make_product("Hammer"), 2)
        cart = Cart(self.client.session)
        self.assertTrue(cart.can_checkout(cart.lines()))
        self.assertFalse(cart.can_checkout([]))


class StorefrontIntegrationTests(CartTestCase):
    def test_header_shows_item_count(self):
        product = make_product("Hammer")
        self.add(product, 3)
        response = self.client.get(reverse("pages:home"))
        self.assertContains(response, "Cart (3)")
        self.assertContains(response, 'aria-label="Cart, 3 items"')

    def test_header_count_starts_at_zero(self):
        self.assertContains(self.client.get(reverse("pages:home")), "Cart (0)")

    def test_cards_and_product_page_have_add_buttons(self):
        product = make_product("Hammer", is_featured=True)
        action = reverse("orders:cart_add", args=[product.pk])
        self.assertContains(self.client.get(reverse("pages:home")), action)
        self.assertContains(self.client.get(product.get_absolute_url()), action)

    def test_out_of_stock_product_shows_disabled_button(self):
        product = make_product("Padlock", stock_on_hand=0)
        response = self.client.get(product.get_absolute_url())
        self.assertNotContains(response, reverse("orders:cart_add", args=[product.pk]))
        self.assertContains(response, "disabled")

    def test_add_from_listing_returns_to_listing_with_confirmation(self):
        product = make_product("Hammer")
        response = self.add(product, next="/products/")
        page = self.client.get(response["Location"])
        self.assertContains(page, "Added Hammer to your cart.")
