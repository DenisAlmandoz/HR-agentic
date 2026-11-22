"""Shared kernel for independently deployable HR AI services.

This package contains only cross-service infrastructure (contracts, HTTP client
behaviour, correlation IDs and error envelopes). It is a build-time library, not
a deployable service, and contains no business logic or data access.
"""
