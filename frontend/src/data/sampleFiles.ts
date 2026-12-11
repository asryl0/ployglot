export interface StarterTemplate {
  filename: string;
  languageId: string;
  content: string;
}

export const STARTER_TEMPLATES: Record<string, StarterTemplate> = {
  python: {
    filename: 'main.py',
    languageId: 'python',
    content: `def classify_score(score):
    if score >= 90:
        return "EXCELLENT"
    elif score >= 70:
        return "SOLID"
    else:
        return "NEEDS_WORK"

scores = [95, 76, 58]
passed = 0

for s in scores:
    label = classify_score(s)
    if s >= 70:
        passed += 1
    print(f"Score {s} -> {label}")

print(f"Total passed: {passed}/{len(scores)}")
`,
  },
  javascript: {
    filename: 'main.js',
    languageId: 'javascript',
    content: `function sumEven(nums) {
  let total = 0;
  for (const n of nums) {
    if (n % 2 === 0) {
      total += n;
    }
  }
  return total;
}

const data = [1, 2, 3, 4, 5, 6];
console.log("Even sum:", sumEven(data));
`,
  },
  typescript: {
    filename: 'main.ts',
    languageId: 'typescript',
    content: `interface Task {
  id: number;
  title: string;
  done: boolean;
}

function countCompleted(tasks: Task[]): number {
  return tasks.filter((t) => t.done).length;
}

const items: Task[] = [
  { id: 1, title: "Compile TS", done: true },
  { id: 2, title: "Run in Node", done: true },
  { id: 3, title: "Ship", done: false },
];

console.log("Completed tasks:", countCompleted(items));
`,
  },
  c: {
    filename: 'main.c',
    languageId: 'c',
    content: `#include <stdio.h>

int factorial(int n) {
    int result = 1;
    for (int i = 2; i <= n; i++) {
        result *= i;
    }
    return result;
}

int main(void) {
    int n = 5;
    printf("factorial(%d) = %d\\n", n, factorial(n));
    return 0;
}
`,
  },
  cpp: {
    filename: 'main.cpp',
    languageId: 'cpp',
    content: `#include <iostream>
#include <vector>

int main() {
    std::vector<int> values = {10, 20, 30, 40};
    int sum = 0;
    for (int v : values) {
        sum += v;
    }
    std::cout << "Sum = " << sum << std::endl;
    return 0;
}
`,
  },
  sql: {
    filename: 'query.sql',
    languageId: 'sql',
    content: `CREATE TABLE engineers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    team TEXT NOT NULL,
    commits INTEGER NOT NULL
);

INSERT INTO engineers (name, team, commits) VALUES
    ('Ada', 'Compilers', 42),
    ('Linus', 'Kernel', 67),
    ('Grace', 'Compilers', 55),
    ('Ken', 'Systems', 38);

SELECT team, COUNT(*) AS members, SUM(commits) AS total_commits
FROM engineers
GROUP BY team
ORDER BY total_commits DESC;
`,
  },
  bash: {
    filename: 'main.sh',
    languageId: 'bash',
    content: `#!/usr/bin/env bash
set -e

COUNT=3
echo "Starting CODEPILOT Bash check..."
for i in 1 2 3; do
  if [ "$i" -eq "$COUNT" ]; then
    echo "Step $i (final)"
  else
    echo "Step $i"
  fi
done
echo "Done!"
`,
  },
  java: {
    filename: 'Main.java',
    languageId: 'java',
    content: `public class Main {
    public static void main(String[] args) {
        int sum = 0;
        for (int i = 1; i <= 5; i++) {
            sum += i;
        }
        System.out.println("Sum 1..5 = " + sum);
    }
}
`,
  },
  go: {
    filename: 'main.go',
    languageId: 'go',
    content: `package main

import "fmt"

func main() {
    total := 0
    for i := 1; i <= 5; i++ {
        total += i
    }
    fmt.Printf("Total = %d\\n", total)
}
`,
  },
  rust: {
    filename: 'main.rs',
    languageId: 'rust',
    content: `fn main() {
    let nums = [2, 4, 6, 8];
    let sum: i32 = nums.iter().sum();
    println!("Sum = {}", sum);
}
`,
  },
  php: {
    filename: 'main.php',
    languageId: 'php',
    content: `<?php
$nums = [3, 6, 9];
$total = array_sum($nums);
echo "Total = " . $total . "\\n";
`,
  },
  ruby: {
    filename: 'main.rb',
    languageId: 'ruby',
    content: `nums = [1, 2, 3, 4]
total = nums.sum
puts "Total = #{total}"
`,
  },
};
