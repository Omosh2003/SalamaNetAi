from django.http import Http404
from django.shortcuts import render

from .content import ARTICLE_MAP, ARTICLES, CATEGORIES, CATEGORY_MAP, QUICK_TIPS


def index(request):
    active = request.GET.get("category", "")
    if active not in CATEGORY_MAP:
        active = ""
    articles = [a for a in ARTICLES if not active or a["category"] == active]
    for a in articles:
        a["category_label"], a["icon"] = CATEGORY_MAP[a["category"]]
    return render(request, "education/index.html", {
        "categories": CATEGORIES, "active": active, "articles": articles,
        "tips": QUICK_TIPS, "all_count": len(ARTICLES)})


def article(request, slug):
    a = ARTICLE_MAP.get(slug)
    if not a:
        raise Http404
    label, icon = CATEGORY_MAP[a["category"]]
    related = [x for x in ARTICLES if x["category"] == a["category"] and x["slug"] != slug][:3]
    return render(request, "education/article.html", {"a": a, "category_label": label, "icon": icon, "related": related})
