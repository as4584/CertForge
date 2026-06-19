from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from certforge.ccna.domains import DOMAINS, map_ccna_domain

TRUSTED_TIER1_DOMAINS = {
    "cisco.com",
    "learningnetwork.cisco.com",
    "learningcontent.cisco.com",
    "netacad.com",
    "rfc-editor.org",
    "ietf.org",
}

REJECT_PATTERNS = {
    "dump",
    "dumps",
    "braindump",
    "brain-dump",
    "actual exam",
    "real exam questions",
    "leaked",
    "pass4sure",
    "examcollection",
}

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BLUEPRINT_PATH = PROJECT_ROOT / "data" / "blueprints" / "ccna_200_301_v1_1.json"
DEFAULT_CANDIDATES_PATH = Path("data/source_candidates/ccna_sources.jsonl")


@dataclass(frozen=True)
class BlueprintObjective:
    objective_id: str
    domain: str
    objective_text: str
    source_url: str
    source_title: str
    trust_tier: int
    notes: str


@dataclass(frozen=True)
class SourceCandidate:
    url: str
    title: str
    domain: str
    likely_objective_id: str
    trust_tier: int
    reason: str
    fetched_at: str
    status: str


CURATED_SEEDS = [
    {
        "url": "https://www.cisco.com/site/us/en/learn/training-certifications/certifications/enterprise/ccna/index.html",
        "title": "Cisco CCNA Certification",
        "domain": "Network Fundamentals",
        "likely_objective_id": "1.0",
        "reason": "Official Cisco CCNA certification page describing exam domains and resources.",
    },
    {
        "url": "https://learningnetwork.cisco.com/s/ccna-exam-topics",
        "title": "Cisco Learning Network CCNA Exam Topics",
        "domain": "Network Fundamentals",
        "likely_objective_id": "1.0",
        "reason": "Official Cisco Learning Network exam topics seed.",
    },
    {
        "url": "https://www.cisco.com/site/us/en/learn/training-certifications/certifications/enterprise/ccna/index.html#network-access",
        "title": "Cisco CCNA Certification - Network Access",
        "domain": "Network Access",
        "likely_objective_id": "2.0",
        "reason": "Official Cisco CCNA certification page seed for Network Access coverage.",
    },
    {
        "url": "https://www.cisco.com/site/us/en/learn/training-certifications/certifications/enterprise/ccna/index.html#ip-connectivity",
        "title": "Cisco CCNA Certification - IP Connectivity",
        "domain": "IP Connectivity",
        "likely_objective_id": "3.0",
        "reason": "Official Cisco CCNA certification page seed for IP Connectivity coverage.",
    },
    {
        "url": "https://www.cisco.com/site/us/en/learn/training-certifications/certifications/enterprise/ccna/index.html#ip-services",
        "title": "Cisco CCNA Certification - IP Services",
        "domain": "IP Services",
        "likely_objective_id": "4.0",
        "reason": "Official Cisco CCNA certification page seed for IP Services coverage.",
    },
    {
        "url": "https://www.cisco.com/site/us/en/learn/training-certifications/certifications/enterprise/ccna/index.html#security-fundamentals",
        "title": "Cisco CCNA Certification - Security Fundamentals",
        "domain": "Security Fundamentals",
        "likely_objective_id": "5.0",
        "reason": "Official Cisco CCNA certification page seed for Security Fundamentals coverage.",
    },
    {
        "url": "https://www.cisco.com/site/us/en/learn/training-certifications/certifications/enterprise/ccna/index.html#automation-programmability",
        "title": "Cisco CCNA Certification - Automation and Programmability",
        "domain": "Automation and Programmability",
        "likely_objective_id": "6.0",
        "reason": "Official Cisco CCNA certification page seed for Automation and Programmability coverage.",
    },
    {
        "url": "https://www.rfc-editor.org/rfc/rfc8200",
        "title": "RFC 8200 IPv6 Specification",
        "domain": "Network Fundamentals",
        "likely_objective_id": "1.8",
        "reason": "Official RFC source for IPv6 fundamentals.",
    },
    {
        "url": "https://www.rfc-editor.org/rfc/rfc2131",
        "title": "RFC 2131 Dynamic Host Configuration Protocol",
        "domain": "IP Services",
        "likely_objective_id": "4.3",
        "reason": "Official RFC source for DHCP.",
    },
    {
        "url": "https://www.rfc-editor.org/rfc/rfc2328",
        "title": "RFC 2328 OSPF Version 2",
        "domain": "IP Connectivity",
        "likely_objective_id": "3.4",
        "reason": "Official RFC source for OSPFv2.",
    },
]


def is_exam_dump_like(url: str, title: str = "") -> bool:
    text = f"{url} {title}".lower()
    return any(pattern in text for pattern in REJECT_PATTERNS)


def normalized_domain(url: str) -> str:
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def is_whitelisted_tier1_url(url: str) -> bool:
    host = normalized_domain(url)
    return host in TRUSTED_TIER1_DOMAINS or any(host.endswith(f".{domain}") for domain in TRUSTED_TIER1_DOMAINS)


def classify_candidate(url: str, title: str = "") -> tuple[int, str, str]:
    if is_exam_dump_like(url, title):
        return 5, "rejected", "Rejected: exam dump, leaked-question, or actual-exam wording detected."
    if is_whitelisted_tier1_url(url):
        return 1, "pending_review", "Accepted as Tier 1 candidate from whitelisted official domain."
    return 4, "rejected", "Rejected or low trust: source is not on the Tier 1 official-domain whitelist."


def load_blueprint(path: Path = DEFAULT_BLUEPRINT_PATH) -> list[BlueprintObjective]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [BlueprintObjective(**item) for item in data["objectives"]]


def map_objective(text: str, domain: str | None = None, blueprint: list[BlueprintObjective] | None = None) -> str | None:
    objectives = blueprint or load_blueprint()
    mapped_domain = domain if domain and domain != "Unmapped" else map_ccna_domain(text)
    text_lower = text.lower()
    best: tuple[int, str | None] = (0, None)
    for objective in objectives:
        if mapped_domain != "Unmapped" and objective.domain != mapped_domain:
            continue
        if "dhcp" in text_lower and "dhcp" in objective.objective_text.lower():
            return objective.objective_id
        if "ospf" in text_lower and "ospf" in objective.objective_text.lower():
            return objective.objective_id
        if "vlan" in text_lower and "vlan" in objective.objective_text.lower():
            return objective.objective_id
        tokens = {
            token
            for token in objective.objective_text.lower().replace("/", " ").replace(",", " ").split()
            if len(token) > 3 and token not in {"server", "client", "mode", "using", "including", "describe", "configure", "verify", "explain"}
        }
        score = sum(1 for token in tokens if token in text_lower)
        if score > best[0]:
            best = (score, objective.objective_id)
    return best[1] if best[0] > 0 else None


def collect_candidates(cert: str, domain: str | None = None) -> list[SourceCandidate]:
    if cert.lower() != "ccna":
        raise ValueError("Only --cert ccna is currently supported")
    now = datetime.now(timezone.utc).isoformat()
    candidates: list[SourceCandidate] = []
    for seed in CURATED_SEEDS:
        if domain and seed["domain"] != domain:
            continue
        trust_tier, status, reason = classify_candidate(seed["url"], seed["title"])
        candidates.append(
            SourceCandidate(
                url=seed["url"],
                title=seed["title"],
                domain=seed["domain"],
                likely_objective_id=seed["likely_objective_id"],
                trust_tier=trust_tier,
                reason=f"{seed['reason']} {reason}",
                fetched_at=now,
                status=status,
            )
        )
    return candidates


def build_coverage_pack_candidates(cert: str) -> list[SourceCandidate]:
    if cert.lower() != "ccna":
        raise ValueError("Only --cert ccna is currently supported")
    now = datetime.now(timezone.utc).isoformat()
    candidates: dict[str, SourceCandidate] = {}
    for objective in load_blueprint():
        if objective.domain == "Unmapped":
            continue
        trust_tier, status, reason = classify_candidate(objective.source_url, objective.source_title)
        if status != "pending_review":
            continue
        if objective.source_url in candidates:
            continue
        candidates[objective.source_url] = SourceCandidate(
            url=objective.source_url,
            title=objective.source_title,
            domain=objective.domain,
            likely_objective_id=objective.objective_id,
            trust_tier=trust_tier,
            reason=f"Coverage pack seed for objective {objective.objective_id}. {reason}",
            fetched_at=now,
            status="pending_review",
        )
    return list(candidates.values())


def review_warning(candidate: SourceCandidate) -> str | None:
    if candidate.likely_objective_id.endswith(".0"):
        return "Broad domain seed; review carefully and expect some chunks to remain Unmapped."
    if "index.html" in candidate.url:
        return "Broad certification page; objective mapping may be weak until more focused docs are added."
    if candidate.trust_tier != 1:
        return "Trust tier is not Tier 1; do not ingest as trusted source without caution."
    return None


def append_candidates(candidates: list[SourceCandidate], path: Path = DEFAULT_CANDIDATES_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                data = json.loads(line)
                existing.add((data["url"], data.get("likely_objective_id", "")))
    with path.open("a", encoding="utf-8") as handle:
        for candidate in candidates:
            key = (candidate.url, candidate.likely_objective_id)
            if key in existing:
                continue
            handle.write(json.dumps(candidate.__dict__, separators=(",", ":")) + "\n")


def load_candidates(path: Path = DEFAULT_CANDIDATES_PATH) -> list[SourceCandidate]:
    if not path.exists():
        return []
    return [SourceCandidate(**json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def save_candidates(candidates: list[SourceCandidate], path: Path = DEFAULT_CANDIDATES_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for candidate in candidates:
            handle.write(json.dumps(candidate.__dict__, separators=(",", ":")) + "\n")


def update_candidate_status(
    url: str,
    status: str,
    *,
    path: Path = DEFAULT_CANDIDATES_PATH,
) -> list[SourceCandidate]:
    candidates = []
    for candidate in load_candidates(path):
        if candidate.url == url:
            candidate = SourceCandidate(**{**candidate.__dict__, "status": status})
        candidates.append(candidate)
    save_candidates(candidates, path)
    return candidates
