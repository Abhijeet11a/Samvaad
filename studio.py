"""Run from the repository root using the project virtual environment."""
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

from dotenv import dotenv_values

SERVICES = {"director.main": 8001, "projects.main": 8002,
            "voice.worker": 8003, "gateway.main": 8000}


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--loopback":
        import uvicorn
        from services import policy

        policy.loopback = True
        uvicorn.run(f"services.{sys.argv[2]}:app", host="127.0.0.1",
                    port=SERVICES[sys.argv[2]], access_log=False, proxy_headers=False)
        sys.exit()

    # Never pass the private provider environment to the frontend.
    os.chdir(Path(__file__).resolve().parent)
    web = {k: v for k, v in os.environ.items() if not k.startswith(("SARVAM_", "SAMVAAD_"))}
    backend = dict(web, SAMVAAD_SERVICE_TOKEN=secrets.token_urlsafe())
    config = dotenv_values(".env", interpolate=False)
    for key in ("SARVAM_API_KEY", "SAMVAAD_LIVE_REQUESTS", "SARVAM_TTS_MODEL"):
        backend[key] = os.getenv(key) or config.get(key) or ""
    processes = []
    try:
        for service in SERVICES:
            env = backend.copy()
            if service != "voice.worker":
                env.pop("SARVAM_TTS_MODEL")
            if service == "projects.main":
                env.pop("SARVAM_API_KEY")
            command = [sys.executable, "studio.py", "--loopback", service]
            processes.append(subprocess.Popen(command, env=env))
        processes.append(subprocess.Popen([shutil.which("node"), "node_modules/vite/bin/vite.js"],
                                          cwd="apps/web", env=web))
        while all(p.poll() is None for p in processes):
            time.sleep(0.5)
        sys.exit("A studio process stopped. Check dependencies and ports.")
    except KeyboardInterrupt:
        pass
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            process.wait()
