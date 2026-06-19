from certforge.ingest.chunker import chunk_text


def test_chunking_maps_domain_and_keeps_section():
    text = "# VLAN Basics\n\nAn access port belongs to one VLAN. A trunk port carries multiple VLANs."
    chunks = chunk_text(text, max_tokens=20, overlap=3)
    assert chunks
    assert chunks[0].section_title == "VLAN Basics"
    assert chunks[0].ccna_domain == "Network Access"


def test_chunking_propagates_page_markers():
    text = "Page 3\n\nVLAN Basics\n\nA trunk port carries traffic for multiple VLANs."
    chunks = chunk_text(text, max_tokens=20, overlap=3)
    assert chunks[0].page_number == 3
