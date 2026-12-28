"""Bounded, local story rendering. No caller-controlled file paths."""
import asyncio
import shutil
import io
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import BinaryIO, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from imageio_ffmpeg import get_ffmpeg_exe
from pydantic import BaseModel, ConfigDict, Field
from services.sessions import Scope, current
from services import policy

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
    def __init__(self):
        self.progress = 0
        self.prepared = 0
        self.cancelled = False
        self.waiting = None

    def cancel(self):
        self.cancelled = True
        if self.waiting:
            self.waiting.cancel()

    def check(self):
        current.get().check()
        if self.cancelled:
            raise HTTPException(409, "Export cancelled.")


active: dict[tuple[Scope, UUID], Render] = {}
slots = asyncio.Semaphore(2)
# Only exact server-rendered mixes are eligible for voice-preserving dubbing.
exports: dict[Scope, tuple[UUID, BinaryIO]] = {}


def snapshot(target):
    # One private, seekable file per session. The render directory still expires after download.
    saved = tempfile.TemporaryFile()
    try:
        with target.open("rb") as source:
            shutil.copyfileobj(source, saved)
        saved.seek(0)
        return saved
    except BaseException:
        saved.close()
        raise


def discard(scope):
    if previous := exports.pop(scope, None):
        previous[1].close()
    for (owner, _), render in active.items():
        if owner == scope:
            render.cancel()


@router.get("/{key}")
async def progress(key: UUID):
    render = active.get((current.get(), key), Render())
    return {"progress": render.progress, "prepared": render.prepared}


@router.post("/{key}/cancel")
async def cancel(key: UUID):
    render = active.get((current.get(), key))
    if render:
        render.cancel()
    return {"cancelled": render is not None}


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
    args = [await asyncio.to_thread(get_ffmpeg_exe), "-nostdin", "-v", "error", "-xerror", "-filter_complex_threads", "1"]
    graph = []
    seconds = size = 0
    count = len(mix.clips)
    for i, clip in enumerate(mix.clips):
        render.check()
        data = (await production.audio(clip.take)).body
        size += len(data)
        if policy.hosted and (size > 25_000_000 or count > 100):
            raise HTTPException(413, "Export up to 100 clips and 25 MB of audio at a time.")
        if size > 200_000_000:
            raise HTTPException(413, "Export up to 200 MB of takes at a time.")
        name = f"{i}.wav"
        length, filters = await asyncio.to_thread(prepare, root / name, data, clip, i)
        seconds = max(seconds, length)
        if policy.hosted and seconds > 600:
            raise HTTPException(413, "Export up to ten minutes at a time.")
        if seconds > 3600:
            raise HTTPException(413, "Export up to one hour at a time.")
        args.extend(["-f", "wav", "-i", name])
        graph.append(filters)
        render.prepared = i + 1
        render.progress = int(75 * (i + 1) / count)
    graph.append("".join(f"[c{i}]" for i in range(count)) + f"amix=inputs={count}:normalize=0:duration=longest[out]")
    render.check()
    return await asyncio.to_thread(render_audio, root, mix, render, args, graph, seconds)


def render_audio(root, mix, render, args, graph, seconds):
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
                time.sleep(.1)
        finally:
            if proc.poll() is None:
                proc.kill()
    if proc.returncode or not target.stat().st_size:
        raise RuntimeError
    render.check()
    render.progress = 100
    return target


class Download(FileResponse):
    def __init__(self, target, directory, key, media_type):
        super().__init__(target, filename=target.name, media_type=media_type)
        self.directory, self.key = directory, key

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            active.pop(self.key, None)
            await asyncio.to_thread(self.directory.cleanup)


@router.post("/{key}")
async def export(key: UUID, mix: Mix):
    owner = current.get()
    if any(scope == owner for scope, _ in active):
        raise HTTPException(409, "An export is already in progress in this session.")
    if len(active) >= 8:
        raise HTTPException(429, "Export queue full. Try again shortly.")
    directory = tempfile.TemporaryDirectory(prefix="samvaad-")
    job = (owner, key)
    active[job] = render = Render()
    deadline = time.monotonic() + 300
    try:
        render.waiting = asyncio.create_task(slots.acquire())
        try:
            await asyncio.wait_for(render.waiting, timeout=300)
        except asyncio.CancelledError:
            render.check()
            raise
        finally:
            render.waiting = None
        try:
            render.check()
            task = asyncio.create_task(encode(Path(directory.name), mix, render))
            try:
                target = await asyncio.wait_for(asyncio.shield(task), timeout=deadline - time.monotonic())
            finally:
                if not task.done():
                    # Don't remove a directory while the encoder still owns it.
                    render.cancel()
                    await asyncio.gather(task, return_exceptions=True)
        finally:
            slots.release()
        response = Download(target, directory, job, "audio/wav" if mix.format == "wav" else "audio/mpeg")
        if policy.hosted and mix.format == "wav":
            saved = await asyncio.to_thread(snapshot, target)
            if owner.closed.is_set():
                saved.close()
                raise HTTPException(401, "Session ended.")
            if previous := exports.get(owner):
                previous[1].close()
            export_id = uuid4()
            exports[owner] = (export_id, saved)
            response.headers["X-Studio-Export"] = str(export_id)
        return response
    except BaseException as exc:
        active.pop(job, None)
        await asyncio.to_thread(directory.cleanup)
        if isinstance(exc, TimeoutError):
            raise HTTPException(504, "Export timed out. Try a shorter mix.") from None
        if isinstance(exc, (OSError, RuntimeError, ValueError, EOFError, wave.Error)):
            raise HTTPException(500, "Export failed. Check FFmpeg, free space and take audio.") from None
        raise
