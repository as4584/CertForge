from certforge.app.models import RetrievedChunk
from certforge.truth.claim_check import split_claims
from certforge.truth.verifier import verify_claims


def test_unsupported_claim_detection():
    chunks = [RetrievedChunk(1, "Cisco", 1, "Doc", None, "Network Access", "Access ports carry traffic for one VLAN.", 1.0)]
    results = verify_claims("OSPF uses area 0 as a backbone.", chunks)
    assert results[0].status == "unsupported"


def test_split_claims_strips_citations():
    claims = split_claims("An access port belongs to one VLAN. [Sample, chunk 1]")
    assert claims == ["An access port belongs to one VLAN."]
