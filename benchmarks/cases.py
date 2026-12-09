from dataclasses import dataclass


@dataclass(frozen=True)
class BenchmarkCase:
    """Single reproducible regression-repair or script-generation benchmark task."""

    case_id: str
    category: str
    title: str
    prompt: str
    files: dict[str, str]
    expected_fixed_files: dict[str, str]


BENCHMARK_CASES: list[BenchmarkCase] = [
    # --- Category 1: Runtime Errors (5 cases) ---
    BenchmarkCase(
        case_id="case_01_zero_division",
        category="runtime_errors",
        title="ZeroDivisionError on Empty List",
        prompt="Fix the empty input crash tested in test_stats.py.",
        files={
            "stats.py": (
                "def average(values: list[float]) -> float:\n"
                "    return sum(values) / len(values)\n"
            ),
            "test_stats.py": (
                "import unittest\n"
                "from stats import average\n\n"
                "class TestStats(unittest.TestCase):\n"
                "    def test_non_empty(self):\n"
                "        self.assertEqual(average([10.0, 20.0]), 15.0)\n"
                "    def test_empty(self):\n"
                "        self.assertEqual(average([]), 0.0)\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "stats.py": (
                "def average(values: list[float]) -> float:\n"
                "    if not values:\n"
                "        return 0.0\n"
                "    return sum(values) / len(values)\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_02_key_error",
        category="runtime_errors",
        title="Missing Optional Dictionary KeyError",
        prompt="Fix the KeyError when port is absent in test_config.py.",
        files={
            "config.py": (
                "def get_port(cfg: dict[str, int]) -> int:\n"
                "    return cfg['port']\n"
            ),
            "test_config.py": (
                "import unittest\n"
                "from config import get_port\n\n"
                "class TestConfig(unittest.TestCase):\n"
                "    def test_explicit_port(self):\n"
                "        self.assertEqual(get_port({'port': 9000}), 9000)\n"
                "    def test_default_port(self):\n"
                "        self.assertEqual(get_port({}), 8000)\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "config.py": (
                "def get_port(cfg: dict[str, int]) -> int:\n"
                "    return cfg.get('port', 8000)\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_03_index_error",
        category="runtime_errors",
        title="IndexError on Empty Stack Peek",
        prompt="Fix the IndexError in peek_top tested by test_stack.py.",
        files={
            "stack_utils.py": (
                "def peek_top(items: list[int]) -> int | None:\n"
                "    return items[-1]\n"
            ),
            "test_stack.py": (
                "import unittest\n"
                "from stack_utils import peek_top\n\n"
                "class TestStack(unittest.TestCase):\n"
                "    def test_non_empty(self):\n"
                "        self.assertEqual(peek_top([1, 2, 3]), 3)\n"
                "    def test_empty(self):\n"
                "        self.assertIsNone(peek_top([]))\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "stack_utils.py": (
                "def peek_top(items: list[int]) -> int | None:\n"
                "    if not items:\n"
                "        return None\n"
                "    return items[-1]\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_04_type_error",
        category="runtime_errors",
        title="TypeError Formatting Mixed Numeric Tag",
        prompt="Fix the TypeError in format_label tested by test_labels.py.",
        files={
            "labels.py": (
                "def format_label(prefix: str, version: int) -> str:\n"
                "    return prefix + '-' + version\n"
            ),
            "test_labels.py": (
                "import unittest\n"
                "from labels import format_label\n\n"
                "class TestLabels(unittest.TestCase):\n"
                "    def test_label(self):\n"
                "        self.assertEqual(format_label('v', 2), 'v-2')\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "labels.py": (
                "def format_label(prefix: str, version: int) -> str:\n"
                "    return f'{prefix}-{version}'\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_05_attribute_error",
        category="runtime_errors",
        title="AttributeError on None Username",
        prompt="Fix the AttributeError when username is None in test_user.py.",
        files={
            "user_utils.py": (
                "def normalize_username(name: str | None) -> str:\n"
                "    return name.strip().lower()\n"
            ),
            "test_user.py": (
                "import unittest\n"
                "from user_utils import normalize_username\n\n"
                "class TestUser(unittest.TestCase):\n"
                "    def test_valid(self):\n"
                "        self.assertEqual(normalize_username(' Alice '), 'alice')\n"
                "    def test_none(self):\n"
                "        self.assertEqual(normalize_username(None), '')\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "user_utils.py": (
                "def normalize_username(name: str | None) -> str:\n"
                "    if not name:\n"
                "        return ''\n"
                "    return name.strip().lower()\n"
            ),
        },
    ),
    # --- Category 2: Syntax / Import / Edge-Case Bugs (4 cases) ---
    BenchmarkCase(
        case_id="case_06_missing_import",
        category="syntax_import_edge",
        title="Missing Standard Library Import",
        prompt="Fix the NameError caused by a missing import in geometry.py.",
        files={
            "geometry.py": (
                "def circle_area(radius: float) -> float:\n"
                "    return math.pi * (radius ** 2)\n"
            ),
            "test_geometry.py": (
                "import math\n"
                "import unittest\n"
                "from geometry import circle_area\n\n"
                "class TestGeometry(unittest.TestCase):\n"
                "    def test_area(self):\n"
                "        self.assertAlmostEqual(circle_area(2.0), math.pi * 4.0)\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "geometry.py": (
                "import math\n\n"
                "def circle_area(radius: float) -> float:\n"
                "    return math.pi * (radius ** 2)\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_07_syntax_colon",
        category="syntax_import_edge",
        title="SyntaxError Missing Function Colon",
        prompt="Fix the SyntaxError in parser_helper.py so test_parser.py passes.",
        files={
            "parser_helper.py": (
                "def parse_int(raw: str) -> int\n"
                "    return int(raw.strip())\n"
            ),
            "test_parser.py": (
                "import unittest\n"
                "from parser_helper import parse_int\n\n"
                "class TestParser(unittest.TestCase):\n"
                "    def test_parse(self):\n"
                "        self.assertEqual(parse_int(' 42 '), 42)\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "parser_helper.py": (
                "def parse_int(raw: str) -> int:\n"
                "    return int(raw.strip())\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_08_mutable_default",
        category="syntax_import_edge",
        title="Mutable Default Argument Regression",
        prompt="Fix the shared state bug in append_tag tested by test_tags.py.",
        files={
            "tags.py": (
                "def append_tag(tag: str, tags: list[str] = []) -> list[str]:\n"
                "    tags.append(tag)\n"
                "    return tags\n"
            ),
            "test_tags.py": (
                "import unittest\n"
                "from tags import append_tag\n\n"
                "class TestTags(unittest.TestCase):\n"
                "    def test_isolated_calls(self):\n"
                "        first = append_tag('a')\n"
                "        second = append_tag('b')\n"
                "        self.assertEqual(first, ['a'])\n"
                "        self.assertEqual(second, ['b'])\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "tags.py": (
                "def append_tag(tag: str, tags: list[str] | None = None) -> list[str]:\n"
                "    if tags is None:\n"
                "        tags = []\n"
                "    tags.append(tag)\n"
                "    return tags\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_09_whitespace_split",
        category="syntax_import_edge",
        title="Empty String Word Count Edge Case",
        prompt="Fix word_count edge case on empty/whitespace input in test_words.py.",
        files={
            "words.py": (
                "def word_count(text: str) -> int:\n"
                "    return len(text.split(' '))\n"
            ),
            "test_words.py": (
                "import unittest\n"
                "from words import word_count\n\n"
                "class TestWords(unittest.TestCase):\n"
                "    def test_normal(self):\n"
                "        self.assertEqual(word_count('hello  world'), 2)\n"
                "    def test_empty(self):\n"
                "        self.assertEqual(word_count('   '), 0)\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "words.py": (
                "def word_count(text: str) -> int:\n"
                "    return len(text.split())\n"
            ),
        },
    ),
    # --- Category 3: Multi-Function Logic & Off-by-One Regressions (5 cases) ---
    BenchmarkCase(
        case_id="case_10_precedence",
        category="logic_regressions",
        title="Arithmetic Operator Precedence Regression",
        prompt="Fix the failing operator precedence test in test_calc.py.",
        files={
            "calc.py": (
                "def evaluate(a: int, b: int, c: int, op1: str, op2: str) -> int:\n"
                "    if op1 == '+' and op2 == '*':\n"
                "        return (a + b) * c  # BUG: wrong precedence\n"
                "    return a + b + c\n"
            ),
            "test_calc.py": (
                "import unittest\n"
                "from calc import evaluate\n\n"
                "class TestCalc(unittest.TestCase):\n"
                "    def test_add_then_mul(self):\n"
                "        self.assertEqual(evaluate(2, 3, 4, '+', '*'), 14)\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "calc.py": (
                "def evaluate(a: int, b: int, c: int, op1: str, op2: str) -> int:\n"
                "    if op1 == '+' and op2 == '*':\n"
                "        return a + (b * c)\n"
                "    return a + b + c\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_11_binary_search",
        category="logic_regressions",
        title="Binary Search Off-By-One Bug",
        prompt="Fix the failing binary search test in test_search.py.",
        files={
            "search.py": (
                "def binary_search(nums: list[int], target: int) -> int:\n"
                "    left, right = 0, len(nums) - 1\n"
                "    while left < right:\n"
                "        mid = (left + right) // 2\n"
                "        if nums[mid] == target:\n"
                "            return mid\n"
                "        if nums[mid] < target:\n"
                "            left = mid + 1\n"
                "        else:\n"
                "            right = mid - 1\n"
                "    return -1\n"
            ),
            "test_search.py": (
                "import unittest\n"
                "from search import binary_search\n\n"
                "class TestSearch(unittest.TestCase):\n"
                "    def test_last_element(self):\n"
                "        self.assertEqual(binary_search([1, 3, 5, 7], 7), 3)\n"
                "    def test_single_element(self):\n"
                "        self.assertEqual(binary_search([42], 42), 0)\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "search.py": (
                "def binary_search(nums: list[int], target: int) -> int:\n"
                "    left, right = 0, len(nums) - 1\n"
                "    while left <= right:\n"
                "        mid = (left + right) // 2\n"
                "        if nums[mid] == target:\n"
                "            return mid\n"
                "        if nums[mid] < target:\n"
                "            left = mid + 1\n"
                "        else:\n"
                "            right = mid - 1\n"
                "    return -1\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_12_palindrome_case",
        category="logic_regressions",
        title="Case-Sensitive String Normalization Bug",
        prompt="Fix the case-insensitive palindrome check in test_text.py.",
        files={
            "text_utils.py": (
                "def is_palindrome(text: str) -> bool:\n"
                "    cleaned = ''.join(ch for ch in text if ch.isalnum())\n"
                "    return cleaned == cleaned[::-1]\n"
            ),
            "test_text.py": (
                "import unittest\n"
                "from text_utils import is_palindrome\n\n"
                "class TestTextUtils(unittest.TestCase):\n"
                "    def test_mixed_case_phrase(self):\n"
                "        self.assertTrue(is_palindrome('RaceCar'))\n"
                "    def test_punctuation_and_spaces(self):\n"
                "        self.assertTrue(is_palindrome('A man, a plan, a canal: Panama'))\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "text_utils.py": (
                "def is_palindrome(text: str) -> bool:\n"
                "    cleaned = ''.join(ch.lower() for ch in text if ch.isalnum())\n"
                "    return cleaned == cleaned[::-1]\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_13_pagination_slice",
        category="logic_regressions",
        title="Pagination 1-Based Offset Off-By-One",
        prompt="Fix the pagination slicing bug tested in test_pagination.py.",
        files={
            "pagination.py": (
                "def get_page(items: list[int], page: int, size: int) -> list[int]:\n"
                "    start = page * size\n"
                "    return items[start:start + size]\n"
            ),
            "test_pagination.py": (
                "import unittest\n"
                "from pagination import get_page\n\n"
                "class TestPagination(unittest.TestCase):\n"
                "    def test_first_page(self):\n"
                "        self.assertEqual(get_page([1, 2, 3, 4, 5], 1, 2), [1, 2])\n"
                "    def test_second_page(self):\n"
                "        self.assertEqual(get_page([1, 2, 3, 4, 5], 2, 2), [3, 4])\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "pagination.py": (
                "def get_page(items: list[int], page: int, size: int) -> list[int]:\n"
                "    start = max(page - 1, 0) * size\n"
                "    return items[start:start + size]\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_14_discount_tax",
        category="logic_regressions",
        title="Multi-Function Discount & Tax Calculation Bug",
        prompt="Fix the multi-function billing calculation in billing.py tested by test_billing.py.",
        files={
            "billing.py": (
                "def apply_discount(amount: float, pct: float) -> float:\n"
                "    return amount * (1.0 + pct)\n\n"
                "def calculate_total(amount: float, discount_pct: float, tax_pct: float) -> float:\n"
                "    discounted = apply_discount(amount, discount_pct)\n"
                "    return round(discounted * (1.0 + tax_pct), 2)\n"
            ),
            "test_billing.py": (
                "import unittest\n"
                "from billing import calculate_total\n\n"
                "class TestBilling(unittest.TestCase):\n"
                "    def test_total(self):\n"
                "        self.assertEqual(calculate_total(100.0, 0.2, 0.1), 88.0)\n\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "billing.py": (
                "def apply_discount(amount: float, pct: float) -> float:\n"
                "    return amount * (1.0 - pct)\n\n"
                "def calculate_total(amount: float, discount_pct: float, tax_pct: float) -> float:\n"
                "    discounted = apply_discount(amount, discount_pct)\n"
                "    return round(discounted * (1.0 + tax_pct), 2)\n"
            ),
        },
    ),
    # --- Category 4: General Script Generation Tasks (4 cases) ---
    BenchmarkCase(
        case_id="case_15_csv_summary",
        category="script_generation",
        title="Messy CSV Parser & Summary JSON Script",
        prompt=(
            "Fix or write process_csv.py so running it parses data.csv (ignoring blank or invalid rows) "
            "and writes summary.json with total_revenue and valid_rows."
        ),
        files={
            "data.csv": "item,price\napple,10.5\nbad_row,not_a_number\nbanana,4.5\n",
            "process_csv.py": (
                "import csv, json\n"
                "def main():\n"
                "    with open('data.csv') as f:\n"
                "        rows = list(csv.DictReader(f))\n"
                "    total = sum(float(r['price']) for r in rows)\n"
                "    with open('summary.json', 'w') as out:\n"
                "        json.dump({'total_revenue': total, 'valid_rows': len(rows)}, out)\n"
                "if __name__ == '__main__':\n"
                "    main()\n"
            ),
            "test_verify.py": (
                "import json, subprocess, sys, unittest\n"
                "class TestCSV(unittest.TestCase):\n"
                "    def test_script(self):\n"
                "        res = subprocess.run([sys.executable, 'process_csv.py'], capture_output=True)\n"
                "        self.assertEqual(res.returncode, 0)\n"
                "        with open('summary.json') as f:\n"
                "            d = json.load(f)\n"
                "        self.assertEqual(d['valid_rows'], 2)\n"
                "        self.assertAlmostEqual(d['total_revenue'], 15.0)\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "process_csv.py": (
                "import csv, json\n"
                "def main():\n"
                "    total = 0.0\n"
                "    valid = 0\n"
                "    with open('data.csv') as f:\n"
                "        for r in csv.DictReader(f):\n"
                "            try:\n"
                "                total += float(r['price'])\n"
                "                valid += 1\n"
                "            except (TypeError, ValueError, KeyError):\n"
                "                continue\n"
                "    with open('summary.json', 'w') as out:\n"
                "        json.dump({'total_revenue': total, 'valid_rows': valid}, out)\n"
                "if __name__ == '__main__':\n"
                "    main()\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_16_json_aggregator",
        category="script_generation",
        title="Nested JSON Order Aggregator Script",
        prompt="Fix aggregate_orders.py so it writes report.json with total_amount across all orders.",
        files={
            "orders.json": '[{"id": 1, "items": [{"price": 12}, {"price": 8}]}, {"id": 2, "items": []}]',
            "aggregate_orders.py": (
                "import json\n"
                "def main():\n"
                "    with open('orders.json') as f:\n"
                "        orders = json.load(f)\n"
                "    total = sum(o['items'][0]['price'] for o in orders)\n"
                "    with open('report.json', 'w') as out:\n"
                "        json.dump({'total_amount': total}, out)\n"
                "if __name__ == '__main__':\n"
                "    main()\n"
            ),
            "test_verify.py": (
                "import json, subprocess, sys, unittest\n"
                "class TestOrders(unittest.TestCase):\n"
                "    def test_script(self):\n"
                "        res = subprocess.run([sys.executable, 'aggregate_orders.py'], capture_output=True)\n"
                "        self.assertEqual(res.returncode, 0)\n"
                "        with open('report.json') as f:\n"
                "            d = json.load(f)\n"
                "        self.assertEqual(d['total_amount'], 20)\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "aggregate_orders.py": (
                "import json\n"
                "def main():\n"
                "    with open('orders.json') as f:\n"
                "        orders = json.load(f)\n"
                "    total = sum(item['price'] for o in orders for item in o.get('items', []))\n"
                "    with open('report.json', 'w') as out:\n"
                "        json.dump({'total_amount': total}, out)\n"
                "if __name__ == '__main__':\n"
                "    main()\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_17_log_parser",
        category="script_generation",
        title="Server Log Error Counter Script",
        prompt="Fix count_logs.py so it counts INFO and ERROR lines into error_counts.json.",
        files={
            "app.log": "INFO started\nERROR failed db\nERROR timeout\n",
            "count_logs.py": (
                "import json\n"
                "def main():\n"
                "    counts = {}\n"
                "    with open('app.log') as f:\n"
                "        for line in f:\n"
                "            level = line.split()[0]\n"
                "            counts[level] += 1\n"
                "    with open('error_counts.json', 'w') as out:\n"
                "        json.dump(counts, out)\n"
                "if __name__ == '__main__':\n"
                "    main()\n"
            ),
            "test_verify.py": (
                "import json, subprocess, sys, unittest\n"
                "class TestLogs(unittest.TestCase):\n"
                "    def test_script(self):\n"
                "        res = subprocess.run([sys.executable, 'count_logs.py'], capture_output=True)\n"
                "        self.assertEqual(res.returncode, 0)\n"
                "        with open('error_counts.json') as f:\n"
                "            d = json.load(f)\n"
                "        self.assertEqual(d, {'INFO': 1, 'ERROR': 2})\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "count_logs.py": (
                "import json\n"
                "def main():\n"
                "    counts = {}\n"
                "    with open('app.log') as f:\n"
                "        for line in f:\n"
                "            parts = line.split()\n"
                "            if not parts:\n"
                "                continue\n"
                "            level = parts[0]\n"
                "            counts[level] = counts.get(level, 0) + 1\n"
                "    with open('error_counts.json', 'w') as out:\n"
                "        json.dump(counts, out)\n"
                "if __name__ == '__main__':\n"
                "    main()\n"
            ),
        },
    ),
    BenchmarkCase(
        case_id="case_18_chart_generator",
        category="script_generation",
        title="Headless Matplotlib Chart Generation Script",
        prompt="Fix make_chart.py so it saves a valid PNG chart to output_chart.png and exits with code 0.",
        files={
            "make_chart.py": (
                "import matplotlib.pyplot as plt\n"
                "def main():\n"
                "    plt.bar(['A', 'B'], [10, '20'])\n"
                "    plt.savefig('output_chart.png')\n"
                "if __name__ == '__main__':\n"
                "    main()\n"
            ),
            "test_verify.py": (
                "import os, subprocess, sys, unittest\n"
                "class TestChart(unittest.TestCase):\n"
                "    def test_chart_file(self):\n"
                "        res = subprocess.run([sys.executable, 'make_chart.py'], capture_output=True)\n"
                "        self.assertEqual(res.returncode, 0)\n"
                "        self.assertTrue(os.path.isfile('output_chart.png'))\n"
                "        self.assertGreater(os.path.getsize('output_chart.png'), 100)\n"
                "if __name__ == '__main__':\n"
                "    unittest.main()\n"
            ),
        },
        expected_fixed_files={
            "make_chart.py": (
                "import matplotlib\n"
                "matplotlib.use('Agg')\n"
                "import matplotlib.pyplot as plt\n"
                "def main():\n"
                "    plt.bar(['A', 'B'], [10, 20])\n"
                "    plt.savefig('output_chart.png')\n"
                "if __name__ == '__main__':\n"
                "    main()\n"
            ),
        },
    ),
]
