"""Automatic table sizing with synthetic cells and no Word templates."""
import unittest

from build_word import widths
from table_widths import estimate, fit
from word_cover import em_width


class TableWidths(unittest.TestCase):
    def setUp(self):
        self.rows = [["组别", "参数甲统计均值（单位）", "参数乙统计均值（单位）", "参数丙统计均值（单位）"]]
        self.rows.extend([["测试样品第二组", "1", "2", "3"]] * 5)

    def test_recover_short_table_eligibility(self):
        original = widths(self.rows, None, 8504, {"small_table_rows": 5})
        auto = widths(self.rows, None, 8504)
        self.assertGreater(estimate(self.rows, original, 340), 2600)
        self.assertLessEqual(estimate(self.rows, auto, 340), 2600)
        self.assertEqual(sum(auto), 8504)
        self.assertGreater(auto[0], original[0])
        self.assertEqual(widths(self.rows, None, 8504, {"small_table_twips": 3400}), original)

    def test_exact_manual_weights(self):
        self.assertEqual(widths(self.rows, [1, 2, 3, 4], 8504), [850, 1701, 2551, 3402])
        with self.assertRaises(ValueError):
            widths(self.rows, [1, 2, 3], 8504)

    def test_identifiers_numbers_units_and_symbols(self):
        for token in ["−123.45 mV", "85.7%", "ABCDEF", "$x_i$", "52×110"]:
            rows = [["指标", "说明"]] + [[token, "备注"]] * 8
            auto = fit(rows, [360, 4000], {})
            self.assertGreaterEqual(auto[0]-96, em_width(token)*225)
            self.assertGreaterEqual(min(auto), 336)
            self.assertEqual(sum(auto), 4360)

    def test_no_feasible_fit(self):
        rows = [["列一","列二"],["X"*300,"Y"*200]]
        self.assertEqual(fit(rows,[500,500],{}), [500,500])


if __name__ == "__main__":
    unittest.main()
