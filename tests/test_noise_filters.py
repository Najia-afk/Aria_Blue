"""Noise filter behavior tests — verify that noise/test payloads are properly rejected.

The API has silent noise filters that return {skipped: true} instead of errors.
These tests verify the filters work correctly for each domain.
"""
import pytest


class TestSocialNoiseFilter:
    """Social noise filter blocks test-like payloads."""

    def test_test_post_content_blocked(self, api):
        """POST /social with 'test post' content → skipped."""
        r = api.post("/social", json={"content": "test post for verification"})
        if r.status_code in (502, 503):
            pytest.skip("social service unavailable")
        assert r.status_code in (200, 201)
        data = r.json()
        assert data.get("skipped") is True, f"Expected skipped=true, got: {data}"

    def test_metadata_test_flag_blocked(self, api):
        """POST /social with metadata.test=true → skipped."""
        r = api.post("/social", json={
            "content": "Legitimate looking content",
            "metadata": {"test": True},
        })
        if r.status_code in (502, 503):
            pytest.skip("social service unavailable")
        assert r.status_code in (200, 201)
        data = r.json()
        assert data.get("skipped") is True, f"Expected skipped=true, got: {data}"
