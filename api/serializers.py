from rest_framework import serializers

from scanner.models import DocumentAnalysis, Incident, IncidentEvent, MessageAnalysis, Scan


class ScanSerializer(serializers.ModelSerializer):
    risk_level = serializers.CharField(read_only=True)
    risk_label = serializers.CharField(read_only=True)

    class Meta:
        model = Scan
        fields = ['id', 'submitted_url', 'normalized_host', 'verdict', 'score', 'findings', 'risk_level', 'risk_label', 'created_at']
        read_only_fields = ['id', 'normalized_host', 'verdict', 'score', 'findings', 'created_at']


class MessageSerializer(serializers.ModelSerializer):
    risk_level = serializers.CharField(read_only=True)
    risk_label = serializers.CharField(read_only=True)

    class Meta:
        model = MessageAnalysis
        fields = ['id', 'message_type', 'subject', 'content', 'verdict', 'score', 'findings', 'risk_level', 'risk_label', 'created_at']
        read_only_fields = ['id', 'verdict', 'score', 'findings', 'created_at']


class DocumentSerializer(serializers.ModelSerializer):
    risk_level = serializers.CharField(read_only=True)
    risk_label = serializers.CharField(read_only=True)

    class Meta:
        model = DocumentAnalysis
        fields = ['id', 'original_name', 'file_size', 'sha256', 'detected_type', 'verdict', 'score', 'findings',
                  'risk_level', 'risk_label', 'created_at']
        read_only_fields = fields


class DocumentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()


class IncidentEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = IncidentEvent
        fields = ['kind', 'message', 'created_at']


class IncidentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Incident
        fields = ['id', 'title', 'description', 'severity', 'status', 'source_kind', 'source_id', 'resolved_at', 'created_at', 'updated_at']
        read_only_fields = ['id', 'source_kind', 'source_id', 'resolved_at', 'created_at', 'updated_at']


class IncidentDetailSerializer(IncidentSerializer):
    events = IncidentEventSerializer(many=True, read_only=True)

    class Meta(IncidentSerializer.Meta):
        fields = IncidentSerializer.Meta.fields + ['events']
