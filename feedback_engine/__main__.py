"""Run the app:  python -m feedback_engine"""

import os

import uvicorn

from .api import create_app


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"Feedback Engine: http://{'localhost' if host == '127.0.0.1' else host}:{port}")
    uvicorn.run(create_app(), host=host, port=port, proxy_headers=True)


if __name__ == "__main__":
    main()
