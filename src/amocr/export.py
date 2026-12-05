"""A book's transcription as a file to keep or share: plain text, or TEI XML (the scholarly standard).

Both are made from the saved pages exactly as typed (a diplomatic transcription: the scribe's spelling,
numerals and line breaks), never from the assembled passages, so nothing is normalised on the way out.
For a manuscript (`amocr manuscript`), the TEI header carries its description (repository, shelfmark,
microfilm, material, script, size, folios), and the transcription marks become TEI:

  [1v]          <milestone unit="folio" n="1v"/>      a new leaf side
  […]           <gap reason="illegible"/>             lost or illegible text
  [3]           <gap quantity="3" unit="akṣara"/>     about three akṣaras lost
  ⟨ … ⟩         <unclear>…</unclear>                  letters read with doubt
  [margin: …]   <add place="margin">…</add>            a marginal addition

Each page is a <pb/> with its status (draft, proofread, validated) and who transcribed and checked it.
Like everything derived from the texts, exports stay with the team (never in the repository).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from .assemble import FOLIO, is_manuscript
from .catalog import Work
from .patterns import gt_paths

MS_FIELDS = ("repository", "settlement", "shelfmark", "film", "material", "script", "size", "folios", "date", "note")


def _pages(work: Work) -> list[tuple[int, str, dict]]:
    """[(page, saved text, meta)] for every page someone saved, in order."""
    inv = work.workdir / "inventory.jsonl"
    n = len([ln for ln in inv.read_text(encoding="utf-8").splitlines() if ln.strip()]) if inv.exists() else 0
    out = []
    for p in range(1, n + 1):
        gt, meta = gt_paths(work, p)
        if gt.exists():
            m = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
            out.append((p, gt.read_text(encoding="utf-8"), m))
    return out


def _status(m: dict) -> str:
    from . import ladder

    return ladder.of(m)


def text(work: Work) -> str:
    ms = (work.extra or {}).get("manuscript", {})
    pages = _pages(work)
    head = [work.title, *(f"{k}: {ms[k]}" for k in MS_FIELDS if ms.get(k)),
            f"Transcription exported {datetime.now(timezone.utc).date().isoformat()} from Agama Mancha (Vimarsha "
            "Foundation), for internal use; diplomatic: as written, with folio marks [1v].",
            f"Pages transcribed: {len(pages)}; " + ", ".join(f"{s} {sum(_status(m) == s for _, _, m in pages)}"
                                                         for s in ("validated", "proofread", "draft")), ""]
    body = []
    for p, t, m in pages:
        body.append(f"--- page {p} ({_status(m)}) ---")
        body.append(t.rstrip("\n"))
    return "\n".join(head + body) + "\n"


def _line_xml(t: str) -> str:
    """One transcribed line → TEI inline markup (escaped first, then the marks)."""
    x = escape(t)
    x = re.sub(r"\[margin:\s*(.*?)\]", r'<add place="margin">\1</add>', x)
    x = re.sub(r"\[\s*(?:…|\.\.\.)\s*\]", '<gap reason="illegible"/>', x)
    x = re.sub(r"\[\s*(\d+)\s*\]", r'<gap reason="illegible" quantity="\1" unit="akṣara"/>', x)
    x = re.sub(r"⟨(.*?)⟩", r"<unclear>\1</unclear>", x)
    return x


def tei(work: Work) -> str:
    ms = (work.extra or {}).get("manuscript", {})
    pages = _pages(work)
    people = {}
    for _, _, m in pages:
        for role, key in (("transcribed", "saved_by"), ("proofread", "proofread_by"), ("validated", "validated_by")):
            if m.get(key):
                people.setdefault(m[key], set()).add(role)
    resp = "".join(f'<respStmt><resp>{escape(", ".join(sorted(r)))}</resp><name>{escape(n)}</name></respStmt>'
                   for n, r in sorted(people.items()))
    msdesc = ""
    if is_manuscript(work) or ms:
        ident = "".join(f"<{tag}>{escape(ms[k])}</{tag}>" for k, tag in (("settlement", "settlement"), ("repository", "repository"),
                                                                     ("shelfmark", "idno")) if ms.get(k))
        if ms.get("film"):
            ident += f'<altIdentifier type="microfilm"><idno>{escape(ms["film"])}</idno></altIdentifier>'
        phys = "".join(x for x in (
            ms.get("material") and f'<supportDesc material="{escape(ms["material"])}"><support>{escape(ms["material"])}</support></supportDesc>',
            ms.get("folios") and f'<extent><measure unit="folio">{escape(str(ms["folios"]))}</measure>'
                                 + (f'<dimensions><note>{escape(ms["size"])}</note></dimensions>' if ms.get("size") else "") + "</extent>",
        ) if x)
        hand = f'<handDesc><handNote script="{escape(ms["script"])}">{escape(ms["script"])}</handNote></handDesc>' if ms.get("script") else ""
        hist = f'<history><origin><origDate>{escape(ms["date"])}</origDate></origin></history>' if ms.get("date") else ""
        msdesc = (f"<msDesc><msIdentifier>{ident}</msIdentifier><msContents><msItem><title>{escape(work.title)}</title></msItem></msContents>"
                  + (f"<physDesc><objectDesc>{phys}</objectDesc>{hand}</physDesc>" if phys or hand else "") + hist
                  + (f"<additional><adminInfo><note>{escape(ms['note'])}</note></adminInfo></additional>" if ms.get("note") else "")
                  + "</msDesc>")
    body = []
    for p, t, m in pages:
        body.append(f'<pb n="{p}" ana="#{_status(m)}"/>')
        n = 0
        for raw in t.splitlines():
            line = raw.strip()
            if not line:
                continue
            fm = FOLIO.match(line)
            if fm:
                body.append(f'<milestone unit="folio" n="{escape(fm.group(1).replace(" ", "").lower())}"/>')
                continue
            n += 1
            body.append(f'<lb n="{n}"/>{_line_xml(line)}')
    today = datetime.now(timezone.utc).date().isoformat()
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<TEI xmlns="http://www.tei-c.org/ns/1.0">\n<teiHeader><fileDesc>'
            f"<titleStmt><title>{escape(work.title)}: a diplomatic transcription</title>{resp}</titleStmt>"
            "<publicationStmt><publisher>Vimarsha Foundation (Agama Mancha)</publisher>"
            f"<date>{today}</date><availability><p>For the Vimarsha Foundation's internal use.</p></availability></publicationStmt>"
            f"<sourceDesc>{msdesc or f'<p>{escape(work.source_name or work.title)}</p>'}</sourceDesc></fileDesc>"
            '<encodingDesc><editorialDecl><p>Diplomatic: as written (spelling, numerals, line breaks); folio changes as '
            'milestones; pages as pb with their status (draft, proofread, validated).</p></editorialDecl></encodingDesc>'
            "<revisionDesc><list>" + "".join(f'<item>page {p}: {escape(_status(m))}</item>' for p, _, m in pages) + "</list></revisionDesc>"
            "</teiHeader>\n<text><body><div>\n" + "\n".join(body) + "\n</div></body></text>\n</TEI>\n")
