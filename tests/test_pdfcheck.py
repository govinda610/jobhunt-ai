"""Tests for `jh pdfcheck` (checks a rendered PDF), run through the real CLI. PDFs are written as raw bytes."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PDF_TOOLS_PRESENT = bool(shutil.which("pdftotext") and shutil.which("pdfinfo"))
LINE = "Senior engineer who built payment systems and data platforms for banks and fintech teams."


def run_jh(*args, env=None):
    """Run the jh CLI as a subprocess. Without `env`, the current environment is used."""
    return subprocess.run(
        [sys.executable, "-m", "jh.cli", *args],
        cwd=REPO,
        env=env if env is not None else dict(os.environ),
        capture_output=True,
        text=True,
    )


def run_json(*args):
    """Run a command with --json; return (exit code, parsed stdout)."""
    result = run_jh(*args, "--json")
    return result.returncode, json.loads(result.stdout)


def pdf_escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(path, pages):
    """Write a minimal PDF: `pages` is a list of pages, each a list of text lines (ASCII only)."""
    count = len(pages)
    font_number = 3 + 2 * count
    kids = " ".join(f"{3 + 2 * index} 0 R" for index in range(count))
    bodies = ["<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {count} >>"]
    for index, lines in enumerate(pages):
        shown = " ".join(f"({pdf_escape(line)}) Tj T*" for line in lines)
        content = f"BT /F1 11 Tf 14 TL 72 720 Td {shown} ET"
        resources = f"<< /Font << /F1 {font_number} 0 R >> >>"
        bodies.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * index} 0 R /Resources {resources} >>")
        bodies.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    bodies.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(bodies, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref_at = len(out)
    out += f"xref\n0 {len(bodies) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(bodies) + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n".encode()
    path.write_bytes(out)


@unittest.skipUnless(PDF_TOOLS_PRESENT, "pdftotext/pdfinfo not installed: skipping pdfcheck tests")
class PdfcheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pdf = Path(self.tmp.name) / "resume.pdf"

    def check(self, pages, *extra):
        make_pdf(self.pdf, pages)
        return run_json("pdfcheck", str(self.pdf), *extra)

    def test_good_resume_passes_every_check(self):
        contact = ["Contact: jane.doe@example.com", "Phone: +91 98765 43210"]
        code, data = self.check([[LINE] * 4 + contact])
        self.assertEqual(code, 0, data)
        self.assertEqual(data["pages"], 1)
        self.assertTrue(all(data["checks"].values()), data["checks"])

    def test_missing_email_exits_2(self):
        code, data = self.check([[LINE] * 4 + ["Phone: +91 98765 43210"]])
        self.assertEqual(code, 2, data)
        self.assertFalse(data["checks"]["has_email"])

    def test_too_many_pages_exits_2(self):
        page = [LINE] * 4 + ["jane.doe@example.com", "+91 98765 43210"]
        code, data = self.check([page, page, page], "--max-pages", "2")
        self.assertEqual(code, 2, data)
        self.assertEqual(data["pages"], 3)
        self.assertFalse(data["checks"]["pages_within_max"])

    def test_too_little_text_exits_2(self):
        code, data = self.check([["Hi there"]])
        self.assertEqual(code, 2, data)
        self.assertFalse(data["checks"]["enough_text"])

    def test_missing_pdf_tools_exit_1(self):
        make_pdf(self.pdf, [[LINE]])
        empty_path = Path(self.tmp.name) / "empty-bin"
        empty_path.mkdir()
        env = {**os.environ, "PATH": str(empty_path)}
        result = run_jh("pdfcheck", str(self.pdf), env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("not found", result.stderr)


if __name__ == "__main__":
    unittest.main()
