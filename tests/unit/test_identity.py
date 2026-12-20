"""Brief §5.1 — identity. The first required test: same name, two tenants, never merged."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ucio.identity import ABSENT, UNKNOWN, IdentityError, IdentityKey, resource_id


def test_same_named_resources_in_two_tenants_never_merge():
    a = resource_id("demo-freight", "kubernetes", ABSENT, "cluster-uid-1", "apps/v1/Deployment", "uid-0001")
    b = resource_id("demo-rival", "kubernetes", ABSENT, "cluster-uid-1", "apps/v1/Deployment", "uid-0001")
    assert a != b
    assert a.startswith("r_") and "demo" not in a and "uid-0001" not in a  # opaque


def test_identity_is_deterministic():
    args = ("demo-freight", "aws", "aws", "111111111111/us-east-1", "AWS::EC2::Instance", "i-00000000000000001")
    assert resource_id(*args) == resource_id(*args)


def test_absent_and_unknown_are_distinct_and_distinct_from_strings():
    base = ("t", "gcp", ABSENT)
    ids = {
        resource_id(*base, ABSENT, "compute.googleapis.com/Network", "n1"),
        resource_id(*base, UNKNOWN, "compute.googleapis.com/Network", "n1"),
        resource_id(*base, "absent", "compute.googleapis.com/Network", "n1"),
        resource_id(*base, "unknown", "compute.googleapis.com/Network", "n1"),
    }
    assert len(ids) == 4


def test_case_sensitivity_follows_the_provider():
    # Azure resource IDs are case-insensitive.
    az1 = resource_id("t", "azure", "AzureCloud", "Sub-1", "Microsoft.Compute/virtualMachines", "/subscriptions/S/rg/VM1")
    az2 = resource_id("t", "azure", "AzureCloud", "sub-1", "microsoft.compute/virtualmachines", "/SUBSCRIPTIONS/s/RG/vm1/")
    assert az1 == az2
    # Google Cloud / AWS / Kubernetes identifiers are case-sensitive.
    g1 = resource_id("t", "gcp", ABSENT, "p", "storage.googleapis.com/Bucket", "Bucket-A")
    g2 = resource_id("t", "gcp", ABSENT, "p", "storage.googleapis.com/Bucket", "bucket-a")
    assert g1 != g2


def test_region_only_matters_when_encoded_in_scope():
    regional_a = resource_id("t", "aws", "aws", "111/us-east-1", "AWS::EC2::Instance", "i-1")
    regional_b = resource_id("t", "aws", "aws", "111/us-west-2", "AWS::EC2::Instance", "i-1")
    assert regional_a != regional_b
    global_bucket = IdentityKey("t", "aws", "aws", ABSENT, "AWS::S3::Bucket", "freight-docs")
    assert '["m","absent"]' in global_bucket.canonical()


def test_kubernetes_uid_incarnation_distinguishes_name_reuse():
    # namespace/name reused after deletion: a new UID is a new resource.
    first = resource_id("t", "kubernetes", ABSENT, "cluster-1", "apps/v1/Deployment", "uid-a")
    second = resource_id("t", "kubernetes", ABSENT, "cluster-1", "apps/v1/Deployment", "uid-b")
    assert first != second
    # Providers whose native ID can be reused carry an explicit incarnation.
    i1 = resource_id("t", "aws", "aws", ABSENT, "AWS::S3::Bucket", "name", "2026-01-01T00:00:00Z")
    i2 = resource_id("t", "aws", "aws", ABSENT, "AWS::S3::Bucket", "name", "2026-02-01T00:00:00Z")
    assert i1 != i2


def test_missing_required_component_is_rejected():
    with pytest.raises(IdentityError):
        resource_id("", "aws", "aws", ABSENT, "AWS::S3::Bucket", "x")
    with pytest.raises(IdentityError):
        resource_id("t", "not-a-provider", ABSENT, ABSENT, "k", "x")
    with pytest.raises(IdentityError):
        resource_id("t", "aws", "aws", ABSENT, "AWS::S3::Bucket", "")


_text = st.text(min_size=1, max_size=12)


@given(_text, _text, _text, _text)
def test_encoding_is_unambiguous_across_component_boundaries(a, b, c, d):
    """Concatenation ambiguity must not exist: differing tuples give differing canonical forms."""
    k1 = IdentityKey("t", "gcp", ABSENT, a, b, c + d)
    k2 = IdentityKey("t", "gcp", ABSENT, a, b + c, d)
    if (b, c + d) != (b + c, d):
        assert k1.canonical() != k2.canonical()


@given(_text, _text)
def test_tenant_always_separates(t1, t2):
    if t1 != t2:
        assert resource_id(t1, "aws", "aws", ABSENT, "K", "id") != resource_id(t2, "aws", "aws", ABSENT, "K", "id")
