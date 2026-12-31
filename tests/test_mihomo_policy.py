#!/usr/bin/env python3
"""Runtime integration test: vendor DNS policy must beat overlapping full domestic rules."""

import ipaddress
import os
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIHOMO = os.environ.get("MIHOMO_BIN", "/tmp/mihomo")
DNS_PORT = 1053

VENDOR_IP = "198.51.100.11"
FALLBACK_IP = "198.51.100.22"


class MockDNSHandler(socketserver.BaseRequestHandler):
    def handle(self):
        packet, sock = self.request
        if len(packet) < 17:
            return
        offset = 12
        while offset < len(packet) and packet[offset] != 0:
            offset += 1 + packet[offset]
        if offset + 5 > len(packet):
            return
        qtype, qclass = struct.unpack_from("!HH", packet, offset + 1)
        question = packet[12 : offset + 5]
        transaction_id = packet[:2]

        answers = b""
        answer_count = 0
        if qtype == 1 and qclass == 1:
            answers = (
                b"\xc0\x0c"
                + struct.pack("!HHIH", 1, 1, 30, 4)
                + ipaddress.ip_address(self.server.answer_ip).packed
            )
            answer_count = 1

        header = transaction_id + struct.pack(
            "!HHHHH",
            0x8180,  # standard response, recursion available, no error
            1,
            answer_count,
            0,
            0,
        )
        sock.sendto(header + question + answers, self.client_address)


class ReusableUDPServer(socketserver.UDPServer):
    allow_reuse_address = True


def start_dns_server(port, answer_ip):
    server = ReusableUDPServer(("127.0.0.1", port), MockDNSHandler)
    server.answer_ip = answer_ip
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def build_query(domain):
    qname = b"".join(
        bytes([len(label)]) + label.encode("ascii")
        for label in domain.rstrip(".").split(".")
    ) + b"\x00"
    question = qname + struct.pack("!HH", 1, 1)
    return struct.pack("!HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0) + question


def parse_a_records(response):
    if len(response) < 12:
        raise ValueError("short DNS response")
    flags = struct.unpack_from("!H", response, 2)[0]
    if flags & 0x000F:
        raise ValueError(f"DNS response rcode={flags & 0x000F}")

    qdcount, ancount = struct.unpack_from("!HH", response, 4)
    offset = 12
    for _ in range(qdcount):
        while offset < len(response):
            length = response[offset]
            offset += 1
            if length == 0:
                break
            if length & 0xC0 == 0xC0:
                offset += 1
                break
            offset += length
        offset += 4  # QTYPE + QCLASS

    results = []
    for _ in range(ancount):
        if offset >= len(response):
            raise ValueError("truncated DNS answer")
        if response[offset] & 0xC0 == 0xC0:
            offset += 2
        else:
            while offset < len(response):
                length = response[offset]
                offset += 1
                if length == 0:
                    break
                offset += length

        rtype, rclass, ttl, rdlength = struct.unpack_from("!HHIH", response, offset)
        offset += 10
        rdata = response[offset : offset + rdlength]
        offset += rdlength
        if rtype == 1 and rclass == 1 and rdlength == 4:
            results.append(str(ipaddress.ip_address(rdata)))
    return results


def query(domain):
    request = build_query(domain)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(1.0)
        client.sendto(request, ("127.0.0.1", DNS_PORT))
        response, _ = client.recvfrom(4096)
    return parse_a_records(response)


def assert_resolution(domain, expected_ip, process, log_path):
    last_error = None
    for _ in range(30):
        if process.poll() is not None:
            raise RuntimeError(
                "Mihomo exited unexpectedly:\n" + log_path.read_text(encoding="utf-8")
            )
        try:
            actual = query(domain)
            if expected_ip in actual:
                print(f"PASS {domain}: {expected_ip}")
                return
            if actual:
                raise AssertionError(
                    f"{domain}: expected {expected_ip}, got {actual}; "
                    "DNS policy priority did not select the expected upstream"
                )
        except (OSError, TimeoutError, ValueError) as error:
            last_error = error
            time.sleep(0.2)
    raise AssertionError(
        f"DNS query for {domain} did not return {expected_ip}; last error={last_error}\n"
        + log_path.read_text(encoding="utf-8")
    )


def main():
    vendor_server = start_dns_server(5301, VENDOR_IP)
    fallback_server = start_dns_server(5302, FALLBACK_IP)
    log_path = Path("/tmp/mihomo-priority-smoke.log")
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [MIHOMO, "-d", str(ROOT), "-f", str(ROOT / "mihomo-priority-smoke-test.yaml")],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            # Tencent's actual upstream mapping overlaps the full domestic provider.
            assert_resolution("www.qq.com", VENDOR_IP, process, log_path)
            # Alibaba exact and Baidu exact entries must override Bilibili's broad
            # subdomain-only bilivideo.com mapping, regardless of provider order.
            assert_resolution(
                "upos-sz-mirrorali.bilivideo.com", VENDOR_IP, process, log_path
            )
            assert_resolution(
                "upos-sz-mirrorbd.bilivideo.com", VENDOR_IP, process, log_path
            )
            # sohu.com is only matched by the full domestic set.
            assert_resolution("www.sohu.com", FALLBACK_IP, process, log_path)
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            vendor_server.shutdown()
            fallback_server.shutdown()
            vendor_server.server_close()
            fallback_server.server_close()

    print("Mihomo ordered nameserver-policy priority test passed.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("ERROR:", error, file=sys.stderr)
        raise
