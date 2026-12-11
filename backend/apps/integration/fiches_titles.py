from apps.integration.models import RecipeSnapshot


def _normalize_title(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    # Some legacy fiches exports contain UTF-8 bytes interpreted as latin1.
    if "Ã" in text:
        try:
            fixed = text.encode("latin1").decode("utf-8")
            if fixed:
                return fixed
        except (UnicodeEncodeError, UnicodeDecodeError):
            return text
    return text


def fetch_recipe_titles(organization_id, query: str = "", limit: int = 30) -> list[dict[str, object]]:
    """Recipe titles for menus, from the snapshots imported through the Fiches API.

    Fiches archived or deleted in Fiches (``source_active`` false) are not suggested.
    """
    limit = max(1, min(limit, 2000))
    query = query.strip()

    queryset = RecipeSnapshot.objects.filter(organization_id=organization_id, source_active=True).values(
        "fiche_product_id", "title", "portions", "category"
    )
    if query:
        queryset = queryset.filter(title__icontains=query)
    titles = queryset.order_by("title").distinct()[:limit]
    return [
        {
            "fiche_product_id": str(item["fiche_product_id"]),
            "title": _normalize_title(item["title"]),
            "portions": item.get("portions"),
            "category": _normalize_title(item.get("category")),
        }
        for item in titles
        if item.get("title")
    ]
