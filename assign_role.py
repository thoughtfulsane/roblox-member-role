"""
Gives the "★ Member" role to every member of the Syntax Studios Roblox group
who doesn't have it yet. Run on a timer by GitHub Actions.

Needs the ROBLOX_API_KEY secret (a group-owned Open Cloud key with
group membership write permission).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

GROUP_ID = os.environ.get("GROUP_ID", "646687884")
ROLE_NAME = os.environ.get("ROLE_NAME", "★ Member")
API_KEY = os.environ.get("ROBLOX_API_KEY", "").strip()
BASE = f"https://apis.roblox.com/cloud/v2/groups/{GROUP_ID}"


def call(method, url, body=None):
    """Send a request to Roblox, retrying if we hit the rate limit."""
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(6):
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("x-api-key", API_KEY)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                text = res.read().decode()
                return json.loads(text) if text else {}
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                wait = 2 ** attempt
                print(f"  Roblox said {e.code}, waiting {wait}s and retrying...")
                time.sleep(wait)
                continue
            raise RuntimeError(f"{method} {url} failed: {e.code} {e.read().decode()}") from None
    raise RuntimeError(f"{method} {url} kept failing after retries")


def list_all(url, key, page_size):
    """Fetch every page of a Roblox list endpoint."""
    items, token = [], ""
    while True:
        sep = "&" if "?" in url else "?"
        page_url = f"{url}{sep}maxPageSize={page_size}"
        if token:
            page_url += "&pageToken=" + urllib.parse.quote(token)
        data = call("GET", page_url)
        items += data.get(key, [])
        token = data.get("nextPageToken", "")
        if not token:
            return items


def main():
    if not API_KEY:
        sys.exit("ROBLOX_API_KEY secret is missing. Add it in the repo's Settings > Secrets and variables > Actions.")

    # 1. Find the role's ID from its name
    roles = list_all(f"{BASE}/roles", "groupRoles", 20)
    role = next((r for r in roles if r.get("displayName") == ROLE_NAME), None)
    if not role:
        names = ", ".join(r.get("displayName", "?") for r in roles)
        sys.exit(f"No role called '{ROLE_NAME}'. Roles found: {names}")
    role_path = f"groups/{GROUP_ID}/roles/{role['id']}"
    print(f"Role '{ROLE_NAME}' = {role_path}")

    # 2. Who already has it?
    filt = urllib.parse.quote(f"role == '{role_path}'")
    have = {m["user"] for m in list_all(f"{BASE}/memberships?filter={filt}", "groupMemberships", 100)}

    # 3. Everyone in the group
    members = list_all(f"{BASE}/memberships", "groupMemberships", 100)
    missing = [m for m in members if m.get("user") not in have and m.get("role") != role_path]
    print(f"{len(members)} members, {len(have)} already have the role, {len(missing)} to update")

    # 4. Give the role to everyone missing it
    given, failed = 0, 0
    for m in missing:
        membership_id = m["path"].rsplit("/", 1)[-1]
        try:
            call("POST", f"{BASE}/memberships/{membership_id}:assignRole", {"role": role_path})
            given += 1
            print(f"  Gave role to {m['user']}")
        except RuntimeError as e:
            failed += 1
            print(f"  Couldn't give role to {m['user']}: {e}")
        time.sleep(0.3)  # stay well under Roblox's rate limit

    print(f"Done: {given} given, {failed} failed")
    if failed and not given:
        sys.exit(1)


if __name__ == "__main__":
    main()
