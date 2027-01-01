"""Tests for jh/resume.py: the gallery, filling templates, RenderCV input, and the checks."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from jh import cmd_resume, prefs, resume, synonyms, templating
from jh.shared import UsageError

SAMPLE = json.loads(resume.SAMPLE_CONTENT.read_text())
HAS_POPPLER = all(shutil.which(tool) for tool in ("pdftotext", "pdfinfo", "pdffonts", "pdftoppm"))


def minimal_pdf(path, lines, paint=""):
    """A one-page Letter PDF that shows `lines` in Helvetica, not embedded (a standard font)."""
    stream = paint + "BT /F1 10 Tf 50 740 Td 14 TL " + " ".join(f"({line}) '" for line in lines) + " ET"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               "/Resources << /Font << /F1 5 0 R >> >> >>",
               f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = "%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    Path(path).write_bytes(out.encode("latin-1"))


class GalleryTests(unittest.TestCase):
    def test_every_gallery_template_is_described_and_has_its_file(self):
        templates = [resume.describe(where, folder) for where, folder in resume.template_folders(None)]
        self.assertGreaterEqual(len(templates), 6)
        for template in templates:
            folder = resume.GALLERY / template["id"]
            needed = resume.ENGINES[template["engine"]]
            if needed:
                self.assertTrue((folder / needed).exists(), template["id"])
            self.assertIn(template["page"], resume.PAGES)
            self.assertTrue(template["license"], template["id"])

    def test_personal_templates_come_first(self):
        with tempfile.TemporaryDirectory() as home:
            mine = Path(home) / resume.PERSONAL / "mine-one"
            mine.mkdir(parents=True)
            (mine / "about.toml").write_text('engine = "chrome"\n')
            (mine / "template.html").write_text("<p>{{basics.name}}</p>")
            self.assertEqual(resume.template_folders(Path(home))[0], ("mine", mine))
            self.assertEqual(resume.find_template(Path(home), "mine-one"), mine)

    def test_a_draft_folder_can_be_named_by_its_path(self):
        self.assertEqual(resume.find_template(None, str(resume.GALLERY / "modern")), resume.GALLERY / "modern")
        with self.assertRaises(UsageError):
            resume.find_template(None, "out/no-such-draft")

    def test_an_unknown_template_is_a_usage_error(self):
        with self.assertRaises(UsageError):
            resume.find_template(None, "nope")

    def test_the_sample_fills_every_template_completely(self):
        data = templating.prepare(SAMPLE)
        data["page"], data["paper"] = "Letter", "letterpaper"
        for name, fmt, delimiters in (("template.html", "html", ("{{", "}}")), ("template.tex", "latex", ("<<", ">>"))):
            for path in resume.GALLERY.glob(f"*/{name}"):
                filled = templating.fill(path.read_text(), data, fmt, delimiters)
                self.assertNotIn(delimiters[0], filled.replace("<<=", ""), path)
                self.assertIn("Northwind Payments", filled, path)
                self.assertIn("forecast error fell", filled, path)


class ResumePreferencesTests(unittest.TestCase):
    def test_a_partial_resume_table_keeps_the_other_defaults(self):
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "profile").mkdir()
            (Path(home) / "profile" / "preferences.toml").write_text('[resume]\npage = "by-country"\n')
            loaded = prefs.load(Path(home))["resume"]
        self.assertEqual((loaded["page"], loaded["overflow"], loaded["template"]), ("by-country", "ask", ""))


class DefaultTemplateTests(unittest.TestCase):
    """Without --template, a person's own design is used, never a gallery one."""

    def home_with(self, *ids, chosen=""):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for template_id in ids:
            folder = home / resume.PERSONAL / template_id
            folder.mkdir(parents=True)
            (folder / "about.toml").write_text('engine = "chrome"\n')
        (home / "profile").mkdir(exist_ok=True)
        (home / "profile" / "preferences.toml").write_text(f'[resume]\ntemplate = "{chosen}"\n')
        return home

    def test_the_chosen_template_wins(self):
        self.assertEqual(cmd_resume.default_template(self.home_with("july", "kg", chosen="kg")), "kg")

    def test_an_only_template_is_used(self):
        self.assertEqual(cmd_resume.default_template(self.home_with("kg")), "kg")

    def test_several_without_a_choice_name_them(self):
        with self.assertRaisesRegex(UsageError, "yours: july, kg"):
            cmd_resume.default_template(self.home_with("july", "kg"))

    def test_no_workspace_never_falls_back_to_the_gallery(self):
        with self.assertRaisesRegex(UsageError, "jh resume templates"):
            cmd_resume.default_template(None)


class RenderCvInputTests(unittest.TestCase):
    def test_json_resume_maps_to_rendercv_sections(self):
        source = resume.rendercv_input(SAMPLE, {"theme": "classic", "font_size": 10}, "A4", 1.0)
        cv = source["cv"]
        self.assertEqual(cv["name"], "Asha Verma")
        self.assertEqual(cv["location"], "Pune, India")
        self.assertEqual(cv["custom_connections"][0]["placeholder"], "linkedin.com/in/asha-verma-example")
        self.assertEqual(cv["sections"]["education"][0]["start_date"], 2014)
        job = cv["sections"]["experience"][0]
        self.assertEqual((job["company"], job["start_date"], job["end_date"]), ("Northwind Payments", "2023-04", "present"))
        self.assertEqual(cv["sections"]["skills"][0]["label"], "Machine learning")
        self.assertEqual(cv["sections"]["certifications"][0], {"bullet": "**AWS:** Machine Learning Specialty"})
        self.assertEqual(source["design"]["page"]["size"], "a4")
        self.assertFalse(source["design"]["header"]["connections"]["show_icons"])
        self.assertNotIn("font_size", source["design"]["typography"])

    def test_the_templates_design_table_is_merged_in(self):
        about = {"theme": "classic", "design": {"page": {"top_margin": "0.5in"}, "colors": {"name": "#000"}}}
        design = resume.rendercv_input(SAMPLE, about, "A4", 1.0)["design"]
        self.assertEqual(design["page"], {"size": "a4", "show_footer": False, "show_top_note": False,
                                          "top_margin": "0.5in"})
        self.assertEqual(design["colors"], {"name": "#000"})

    def test_shrinking_sets_the_body_size_and_needs_a_base(self):
        source = resume.rendercv_input(SAMPLE, {"theme": "classic", "font_size": 10}, "Letter", 0.9)
        self.assertEqual(source["design"]["typography"]["font_size"]["body"], "9.0pt")
        with self.assertRaises(UsageError):
            resume.rendercv_input(SAMPLE, {"theme": "classic"}, "Letter", 0.9)


class CheckPartsTests(unittest.TestCase):
    def test_keywords_match_through_synonyms(self):
        groups = synonyms.DEFAULT_GROUPS
        result, detail = resume.keyword_check("Built RAG systems in Python and k8s", ["python", "kubernetes", "rust"],
                                              groups + [["kubernetes", "k8s"]])
        self.assertEqual(result, "warn")
        self.assertIn("2 of 3", detail)
        self.assertIn("missing: rust", detail)

    def test_plain_ignores_spacing_hyphenation_and_bold(self):
        self.assertEqual(resume.plain("**Cut** latency\nfrom 180 ms"), resume.plain("Cut la-tency from 180ms"))

    def test_content_checks_find_missing_lines_and_weak_bullets(self):
        content = {"basics": {"name": "A B"}, "work": [{"name": "Acme", "position": "Engineer",
                                                       "highlights": ["Responsible for reports", "Grew sales 20%"]}]}
        by_name = {}
        resume.add_content_checks(content, "A B\nAcme Engineer\nResponsible for reports",
                                  lambda name, result, detail="": by_name.update({name: (result, detail)}))
        self.assertEqual(by_name["text round trip"][0], "fail")
        self.assertIn("Grew sales", by_name["text round trip"][1])
        self.assertEqual(by_name["strong openings"][0], "warn")
        self.assertEqual(by_name["numbers in bullets"][0], "pass")

    def test_facts_must_be_in_the_master_cv(self):
        result, detail = resume.facts_check("Cut cost 25% and saved $1.1M", "Cut cost 25% in 2024")
        self.assertEqual(result, "fail")
        self.assertIn("$1.1M", detail)


def line(x0, y0, x1, y1, *words):
    """A layout line whose words share its box evenly."""
    step = (x1 - x0) / len(words)
    return ((x0, y0, x1, y1), [((x0 + i * step, y0, x0 + (i + 1) * step, y1), word) for i, word in enumerate(words)])


class LayoutCheckTests(unittest.TestCase):
    def results(self, *pages):
        found = {}
        resume.add_layout_checks(list(pages), lambda name, result, detail="": found.setdefault(name, (result, detail)))
        return found

    def test_a_full_page_with_clean_lines_passes(self):
        page = (612, 792, [line(50, 40, 560, 52, "Asha", "Verma"), line(50, 700, 560, 712, "Python", "SQL")])
        found = self.results(page)
        self.assertEqual({name: result for name, (result, _) in found.items()},
                         {"page fill": "pass", "edges": "pass", "dangling separators": "pass", "short last lines": "pass",
                          "overlapping text": "pass"})

    def test_a_short_page_warns_with_how_far_the_text_reaches(self):
        result, detail = self.results((612, 792, [line(50, 40, 560, 400, "Short")]))["page fill"]
        self.assertEqual(result, "warn")
        self.assertIn("51%", detail)

    def test_a_mostly_empty_last_page_warns(self):
        full = (612, 792, [line(50, 40, 560, 740, "Full")])
        self.assertEqual(self.results(full, (612, 792, [line(50, 40, 560, 120, "Spill")]))["page fill"][0], "warn")

    def test_a_separator_at_a_line_end_or_start_warns(self):
        page = (612, 792, [line(50, 40, 560, 52, "a@b.com", "|", "Pune", "|"), line(50, 54, 300, 66, "github.com/x"),
                           line(50, 700, 560, 712, "•", "Bullets", "may", "start", "a", "line")])
        result, detail = self.results(page)["dangling separators"]
        self.assertEqual(result, "warn")
        self.assertIn("a@b.com | Pune |", detail)
        self.assertNotIn("Bullets", detail)

    def test_a_paragraph_ending_in_one_or_two_words_warns(self):
        page = (612, 792, [line(50, 40, 560, 52, "Cut", "latency", "by", "distilling", "into", "a", "small"),
                           line(62, 53, 100, 65, "network."),
                           line(50, 80, 300, 92, "Senior", "Engineer"), line(50, 93, 120, 105, "Pune,", "India"),
                           line(50, 700, 560, 712, "Python")])
        result, detail = self.results(page)["short last lines"]
        self.assertEqual(result, "warn")
        self.assertIn("network.", detail)
        self.assertNotIn("India", detail)

    def test_text_at_the_edge_warns_and_off_the_page_fails(self):
        self.assertEqual(self.results((612, 792, [line(5, 40, 560, 740, "Edge")]))["edges"][0], "warn")
        self.assertEqual(self.results((612, 792, [line(50, 40, 640, 740, "Off")]))["edges"][0], "fail")

    def test_words_drawn_over_each_other_fail(self):
        page = (612, 792, [line(50, 40, 560, 740, "Title"), line(400, 300, 560, 312, "2016"),
                           line(50, 760, 300, 790, "Name"), line(50, 784, 300, 794, "touching")])
        result, detail = self.results(page)["overlapping text"]
        self.assertEqual(result, "fail")
        self.assertIn("2016", detail)
        self.assertNotIn("touching", detail)  # boxes that only touch at their edges are fine


@unittest.skipUnless(HAS_POPPLER, "needs poppler-utils")
class CheckPdfTests(unittest.TestCase):
    def test_a_plain_pdf_is_checked_and_its_unembedded_font_fails(self):
        with tempfile.TemporaryDirectory() as work:
            pdf = Path(work) / "r.pdf"
            minimal_pdf(pdf, ["Asha Verma", "asha@example.com  +91 98765 43210", "Summary",
                              "Machine learning engineer building ranking systems for retail and payments teams.",
                              "Experience", "Senior ML Engineer, Northwind   Apr 2023 - Present",
                              "Shipped a forecasting service used by 1,200 stores across the country every day.",
                              "Skills", "Python, PyTorch, Spark, Kubernetes, SQL, Docker, AWS and GCP",
                              "Education", "BTech Computer Science, University of Pune   2016 - 2020"])
            report = resume.check(pdf, keywords=["python", "pytorch"], groups=synonyms.DEFAULT_GROUPS)
            results = {item["check"]: item["result"] for item in report["checks"]}
            self.assertEqual(results["fonts embedded"], "fail")
            self.assertFalse(report["ok"])
            for name in ("text layer", "contact details", "section headings", "dates", "keywords", "pages",
                         "reading order", "broken characters"):
                self.assertEqual(results[name], "pass", name)

    def test_words_nobody_can_see_are_found(self):
        with tempfile.TemporaryDirectory() as work:
            pdf = Path(work) / "r.pdf"
            minimal_pdf(pdf, ["Asha Verma", "Experience"])
            self.assertEqual(resume.hidden_text_check(pdf, resume.layout_pages(pdf))[0], "pass")
            minimal_pdf(pdf, ["python kubernetes"], paint="1 g ")  # white on white
            self.assertEqual(resume.hidden_text_check(pdf, resume.layout_pages(pdf))[0], "fail")

    def test_a_pdf_looks_the_same_as_itself(self):
        with tempfile.TemporaryDirectory() as work:
            pdf = Path(work) / "r.pdf"
            minimal_pdf(pdf, ["Asha Verma", "Experience"])
            self.assertEqual(resume.visual_difference(pdf, pdf), 0)
            self.assertEqual(resume.font_families(pdf), {"Helvetica"})


if __name__ == "__main__":
    unittest.main()
