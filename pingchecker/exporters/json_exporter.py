"""JSON-экспорт. UTC ISO-8601, кириллица без escape."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Sequence

from ..core.models import HostSnapshot


def _snap_to_dict(s: HostSnapshot) -> dict[str, Any]:
    st = s.stats
    return {
        "host": s.host.raw,
        "resolved_ip": s.resolved.ip if s.resolved else None,
        "status": s.status.value,
        "sent": st.sent,
        "received": st.received,
        "loss_pct": round(s.loss_pct, 2) if s.loss_pct is not None else None,
        "rtt_min_ms": st.rtt_min_ms,
        "rtt_avg_ms": round(st.rtt_avg_ms, 3) if st.rtt_avg_ms is not None else None,
        "rtt_max_ms": st.rtt_max_ms,
        "jitter_ms": round(st.jitter_ms, 3) if st.jitter_ms is not None else None,
        "rtt_last_ms": st.rtt_last_ms,
        "error": s.error,
    }


def export_summary(
    snapshots: Sequence[HostSnapshot],
    *,
    timestamp_utc: datetime | None = None,
) -> bytes:
    ts = timestamp_utc or datetime.now(timezone.utc)
    doc = {
        "exported_at": ts.isoformat(timespec="seconds"),
        "total": len(snapshots),
        "results": [_snap_to_dict(s) for s in snapshots],
    }
    return json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8")