import hashlib
import hmac

from redpen.github.signature import verify_signature


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_valid_signature():
    assert verify_signature("s3cret", b"{}", sign("s3cret", b"{}"))


def test_wrong_secret():
    assert not verify_signature("s3cret", b"{}", sign("other", b"{}"))


def test_missing_header_or_secret():
    assert not verify_signature("s3cret", b"{}", None)
    assert not verify_signature("", b"{}", sign("", b"{}"))
    assert not verify_signature("s3cret", b"{}", "sha1=abc")
