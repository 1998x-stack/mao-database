import unittest
from epub_parser.date_resolver import resolve_date


class ChronologyDateTests(unittest.TestCase):
    def test_inherited_month_list(self):
        result = resolve_date("6月3日、8日、25日", 1935)
        self.assertEqual(result["date_list"], ["1935-06-03", "1935-06-08", "1935-06-25"])

    def test_month_list(self):
        self.assertEqual(resolve_date("7月、8月", 1935)["date_list"], ["1935-07", "1935-08"])

    def test_mixed_month_list(self):
        self.assertEqual(resolve_date("1月31日、2月1日、2日", 1935)["date_list"],
                         ["1935-01-31", "1935-02-01", "1935-02-02"])

    def test_periods(self):
        for raw, period in [("10月中下旬", "中下旬"), ("3月上中旬", "上中旬")]:
            self.assertEqual(resolve_date(raw, 1935)["ten_day_period"], period)

    def test_cross_year(self):
        result = resolve_date("12月31日—1月2日", 1935)
        self.assertEqual(result["date_end"], {"year": 1936, "month": 1, "day": 2})
        self.assertEqual(resolve_date("12月—1月", 1935)["date_end"]["year"], 1936)

    def test_same_month_precision(self):
        prev = resolve_date("4月14日", 1918)
        result = resolve_date("同月", 1918, prev)
        self.assertIsNone(result["day"])
        self.assertEqual(result["date_display"], "1918年4月")

    def test_same_day_chain(self):
        prev = resolve_date("4月14日", 1918)
        for _ in range(3):
            prev = resolve_date("同日", 1918, prev)
        self.assertEqual((prev["year"], prev["month"], prev["day"]), (1918, 4, 14))

    def test_relative_boundary(self):
        prev = resolve_date("12月31日", 1935)
        result = resolve_date("同日", 1936, prev)
        self.assertIsNone(result["day"])
        self.assertTrue(result["is_approximate"])

    def test_relative_after_range_not_exact(self):
        prev = resolve_date("1月15日—17日", 1935)
        self.assertIsNone(resolve_date("同日", 1935, prev)["day"])

    def test_period_and_season_relative(self):
        prev = resolve_date("3月上旬", 1935)
        self.assertEqual(resolve_date("同旬", 1935, prev)["ten_day_period"], "上旬")
        prev = resolve_date("春", 1935)
        result = resolve_date("同季", 1935, prev)
        self.assertEqual(result["season"], "春")
        self.assertIsNone(result["day"])

    def test_invalid_calendar(self):
        for raw in ("2月30日", "13月1日", "2月29日", "4月31日", "6月3日、31日"):
            result = resolve_date(raw, 1935)
            self.assertIsNone(result["day"])
            self.assertTrue(result["is_approximate"])
        self.assertEqual(resolve_date("2月29日", 1936)["day"], 29)

    def test_fuzzy_precision(self):
        result = resolve_date("4月14日前后", 1918)
        self.assertTrue(result["is_approximate"])
        self.assertIn("前后", result["date_display"])
        self.assertTrue(resolve_date("同日", 1918, result)["is_approximate"])
        self.assertEqual(resolve_date("11月前后", 1918)["month"], 11)

    def test_year_and_season(self):
        self.assertEqual(resolve_date("本年冬", 1935)["season"], "冬")
        self.assertEqual(resolve_date("1934年—1935年", 1934)["date_end"]["year"], 1935)
        self.assertEqual(resolve_date("1937年冬", 1936)["year"], 1937)


if __name__ == "__main__":
    unittest.main()
