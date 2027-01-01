"""Where the lines of a tailored resume come from (jh/ground.py). The person is made up."""

import unittest

from jh import ground, synonyms

MASTER = """- **Store forecast:** demand model (LightGBM, Airflow) for 1,200 stores; error 18% lower than the old rules.
- Ranking service in PyTorch for the search page, 40 ms a request.
Skills: Python, SQL, Hugging Face Transformers, CI/CD, large language models (LLMs)
"""


def resume_with(*lines, skills=()):
    return {"basics": {"name": "Asha Verma", "summary": ""}, "work": [{"name": "Northwind", "highlights": list(lines)}], "skills": [{"name": "Tools", "keywords": list(skills)}]}


class NamesTests(unittest.TestCase):
    def unknown(self, *lines, skills=()):
        return ground.unknown_names(resume_with(*lines, skills=skills), MASTER, synonyms.DEFAULT_GROUPS)

    def test_a_tool_nobody_ever_used_is_named(self):
        self.assertEqual(self.unknown("Built the store forecast with LightGBM and Kafka."), ["Kafka"])
        self.assertEqual(self.unknown(skills=["Python", "Rust", "Transformers (Hugging Face, TRL)"]), ["Rust", "TRL"])

    def test_another_way_of_writing_it_is_no_new_tool(self):
        self.assertEqual(self.unknown("Serves a Light-GBM model.", "Trained LLMs for 1,200 stores.", skills=["CI/CD", "Hugging-Face Transformers"]), [])

    def test_first_words_and_figures_are_no_names(self):
        self.assertEqual(self.unknown("Cut errors. Shipped it to 30K stores for $2M."), [])


    def test_titles_the_tagline_and_projects_are_looked_at_too(self):
        content = resume_with()
        content["basics"]["label"] = "Data Scientist | Rust"
        content["work"][0]["position"] = "Head of Machine Learning"
        content["projects"] = [{"name": "Terraform setup", "keywords": ["Kafka"]}]
        source = MASTER + "Data Scientist at Northwind"
        self.assertEqual(ground.unknown_names(content, source, synonyms.DEFAULT_GROUPS), ["Kafka", "Rust", "Terraform"])
        self.assertEqual(ground.unknown_titles(content, source), ["Head of Machine Learning", "Rust"])


class LinesTests(unittest.TestCase):
    def test_only_what_is_new_is_shown_with_its_source(self):
        old, new, odd = "Ranking service in PyTorch for the search page.", "Forecast demand for 1,200 stores; error 18% lower than the old rules.", "Led a team of ten engineers across three continents."
        found = ground.new_lines(resume_with(old, new, odd), [resume_with(f"**{old}**")], MASTER)
        self.assertEqual([one["line"] for one in found], [new, odd])
        self.assertIn("Store forecast", found[0]["nearest"])
        self.assertIsNone(found[1]["nearest"])


if __name__ == "__main__":
    unittest.main()
