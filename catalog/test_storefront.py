from datetime import timedelta
from decimal import Decimal

from django.template import Context, Template
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Brand, Category, Product


def make_product(category, name, **kwargs):
    from django.utils.text import slugify

    defaults = {"slug": slugify(name), "price": Decimal("100.00"), "stock_on_hand": 50}
    defaults.update(kwargs)
    return Product.objects.create(category=category, name=name, **defaults)


class AvailabilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="Tools", slug="tools")

    def status(self, stock, low=5):
        product = make_product(
            self.category, f"Item {stock}-{low}", stock_on_hand=stock, low_stock_level=low
        )
        return product.stock_status

    def test_zero_is_out(self):
        self.assertEqual(self.status(0), "out")

    def test_at_or_below_low_level_is_low(self):
        self.assertEqual(self.status(1), "low")
        self.assertEqual(self.status(5), "low")

    def test_above_low_level_is_in(self):
        self.assertEqual(self.status(6), "in")

    def test_new_means_added_in_last_30_days(self):
        product = make_product(self.category, "Fresh")
        self.assertTrue(product.is_new)
        Product.objects.filter(pk=product.pk).update(created_at=timezone.now() - timedelta(days=31))
        product.refresh_from_db()
        self.assertFalse(product.is_new)


class KesFilterTests(TestCase):
    def render(self, value):
        return Template("{% load shop %}{{ v|kes }}").render(Context({"v": value}))

    def test_whole_amounts_have_no_cents(self):
        self.assertEqual(self.render(Decimal("1250.00")), "KES 1,250")

    def test_cents_are_kept(self):
        self.assertEqual(self.render(Decimal("1250.50")), "KES 1,250.50")

    def test_large_amounts_use_separators(self):
        self.assertEqual(self.render(Decimal("1234567")), "KES 1,234,567")


class StorefrontTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.building = Category.objects.create(name="Building materials", slug="building-materials")
        cls.tools = Category.objects.create(name="Hand tools", slug="hand-tools")
        cls.brand = Brand.objects.create(name="Acme", slug="acme")
        cls.cement = make_product(
            cls.building, "Cement 50 kg", keywords="saruji", stock_on_hand=3, is_featured=True
        )
        cls.sheet = make_product(
            cls.building, "Roofing sheet 3 m", keywords="mabati", brand=cls.brand
        )
        cls.hammer = make_product(cls.tools, "Claw hammer", is_featured=True, stock_on_hand=0)
        cls.hidden = make_product(cls.tools, "Hidden hammer", is_active=False, keywords="mabati")


class SearchTests(StorefrontTestCase):
    def search(self, **params):
        return self.client.get(reverse("catalog:search"), params)

    def test_finds_by_name(self):
        self.assertContains(self.search(q="cement"), "Cement 50 kg")

    def test_finds_by_local_name_keyword(self):
        response = self.search(q="mabati")
        self.assertContains(response, "Roofing sheet 3 m")
        self.assertNotContains(response, "Cement 50 kg")

    def test_finds_by_brand_and_category_name(self):
        self.assertContains(self.search(q="acme"), "Roofing sheet 3 m")
        self.assertContains(self.search(q="hand tools"), "Claw hammer")

    def test_all_words_must_match(self):
        response = self.search(q="roofing cement")
        self.assertContains(response, "No products found")

    def test_inactive_products_never_appear(self):
        self.assertNotContains(self.search(q="mabati"), "Hidden hammer")

    def test_category_filter(self):
        response = self.search(q="m", category="hand-tools")
        self.assertContains(response, "Claw hammer")
        self.assertNotContains(response, "Cement 50 kg")

    def test_no_match_shows_empty_state(self):
        response = self.search(q="zzzz")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No products found")

    def test_empty_query_goes_to_all_products(self):
        self.assertRedirects(self.search(q=" "), reverse("catalog:products"))

    def test_query_is_escaped(self):
        response = self.search(q="<script>x</script>")
        self.assertNotContains(response, "<script>x</script>")


class ListingTests(StorefrontTestCase):
    def test_category_page_lists_only_its_active_products(self):
        response = self.client.get(self.building.get_absolute_url())
        self.assertContains(response, "Cement 50 kg")
        self.assertNotContains(response, "Claw hammer")
        self.assertEqual(response.context["page_obj"].paginator.count, 2)

    def test_unknown_category_is_404(self):
        self.assertEqual(self.client.get("/category/nope/").status_code, 404)

    def test_all_products_excludes_inactive(self):
        response = self.client.get(reverse("catalog:products"))
        self.assertNotContains(response, "Hidden hammer")
        self.assertEqual(response.context["page_obj"].paginator.count, 3)

    def test_brand_filter(self):
        response = self.client.get(reverse("catalog:products"), {"brand": "acme"})
        self.assertContains(response, "Roofing sheet 3 m")
        self.assertNotContains(response, "Cement 50 kg")

    def test_pagination(self):
        for n in range(12):  # plus the hammer from setup: 13 active products
            make_product(self.tools, f"Bulk {n:02d}")
        url = self.tools.get_absolute_url()
        first = self.client.get(url)
        self.assertEqual(len(first.context["products"]), 12)
        self.assertContains(first, "Page 1 of 2")
        second = self.client.get(url, {"page": 2})
        self.assertEqual(len(second.context["products"]), 1)

    def test_pagination_keeps_search_terms(self):
        for n in range(13):
            make_product(self.tools, f"Bulk hammer {n:02d}")
        response = self.client.get(reverse("catalog:search"), {"q": "hammer"})
        self.assertContains(response, "?q=hammer&amp;page=2")


class ProductPageTests(StorefrontTestCase):
    def test_shows_price_unit_and_status_word_not_number(self):
        response = self.client.get(self.cement.get_absolute_url())
        self.assertContains(response, "KES 100")
        self.assertContains(response, "/ piece")
        self.assertContains(response, "Low stock")
        self.assertNotContains(response, ">3<")

    def test_out_of_stock_label(self):
        self.assertContains(self.client.get(self.hammer.get_absolute_url()), "Out of stock")

    def test_inactive_product_is_404(self):
        self.assertEqual(self.client.get(self.hidden.get_absolute_url()).status_code, 404)

    def test_title_and_single_h1(self):
        response = self.client.get(self.cement.get_absolute_url())
        self.assertContains(response, "<title>Cement 50 kg |")
        self.assertEqual(response.content.decode().count("<h1"), 1)

    def test_related_products_are_same_category_and_exclude_self(self):
        response = self.client.get(self.cement.get_absolute_url())
        self.assertEqual(list(response.context["related"]), [self.sheet])


class HomePageContentTests(StorefrontTestCase):
    def test_featured_tab_is_default_and_lists_only_featured(self):
        response = self.client.get(reverse("pages:home"))
        self.assertEqual(response.context["tab"], "featured")
        self.assertEqual(
            {p.name for p in response.context["products"]}, {"Cement 50 kg", "Claw hammer"}
        )

    def test_new_tab_lists_latest_first_and_skips_inactive(self):
        response = self.client.get(reverse("pages:home"), {"tab": "new"})
        names = [p.name for p in response.context["products"]]
        self.assertEqual(names[0], "Claw hammer")
        self.assertNotIn("Hidden hammer", names)

    def test_unknown_tab_falls_back_to_featured(self):
        response = self.client.get(reverse("pages:home"), {"tab": "<x>"})
        self.assertEqual(response.context["tab"], "featured")

    def test_tiles_are_first_three_categories(self):
        Category.objects.create(name="Zinc", slug="zinc")
        Category.objects.create(name="Yard", slug="yard")
        response = self.client.get(reverse("pages:home"))
        self.assertEqual(
            [c.name for c in response.context["tiles"]],
            ["Building materials", "Hand tools", "Yard"],
        )

    def test_empty_shop_still_renders(self):
        Product.objects.all().delete()
        Category.objects.all().delete()
        response = self.client.get(reverse("pages:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No products here yet.")

    def test_header_has_search_form_and_category_menu(self):
        response = self.client.get(reverse("pages:home"))
        self.assertContains(response, 'role="search"')
        self.assertContains(response, 'href="/category/hand-tools/"')
