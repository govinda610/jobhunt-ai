"""Tests for jh/templating.py: the Mustache subset that fills resume templates, and the fields it derives."""

import unittest

from jh import templating


def fill(text, data, fmt="html", delimiters=("{{", "}}")):
    return templating.fill(text, data, fmt, delimiters)


class FillTests(unittest.TestCase):
    def test_values_are_escaped_for_the_format(self):
        self.assertEqual(fill("<p>{{name}}</p>", {"name": "R&D <x>"}), "<p>R&amp;D &lt;x&gt;</p>")
        tex = fill("<<name>>", {"name": "R&D 50% $5 #1 a_b {x} ~ ^ \\"}, "latex", ("<<", ">>"))
        self.assertEqual(tex, r"R\&D 50\% \$5 \#1 a\_b \{x\} \textasciitilde{} \textasciicircum{} \textbackslash{}")

    def test_double_stars_are_bold(self):
        self.assertEqual(fill("{{t}}", {"t": "cut **latency 40%** fast"}), "cut <b>latency 40%</b> fast")
        self.assertEqual(fill("<<t>>", {"t": "**R&D** lead"}, "latex", ("<<", ">>")), r"\textbf{R\&D} lead")

    def test_sections_repeat_over_lists_and_skip_empty(self):
        data = {"work": [{"name": "A", "highlights": ["x", "y"]}, {"name": "B", "highlights": []}]}
        text = "{{#work}}[{{name}}:{{#highlights}}({{.}}){{/highlights}}{{^highlights}}none{{/highlights}}]{{/work}}"
        self.assertEqual(fill(text, data), "[A:(x)(y)][B:none]")

    def test_names_are_looked_up_outward_and_by_dots(self):
        data = {"basics": {"name": "Asha", "location": {"city": "Pune"}}, "work": [{"name": "A"}]}
        self.assertEqual(fill("{{#work}}{{name}}/{{basics.name}}{{/work}} {{basics.location.city}}", data), "A/Asha Pune")

    def test_a_present_scalar_section_renders_once_and_a_missing_one_not_at_all(self):
        data = {"phone": "+91 1", "email": ""}
        self.assertEqual(fill("{{#phone}}| {{phone}}{{/phone}}{{#email}}| {{email}}{{/email}}", data), "| +91 1")

    def test_a_section_tag_alone_on_its_line_leaves_no_blank_line(self):
        text = "a\n  {{#xs}}\n- {{.}}\n  {{/xs}}\nb\n"
        self.assertEqual(fill(text, {"xs": ["1", "2"]}), "a\n- 1\n- 2\nb\n")

    def test_a_separator_can_skip_the_last_item(self):
        data = templating.prepare({"xs": [{"n": "a"}, {"n": "b"}]})
        self.assertEqual(fill("{{#xs}}{{n}}{{^last_item}}, {{/last_item}}{{/xs}}", data), "a, b")

    def test_comments_vanish_and_missing_values_are_empty(self):
        self.assertEqual(fill("x{{! note }}{{nothing}}y", {}), "xy")

    def test_an_unclosed_section_is_an_error(self):
        with self.assertRaises(ValueError):
            fill("{{#work}}x", {"work": []})


class PrepareTests(unittest.TestCase):
    def test_dates_lists_and_links_are_derived(self):
        data = templating.prepare({
            "basics": {"location": {"city": "Bengaluru", "countryCode": "IN"},
                       "profiles": [{"network": "LinkedIn", "url": "https://www.linkedin.com/in/someone/"}]},
            "work": [{"startDate": "2026-02", "endDate": ""}, {"startDate": "2022-07", "endDate": "2025-03"}],
            "education": [{"startDate": "2020", "endDate": "2022"}],
            "skills": [{"name": "ML", "keywords": ["PyTorch", "XGBoost"]}],
        })
        self.assertEqual([job["dates"] for job in data["work"]], ["Feb 2026 – Present", "Jul 2022 – Mar 2025"])
        self.assertEqual(data["education"][0]["dates"], "2020 – 2022")
        self.assertEqual(data["skills"][0]["keywords_joined"], "PyTorch, XGBoost")
        self.assertTrue(data["has_work"])
        self.assertNotIn("has_projects", data)
        self.assertEqual([job["last_item"] for job in data["work"]], [False, True])
        self.assertEqual(data["basics"]["profiles"][0]["display"], "linkedin.com/in/someone")
        self.assertEqual(data["basics"]["location"]["display"], "Bengaluru, India")


if __name__ == "__main__":
    unittest.main()
