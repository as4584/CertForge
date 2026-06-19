from __future__ import annotations

DOMAINS = (
    "Network Fundamentals",
    "Network Access",
    "IP Connectivity",
    "IP Services",
    "Security Fundamentals",
    "Automation and Programmability",
    "Unmapped",
)

DOMAIN_KEYWORDS = {
    "Network Fundamentals": {
        "osi",
        "tcp",
        "udp",
        "ethernet",
        "ipv4",
        "ipv6",
        "subnet",
        "cabling",
        "wireless",
        "topology",
    },
    "Network Access": {
        "vlan",
        "trunk",
        "access port",
        "switch",
        "stp",
        "etherchannel",
        "wlan",
        "ap",
        "mac address",
    },
    "IP Connectivity": {
        "routing",
        "route",
        "router",
        "ospf",
        "eigrp",
        "feasible successor",
        "successor",
        "default gateway",
        "static route",
        "longest match",
    },
    "IP Services": {
        "dhcp",
        "dns",
        "nat",
        "ntp",
        "snmp",
        "syslog",
        "qos",
        "tftp",
    },
    "Security Fundamentals": {
        "acl",
        "security",
        "authentication",
        "authorization",
        "encryption",
        "vpn",
        "port security",
        "dhcp snooping",
    },
    "Automation and Programmability": {
        "api",
        "rest",
        "json",
        "controller",
        "automation",
        "python",
        "ansible",
        "netconf",
        "yang",
    },
}


def map_ccna_domain(text: str) -> str:
    lowered = text.lower()
    scores = {
        domain: sum(1 for keyword in keywords if keyword in lowered)
        for domain, keywords in DOMAIN_KEYWORDS.items()
    }
    best_domain, best_score = max(scores.items(), key=lambda item: item[1])
    return best_domain if best_score > 0 else "Unmapped"
