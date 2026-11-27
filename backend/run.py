"""Single-worker local launcher; reads the same root .env as the application."""

import signal

import uvicorn

from app.config import get_settings

if __name__ == "__main__":
    # Launcher environments may ignore/block TERM; uvicorn needs a deliverable
    # signal for graceful lifespan cleanup. Never change another process's mask.
    if hasattr(signal, "pthread_sigmask"):
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM, signal.SIGINT})
    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.backend_host, port=settings.backend_port)
