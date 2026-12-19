from __future__ import annotations

import os
import socket

import uvicorn


def lan_ips() -> list[str]:
    found: list[str] = []
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("1.1.1.1", 80))
        ip = sock.getsockname()[0]
        sock.close()
        if ip and not ip.startswith("127."):
            found.append(ip)
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in found and not ip.startswith("127."):
                found.append(ip)
    except OSError:
        pass
    return found


def main() -> None:
    host = os.environ.get("TGETTER_HOST", "0.0.0.0")
    port = int(os.environ.get("TGETTER_PORT", "8787"))
    print("\nTgetter")
    print(f"  local   http://127.0.0.1:{port}")
    for ip in lan_ips():
        print(f"  celular http://{ip}:{port}")
    print("  fontes  Knaben, The Pirate Bay, YTS, Nyaa, Torrents CSV\n")
    uvicorn.run("app.main:app", host=host, port=port, reload=True)


if __name__ == "__main__":
    main()
