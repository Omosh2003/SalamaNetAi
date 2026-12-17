from django.urls import path

from . import views

app_name = 'payments'

urlpatterns = [
    path('', views.payment_home, name='home'),
    path('checkout/', views.mpesa_checkout, name='mpesa_checkout'),
    path('callback/', views.mpesa_callback, name='mpesa_callback'),
]