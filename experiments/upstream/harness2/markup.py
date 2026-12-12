"""Check the document-conversion mechanism of Harness² Figure 18, without an LLM judge."""

import argparse
import io
import subprocess
import xml.etree.ElementTree as ET
import zipfile

from pinned import SOURCE, UPSTREAM, WORK, git, publish, require

PANDOC = "3dde36a9ddd68b8677397d9c59c891d9b8763b89"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def fixture(name):
    return git(WORK / "pandoc", "show", f"{PANDOC}:test/docx/{name}")


def markup(container, tracked):
    """Hold proposed wording constant while changing only the revision encoding."""
    old = '<w:r><w:rPr><w:strike/></w:rPr><w:t xml:space="preserve">Tuesday </w:t></w:r>'
    new = "<w:r><w:rPr><w:b/></w:rPr><w:t>Friday</w:t></w:r>"
    if tracked:
        old = (
            '<w:del w:id="1" w:author="Editor"><w:r><w:delText xml:space="preserve">'
            "Tuesday </w:delText></w:r></w:del>"
        )
        new = '<w:ins w:id="2" w:author="Editor"><w:r><w:t>Friday</w:t></w:r></w:ins>'
    document = (
        f'<w:document xmlns:w="{W}"><w:body><w:p>'
        '<w:r><w:t xml:space="preserve">The meeting is on </w:t></w:r>'
        + old
        + new
        + "<w:r><w:t>.</w:t></w:r></w:p></w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as out:
        for name in container.namelist():
            out.writestr(name, document if name == "word/document.xml" else container.read(name))
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader", choices=["pandoc", "textutil"], required=True)
    args = parser.parse_args()
    scoring = git(
        UPSTREAM, "show", f"{SOURCE}:tests/fixtures/harvey-labs/evaluation/scoring.py.txt"
    )
    require(
        b"track_changes: DocxTrackChanges = DocxTrackChanges.ACCEPT" in scoring,
        "LAB reader changed",
    )
    require(b"--track-changes={track_changes.value}" in scoring, "reader does not enforce mode")

    # Independently check both encodings against Pandoc's own reader test artifacts.
    container = zipfile.ZipFile(io.BytesIO(fixture("track_changes_deletion.docx")))
    doc = ET.fromstring(container.read("word/document.xml"))
    word = doc.find(f".//{{{W}}}delText").text.split()[1].encode()
    require(word not in fixture("track_changes_deletion_accept.native"), "unexpected deletion")
    require(word in fixture("track_changes_deletion_all.native"), "missing deletion control")
    with zipfile.ZipFile(io.BytesIO(fixture("inline_formatting.docx"))) as inline:
        body = ET.fromstring(inline.read("word/document.xml"))
        strike = next(
            r for r in body.iter(f"{{{W}}}r") if r.find(f"{{{W}}}rPr/{{{W}}}strike") is not None
        )
        phrase = strike.find(f"{{{W}}}t").text
        require(
            f'Strikeout [Str "{phrase}"]'.encode() in fixture("inline_formatting.native"),
            "strike lost",
        )

    if args.reader == "pandoc":
        cmd = ["pandoc", "-f", "docx", "-t", "markdown", "--wrap=none", "--track-changes=accept"]
    else:
        cmd = ["/usr/bin/textutil", "-convert", "txt", "-format", "docx", "-stdin", "-stdout"]
    results = {}
    for variant in ("tracked", "inline"):
        data = markup(container, variant == "tracked")
        text = subprocess.check_output(cmd, input=data, timeout=30).decode()
        results[variant] = {
            "former_word_visible": "Tuesday" in text,
            "new_word_visible": "Friday" in text,
        }
        require(
            "Friday" in text and ("Tuesday" in text) == (variant == "inline"), "reader mismatch"
        )
    publish(
        {
            "source": SOURCE,
            "pandoc_fixture_revision": PANDOC,
            "fixture_checks": 3,
            "paired_reader": args.reader,
            "model_calls": 0,
            "public_fixture_results": results,
        }
    )


if __name__ == "__main__":
    main()
