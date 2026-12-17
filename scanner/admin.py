from django.contrib import admin
from .models import Scan,DocumentAnalysis,MessageAnalysis,Incident
@admin.register(Scan)
class ScanAdmin(admin.ModelAdmin): list_display=('normalized_host','user','verdict','score','created_at'); list_filter=('verdict','created_at'); search_fields=('normalized_host','submitted_url','user__username')
@admin.register(DocumentAnalysis)
class DocumentAdmin(admin.ModelAdmin): list_display=('original_name','user','verdict','score','created_at'); search_fields=('original_name','sha256','user__username')
@admin.register(MessageAnalysis)
class MessageAdmin(admin.ModelAdmin): list_display=('message_type','user','verdict','score','created_at')
@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin): list_display=('title','user','severity','status','created_at'); list_filter=('severity','status')
