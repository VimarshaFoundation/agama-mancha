"""Per-machine settings in data/config.toml (never committed)."""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass

from .catalog import data_dir


@dataclass
class Config:
    operator: str = ""  # name credited on every page this machine processes
    proton_bin: str = "proton-drive"  # path to the Proton Drive CLI
    # Where the Proton tool keeps its sign-in: "" (the OS keychain, for a person at their own computer) or
    # "pass" (a GPG-encrypted file: a server's background jobs can't open a keychain). docs/deploy-mac.md.
    proton_store: str = ""
    proton_root: str = ""  # team folder, e.g. "/shared-with-me/Library"
    # The material folder: where Agama Mancha's material (readings, proofread text) is written.
    # A full path ("/shared-with-me/[OCR Mirror]/Agama Mancha") or a folder name inside
    # proton_root. It must be a folder volunteers can write to while the library stays
    # view-only for them (docs/drive-setup.md). There is no default: amocr won't guess.
    material: str = ""


def path():
    return data_dir() / "config.toml"


def apply_proton_store(cfg: "Config") -> None:
    """Tell the Proton tool where its sign-in is, through the environment it inherits
    (PROTON_DRIVE_CREDENTIALS_STORE, its README): set here, before any Proton call, so the safety
    wrapper (proton.py) stays unchanged. Keychain is the tool's own default."""
    import os

    if cfg.proton_store not in ("", "keychain", "pass"):
        raise SystemExit(f'proton_store must be "keychain" or "pass", not {cfg.proton_store!r}')
    if cfg.proton_store:
        os.environ["PROTON_DRIVE_CREDENTIALS_STORE"] = cfg.proton_store


def load() -> Config:
    p = path()
    if not p.exists():
        return Config()
    raw = tomllib.loads(p.read_text(encoding="utf-8"))
    if "mirror" in raw and "material" not in raw:  # the setting's earlier name
        raw["material"] = raw.pop("mirror")
    return Config(**{k: v for k, v in raw.items() if k in Config.__dataclass_fields__})


def save(cfg: Config) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)

    def q(s: str) -> str:
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

    p.write_text("".join(f"{k} = {q(v)}\n" for k, v in asdict(cfg).items()), encoding="utf-8")
