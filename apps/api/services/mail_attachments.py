"""Extra PDFs that go with a mail (DD6): stored when the mail is queued, checked when it is sent."""

from __future__ import annotations

import hashlib
import uuid

from . import quote_service as qs
from . import s3_service


def store(company_id: uuid.UUID, folder: str, name: str, pdf: bytes) -> dict[str, str]:
    """Keep the file; returns what the worker needs to attach it."""
    digest = hashlib.sha256(pdf).hexdigest()
    key = f"documents/{company_id}/{folder}/{digest[:16]}.pdf"
    s3_service.put_object(key, pdf, content_type="application/pdf")
    return {"key": key, "sha256": digest, "name": name}


def fetch(key: str, sha256: str) -> bytes:
    """The stored file, checked against the hash written when it was made."""
    body = s3_service.get_s3_client().get_object(Bucket=s3_service.settings.s3_bucket, Key=key)["Body"].read()
    if hashlib.sha256(body).hexdigest() != sha256:
        raise qs.QuoteError("A stored attachment no longer matches the file made for it. Tell your administrator.")
    return body
