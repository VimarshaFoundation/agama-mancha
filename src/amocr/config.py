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
    # A second folder of PDFs, listed in the Library beside the team's, under own_name (docs/drive-setup.md,
    # "A folder of your own"). Only ever read: its books' results go to the material folder like any other's.
    own_folder: str = ""  # e.g. "/my-files/My Books"
    own_name: str = ""  # e.g. "Bala's texts"; the same on every machine that reads the folder


def check_own_folder(cfg: "Config") -> None:
    """Refuse a second folder that would list books twice, or the results as books."""
    from .proton import _inside, results_root

    if not cfg.own_folder:
        return
    if not cfg.own_folder.startswith("/"):
        raise SystemExit(f'the folder of your own must be a full Proton path like "/my-files/My Books", not {cfg.own_folder!r}')
    if not cfg.own_name.strip() or "/" in cfg.own_name or cfg.own_name in (".", ".."):
        raise SystemExit(f"the name of your own folder can't be empty or hold a slash: {cfg.own_name!r}")
    others = [("team folder", cfg.proton_root)] if cfg.proton_root else []
    if cfg.proton_root and cfg.material.strip():
        others.append(("material folder", results_root(cfg.proton_root, cfg.material)))
    for what, other in others:
        if _inside(cfg.own_folder, other) or _inside(other, cfg.own_folder):
            raise SystemExit(f"your own folder {cfg.own_folder!r} and the {what} {other!r} overlap; keep them apart")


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
