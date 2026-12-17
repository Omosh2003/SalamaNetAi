from rest_framework import generics, permissions, serializers as drf_serializers
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from core import stats
from scanner.models import DocumentAnalysis, Incident, MessageAnalysis, Scan
from scanner.workflow import record_document_scan, record_message_scan, record_url_scan

from .throttles import AnalysisThrottle
from .serializers import (DocumentSerializer, DocumentUploadSerializer, IncidentDetailSerializer, IncidentSerializer,
                          MessageSerializer, ScanSerializer)


class URLScanAPI(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [AnalysisThrottle]

    def post(self, request):
        s = ScanSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        obj = record_url_scan(request.user, s.validated_data['submitted_url'], request)
        return Response(ScanSerializer(obj).data, status=201)


class MessageScanAPI(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [AnalysisThrottle]

    def post(self, request):
        s = MessageSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        obj = record_message_scan(request.user, d.get('message_type', 'sms'), d.get('subject', ''), d['content'], request)
        return Response(MessageSerializer(obj).data, status=201)


class DocumentScanAPI(APIView):
    """multipart/form-data upload with a single `file` field."""
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        s = DocumentUploadSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            obj = record_document_scan(request.user, s.validated_data['file'], request)
        except ValueError as exc:
            raise drf_serializers.ValidationError({'file': [str(exc)]})
        return Response(DocumentSerializer(obj).data, status=201)


class ScanListAPI(generics.ListAPIView):
    serializer_class = ScanSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Scan.objects.filter(user=self.request.user)


class ScanDetailAPI(generics.RetrieveAPIView):
    serializer_class = ScanSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Scan.objects.filter(user=self.request.user)


class MessageListAPI(generics.ListAPIView):
    serializer_class = MessageSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return MessageAnalysis.objects.filter(user=self.request.user)


class DocumentListAPI(generics.ListAPIView):
    serializer_class = DocumentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return DocumentAnalysis.objects.filter(user=self.request.user)


class IncidentListCreateAPI(generics.ListCreateAPIView):
    serializer_class = IncidentSerializer
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def get_queryset(self):
        return Incident.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        incident = serializer.save(user=self.request.user)
        incident.apply_status(incident.status)
        incident.save()
        incident.log('created', 'Incident reported through the API.')


class IncidentDetailAPI(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = IncidentDetailSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Incident.objects.filter(user=self.request.user)

    def perform_update(self, serializer):
        before = self.get_object()
        old_status, old_sev = before.status, before.severity
        incident = serializer.save()
        incident.apply_status(incident.status)
        incident.save()
        if old_status != incident.status:
            incident.log('status', f'Status changed to {incident.get_status_display()}.')
        if old_sev != incident.severity:
            incident.log('severity', f'Severity changed to {incident.get_severity_display()}.')


class StatsAPI(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response({'summary': stats.summary(request.user), 'activity': stats.daily_activity(request.user, 14)})
