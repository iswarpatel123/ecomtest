"""CJ auth CLI in Python."""
from __future__ import annotations

import sys
from cj_client import (
    init_cj_client,
    get_access_token,
    refresh_access_token,
    logout,
    read_stored_tokens,
    token_health,
    redact,
)

def print_health(store):
    h = token_health(store)
    print("CJ token health")
    print("---------------")
    print(f"  openId:         {h['openId'] or '—'}")
    print(f"  access token:   {'stored' if h['accessTokenSet'] else 'none'}  ({h['accessDaysLeft'] if h['accessDaysLeft'] is not None else '—'} day(s) left)")
    print(f"  refresh token:  {'stored' if h['refreshTokenExpiryDate'] else 'none'}  ({h['refreshDaysLeft'] if h['refreshDaysLeft'] is not None else '—'} day(s) left)")
    print(f"  access expiry:  {h['accessTokenExpiryDate'] or '—'}")
    print(f"  refresh expiry: {h['refreshTokenExpiryDate'] or '—'}")
    print(f"  fetched at:     {h['fetchedAt'] or '—'}")

def main():
    init_cj_client()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"

    try:
        if cmd == "status":
            store = read_stored_tokens()
            if not store:
                print("No stored tokens — fetching a fresh pair with CJ_API_KEY...")
                print_health(get_access_token())
                print("\nStored to scripts/sourcing_output/.cj-tokens.json")
            else:
                print_health(store)
        elif cmd == "refresh":
            print_health(refresh_access_token())
            print("\nRefreshed. Note: CJ returns the same cached pair within a 24h window;")
            print("a genuinely new pair only appears after the window rolls over.")
        elif cmd == "reauth":
            print_health(get_access_token())
            print("\nRe-authenticated with CJ_API_KEY.")
        elif cmd == "logout":
            logout()
            print("Logged out: tokens revoked on CJ, store deleted.")
        else:
            print(f'Unknown command "{cmd}" — use status | refresh | reauth | logout', file=sys.stderr)
            sys.exit(1)
    except Exception as e:
        print(f"cj-auth failed: {redact(str(e))}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
