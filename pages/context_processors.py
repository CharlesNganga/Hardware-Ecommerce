from django.conf import settings

from catalog.models import Category


def shop(request):
    # Replaced by the SiteSettings model in Phase 6.
    return {"shop_name": settings.SHOP_NAME, "nav_categories": Category.objects.all()}
