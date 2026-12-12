"""Built-in Interactive Debugging Challenges API."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.models.debug import VerificationTestCase

router = APIRouter(prefix="/api/challenges", tags=["challenges"])

ChallengeDifficulty = Literal["easy", "medium", "hard"]


class DebuggingChallenge(BaseModel):
    id: str
    title: str
    language_id: str
    difficulty: ChallengeDifficulty
    filename: str
    description: str
    buggy_code: str
    hint: str
    test_cases: list[VerificationTestCase] = Field(default_factory=list)


class ChallengesListResponse(BaseModel):
    challenges: list[DebuggingChallenge]
    total: int


CHALLENGES: list[DebuggingChallenge] = [
    DebuggingChallenge(
        id="py-running-average",
        title="Zero-Division & Off-by-One in Running Average",
        language_id="python",
        difficulty="easy",
        filename="main.py",
        description=(
            "Reads space-separated integers from stdin and prints their average rounded to "
            "2 decimal places (or '0.00' when input is empty). Currently skips the final element "
            "due to an off-by-one range bound and crashes with ZeroDivisionError on empty input."
        ),
        buggy_code=(
            "import sys\n"
            "\n"
            "def compute_average(nums):\n"
            "    total = 0\n"
            "    for i in range(len(nums) - 1):\n"
            "        total += nums[i]\n"
            "    return total / len(nums)\n"
            "\n"
            "raw = sys.stdin.read().strip()\n"
            "values = [int(x) for x in raw.split()] if raw else []\n"
            'print(f"{compute_average(values):.2f}")\n'
        ),
        hint=(
            "Return 0.0 early when nums is empty, and iterate over range(len(nums)) "
            "(or use sum(nums)) so the last element is included."
        ),
        test_cases=[
            VerificationTestCase(
                name="standard_list",
                stdin="10 20 30 40\n",
                expected_stdout_contains="25.00",
                expected_exit_code=0,
            ),
            VerificationTestCase(
                name="single_value",
                stdin="7\n",
                expected_stdout_contains="7.00",
                expected_exit_code=0,
            ),
            VerificationTestCase(
                name="empty_input",
                stdin="",
                expected_stdout_contains="0.00",
                expected_exit_code=0,
            ),
        ],
    ),
    DebuggingChallenge(
        id="c-array-max-bounds",
        title="Out-of-Bounds Loop & Uninitialized Max in C",
        language_id="c",
        difficulty="medium",
        filename="main.c",
        description=(
            "Reads an integer N followed by N signed integers from stdin and prints MAX=<value>. "
            "Currently reads one element past N (i <= n) and initializes best to 0, which produces "
            "the wrong result when all input integers are negative."
        ),
        buggy_code=(
            "#include <stdio.h>\n"
            "\n"
            "int main(void) {\n"
            "    int n = 0;\n"
            '    if (scanf("%d", &n) != 1 || n <= 0) {\n'
            '        printf("EMPTY\\n");\n'
            "        return 0;\n"
            "    }\n"
            "    int nums[128];\n"
            "    for (int i = 0; i <= n; i++) {\n"
            '        scanf("%d", &nums[i]);\n'
            "    }\n"
            "    int best = 0;\n"
            "    for (int i = 0; i < n; i++) {\n"
            "        if (nums[i] > best) {\n"
            "            best = nums[i];\n"
            "        }\n"
            "    }\n"
            '    printf("MAX=%d\\n", best);\n'
            "    return 0;\n"
            "}\n"
        ),
        hint=(
            "Change the input loop condition from i <= n to i < n (clamping n <= 128), "
            "and initialize best = nums[0] so negative numbers are compared properly."
        ),
        test_cases=[
            VerificationTestCase(
                name="positive_values",
                stdin="4\n3 9 2 7\n",
                expected_stdout_contains="MAX=9",
                expected_exit_code=0,
            ),
            VerificationTestCase(
                name="all_negative_values",
                stdin="3\n-15 -4 -22\n",
                expected_stdout_contains="MAX=-4",
                expected_exit_code=0,
            ),
        ],
    ),
    DebuggingChallenge(
        id="cpp-palindrome-counter",
        title="Off-by-One Pointer & Case-Sensitivity in Palindrome Counter",
        language_id="cpp",
        difficulty="medium",
        filename="main.cpp",
        description=(
            "Reads whitespace-separated words from stdin and prints PALINDROMES=<count> using "
            "case-insensitive matching. Currently initializes the right index to word.size() "
            "(reading the null terminator) and compares characters without lowercasing."
        ),
        buggy_code=(
            "#include <cctype>\n"
            "#include <iostream>\n"
            "#include <string>\n"
            "\n"
            "bool is_palindrome(const std::string& word) {\n"
            "    int left = 0;\n"
            "    int right = static_cast<int>(word.size());\n"
            "    while (left < right) {\n"
            "        if (word[left] != word[right]) {\n"
            "            return false;\n"
            "        }\n"
            "        left++;\n"
            "        right--;\n"
            "    }\n"
            "    return true;\n"
            "}\n"
            "\n"
            "int main() {\n"
            "    std::string token;\n"
            "    int count = 0;\n"
            "    while (std::cin >> token) {\n"
            "        if (is_palindrome(token)) {\n"
            "            count++;\n"
            "        }\n"
            "    }\n"
            '    std::cout << "PALINDROMES=" << count << "\\n";\n'
            "    return 0;\n"
            "}\n"
        ),
        hint=(
            "Set right = static_cast<int>(word.size()) - 1 and compare "
            "std::tolower(static_cast<unsigned char>(word[left])) against word[right]."
        ),
        test_cases=[
            VerificationTestCase(
                name="mixed_case_words",
                stdin="Level radar codePilot Civic\n",
                expected_stdout_contains="PALINDROMES=3",
                expected_exit_code=0,
            ),
            VerificationTestCase(
                name="no_palindromes",
                stdin="alpha beta gamma\n",
                expected_stdout_contains="PALINDROMES=0",
                expected_exit_code=0,
            ),
        ],
    ),
    DebuggingChallenge(
        id="js-cart-discount",
        title="String Concatenation & Inverted Discount in Cart Total",
        language_id="javascript",
        difficulty="easy",
        filename="main.js",
        description=(
            "Reads a JSON array of cart items ({price, qty}) from stdin, applies a 10% discount "
            "when the subtotal is at least 100, and prints TOTAL=<amount> to 2 decimal places. "
            "Currently initializes subtotal as an empty string and applies the discount to the wrong branch."
        ),
        buggy_code=(
            'const fs = require("fs");\n'
            "\n"
            "function calculateTotal(items) {\n"
            '  let subtotal = "";\n'
            "  for (const item of items) {\n"
            "    subtotal += item.price * item.qty;\n"
            "  }\n"
            "  const finalAmount = subtotal < 100 ? subtotal * 0.9 : subtotal;\n"
            "  return Number(finalAmount).toFixed(2);\n"
            "}\n"
            "\n"
            'const input = fs.readFileSync(0, "utf8").trim();\n'
            "const items = input ? JSON.parse(input) : [];\n"
            "console.log(`TOTAL=${calculateTotal(items)}`);\n"
        ),
        hint=(
            "Initialize subtotal = 0 (number, not empty string) and apply the 10% discount "
            "when subtotal >= 100 instead of subtotal < 100."
        ),
        test_cases=[
            VerificationTestCase(
                name="with_discount",
                stdin='[{"price": 40, "qty": 2}, {"price": 30, "qty": 1}]\n',
                expected_stdout_contains="TOTAL=99.00",
                expected_exit_code=0,
            ),
            VerificationTestCase(
                name="without_discount",
                stdin='[{"price": 15, "qty": 2}, {"price": 20, "qty": 1}]\n',
                expected_stdout_contains="TOTAL=50.00",
                expected_exit_code=0,
            ),
        ],
    ),
    DebuggingChallenge(
        id="ts-strict-invoice-summary",
        title="Strict Null Check & Inverted Filter in TypeScript Invoices",
        language_id="typescript",
        difficulty="hard",
        filename="main.ts",
        description=(
            "Summarizes paid invoices under strict TypeScript compilation (--strict) and prints "
            "PAID_TOTAL=<amount> COUNT=<n>. Currently fails tsc strict null checking on the optional "
            "discount field and sums unpaid invoices instead of paid ones."
        ),
        buggy_code=(
            "interface Invoice {\n"
            "  id: string;\n"
            "  amount: number;\n"
            "  paid: boolean;\n"
            "  discount?: number;\n"
            "}\n"
            "\n"
            "function summarizePaid(invoices: Invoice[]): { total: number; count: number } {\n"
            "  let total = 0;\n"
            "  let count = 0;\n"
            "  for (const inv of invoices) {\n"
            "    if (!inv.paid) {\n"
            "      total += inv.amount - inv.discount;\n"
            "      count += 1;\n"
            "    }\n"
            "  }\n"
            "  return { total, count };\n"
            "}\n"
            "\n"
            "const sample: Invoice[] = [\n"
            '  { id: "INV-1", amount: 120, paid: true, discount: 20 },\n'
            '  { id: "INV-2", amount: 80, paid: false },\n'
            '  { id: "INV-3", amount: 50, paid: true },\n'
            "];\n"
            "\n"
            "const summary = summarizePaid(sample);\n"
            "console.log(`PAID_TOTAL=${summary.total} COUNT=${summary.count}`);\n"
        ),
        hint=(
            "Check if (inv.paid) instead of !inv.paid, and default the optional discount "
            "using nullish coalescing: inv.amount - (inv.discount ?? 0)."
        ),
        test_cases=[
            VerificationTestCase(
                name="paid_invoice_summary",
                stdin="",
                expected_stdout_contains="PAID_TOTAL=150 COUNT=2",
                expected_exit_code=0,
            ),
        ],
    ),
    DebuggingChallenge(
        id="sql-department-revenue",
        title="Aggregate WHERE & Status Filter Bug in Department Revenue",
        language_id="sql",
        difficulty="hard",
        filename="query.sql",
        description=(
            "Computes total completed sales revenue per department for departments exceeding 500, "
            "ordered from highest to lowest revenue. Currently uses WHERE on SUM(s.amount) (invalid "
            "in SQL) and forgets to exclude cancelled sales."
        ),
        buggy_code=(
            "CREATE TABLE employees (\n"
            "    id INTEGER PRIMARY KEY,\n"
            "    name TEXT NOT NULL,\n"
            "    department TEXT NOT NULL\n"
            ");\n"
            "\n"
            "CREATE TABLE sales (\n"
            "    id INTEGER PRIMARY KEY,\n"
            "    employee_id INTEGER NOT NULL,\n"
            "    amount INTEGER NOT NULL,\n"
            "    status TEXT NOT NULL\n"
            ");\n"
            "\n"
            "INSERT INTO employees (id, name, department) VALUES\n"
            "    (1, 'Ada', 'Engineering'),\n"
            "    (2, 'Grace', 'Engineering'),\n"
            "    (3, 'Linus', 'Operations'),\n"
            "    (4, 'Margaret', 'Research');\n"
            "\n"
            "INSERT INTO sales (id, employee_id, amount, status) VALUES\n"
            "    (1, 1, 400, 'completed'),\n"
            "    (2, 2, 350, 'completed'),\n"
            "    (3, 2, 500, 'cancelled'),\n"
            "    (4, 3, 200, 'completed'),\n"
            "    (5, 4, 600, 'completed');\n"
            "\n"
            "SELECT e.department, SUM(s.amount) AS total_revenue\n"
            "FROM employees e\n"
            "JOIN sales s ON s.employee_id = e.id\n"
            "WHERE SUM(s.amount) > 500\n"
            "GROUP BY e.department\n"
            "ORDER BY total_revenue DESC;\n"
        ),
        hint=(
            "Filter rows before grouping with WHERE s.status = 'completed', and move "
            "SUM(s.amount) > 500 into a HAVING clause after GROUP BY e.department."
        ),
        test_cases=[
            VerificationTestCase(
                name="engineering_revenue",
                stdin="",
                expected_stdout_contains="Engineering | 750",
                expected_exit_code=0,
            ),
            VerificationTestCase(
                name="research_revenue",
                stdin="",
                expected_stdout_contains="Research | 600",
                expected_exit_code=0,
            ),
        ],
    ),
]

_CHALLENGE_MAP: dict[str, DebuggingChallenge] = {c.id: c for c in CHALLENGES}


@router.get("", response_model=ChallengesListResponse)
async def list_challenges(
    language_id: Optional[str] = None,
    difficulty: Optional[ChallengeDifficulty] = None,
) -> ChallengesListResponse:
    items = CHALLENGES
    if language_id:
        items = [c for c in items if c.language_id == language_id.lower()]
    if difficulty:
        items = [c for c in items if c.difficulty == difficulty]
    return ChallengesListResponse(challenges=items, total=len(items))


@router.get("/{challenge_id}", response_model=DebuggingChallenge)
async def get_challenge(challenge_id: str) -> DebuggingChallenge:
    challenge = _CHALLENGE_MAP.get(challenge_id)
    if not challenge:
        raise HTTPException(status_code=404, detail=f"Challenge '{challenge_id}' not found.")
    return challenge
