"""Tests for jh/ratings.py: one employee rating per company and job from every review source, counted 1:1, each
pulled toward a prior by how few reviews it has, and narrowed to the reviewers most like the job (country, city,
role, recent)."""

import json
import unittest

from jh import ratings


def row(source, rating, reviews, **breakdown):
    return {"source": source, "rating": rating, "reviews": reviews, "breakdown": json.dumps(breakdown), "wrong": 0}


JOB = {"title": "Machine Learning Engineer", "location": "Bengaluru", "country": None}


class ShrinkTests(unittest.TestCase):
    def test_a_few_reviews_barely_move_the_prior(self):
        self.assertAlmostEqual(ratings.shrink(4.0, 1, 3.5, 10), 3.545, places=3)

    def test_thousands_of_reviews_keep_their_mean(self):
        self.assertAlmostEqual(ratings.shrink(3.0, 3100, 3.5, 10), 3.002, places=3)

    def test_no_reviews_is_the_prior(self):
        self.assertEqual(ratings.shrink(None, 0, 3.5, 10), 3.5)


class CompositeTests(unittest.TestCase):
    def test_sources_count_one_to_one(self):
        value, notes = ratings.composite([row("glassdoor", 1.7, 18), row("ambitionbox", 3.5, 200)], {}, 3.5, 10)
        self.assertAlmostEqual(value, (ratings.shrink(1.7, 18, 3.5, 10) + ratings.shrink(3.5, 200, 3.5, 10)) / 2)
        self.assertIn("glassdoor 1.7 (18)", notes)
        self.assertIn("ambitionbox 3.5 (200)", notes)

    def test_a_source_marked_wrong_is_left_out(self):
        rows = [row("glassdoor", 1.8, 18), row("ambitionbox", 4.0, 400)]
        rows[0]["wrong"] = 1
        value, notes = ratings.composite(rows, {}, 3.5, 10)
        self.assertAlmostEqual(value, ratings.shrink(4.0, 400, 3.5, 10))
        self.assertNotIn("glassdoor", notes)

    def test_no_usable_source_is_none(self):
        self.assertIsNone(ratings.composite([], {}, 3.5, 10))
        self.assertIsNone(ratings.composite([row("ambitionbox", None, None)], {}, 3.5, 10))

    def test_reviewers_in_the_jobs_city_count_most(self):
        city = row("glassdoor", 3.0, 500, location=[["Bengaluru", 4.4, 300], ["Bogota", 2.0, 200]])
        plain = row("glassdoor", 3.0, 500)
        here = ratings.composite([city], JOB, 3.5, 10)[0]
        self.assertGreater(here, ratings.composite([plain], JOB, 3.5, 10)[0] + 1)
        self.assertGreater(here, 4.2)

    def test_the_jobs_country_counts_when_its_city_has_no_reviews(self):
        source = row("glassdoor", 3.0, 500, location=[["Hyderabad", 4.0, 100], ["Pune", 4.0, 100], ["Bogota", 2.0, 300]])
        value, notes = ratings.composite([source], JOB, 3.5, 10)
        self.assertGreater(value, 3.8)
        self.assertIn("in IN 4 (200)", notes)

    def test_city_names_match_their_other_spellings(self):
        source = row("ambitionbox", 3.0, 500, location=[["Bangalore", 4.5, 400]])
        self.assertGreater(ratings.composite([source], JOB, 3.5, 10)[0], 4.3)

    def test_reviewers_in_the_jobs_kind_of_role_count(self):
        source = row("ambitionbox", 3.0, 1000, role=[["Software Engineer", 4.2, 200], ["Sales Executive", 2.0, 500]])
        value, notes = ratings.composite([source], JOB, 3.5, 10)
        self.assertGreater(value, 4.0)
        self.assertIn("as Software Engineer", notes)

    def test_recent_reviews_count_last(self):
        source = row("ambitionbox", 4.0, 1000, recent=[2.5, 300])
        self.assertLess(ratings.composite([source], JOB, 3.5, 10)[0], 2.7)

    def test_a_small_group_is_pulled_toward_the_wider_one(self):
        source = row("ambitionbox", 4.0, 2000, location=[["Bengaluru", 1.0, 2]])
        self.assertGreater(ratings.composite([source], JOB, 3.5, 10)[0], 3.4)


if __name__ == "__main__":
    unittest.main()
