"""ASGI entry point for local development and Vercel FastAPI deployments."""

from app.main import app

__all__ = ["app"]


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001, access_log=False, proxy_headers=False)
