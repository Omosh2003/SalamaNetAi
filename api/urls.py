from django.urls import path

from .views import (DocumentListAPI, DocumentScanAPI, IncidentDetailAPI, IncidentListCreateAPI, MessageListAPI,
                    MessageScanAPI, ScanDetailAPI, ScanListAPI, StatsAPI, URLScanAPI)

urlpatterns = [
    path('scans/url/', URLScanAPI.as_view(), name='api-url-scan'),
    path('scans/messages/', MessageScanAPI.as_view(), name='api-message-scan'),
    path('scans/documents/', DocumentScanAPI.as_view(), name='api-document-scan'),
    path('scans/', ScanListAPI.as_view(), name='api-scans'),
    path('scans/<int:pk>/', ScanDetailAPI.as_view(), name='api-scan-detail'),
    path('messages/', MessageListAPI.as_view(), name='api-messages'),
    path('documents/', DocumentListAPI.as_view(), name='api-documents'),
    path('incidents/', IncidentListCreateAPI.as_view(), name='api-incidents'),
    path('incidents/<int:pk>/', IncidentDetailAPI.as_view(), name='api-incident-detail'),
    path('stats/', StatsAPI.as_view(), name='api-stats'),
]
