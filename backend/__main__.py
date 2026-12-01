"""Start only the authenticated, single-user loopback development server."""

import argparse

import uvicorn

from .api import create_app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    uvicorn.run(create_app(), host="127.0.0.1", port=parser.parse_args().port, proxy_headers=False,
                access_log=False, limit_concurrency=24, timeout_keep_alive=5)
