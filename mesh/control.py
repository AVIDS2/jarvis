"""Interactive launcher. Keep the user's addresses outside the source tree."""
import json
import sys

from launch import STATE, desktop, fingerprint, main, pairing


def open_mesh():
    cfg = STATE / "endpoints.json"
    STATE.mkdir(exist_ok=True, parents=True)
    if not cfg.exists():
        cfg.write_text(json.dumps({
            "x3":input("X3 user@IP: ").strip(), "wlan":input("Windows direct IPv4: ").strip(),
            "vps":input("VPS user@IP (optional): ").strip()
        }), encoding="utf-8")
    hosts = json.loads(cfg.read_text(encoding="utf-8-sig"))
    if len(sys.argv)==1:
        try:
            desktop().call("state")
        except (OSError, ValueError):
            sys.argv.append("start")
        else:
            print("Dashboard: https://127.0.0.1:19443/  (verify certificate first)")
            print("TLS SHA-256:", fingerprint())
            pairing("admin")
            print("Use the admin dashboard to issue a mobile code.")
            return
    if sys.argv[1] in ("start", "resume", "stop-hub"):
        sys.argv += ["--x3",hosts["x3"],"--wlan",hosts["wlan"]]
        sys.argv += ["--vps",hosts["vps"]] if hosts.get("vps") else ["--no-vps"]
    main()


if __name__ == "__main__":
    try:
        open_mesh()
    except (OSError,ValueError) as error:
        sys.exit("Mesh unavailable. Check X3 connection and endpoints.json, then run start. "+str(error))
