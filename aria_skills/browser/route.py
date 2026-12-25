"""Where the browser of her hands may connect to, held by its network stack.

The interception (hands.py) sees every request before it leaves. It does not see WebSockets, WebRTC and the
connection Chrome opens ahead of a request, and it checks a name that Chrome looks up again later. Chrome asks the
proxy script below for the way of each connection; it answers by the address: "DIRECT", or a proxy where nobody listens.
"""
import base64
import ipaddress
import json

# Chrome does not ask the script about its own machine and link-local addresses: these lead nowhere by themselves. The
# browser service listens there, and a page that reached it would have a browser without any limit.
OWN_MACHINE = ("localhost", "*.localhost", "127.*", "169.254.*", "0.0.0.0", "::1", "[::1]", "fe80:*", "[fe80:*")
# Not the public web. What ARIA_BROWSER_LAN_CIDRS names is open again, never loopback and link-local.
NEVER = ("0.0.0.0/8", "127.0.0.0/8", "169.254.0.0/16")
PRIVATE = ("10.0.0.0/8", "100.64.0.0/10", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15",
           "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/3")
SCRIPT = """function FindProxyForURL(url, host) {
  var nowhere = "PROXY 127.0.0.1:9", never = %s, open = %s, shut = %s;
  if (!/^https?:/i.test(url)) return nowhere;
  var found = /^[0-9.]+$|:/.test(host) ? host : dnsResolveEx(host);
  if (!found) return nowhere;
  return found.split(";").every(function (address) {
    var four = address.split(".");
    if (four.length != 4) return /^[23]/.test(address);
    var number = four.reduce(function (sum, part) { return sum * 256 + Number(part); }, 0);
    function within(ranges) { return ranges.some(function (one) { return number >= one[0] && number <= one[1]; }); }
    return !within(never) && (within(open) || !within(shut));
  }) ? "DIRECT" : nowhere;
}"""


def _ranges(networks) -> str:
    return json.dumps([[int(net.network_address), int(net.broadcast_address)]
                       for net in map(ipaddress.ip_network, networks) if net.version == 4])


def launch(lan) -> dict:
    """How the browser is started; ``lan`` are the private networks the operator opened."""
    script = SCRIPT % (_ranges(NEVER), _ranges(lan), _ranges(PRIVATE))
    return {"args": [
        "--proxy-pac-url=data:application/x-ns-proxy-autoconfig;base64," + base64.b64encode(script.encode()).decode(),
        "--host-resolver-rules=" + ",".join(f"MAP {host} ~NOTFOUND" for host in OWN_MACHINE),
        "--webrtc-ip-handling-policy=disable_non_proxied_udp",
    ]}
