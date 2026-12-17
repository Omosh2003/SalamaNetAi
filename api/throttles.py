from rest_framework.throttling import UserRateThrottle


class AnalysisThrottle(UserRateThrottle):
    """Strict limit for operations that run an analysis (URL, message, document scans)."""
    scope = "analysis"


class UploadThrottle(UserRateThrottle):
    """Limit for dataset uploads."""
    scope = "upload"
