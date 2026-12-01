import sys
from pingchecker.backends.windows_icmp import WindowsIcmpBackend
from pingchecker.core.cancellation import CancellationToken
from pingchecker.core.enums import IPFamily, PingOutcome
from pingchecker.core.models import ProbeParams, ResolvedTarget
from pingchecker.core.statistics import compute_stats

ip = sys.argv[1] if len(sys.argv) > 1 else "8.8.8.8"
b, tok, p = WindowsIcmpBackend(), CancellationToken(), ProbeParams(count=4)
t = ResolvedTarget(ip, IPFamily.IPV4)
res = [b.probe(t, p, i, tok) for i in range(4)]
print([(r.outcome.value, r.rtt_ms, r.detail) for r in res])
print(compute_stats([r.rtt_ms if r.outcome is PingOutcome.REPLY else None for r in res]))