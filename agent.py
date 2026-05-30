import argparse
import ipaddress
import os
import socket
import subprocess
import time
from datetime import datetime, timezone

import requests


COMMON_PORTS = {
    22: "ssh",
    23: "telnet",
    53: "dns",
    80: "http",
    443: "https",
    554: "rtsp",
    8080: "http-alt",
    8443: "https-alt",
}


def ping_host(ip_address, timeout_ms=700):
    flag = "-n" if os.name == "nt" else "-c"
    timeout_flag = "-w" if os.name == "nt" else "-W"
    timeout_value = str(timeout_ms) if os.name == "nt" else str(max(1, timeout_ms // 1000))
    result = subprocess.run(
        ["ping", flag, "1", timeout_flag, timeout_value, ip_address],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def port_open(ip_address, port, timeout=0.35):
    try:
        with socket.create_connection((ip_address, port), timeout=timeout):
            return True
    except OSError:
        return False


def classify_device(open_ports, ip_address, router_ip):
    ports = set(open_ports)
    if ip_address == router_ip:
        return "router"
    if 554 in ports or 8080 in ports:
        return "cctv"
    if 22 in ports or 23 in ports:
        return "switch"
    if 80 in ports or 443 in ports:
        return "web-device"
    return "host"


def scan_subnet(cidr, router_ip=None):
    network = ipaddress.ip_network(cidr, strict=False)
    router_ip = router_ip or str(next(network.hosts(), ""))
    devices = []
    events = []

    for address in network.hosts():
        ip_address = str(address)
        online = ping_host(ip_address)
        open_ports = [port for port in COMMON_PORTS if port_open(ip_address, port)]
        if not online and not open_ports:
            continue

        device_type = classify_device(open_ports, ip_address, router_ip)
        devices.append(
            {
                "ip": ip_address,
                "name": f"{device_type}-{ip_address}",
                "type": device_type,
                "status": "online",
                "open_ports": [{"port": port, "service": COMMON_PORTS[port]} for port in open_ports],
            }
        )
        events.append(
            {
                "ip": ip_address,
                "event": "Device discovered or refreshed by LAN agent",
                "severity": "info",
                "details": {"ports": open_ports, "scan_time": datetime.now(timezone.utc).isoformat()},
            }
        )

    return {"devices": devices, "events": events}


def send_payload(server_url, token, payload):
    response = requests.post(
        f"{server_url.rstrip('/')}/api/agent/ingest",
        json=payload,
        headers={"X-Agent-Token": token},
        timeout=15,
    )
    response.raise_for_status()
    return response.json()


def main():
    parser = argparse.ArgumentParser(description="LAN monitoring agent for WatchmeWhip.")
    parser.add_argument("--server", default=os.environ.get("SERVER_URL", "http://127.0.0.1:5000"))
    parser.add_argument("--token", default=os.environ.get("AGENT_TOKEN"))
    parser.add_argument("--subnet", default=os.environ.get("MONITOR_SUBNET", "192.168.1.0/24"))
    parser.add_argument("--router-ip", default=os.environ.get("ROUTER_IP"))
    parser.add_argument("--interval", type=int, default=int(os.environ.get("AGENT_INTERVAL", "60")))
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    if not args.token:
        raise SystemExit("Set AGENT_TOKEN before running the agent.")

    while True:
        payload = scan_subnet(args.subnet, args.router_ip)
        result = send_payload(args.server, args.token, payload)
        print(f"sent {result['devices']} devices and {result['events']} events to {args.server}")
        if args.once:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
