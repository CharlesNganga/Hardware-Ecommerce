from django.http import HttpResponse
from django.shortcuts import render

from catalog.models import Brand, Category, Product

HOME_PRODUCTS = 8


def home(request):
    tab = "new" if request.GET.get("tab") == "new" else "featured"
    products = Product.objects.filter(is_active=True).select_related("category", "brand")
    if tab == "new":
        products = products.order_by("-created_at", "name")
    else:
        products = products.filter(is_featured=True).order_by("name")
    context = {
        "tab": tab,
        "products": products[:HOME_PRODUCTS],
        # Banner tiles: the first three categories, so no invented promotions.
        "tiles": Category.objects.all()[:3],
        "brands": Brand.objects.filter(products__is_active=True).distinct()[:6],
    }
    return render(request, "pages/home.html", context)


def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /cart/",
        "Disallow: /search/",
        f"Sitemap: {request.scheme}://{request.get_host()}/sitemap.xml",
        "",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")
