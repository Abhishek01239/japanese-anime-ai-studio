"""Sound-effect library: manifest, asset validation and the fallback chain.

`assets/sfx/manifest.json` lists every sound event (name → path, volume,
speed, start offset, pitch variation, fallback, licence). `resolve(name)`
finds a playable file for an event in this order:

1. the manifest path, if the file exists and ffprobe reads it as audio;
2. a file named after the event in any configured asset directory;
3. a download from an *approved* source, only when the entry configures
   one with a URL, a SHA-256 checksum and a licence in `allowed_licenses`
   (CC0 / public domain) and the URL's host is in `approved_sources`; the
   file is checksum-verified, probed, and its source and licence recorded
   in `<cache>/provenance.json`;
4. the entry's `fallback`: another event (`event:<name>`) or procedural
   synthesis (`procedural:<name>`) written to the cache.

Nothing copyrighted or unlicensed is ever fetched: without an approved
source configured, step 3 is skipped and the procedural sound is used.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from audio import sfx_synth

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "assets" / "sfx" / "manifest.json"
EXTS = (".wav", ".ogg", ".flac", ".mp3")


@dataclass
class SfxEntry:
    name: str
    path: str = ""
    volume: float = 1.0
    speed: float = 1.0
    start_offset: float = 0.0
    pitch_variation: float = 0.0       # semitones, ± (random per trigger, seeded)
    fallback: str = ""
    license: str = ""
    download: dict = field(default_factory=dict)
    description: str = ""


@dataclass
class Resolved:
    name: str
    file: Path
    entry: SfxEntry
    origin: str                         # manifest | asset_dir | download | procedural


class ManifestError(ValueError):
    pass


def probe_audio(path: Path) -> bool:
    """True if ffprobe finds an audio stream with a positive duration."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=codec_type:format=duration", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=30)
        data = json.loads(out.stdout or "{}")
        return bool(data.get("streams")) and float(data.get("format", {}).get("duration", 0)) > 0
    except Exception:  # noqa: BLE001
        return False


class SfxLibrary:
    def __init__(self, manifest: str | Path = MANIFEST, root: str | Path = ROOT,
                 allow_download: bool = True, log=print):
        self.root = Path(root)
        self.manifest_path = Path(manifest)
        self.allow_download = allow_download
        self.log = log
        self.data = self._load()
        self.cache = self.root / self.data.get("cache_dir", "data/sfx_cache")
        self.entries = {n: SfxEntry(name=n, **{k: v for k, v in e.items()
                                                if k in SfxEntry.__dataclass_fields__ and k != "name"})
                        for n, e in self.data["events"].items()}
        self._resolved: dict[str, Resolved] = {}

    def _load(self) -> dict:
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ManifestError(f"cannot read SFX manifest {self.manifest_path}: {e}") from e
        if not isinstance(data.get("events"), dict) or not data["events"]:
            raise ManifestError("SFX manifest has no 'events'")
        for name, e in data["events"].items():
            if not isinstance(e, dict):
                raise ManifestError(f"SFX event {name!r} must be an object")
            for key in ("volume", "speed"):
                if key in e and (not isinstance(e[key], (int, float)) or e[key] <= 0):
                    raise ManifestError(f"SFX event {name!r}: {key} must be a positive number")
        return data

    def names(self) -> list[str]:
        return sorted(self.entries)

    def entry(self, name: str) -> SfxEntry:
        return self.entries.get(name) or SfxEntry(name=name, fallback=f"procedural:{name}")

    # -- resolution ---------------------------------------------------------------
    def resolve(self, name: str, _depth: int = 0) -> Resolved:
        if name in self._resolved:
            return self._resolved[name]
        e = self.entry(name)
        res = None
        if e.path:
            p = self.root / e.path
            if p.exists() and probe_audio(p):
                res = Resolved(name, p, e, "manifest")
        if res is None:
            for d in self.data.get("asset_dirs", []):
                for ext in EXTS:
                    p = self.root / d / f"{name}{ext}"
                    if p.exists() and probe_audio(p):
                        res = Resolved(name, p, e, "asset_dir")
                        break
                if res:
                    break
        if res is None and e.download and self.allow_download:
            p = self._download(e)
            if p is not None:
                res = Resolved(name, p, e, "download")
        if res is None:
            fb = e.fallback or f"procedural:{name}"
            if fb.startswith("event:") and _depth < 4:
                other = self.resolve(fb.split(":", 1)[1], _depth + 1)
                res = Resolved(name, other.file, e, other.origin)
            else:
                synth = fb.split(":", 1)[1] if ":" in fb else name
                res = Resolved(name, self._procedural(synth), e, "procedural")
        self._resolved[name] = res
        return res

    def _procedural(self, name: str) -> Path:
        out = self.cache / "procedural" / f"{name}.wav"
        if not out.exists():
            sfx_synth.write_wav(out, sfx_synth.make(name, seed=sum(map(ord, name))))
        return out

    def _approved(self, url: str, licence: str) -> bool:
        host = urllib.parse.urlparse(url).hostname or ""
        hosts = {s.get("host") for s in self.data.get("approved_sources", []) if isinstance(s, dict)}
        return (urllib.parse.urlparse(url).scheme == "https" and host in hosts
                and licence in set(self.data.get("allowed_licenses", [])))

    def _download(self, e: SfxEntry) -> Path | None:
        url, sha, lic = e.download.get("url", ""), e.download.get("sha256", ""), e.download.get("license", "")
        if not (url and sha and lic):
            self.log(f"[sfx] {e.name}: download skipped (needs url, sha256 and license)")
            return None
        if not self._approved(url, lic):
            self.log(f"[sfx] {e.name}: download refused ({lic!r} from an unapproved source)")
            return None
        dest = self.cache / "downloads" / f"{e.name}{Path(urllib.parse.urlparse(url).path).suffix or '.wav'}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(url, timeout=30) as r:   # noqa: S310 - https + allowlist
                data = r.read(20_000_000)
        except Exception as ex:  # noqa: BLE001
            self.log(f"[sfx] {e.name}: download failed ({ex}); using the fallback")
            return None
        if hashlib.sha256(data).hexdigest() != sha.lower():
            self.log(f"[sfx] {e.name}: checksum mismatch; download discarded")
            return None
        dest.write_bytes(data)
        if not probe_audio(dest):
            dest.unlink(missing_ok=True)
            self.log(f"[sfx] {e.name}: downloaded file is not audio; discarded")
            return None
        prov = self.cache / "provenance.json"
        rec = json.loads(prov.read_text()) if prov.exists() else {}
        rec[e.name] = {"url": url, "sha256": sha, "license": lic,
                       "source": e.download.get("source", ""), "fetched": time.strftime("%Y-%m-%d")}
        prov.write_text(json.dumps(rec, indent=2))
        return dest

    # -- music ------------------------------------------------------------------
    def music(self, mood: str, seed: int = 0) -> tuple[Path, float]:
        """(loop file, volume dB) for a mood: the manifest file, else a generated loop."""
        cfg = self.data.get("music", {}).get(mood) or self.data.get("music", {}).get("funny", {})
        vol = float(cfg.get("volume_db", -20))
        p = self.root / cfg.get("path", "") if cfg.get("path") else None
        if p is not None and p.exists() and probe_audio(p):
            return p, vol
        out = self.cache / "music" / f"{mood}_{seed % 3}.wav"
        if not out.exists():
            sfx_synth.write_wav(out, sfx_synth.music_loop(mood, seed % 3))
        return out, vol

    def report(self) -> dict:
        """{event: origin} for every manifest event (resolves them all)."""
        return {n: self.resolve(n).origin for n in self.names()}
