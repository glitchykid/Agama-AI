"""Start only the authenticated loopback development server."""

import argparse
import os

import uvicorn

from .api import create_app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--accounts", action="store_true", help="Use browser accounts and OAuth devices")
    parser.add_argument("--beta", action="store_true", help="Require invited accounts on the private host")
    args = parser.parse_args()
    if args.beta:
        os.environ["AGAMA_PRIVATE_BETA"] = "1"
    if args.accounts or os.environ.get("AGAMA_PRIVATE_BETA") == "1":
        from .accounts.host import create
        app = create(args.port)
    else:
        app = create_app()
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False,
                access_log=False, limit_concurrency=24, timeout_keep_alive=5)
