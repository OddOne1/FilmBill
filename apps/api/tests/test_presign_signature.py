"""Presigned download links use Signature Version 4 (storage swap, licences.md).

botocore signs a presigned GET in "us-east-1" with the legacy Version 2 query
form (`AWSAccessKeyId=…&Signature=…&Expires=…`) unless it is told otherwise.
MinIO accepts that; Garage and SeaweedFS refuse it as anonymous access, which
was observed against a real Garage while preparing the move to a self-hosted
store. The function under test is the real `generate_presigned_get_url`
(presigning is computed locally, so no store has to be running), and the
assertions are on the query parameters that are present, not on the absence of
the old ones.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from apps.api.config import settings
from apps.api.services import s3_service


def test_a_presigned_link_is_signed_with_signature_version_4(monkeypatch):
    monkeypatch.setattr(settings, "s3_storage", "minio")
    monkeypatch.setattr(settings, "s3_endpoint", "http://storage.internal:3900")
    monkeypatch.setattr(settings, "s3_public_endpoint", "https://files.example.test")
    monkeypatch.setattr(settings, "s3_region", "us-east-1")
    url = s3_service.generate_presigned_get_url("quotes/q.pdf", expires_in=600, download_filename="q.pdf")
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    # Rule 16: the browser-facing endpoint, https, path-style for a custom store.
    assert (parts.scheme, parts.netloc, parts.path) == ("https", "files.example.test", f"/{settings.s3_bucket}/quotes/q.pdf")
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["X-Amz-Expires"] == ["600"]
    assert len(query["X-Amz-Signature"][0]) == 64
    assert query["X-Amz-Credential"][0].endswith("/us-east-1/s3/aws4_request")
    assert query["response-content-disposition"] == ['attachment; filename="q.pdf"']
