from django.urls import path

from .views import article, index

urlpatterns = [
    path('', index, name='education'),
    path('<slug:slug>/', article, name='education_article'),
]
