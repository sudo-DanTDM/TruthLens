"""Start TruthLens: python run.py"""
import os

from truthlens import create_app

app = create_app()

if __name__ == "__main__":
    from waitress import serve
    host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "5000"))
    print(f"TruthLens is running at http://{host}:{port}")
    # One process only: the analysis queue and rate limits live in memory.
    serve(app, host=host, port=port, threads=8, max_request_body_size=app.config["MAX_CONTENT_LENGTH"])
