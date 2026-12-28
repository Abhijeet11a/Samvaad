"""Sarvam dubbing transport. The caller owns identity, consent and quota reservation."""
import asyncio
import ipaddress
import os
import re
import socket
import struct
import subprocess
from http.client import HTTPException as ProtocolError, HTTPSConnection
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import HTTPException
from imageio_ffmpeg import get_ffmpeg_exe

from services import policy
from services.gateway.production import LOCAL_CONTEXT

LANGUAGES = frozenset(code + "-IN" for code in "hi en bn gu kn ml mr or pa ta te as".split())
MAX_WAV = 16 * 1024 * 1024
API = "https://api.sarvam.ai/dubbing/jobs"
BUCKET = "saas-prod-studio-app.s3.amazonaws.com"
_JOB = re.compile(r"[a-zA-Z0-9_-]{1,128}")
_PCM = bytes.fromhex("0100000000001000800000aa00389b71")


async def _api(path, body=None):
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        raise HTTPException(503, "Dubbing is unavailable.")
    try:
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=25,
                                     verify=LOCAL_CONTEXT) as client:
            response = await client.request("GET" if body is None else "POST", API + path,
                                            headers={"api-subscription-key": key}, json=body)
        if response.status_code == 402:
            raise HTTPException(402, await asyncio.to_thread(policy.exhausted))
        if response.status_code == 429:
            raise HTTPException(429, "The dubbing service is busy.")
        response.raise_for_status()
        data = response.json()["data"]
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Could not confirm the dubbing request.") from None


def _signed(link, upload_id):
    if not isinstance(link, str) or len(link) > 16384 or re.search(r"[\x00-\x20\\]", link):
        raise ValueError
    url = urlsplit(link)
    host = url.hostname
    if not host or url.scheme != "https" or url.netloc not in (host, host + ":443") or url.fragment:
        raise ValueError
    params = parse_qs(url.query, max_num_fields=64)
    if host == BUCKET:
        if (params.get("X-Amz-Algorithm") != ["AWS4-HMAC-SHA256"]
                or not re.fullmatch(r"[0-9a-fA-F]{64}", params.get("X-Amz-Signature", [""])[0])
                or "host" not in params.get("X-Amz-SignedHeaders", [""])[0].split(";")
                or not {"X-Amz-Date", "X-Amz-Expires", "X-Amz-Credential"} <= params.keys()
                or upload_id and upload_id not in url.path):
            raise ValueError
    elif not (params.get("sig") and (host == "api.sarvam.ai" or re.fullmatch(
            r"[a-z0-9]{3,24}\.(?:blob\.core\.windows\.net|z\d{2}\.blob\.storage\.azure\.net)", host))):
        raise ValueError
    return host, url.path + "?" + url.query


def _storage(host):
    # Pin a public address for the socket. Preserve the original hostname for TLS and Host.
    address = socket.gethostbyname(host)
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast:
        raise ValueError
    conn = HTTPSConnection(host, timeout=40, context=LOCAL_CONTEXT)
    with socket.create_connection((address, 443), timeout=40) as raw:
        conn.sock = LOCAL_CONTEXT.wrap_socket(raw, server_hostname=host)
    return conn


def _media(link, upload_id=None, wav=None):
    # Signed URLs must not pass through an API client, redirect handler or HTTP access logger.
    try:
        host, path = _signed(link, upload_id)
        headers = {}
        if wav is not None:
            headers["Content-Type"] = "audio/wav"
            if host != BUCKET:
                headers["x-ms-blob-type"] = "BlockBlob"
        conn = _storage(host)
        try:
            conn.request("PUT" if wav is not None else "GET", path, headers=headers, body=wav)
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                raise ValueError
            if wav is None:
                audio = response.read(MAX_WAV + 1)
                _check_wave(audio)
                return audio
        finally:
            conn.close()
    except (ValueError, OSError, ProtocolError, struct.error):
        raise HTTPException(502, "Dub upload failed." if wav is not None else
                            "Could not retrieve the dubbed WAV. Recheck this job.") from None


def _check_wave(wav):
    if (not 44 <= len(wav) <= MAX_WAV or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE"
            or int.from_bytes(wav[4:8], "little") != len(wav)-8):
        raise ValueError
    pos, rate, found = 12, 0, False
    while pos + 8 <= len(wav):
        tag, size = struct.unpack_from("<4sI", wav, pos)
        pos += 8
        if pos + size > len(wav):
            raise ValueError
        if tag == b"fmt ":
            if rate or size < 16:
                raise ValueError
            fmt, channels, hz, rate, align, bits = struct.unpack_from("<HHIIHH", wav, pos)
            if fmt == 0xfffe:
                if size < 40 or wav[pos+24:pos+40] != _PCM:
                    raise ValueError
                extension, valid = struct.unpack_from("<HH", wav, pos+16)
                if extension != 22 or not 0 < valid <= bits:
                    raise ValueError
            elif fmt != 1:
                raise ValueError
            if (channels not in (1, 2) or not 8000 <= hz <= 96000 or bits not in (8, 16, 24, 32)
                    or align != channels * bits // 8 or rate != hz * align):
                raise ValueError
        if tag == b"data":
            if found or not rate or not 0 < size <= rate * 900 or size % align:
                raise ValueError
            found = True
        pos += size + (size % 2)
    if not found or pos != len(wav):
        raise ValueError


async def submit(wav: bytes, source: str, target: str, speakers: int, *, on_start=None) -> str:
    if (source not in LANGUAGES or target not in LANGUAGES or target == source
            or type(speakers) is not int or not 1 <= speakers <= 9):
        raise HTTPException(422, "Choose two different languages and a valid speaker count.")
    try:
        _check_wave(wav)
    except (ValueError, struct.error):
        raise HTTPException(422, "Choose a valid PCM WAV export.") from None
    data = await _api("", dict(src_lang=source, target_langs=[target], num_speakers=speakers,
                               voice_cloning=True, editor_flow=False, export_options=["audio"]))
    job = data.get("job_id")
    if not isinstance(job, str) or not _JOB.fullmatch(job):
        raise HTTPException(502, "Could not identify the dubbing job.")
    if data.get("processing_started") is not True:
        await asyncio.to_thread(_media, data.get("upload_url"), job, wav)
        try:
            await _api(f"/{job}/start", {})
        except (HTTPException, asyncio.CancelledError) as error:
            # An ambiguous response may already have initiated a billable job.
            if on_start and getattr(error, "status_code", 502) not in (402, 429):
                on_start(job)
            raise
    return job


async def _export(job, target):
    if not _JOB.fullmatch(job) or target not in LANGUAGES:
        raise HTTPException(422, "Invalid dubbing job.")
    data = await _api(f"/{job}/export-status")
    exports = data.get("exports")
    if not isinstance(exports, list):
        raise HTTPException(502, "Could not confirm the export status.")
    return next((entry for entry in exports if isinstance(entry, dict)
                 and entry.get("export_type") == "audio" and entry.get("target_language") == target), {})


async def status(job: str, target: str) -> dict:
    if not _JOB.fullmatch(job) or target not in LANGUAGES:
        raise HTTPException(422, "Invalid dubbing job.")
    live = await _api(f"/{job}/live-status")
    state = live.get("status")
    if state in ("not_started", "queued", "in_progress"):
        progress = live.get("progress")
        if type(progress) in (int, float) and 0 <= progress < 100:
            return dict(state="pending", progress=int(progress))
        return dict(state="pending")
    if state == "failed":
        return dict(state="failed")
    if state != "completed":
        raise HTTPException(502, "Could not confirm the job status.")
    result = await _export(job, target)
    if result.get("status") == "failed":
        return dict(state="failed")
    return dict(state="completed" if result.get("status") == "completed" and result.get("download_url") else "exporting")


async def download(job: str, target: str) -> bytes:
    result = await _export(job, target)
    if result.get("status") != "completed":
        raise HTTPException(409, "The dubbed WAV is not ready.")
    return await asyncio.to_thread(_media, result.get("download_url"))


def _convert(wav):
    try:
        _check_wave(wav)
        result = subprocess.run(
            [get_ffmpeg_exe(), "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "pipe",
             "-f", "wav", "-i", "pipe:0", "-map", "0:a:0", "-map_metadata", "-1",
             "-c:a", "libmp3lame", "-b:a", "128k", "-f", "mp3", "pipe:1"],
            input=wav, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=30,
            env={k: os.environ[k] for k in ("SystemRoot", "TEMP", "TMP", "PATH") if k in os.environ},
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if not result.stdout:
            raise ValueError
        return result.stdout
    except (ValueError, struct.error, subprocess.SubprocessError, RuntimeError, OSError):
        raise HTTPException(502, "MP3 conversion failed. Download the original WAV.") from None


async def mp3(wav: bytes) -> bytes:
    return await asyncio.to_thread(_convert, wav)
