"""python -m server [port] - start the RIS web app."""
import os
import sys

import uvicorn

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8600
    uvicorn.run("server.api:app", host=os.environ.get("HOST", "127.0.0.1"), port=port, log_level="warning")
