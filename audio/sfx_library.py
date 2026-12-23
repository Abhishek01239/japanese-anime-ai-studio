"""Sound-effect library: manifest, asset validation and the fallback chain.

`assets/sfx/manifest.json` lists every sound event (name → path, volume,
speed, delay, start offset, pitch variation, ducking, category, fallback,
licence and source) and the mix settings (music level, ducking, loudness). `resolve(name)`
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
REQUIRED_EVENTS = ("whoosh", "pop", "footstep_sneak", "munch", "vine_boom", "record_scratch",
                   "anger_steam", "sad_trombone", "impact", "jump", "fall", "notification",
                   "laughter", "transition")
EVENT_KEYS = {"path", "volume", "speed", "delay", "start_offset", "pitch_variation", "duck",
              "category", "fallback", "license", "source", "description", "download"}
DEFAULT_MIX = {"music_db": -20.0, "music_fade": 0.6,
               "duck": {"enabled": True, "threshold": 0.03, "ratio": 8.0, "attack_ms": 15,
                        "release_ms": 350, "max_depth_db": 9.0},
               "voice_gain": 1.4, "target_lufs": -14.0, "true_peak_db": -1.5, "lra": 11.0,
               "tolerance_lu": 0.5}


@dataclass
class SfxEntry:
    name: str
    path: str = ""
    volume: float = 1.0
    speed: float = 1.0
    delay: float = 0.0                 # seconds added to every trigger of this event
    start_offset: float = 0.0          # seconds trimmed from the start of the file
    pitch_variation: float = 0.0       # semitones, ± (random per trigger, seeded)
    duck: bool = True                  # this sound pushes the music down
    category: str = "other"
    fallback: str = ""
    license: str = ""
    source: str = ""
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
            unknown = set(e) - EVENT_KEYS
            if unknown:
                raise ManifestError(f"SFX event {name!r}: unknown field(s) {sorted(unknown)}")
            for key in ("volume", "speed"):
                if key in e and (not isinstance(e[key], (int, float)) or e[key] <= 0):
                    raise ManifestError(f"SFX event {name!r}: {key} must be a positive number")
            for key in ("delay", "start_offset"):
                if key in e and (not isinstance(e[key], (int, float)) or e[key] < 0):
                    raise ManifestError(f"SFX event {name!r}: {key} must be a number >= 0")
            pv = e.get("pitch_variation", 0)
            if not isinstance(pv, (int, float)) or not 0 <= pv <= 12:
                raise ManifestError(f"SFX event {name!r}: pitch_variation must be 0-12 semitones")
            if "duck" in e and not isinstance(e["duck"], bool):
                raise ManifestError(f"SFX event {name!r}: duck must be true or false")
            fb = e.get("fallback", "")
            if fb and not (fb.startswith("procedural:") or fb.startswith("event:")):
                raise ManifestError(f"SFX event {name!r}: fallback must be procedural:<name> or event:<name>")
            if fb.startswith("event:") and fb.split(":", 1)[1] not in data["events"]:
                raise ManifestError(f"SFX event {name!r}: fallback names an unknown event")
            if "download" in e and not isinstance(e["download"], dict):
                raise ManifestError(f"SFX event {name!r}: download must be an object")
        self._check_cycles(data["events"])
        return data

    @staticmethod
    def _check_cycles(events: dict):
        for name in events:
            seen, cur = {name}, name
            while (events.get(cur, {}).get("fallback") or "").startswith("event:"):
                cur = events[cur]["fallback"].split(":", 1)[1]
                if cur in seen:
                    raise ManifestError(f"SFX event {name!r}: fallback loop through {cur!r}")
                seen.add(cur)

    def mix_config(self) -> dict:
        """The manifest's mix settings over the defaults (music level, ducking, loudness)."""
        cfg = json.loads(json.dumps(DEFAULT_MIX))
        for k, v in (self.data.get("mix") or {}).items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
        return cfg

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

    # -- validation and attribution ----------------------------------------------------
    def missing(self) -> list[str]:
        """Events whose own recorded file (manifest path or asset dir) is absent or unreadable."""
        out = []
        for n in self.names():
            e = self.entry(n)
            if (e.fallback or "").startswith("event:"):
                continue
            p = self.root / e.path if e.path else None
            found = p is not None and p.exists() and probe_audio(p)
            if not found:
                found = any((self.root / d / f"{n}{x}").exists() for d in self.data.get("asset_dirs", [])
                            for x in EXTS)
            if not found:
                out.append(n)
        return out

    def validate(self) -> dict:
        """Check the whole library: required events, every event playable, licences.

        Returns {"ok", "problems", "warnings", "events": {name: {origin, file, license}}}.
        A missing recorded file is only a warning (the fallback plays); an event that
        resolves to nothing playable, or a recorded file without an allowed licence, is
        a problem."""
        problems, warnings, events = [], [], {}
        for n in REQUIRED_EVENTS:
            if n not in self.entries:
                problems.append(f"required event {n!r} is not in the manifest")
        allowed = set(self.data.get("allowed_licenses", []))
        for n in self.names():
            try:
                r = self.resolve(n)
            except Exception as ex:  # noqa: BLE001
                problems.append(f"{n}: cannot resolve ({ex})")
                continue
            if not probe_audio(r.file):
                problems.append(f"{n}: {r.file} is not playable audio")
            lic = r.entry.license
            if r.origin in ("manifest", "asset_dir") and lic not in allowed:
                problems.append(f"{n}: recorded file {r.file.name} has licence {lic!r}, "
                                f"not one of {sorted(allowed)}")
            if r.origin == "procedural" and not (r.entry.fallback or "").startswith("event:"):
                warnings.append(f"{n}: no recorded file, using the procedural sound")
            events[n] = {"origin": r.origin, "file": str(r.file), "license":
                         "procedural (no licence needed)" if r.origin == "procedural" else lic,
                         "source": r.entry.source}
        return {"ok": not problems, "problems": problems, "warnings": warnings, "events": events}

    def generate_fallbacks(self) -> list[str]:
        """Write the procedural sound of every event without a recorded file. Returns names."""
        made = []
        for n in self.missing():
            fb = self.entry(n).fallback or f"procedural:{n}"
            synth = fb.split(":", 1)[1] if fb.startswith("procedural:") else n
            self._procedural(synth)
            made.append(n)
        return made

    def fetch(self) -> dict:
        """Download every configured, approved CC0 asset that is not on disk yet."""
        out = {}
        for n in self.names():
            e = self.entry(n)
            if not e.download:
                continue
            p = self.root / e.path if e.path else None
            if p is not None and p.exists() and probe_audio(p):
                out[n] = "present"
                continue
            out[n] = "downloaded" if self._download(e) is not None else "refused or failed"
        return out

    def attribution(self) -> str:
        """Markdown attribution for every sound and music bed, from the manifest and
        the download provenance."""
        prov_p = self.cache / "provenance.json"
        prov = json.loads(prov_p.read_text()) if prov_p.exists() else {}
        rows = ["# Sound attribution", "",
                "Generated by `python scripts/sfx_assets.py attribution` from "
                "`assets/sfx/manifest.json`. Only CC0-1.0 and public-domain recordings are "
                "allowed; procedural sounds are synthesised by `audio/sfx_synth.py` and need "
                "no licence.", "",
                "| Event | Plays | Licence | Source |", "|---|---|---|---|"]
        for n in self.names():
            r = self.resolve(n)
            e = r.entry
            if n in prov:
                lic, src = prov[n]["license"], f"{prov[n]['source'] or prov[n]['url']} (fetched {prov[n]['fetched']})"
            elif r.origin == "procedural":
                lic, src = "none needed", e.source or "procedural: audio/sfx_synth.py"
            else:
                lic, src = e.license, e.source
            rows.append(f"| {n} | {r.origin} | {lic} | {src} |")
        rows += ["", "| Music | Plays | Licence |", "|---|---|---|"]
        for mood, cfg in sorted((self.data.get("music") or {}).items()):
            p = self.root / cfg.get("path", "") if cfg.get("path") else None
            have = p is not None and p.exists()
            rows.append(f"| {mood} | {'file' if have else 'procedural loop'} | "
                        f"{cfg.get('license', '') if have else 'none needed'} |")
        return "\n".join(rows) + "\n"
