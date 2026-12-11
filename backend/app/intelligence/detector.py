"""Advisory multi-signal language detector for all 12 CODEPILOT languages."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Optional

from app.models.intelligence import DetectionAlternative, LanguageDetectionResult
from app.registry.languages import language_registry

# Weighted signal rules: (regex, weight, evidence description)
SIGNAL_RULES: dict[str, list[tuple[re.Pattern[str], float, str]]] = {
    "c": [
        (re.compile(r"#include\s*<stdio\.h>"), 4.0, "Includes <stdio.h>"),
        (re.compile(r"#include\s*<stdlib\.h>"), 3.0, "Includes <stdlib.h>"),
        (re.compile(r"\bprintf\s*\("), 2.5, "Uses C printf()"),
        (re.compile(r"\bscanf\s*\("), 2.5, "Uses C scanf()"),
        (re.compile(r"\bint\s+main\s*\(\s*(void)?\s*\)"), 2.0, "Declares int main()"),
        (re.compile(r"\bmalloc\s*\(|\bfree\s*\("), 2.0, "Uses C heap management"),
    ],
    "cpp": [
        (re.compile(r"#include\s*<iostream>"), 5.0, "Includes C++ <iostream>"),
        (re.compile(r"#include\s*<(vector|string|algorithm|map|set|memory)>"), 4.0, "Includes C++ STL header"),
        (re.compile(r"\bstd::(cout|cin|endl|vector|string)\b"), 4.5, "Uses std:: C++ namespace"),
        (re.compile(r"\busing\s+namespace\s+std\s*;"), 4.5, "Uses 'using namespace std;'"),
        (re.compile(r"\bcout\s*<<|\bcin\s*>>"), 4.0, "Uses C++ stream operators"),
        (re.compile(r"\btemplate\s*<"), 3.0, "Uses C++ templates"),
    ],
    "python": [
        (re.compile(r"^\s*def\s+[A-Za-z_]\w*\s*\(.*\)\s*:", re.M), 4.0, "Python function definition (def ...:)"),
        (re.compile(r"^\s*import\s+[A-Za-z_]\w*|^\s*from\s+[A-Za-z_]\w*\s+import\b", re.M), 3.0, "Python import statement"),
        (re.compile(r"\bprint\s*\("), 1.8, "Uses print()"),
        (re.compile(r"if\s+__name__\s*==\s*['\"]__main__['\"]\s*:"), 4.5, "Python __main__ guard"),
        (re.compile(r"^\s*elif\s+.*:", re.M), 3.5, "Uses Python elif keyword"),
    ],
    "java": [
        (re.compile(r"\bpublic\s+class\s+[A-Za-z_]\w*"), 4.5, "Declares Java public class"),
        (re.compile(r"\bpublic\s+static\s+void\s+main\s*\(\s*String\b"), 5.5, "Java main(String[] args) entry point"),
        (re.compile(r"\bSystem\.out\.print(ln)?\s*\("), 4.5, "Uses System.out.println()"),
        (re.compile(r"^\s*import\s+java\.", re.M), 4.0, "Imports java.* package"),
    ],
    "javascript": [
        (re.compile(r"\bconsole\.log\s*\("), 2.8, "Uses console.log()"),
        (re.compile(r"\b(const|let|var)\s+[A-Za-z_$]\w*\s*="), 2.0, "Uses JS variable declaration (const/let/var)"),
        (re.compile(r"\bfunction\s+[A-Za-z_$]\w*\s*\("), 2.2, "Uses JS function declaration"),
        (re.compile(r"=>\s*\{"), 2.0, "Uses arrow function syntax"),
        (re.compile(r"\brequire\s*\(|module\.exports\b"), 3.0, "Uses CommonJS module syntax"),
    ],
    "typescript": [
        (re.compile(r"\binterface\s+[A-Za-z_]\w*\s*\{"), 4.8, "Declares TypeScript interface"),
        (re.compile(r"\btype\s+[A-Za-z_]\w*\s*="), 4.2, "Declares TypeScript type alias"),
        (re.compile(r":\s*(string|number|boolean|void|unknown|never)\b"), 4.5, "Uses TypeScript primitive type annotations"),
        (re.compile(r"\benum\s+[A-Za-z_]\w*\s*\{"), 3.5, "Declares TypeScript enum"),
        (re.compile(r"\bconsole\.log\s*\("), 1.5, "Uses console.log()"),
    ],
    "go": [
        (re.compile(r"^\s*package\s+main\b", re.M), 5.0, "Declares Go package main"),
        (re.compile(r"\bfunc\s+main\s*\(\s*\)"), 4.5, "Declares Go func main()"),
        (re.compile(r"\bfmt\.(Print|Println|Printf)\s*\("), 4.5, "Uses Go fmt package"),
        (re.compile(r":="), 2.2, "Uses Go short variable declaration (:=)"),
    ],
    "rust": [
        (re.compile(r"\bfn\s+main\s*\(\s*\)"), 5.0, "Declares Rust fn main()"),
        (re.compile(r"\bprintln!\s*\("), 5.0, "Uses Rust println! macro"),
        (re.compile(r"\blet\s+mut\s+"), 4.5, "Uses Rust 'let mut' binding"),
        (re.compile(r"\bmatch\s+\w+\s*\{"), 2.5, "Uses Rust match expression"),
    ],
    "php": [
        (re.compile(r"<\?php"), 6.0, "Starts with <?php tag"),
        (re.compile(r"\$[A-Za-z_]\w*\s*="), 2.5, "Uses PHP $variable assignment"),
        (re.compile(r"\becho\s+.*?;"), 2.5, "Uses PHP echo statement"),
    ],
    "ruby": [
        (re.compile(r"^\s*def\s+[A-Za-z_]\w*[^:\n]*$", re.M), 3.0, "Ruby def without colon"),
        (re.compile(r"\bputs\s+"), 3.5, "Uses Ruby puts"),
        (re.compile(r"^\s*end\s*$", re.M), 2.5, "Uses Ruby block 'end'"),
        (re.compile(r"\.each\s+do\s*\|"), 4.5, "Uses Ruby .each do |...| iterator"),
    ],
    "sql": [
        (re.compile(r"\bSELECT\b.+\bFROM\b", re.I | re.S), 5.0, "Contains SELECT ... FROM query"),
        (re.compile(r"\bCREATE\s+TABLE\b", re.I), 5.0, "Contains CREATE TABLE DDL"),
        (re.compile(r"\bINSERT\s+INTO\b", re.I), 4.5, "Contains INSERT INTO DML"),
        (re.compile(r"\bGROUP\s+BY\b|\bORDER\s+BY\b|\bINNER\s+JOIN\b|\bLEFT\s+JOIN\b", re.I), 3.5, "Contains SQL relational clause"),
    ],
    "bash": [
        (re.compile(r"^#!/.*\b(bash|sh)\b", re.M), 6.0, "Has #!/...bash shebang"),
        (re.compile(r"\bif\s+\[\[?.*?\]\]?\s*;\s*then\b", re.S), 4.5, "Uses Bash if [ ... ]; then"),
        (re.compile(r"\bfor\s+\w+\s+in\s+.*;\s*do\b"), 4.0, "Uses Bash for ... in ...; do"),
        (re.compile(r"^\s*echo\s+['\"$A-Za-z]", re.M), 2.5, "Uses shell echo command"),
        (re.compile(r"\bfi\b|\bdone\b"), 2.5, "Uses Bash fi/done block closers"),
    ],
}


def detect_language(
    source_code: str,
    selected_language_id: str,
    filename: Optional[str] = None,
) -> LanguageDetectionResult:
    """Detect likely language with evidence and alternatives. Strictly advisory."""
    scores: dict[str, float] = {spec.id: 0.0 for spec in language_registry.all_specs()}
    evidences: dict[str, list[str]] = {spec.id: [] for spec in language_registry.all_specs()}

    # 1. Extension signal (strong but not absolute when code clearly contradicts)
    if filename:
        ext = Path(filename).suffix.lower()
        ext_lang = language_registry.language_for_extension(ext)
        if ext_lang and ext_lang in scores:
            scores[ext_lang] += 2.5
            evidences[ext_lang].append(f"Filename extension '{ext}' maps to {ext_lang}")

    # 2. Structural & keyword signals
    for lang_id, rules in SIGNAL_RULES.items():
        for pattern, weight, desc in rules:
            if pattern.search(source_code):
                scores[lang_id] += weight
                evidences[lang_id].append(desc)

    # 3. Python AST parse bonus (real parser check!)
    stripped = source_code.strip()
    if stripped:
        try:
            tree = ast.parse(source_code)
            if len(tree.body) > 0 and not re.search(r";\s*$|^\s*#include\b|<\?php|SELECT\s+.*\s+FROM", source_code, re.I | re.M):
                scores["python"] += 1.5
                evidences["python"].append("Valid Python 3 AST parse")
        except SyntaxError:
            pass

    # 4. Disambiguation: C++ vs C
    if scores["cpp"] >= 4.0 and scores["c"] > 0:
        scores["c"] = max(0.0, scores["c"] - 2.0)

    # 5. Disambiguation: TypeScript vs JavaScript
    if scores["typescript"] >= 4.0 and scores["javascript"] > 0:
        scores["typescript"] += scores["javascript"] * 0.4

    # 6. Disambiguation: SQL embedded inside Python/JS string vs pure SQL
    if scores["sql"] > 0 and (scores["python"] >= 4.0 or scores["javascript"] >= 4.0 or scores["java"] >= 4.0):
        scores["sql"] *= 0.35

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top_lang, top_score = ranked[0]

    if top_score <= 0.1:
        detected = selected_language_id.lower()
        confidence = 0.35
        ev_list = ["Insufficient distinctive syntax tokens; defaulting advisory estimate to selected language"]
        alternatives = []
    else:
        detected = top_lang
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0
        margin = top_score - second_score
        confidence = min(0.99, round(0.45 + min(top_score, 12.0) * 0.035 + min(margin, 6.0) * 0.025, 2))
        ev_list = evidences[detected][:5]
        alternatives = [
            DetectionAlternative(
                language_id=lid,
                confidence=min(0.95, round(0.25 + min(sc, 10.0) * 0.05, 2)),
                evidence=evidences[lid][:3],
            )
            for lid, sc in ranked[1:4]
            if sc >= 1.5
        ]

    selected_norm = selected_language_id.lower()
    mismatch = detected != selected_norm and confidence >= 0.6

    if mismatch:
        advisory = (
            f"Detected {detected.upper()} (confidence {int(confidence * 100)}%), "
            f"but selected language is {selected_norm.upper()}. Your selection remains active unless you confirm a switch."
        )
    else:
        advisory = f"Source matches selected language {selected_norm.upper()} (confidence {int(confidence * 100)}%)."

    return LanguageDetectionResult(
        detected_language_id=detected,
        confidence=confidence,
        evidence=ev_list,
        alternatives=alternatives,
        selected_language_id=selected_norm,
        mismatch=mismatch,
        advisory_message=advisory,
    )
