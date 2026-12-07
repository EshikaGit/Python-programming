import unittest

from biobatt.extract import extract_mentions


def hits(text, kind):
    return [(m["value"], m["unit"], m["qualifier"]) for m in extract_mentions(text) if m["kind"] == kind]


class ViabilityTests(unittest.TestCase):
    def test_plain_and_qualifiers(self):
        self.assertEqual(hits("Cell viability of 90% was observed.", "viability"), [(90.0, "%", "")])
        self.assertEqual(hits("Cell viability exceeded 95% after 72 h.", "viability"), [(95.0, "%", ">")])
        self.assertEqual(hits("Viability was > 90 % in all groups.", "viability"), [(90.0, "%", ">")])
        self.assertEqual(hits("Viability dropped to < 70% for zinc.", "viability"), [(70.0, "%", "<")])
        self.assertEqual(hits("Viability stayed at about 85%.", "viability"), [(85.0, "%", "~")])
        self.assertEqual(hits("Viability was ~85%.", "viability"), [(85.0, "%", "~")])

    def test_decimals_and_two_values(self):
        self.assertEqual(hits("Viability fell from 98.5% to 76%.", "viability"),
                         [(98.5, "%", ""), (76.0, "%", "")])

    def test_only_viability_sentences_count(self):
        self.assertEqual(hits("Capacity retention was 80%. Cells were fine.", "viability"), [])

    def test_p_values_and_words_are_not_percentages(self):
        self.assertEqual(hits("Viability differed (p < 0.05) between groups.", "viability"), [])
        self.assertEqual(hits("The recovery was 90% complete; viability unclear.", "viability"),
                         [(90.0, "%", "")])  # known limit: any % in a viability sentence is a candidate

    def test_other_percentages_in_the_sentence_are_dropped(self):
        self.assertEqual(hits("Its capacity retention was 80% and cell viability remained about 90 % at 24 h.",
                              "viability"), [(90.0, "%", "~")])
        self.assertEqual(hits("Viability was 95% and capacity retention was 80%.", "viability"),
                         [(95.0, "%", "")])

    def test_lists_survive(self):
        self.assertEqual(hits("Viability was 95%, 92% and 90% for A, B and C.", "viability"),
                         [(95.0, "%", ""), (92.0, "%", ""), (90.0, "%", "")])

    def test_out_of_range_dropped(self):
        self.assertEqual(hits("Viability of 400% is nonsense.", "viability"), [])

    def test_no_abstract(self):
        self.assertEqual(extract_mentions(None), [])
        self.assertEqual(extract_mentions(""), [])


class CapacityTests(unittest.TestCase):
    def test_units(self):
        c = lambda s: hits(s, "capacity")
        self.assertEqual(c("A capacity of 1,250 mAh g⁻¹ was reached."), [(1250.0, "mAh/g", "")])
        self.assertEqual(c("Capacity: 120 mAh/g."), [(120.0, "mAh/g", "")])
        self.assertEqual(c("Capacity of 120 mAh g-1."), [(120.0, "mAh/g", "")])
        self.assertEqual(c("Capacity of 120 mAh g−1."), [(120.0, "mAh/g", "")])
        self.assertEqual(c("Areal capacity 2.1 mAh cm⁻²."), [(2.1, "mAh/cm2", "")])
        self.assertEqual(c("Areal capacity 2.1 mAh cm-2."), [(2.1, "mAh/cm2", "")])
        self.assertEqual(c("Capacity reached 340 µAh/cm2."), [(340.0, "µAh/cm2", "")])
        self.assertEqual(c("Capacity reached 340 μAh/cm²."), [(340.0, "µAh/cm2", "")])
        self.assertEqual(c("Capacity of 5 mAh."), [(5.0, "mAh", "")])
        self.assertEqual(c("It had a capacity above 100 mAh/g."), [(100.0, "mAh/g", ">")])

    def test_two_values_in_one_sentence(self):
        self.assertEqual(hits("Capacity was 1,250 mAh g⁻¹ and 2.1 mAh cm⁻² areal.", "capacity"),
                         [(1250.0, "mAh/g", ""), (2.1, "mAh/cm2", "")])

    def test_current_density_is_not_capacity(self):
        self.assertEqual(hits("Capacity at 0.1 A g⁻¹ was high.", "capacity"), [])

    def test_needs_capacity_word(self):
        self.assertEqual(hits("The cell stored 5 mAh.", "capacity"), [])


class ProvenanceTests(unittest.TestCase):
    def test_sentence_is_kept(self):
        m = extract_mentions("Intro text. Cell viability exceeded 95% after 72 h (MTT). Outro.")
        self.assertEqual(len(m), 1)
        self.assertEqual(m[0]["sentence"], "Cell viability exceeded 95% after 72 h (MTT).")


if __name__ == "__main__":
    unittest.main()
