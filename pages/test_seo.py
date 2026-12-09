from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from catalog.models import Category, Product


class SeoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="Tools", slug="tools")
        cls.live = Product.objects.create(
            category=cls.category,
            name="Hammer",
            slug="hammer",
            price=Decimal("500"),
            stock_on_hand=5,
        )
        cls.hidden = Product.objects.create(
            category=cls.category,
            name="Secret",
            slug="secret",
            price=Decimal("500"),
            stock_on_hand=5,
            is_active=False,
        )

    def test_robots_txt(self):
        response = self.client.get("/robots.txt")
        self.assertEqual(response["Content-Type"], "text/plain")
        body = response.content.decode()
        self.assertIn("Disallow: /admin/", body)
        self.assertIn("Disallow: /cart/", body)
        self.assertIn("Disallow: /search/", body)
        self.assertIn("Sitemap: http://testserver/sitemap.xml", body)

    def test_sitemap_lists_public_pages_only(self):
        body = self.client.get("/sitemap.xml").content.decode()
        for path in ("/", "/products/", "/category/tools/", "/product/hammer/"):
            self.assertIn(f"http://testserver{path}</loc>", body)
        self.assertNotIn("/product/secret/", body)
        self.assertNotIn("/cart/", body)
        self.assertNotIn("/search/", body)

    def test_canonical_drops_query_string(self):
        body = self.client.get("/products/?utm_source=x").content.decode()
        self.assertIn('<link rel="canonical" href="http://testserver/products/">', body)

    def test_canonical_keeps_page_number(self):
        for i in range(13):
            Product.objects.create(
                category=self.category,
                name=f"Nail {i}",
                slug=f"nail-{i}",
                price=Decimal("5"),
                stock_on_hand=1,
            )
        body = self.client.get("/products/?page=2").content.decode()
        self.assertIn('href="http://testserver/products/?page=2"', body)

    def test_product_page_canonical(self):
        body = self.client.get("/product/hammer/").content.decode()
        self.assertIn('rel="canonical" href="http://testserver/product/hammer/"', body)

    def test_search_and_cart_are_noindex(self):
        self.assertContains(self.client.get(reverse("catalog:search") + "?q=hammer"), "noindex")
        self.assertContains(self.client.get(reverse("orders:cart")), "noindex")

    def test_normal_pages_are_indexable(self):
        self.assertNotContains(self.client.get("/products/"), "noindex")
        self.assertNotContains(self.client.get("/"), "noindex")
