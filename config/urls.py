
from django.contrib import admin
from django.urls import include, path

from core import views as core_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', core_views.home, name='home'),
    path('dashboard/', core_views.dashboard, name='dashboard'),
    path('notifications/read/', core_views.notifications_read, name='notifications_read'),

    path('accounts/', include('accounts.urls')),
    path('accounts/', include('django.contrib.auth.urls')),

    path('scanner/', include('scanner.urls')),
    path('fraud/', include('transactions.web_urls')),
    path('education/', include('education.urls')),
    path('payments/', include('payments.urls')),

    path('api/v1/', include('api.urls')),
    path('api/v1/', include('transactions.urls')),
]

handler403 = 'core.views.handler403'
handler404 = 'core.views.handler404'
handler500 = 'core.views.handler500'
