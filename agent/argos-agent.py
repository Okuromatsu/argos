#!/usr/bin/env python3
"""
Argos Agent
--------------------------
This tool is an agent running as a service:
 - It listen to packets from specific IPs using tcpdump
 - Apply rules for an easier formatting
 - Agregate the data into a JSON file that rotate every 24h

Author: Okuromatsu
GitHub : 
"""

import ipaddress
import json
import os
import queue
import re
import subprocess
import threading
import time
from datetime import datetime, timedelta

# -------------------- Configuration --------------------
# List of internal IPs/networks to include (adjust to your infra)
ipfile = "iplist.conf"
rulefile = "argos-rules.json"
INTERNAL_IPS = []

# Filter: IP traffic only (exclude ARP, etc.)
TCPDUMP_CMD = ["tcpdump", "-i", "any", "-n", "-l", "ip or ip6"]

ARGOS_DIR = "/opt/argos/"
JSON_FILE = ARGOS_DIR + "argos-result_new.json"
REGEX_TCP = r"IP\s+(\d+\.\d+\.\d+\.\d+)\.(\d+)\s+>\s+(\d+\.\d+\.\d+\.\d+)\.(\d+).*?length\s+(\d+)"
REGEX_ICMP = r"IP\s+(\d+\.\d+\.\d+\.\d+)\s+>\s+(\d+\.\d+\.\d+\.\d+).*?length\s+(\d+)"

packet_queue = queue.Queue()
lock = threading.Lock()


# -------------------- Helper Functions --------------------
def expand_network_to_ips(cidr: str) -> list[str]:
    """Convert a CDIR to a list of IPs"""
    try:
        network = ipaddress.ip_network(cidr, strict=False)
        return [str(ip) for ip in network]
    except ValueError as e:
        print(f"Erreur CIDR invalide: {cidr} - {e}")
        return []


def is_internal(ip: str) -> bool:
    """Check if an ip is in INTERNAL list"""
    if ip in INTERNAL_IPS:
        return True
    return False


def load_existing_links(filepath: str) -> list[dict]:
    """Load JSON log link file"""
    if not os.path.exists(filepath):
        with open(filepath, "w") as f:
            f.write(" ")
            return []
    try:
        with open(filepath, "r") as f:
            return json.load(f)
    except Exception as e:
        print(f"Erreur chargement JSON: {e}")
        return []


def extract_argos_rules() -> list[dict]:
    """Extract and parse rules from json file"""
    if not os.path.exists(rulefile):
        return []
    try:
        with open(rulefile, "r") as f:
            return json.load(f)
    except Exception as e:
        print(f"Erreur chargement JSON: {e}")
        return []


def packet_writer():
    """Thread to write packets to file"""
    while True:
        packet = packet_queue.get()
        if packet is None:
            break
        store_or_update_link(packet, JSON_FILE)


def rotate_logs():
    """Thread to rotate the logs every 24h"""
    while True:
        now = datetime.now()
        next_rotation = now + timedelta(days=1)
        time.sleep((next_rotation - now).total_seconds())

        with lock:
            if os.path.exists(ARGOS_DIR + "argos-result.json"):
                os.remove(ARGOS_DIR + "argos-result.json")
            if os.path.exists(ARGOS_DIR + "argos-result_new.json"):
                os.rename(
                    ARGOS_DIR + "argos-result_new.json", ARGOS_DIR + "argos-result.json"
                )


# -------------------- Core Functions --------------------
def store_or_update_link(new_packet: dict, filepath: str):
    """Update JSON log file of argos"""
    # print("Storing function enter")
    with lock:
        links = load_existing_links(filepath)
        matched = False
        # print("Got Links")

        for link in links:
            if (
                link["src"] == new_packet["src"]
                and link["dst"] == new_packet["dst"]
                and link["src_port"] == new_packet["src_port"]
                and link["dst_port"] == new_packet["dst_port"]
                and link["proto"] == new_packet["proto"]
                and link["http_log"] == new_packet["http_log"]
            ):
                # Found an existing link
                # print("Found it! overwrite...")
                link["count"] += 1
                link["total_size"] = str(
                    int(link["total_size"]) + int(new_packet["total_size"]) + 20
                )
                matched = True
                break

        if not matched:
            # Add a new link to the file
            # print("New link, add...")
            new_packet["count"] = 1
            links.append(new_packet)

        try:
            with open(filepath, "w") as f:
                json.dump(links, f, indent=2)
        except Exception as e:
            print(f"Erreur écriture JSON: {e}")


def parse_line(line: str, rules: dict) -> dict:
    """Parse tcpdump line into JSON"""

    parsed_data = {
        "src_ip": "",
        "src_port": "",
        "dst_ip": "",
        "dst_port": "",
        "http_log": "",
        "length": "",
        "proto": "",
    }

    # REGEX to extract data from tcpdump
    match = re.search(
        r"IP\s+(\d+\.\d+\.\d+\.\d+)\.(\d+)\s+>\s+(\d+\.\d+\.\d+\.\d+)\.(\d+).*?length\s+(\d+)",
        line,
    )

    if match:
        (
            parsed_data["src_ip"],
            parsed_data["src_port"],
            parsed_data["dst_ip"],
            parsed_data["dst_port"],
            parsed_data["length"],
        ) = match.groups()
        # print(f"MATCH FT: {match.groups()}")
    else:
        # REGEX to extract data from tcpdump (without port, for ICMP for example)
        match = re.search(
            r"IP\s+(\d+\.\d+\.\d+\.\d+)\s+>\s+(\d+\.\d+\.\d+\.\d+).*?length\s+(\d+)",
            line,
        )
        if match:
            # print(f"MATCH ST: {match.groups()}")
            parsed_data["src_ip"], parsed_data["dst_ip"], parsed_data["length"] = (
                match.groups()
            )
            parsed_data["src_port"] = parsed_data["dst_port"] = None
        else:
            return None  # Ignore line

    # Check if the ip is internal
    if not (is_internal(parsed_data["src_ip"]) and is_internal(parsed_data["dst_ip"])):
        return None

    proto = "UNKNOWN"

    # Deduce used protocol

    if "ICMP" in line:
        proto = "ICMP"
    elif parsed_data["src_port"] != "" and parsed_data["dst_port"] != "":
        parsed_data["proto"] = "TCP/UDP"

    # Apply rules
    for rule in rules:
        c_param, c_value, m_param, m_value = (
            rule["condition_param"],
            rule["condition_value"],
            rule["modified_param"],
            rule["modified_value"],
        )
        if str(parsed_data[c_param]) == c_value:
            parsed_data[m_param] = m_value

    # If protocol is HTTP/S, get apache2/nginx log to correlate the request
    if str(parsed_data["proto"]) in ["HTTP", "HTTPS"]:
        log_path = None
        if os.path.exists("/var/log/apache2/access.log"):
            log_path = "/var/log/apache2/access.log"
        elif os.path.exists("/var/log/nginx/access.log"):
            log_path = "/var/log/nginx/access.log"

        if log_path:
            try:
                # Execute tac + grep via shell
                cmd = f"tac {log_path} | grep -m 1 {parsed_data['src_ip']}"
                result = subprocess.run(
                    cmd, shell=False, capture_output=True, text=True
                )

                if result.stdout:
                    log_line = result.stdout.strip()
                    http_match = re.search(
                        r'"(GET|POST|PUT|DELETE|HEAD|OPTIONS|PATCH)\s+(\S+)\s+HTTP/\d\.\d"\s+(\d{3})',
                        log_line,
                    )
                    if http_match:
                        method, url, code = http_match.groups()
                        parsed_data["http_log"] = f"{method} {url} {code}"

            except Exception as e:
                print(f"[!] Error reading HTTP log : {e}")

    # Return parsed JSON
    return {
        "src": parsed_data["src_ip"],
        "dst": parsed_data["dst_ip"],
        "src_port": parsed_data["src_port"] if proto != "ICMP" else None,
        "dst_port": parsed_data["dst_port"] if proto != "ICMP" else None,
        "proto": parsed_data["proto"],
        "http_log": parsed_data["http_log"],
        "total_size": parsed_data["length"],
    }


# -------------------- Main Function --------------------
def main():
    with open(ipfile, "r") as f:
        for line in f.readlines():
            if line[0] == "#":
                continue
            elif "/" in line:
                INTERNAL_IPS.extend(expand_network_to_ips(line.strip()))
            else:
                INTERNAL_IPS.append(line.strip())

    rules = extract_argos_rules()

    threading.Thread(target=packet_writer, daemon=True).start()
    threading.Thread(target=rotate_logs, daemon=True).start()

    with subprocess.Popen(
        TCPDUMP_CMD, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
    ) as proc:
        for line in proc.stdout:
            result = parse_line(line, rules)
            if result is not None:
                try:
                    packet_queue.put(result)
                except Exception:
                    pass


if __name__ == "__main__":
    main()
