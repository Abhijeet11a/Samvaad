"""Bounded, local story rendering. No caller-controlled file paths."""
import asyncio
import io
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from imageio_ffmpeg import get_ffmpeg_exe
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask

from services.gateway import production

router = APIRouter(prefix="/api/exports")


class Clip(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    take: UUID
    volume: float = Field(ge=0, le=1)
    start: int = Field(ge=0, le=3600000)
    fade: int = Field(ge=0, le=2000)


class Mix(BaseModel):
    project: UUID
    format: Literal["wav", "mp3"]
    clips: list[Clip] = Field(min_length=1, max_length=500)


class Render:
    progress = 0
    cancelled = False

    def check(self):
        if self.cancelled:
            raise HTTPException(409, "Export cancelled.")


active: dict[UUID, Render] = {}


@router.get("/{key}")
def progress(key: UUID):
    return {"progress": active.get(key, Render()).progress}


@router.post("/{key}/cancel")
async def cancel(key: UUID):
    if key in active:
        active[key].cancelled = True
    return {"cancelled": key in active}


def prepare(path: Path, data: bytes, clip: Clip, i: int):
    with wave.open(io.BytesIO(data)) as source:
        duration = source.getnframes() / source.getframerate()
    if duration <= 0:
        raise ValueError
    path.write_bytes(data)
    fade = min(duration / 2, clip.fade / 1000)
    filters = ["aformat=sample_rates=24000:channel_layouts=mono", f"volume={clip.volume:f}"]
    if fade:
        filters.extend([f"afade=t=in:d={fade:f}", f"afade=t=out:st={duration-fade:f}:d={fade:f}"])
    filters.append(f"adelay={clip.start}:all=1")
    return duration + clip.start / 1000, f"[{i}:a]" + ",".join(filters) + f"[c{i}]"


async def encode(root, mix, render):
    ready = {job["id"] for job in await production.jobs(mix.project)
             if job["state"] == "done" and not job["line"].startswith("audition-")}
    if any(str(c.take) not in ready for c in mix.clips):
        raise HTTPException(422, "Choose completed takes from this project.")
    args = [get_ffmpeg_exe(), "-nostdin", "-v", "error", "-xerror", "-filter_complex_threads", "1"]
    graph = []
    seconds = size = 0
    count = len(mix.clips)
    for i, clip in enumerate(mix.clips):
        render.check()
        data = (await production.audio(clip.take)).body
        size += len(data)
        if size > 200_000_000:
            raise HTTPException(413, "Export up to 200 MB of takes at a time.")
        name = f"{i}.wav"
        length, filters = await asyncio.to_thread(prepare, root / name, data, clip, i)
        seconds = max(seconds, length)
        if seconds > 3600:
            raise HTTPException(413, "Export up to one hour at a time.")
        args.extend(["-f", "wav", "-i", name])
        graph.append(filters)
        render.progress = int(75 * (i + 1) / count)
    graph.append("".join(f"[c{i}]" for i in range(count)) + f"amix=inputs={count}:normalize=0:duration=longest[out]")
    (root / "filters.txt").write_text(";\n".join(graph), encoding="ascii")
    args.extend(["-filter_complex_script", "filters.txt", "-map", "[out]", "-progress", "progress.txt"])
    args.extend(["-c:a", "pcm_s16le"] if mix.format == "wav" else ["-c:a", "libmp3lame", "-b:a", "128k"])
    target = root / ("story." + mix.format)
    render.check()
    with subprocess.Popen([*args, target.name], cwd=root, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        try:
            while proc.poll() is None:
                render.check()
                report = root / "progress.txt"
                if report.exists():
                    for line in reversed(report.read_text(encoding="ascii").splitlines()):
                        field, _, value = line.partition("=")
                        if field == "out_time_us" and value.isdigit():
                            render.progress = min(99, 75 + int(24 * int(value) / (seconds * 1_000_000)))
                            break
                await asyncio.sleep(.1)
        finally:
            if proc.poll() is None:
                proc.kill()
    if proc.returncode or not target.stat().st_size:
        raise RuntimeError
    render.check()
    render.progress = 100
    return target


@router.post("/{key}")
async def export(key: UUID, mix: Mix):
    if active:
        raise HTTPException(409, "Another export is running. Wait for it to finish.")
    directory = tempfile.TemporaryDirectory(prefix="samvaad-")
    active[key] = render = Render()
    try:
        target = await asyncio.wait_for(encode(Path(directory.name), mix, render), timeout=300)
        return FileResponse(target, filename=target.name, background=BackgroundTask(directory.cleanup),
                            media_type="audio/wav" if mix.format == "wav" else "audio/mpeg")
    except BaseException as exc:
        directory.cleanup()
        if isinstance(exc, (OSError, RuntimeError, ValueError, EOFError, wave.Error)):
            raise HTTPException(500, "Export failed. Check FFmpeg, free space and take audio.") from None
        raise
    finally:
        active.pop(key, None)
