"""Canned API payloads shaped like the real Ragnar and bettercap responses.

Shared by the unit tests and dev/fake_backends.py so both agree on shapes.
Ragnar keys come from webapp_modern.py get_status(); bettercap from GET /api/session.
"""

RAGNAR_STATUS = {
    "ragnar_status": "NetworkScanner",
    "ragnar_says": "Scanning 192.168.1.0/24 for live hosts",
    "orchestrator_status": "running",
    "automation_enabled": True,
    "target_count": 12,
    "port_count": 48,
    "vulnerability_count": 3,
    "credential_count": 0,
    "data_count": 0,
    "level": 7,
    "points": 1234,
    "coins": 56,
    "scanned_network_count": 2,
    "wifi_connected": True,
    "current_ssid": "HomeLab",
    "ethernet_connected": False,
    "manual_mode": False,
    "headless_mode": True,
    "timestamp": "2026-12-01T14:32:00",
}

CYCLE_ACTIONS = ("IDLE", "NetworkScanner", "SSHBruteforce", "StealFilesSSH", "NmapVulnScanner")

SAYS = {
    "IDLE": "Nothing to do. Watching the network.",
    "NetworkScanner": "Scanning 192.168.1.0/24 for live hosts",
    "SSHBruteforce": "Trying SSH logins on 192.168.1.20",
    "StealFilesSSH": "Copying files from 192.168.1.20",
    "NmapVulnScanner": "Checking 192.168.1.1 for known vulns",
}

BETTERCAP_SESSION = {
    "interfaces": [],
    "modules": [
        {"name": "api.rest", "running": True},
        {"name": "wifi", "running": True},
    ],
    "wifi": {
        "aps": [
            {"hostname": "HomeLab", "mac": "aa:bb:cc:00:00:01"},
            {"hostname": "Neighbour", "mac": "aa:bb:cc:00:00:02"},
            {"hostname": "CoffeeShop", "mac": "aa:bb:cc:00:00:03"},
        ]
    },
}

HANDSHAKES = (
    "HomeLab_aabbcc000001.pcap",
    "Neighbour_aabbcc000002.pcapng",
    "Office_aabbcc000004.pcap",
    "Lab_aabbcc000005.pcap",
)
