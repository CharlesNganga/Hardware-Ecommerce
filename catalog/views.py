from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .models import Category, Product

PAGE_SIZE = 12


def active_products():
    return Product.objects.filter(is_active=True).select_related("category", "brand")


def filter_by_terms(products, query):
    """Every word must match the name, local-name keywords, brand or category."""
    for term in query.split():
        products = products.filter(
            Q(name__icontains=term)
            | Q(keywords__icontains=term)
            | Q(brand__name__icontains=term)
            | Q(category__name__icontains=term)
        )
    return products


def render_listing(request, products, **context):
    page = Paginator(products.order_by("name"), PAGE_SIZE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    context.update(page_obj=page, products=page.object_list, qs_base=params.urlencode())
    return render(request, "catalog/product_list.html", context)


def product_list(request):
    products = active_products()
    brand = request.GET.get("brand", "")
    if brand:
        products = products.filter(brand__slug=brand)
    return render_listing(request, products, title="All products")


def category_detail(request, slug):
    category = get_object_or_404(Category, slug=slug)
    products = active_products().filter(category=category)
    return render_listing(request, products, title=category.name, category=category)


def search(request):
    query = request.GET.get("q", "").strip()[:100]
    category_slug = request.GET.get("category", "")
    if not query and not category_slug:
        return redirect("catalog:products")
    products = active_products()
    if category_slug:
        products = products.filter(category__slug=category_slug)
    products = filter_by_terms(products, query)
    title = f"Results for “{query}”" if query else "Search results"
    return render_listing(
        request, products, title=title, q=query, search_category=category_slug, is_search=True
    )


def product_detail(request, slug):
    product = get_object_or_404(active_products(), slug=slug)
    related = active_products().filter(category=product.category).exclude(pk=product.pk)[:4]
    return render(request, "catalog/product_detail.html", {"product": product, "related": related})
