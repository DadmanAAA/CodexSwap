"""Read-only, per-profile Codex quota snapshots. Never refresh or persist tokens."""
from concurrent.futures import ThreadPoolExecutor
from languages import tr
from contextlib import closing
from datetime import datetime
import http.client
import json
import re
import time


def period(seconds):
    if not seconds:
        return tr("Limit")
    if seconds == 604800:
        return tr("Week")
    for unit, name in ((86400, tr("d")), (3600, tr("h")), (60, tr("min")), (1, tr("s"))):
        if seconds % unit == 0:
            return f"{seconds // unit} {name}"


def reset_text(epoch, now=None):
    if not epoch:
        return tr("reset time unknown")
    seconds = epoch - (time.time() if now is None else now)
    if seconds <= 0:
        return tr("refresh required")
    minutes = max(1, int((seconds + 59) // 60))
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    wait = tr("{}d {}h").format(days, hours) if days else (
        tr("{}h {}min").format(hours, minutes) if hours else tr("{}min").format(minutes))
    return tr("{:%d.%m %H:%M}  ·  in {}").format(datetime.fromtimestamp(epoch), wait)


def _text(value):
    return re.sub(r"[^\w .+/-]", "", value)[:42].strip() if isinstance(value, str) else ""


def _integer(value):
    return value if type(value) is int and 0 <= value <= 32_503_680_000 else None


def parse(data):
    now = int(time.time())
    main = data.get("rate_limit")
    if not isinstance(main, dict):
        return {"error": tr("No quota data")}
    credits = data.get("rate_limit_reset_credits")
    result = {
        "plan": _text(data.get("plan_type")).capitalize(),
        "blocked": main.get("limit_reached") is True or main.get("allowed") is False,
        "resets": _integer(credits.get("available_count")) if isinstance(credits, dict) else None,
        "windows": [], "checked": now,
    }
    groups = [("", main), (tr("Review"), data.get("code_review_rate_limit"))]
    extras = data.get("additional_rate_limits")
    if isinstance(extras, list):
        for entry in extras[:32]:
            if isinstance(entry, dict):
                groups.append((_text(entry.get("limit_name")) or tr("Model"), entry.get("rate_limit")))
    for scope, limits in groups:
        if not isinstance(limits, dict):
            continue
        for key in ("primary_window", "secondary_window"):
            w = limits.get(key)
            if not isinstance(w, dict):
                continue
            used = w.get("used_percent")
            if type(used) not in (int, float) or not 0 <= used <= 100:
                used = None
            reset = _integer(w.get("reset_at"))
            after = _integer(w.get("reset_after_seconds"))
            if not reset and after is not None:
                reset = _integer(now + after)
            if used is not None or reset or (not scope and w):
                result["windows"].append({
                    "scope": scope, "period": period(_integer(w.get("limit_window_seconds"))),
                    "remaining": round(100 - used, 2) if used is not None else None,
                    "reset": reset,
                })
    if not result["windows"] and not result["blocked"]:
        return {"error": tr("No quota data")}
    return result


def fetch(auth):
    tokens = auth["tokens"]
    try:
        # Fixed origin, TLS verification, no redirects and no refresh-token exchange.
        with closing(http.client.HTTPSConnection("chatgpt.com", timeout=8)) as conn:
            conn.request("GET", "/backend-api/wham/usage", headers={
                "Authorization": "Bearer " + tokens["access_token"],
                "ChatGPT-Account-Id": tokens["account_id"],
                "Accept": "application/json", "User-Agent": "CodexSwap/1.1",
            })
            response = conn.getresponse()
            if response.status != 200:
                return {"error": {401: tr("Sign-in required"), 403: tr("Access denied"),
                                  429: tr("Too many requests")}.get(
                                      response.status, tr("HTTP error {}").format(response.status))}
            data = json.loads(response.read(1024 * 1024))
            if data.get("account_id") not in (None, tokens["account_id"]):
                return {"error": tr("Account mismatch")}
            return parse(data)
    except (OSError, http.client.HTTPException):
        return {"error": tr("Could not reach ChatGPT")}
    except (ValueError, TypeError, AttributeError, RecursionError):
        return {"error": tr("Could not read the response")}


def snapshots(profiles):
    if not profiles:
        return {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(zip(profiles, pool.map(fetch, profiles.values())))


def headroom(report):
    core = [w for w in report.get("windows", []) if not w["scope"]]
    if not core or any(w["remaining"] is None or
                       (w["reset"] and w["reset"] <= time.time()) for w in core):
        return -1
    return 0 if report.get("blocked") else min(w["remaining"] for w in core)


def best(reports):
    scores = {name: headroom(report) for name, report in reports.items()}
    key = max(scores, key=scores.get, default=None)
    return key if key and scores[key] > 0 else None


def summary(report):
    fields = [report.get("plan")]
    if report.get("blocked"):
        fields.append(tr("Limit reached"))
    if report.get("resets") is not None:
        fields.append(tr("Resets available — {}").format(report['resets']))
    return "  ·  ".join(filter(None, fields))


def lines(report):
    if "error" in report:
        yield report["error"]
        return
    for w in report["windows"]:
        name = f"{w['scope']} {w['period']}".strip()
        left = w["remaining"]
        if left is None:
            bar = tr("no percentage")
        else:
            blocks = round(left / 10)
            bar = f"[{'█' * blocks}{'░' * (10 - blocks)}] {left:g}%"
        yield f"{name:<10} {bar:<18}  {reset_text(w['reset'])}"
