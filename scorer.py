"""Resume vs job-description scoring engine.

Fully local and deterministic: no API calls, no ML models. It works in three
steps:

1. Extract skills from both texts using the static lexicon in skills.py.
2. Score four dimensions: skill coverage, section completeness, quantified
   achievements, and resume length.
3. Turn the results into a ranked tip list.

Nothing here is a real ATS — it is a coaching tool that tells you what a
matching algorithm is likely to notice.
"""

import re

from skills import SKILLS

# Sections we expect on a typical data/AI resume. Each entry is
# (display name, regex matched against short lines only). The whole
# alternation is anchored (^...$): without the trailing anchor a short
# body line like "Experience in Python" used to count as the section.
SECTIONS = [
    ("Summary", r"^(?:(?:professional\s+)?(?:career\s+)?summary|objective|profile)$"),
    ("Experience", r"^(?:(?:(?:professional|work)\s+)?experience|employment(?:\s+history)?)$"),
    ("Projects", r"^projects?$"),
    ("Skills", r"^(?:(?:technical\s+|core\s+)?skills|core\s+competencies|technologies)$"),
    ("Education", r"^(?:education|academic\s+background)$"),
    ("Certifications", r"^(?:certifications?|licenses?)$"),
]

# A line counts as a section header only if it is short (under 6 words).
_MAX_HEADER_WORDS = 6

# Numbered headers ("1. Experience", "2) Education") are common in resumes;
# the numbering is stripped before matching so they count like plain headers.
_NUMBERED_HEADER = re.compile(r"^\d+[.)]\s+")

# Quantified-achievement patterns: numbers tied to impact words, money,
# percentages, or explicit multipliers.
_METRIC_PATTERNS = [
    r"\$\s?\d[\d,]*(?:\.\d+)?(?:\s?[KMB])?",          # $12K, $4.2M, $50,000
    r"\b\d[\d,]*(?:\.\d+)?\s?%",                       # 38%
    r"\b\d+(?:\.\d+)?\s?x\b",                          # 3x faster
    r"\b(?:increased|improved|reduced|cut|grew|growing|saved|boosted|lifted|"
    r"dropped|decreased|scaled|automated|accelerated)\b.{0,40}?\b\d[\d,]*(?:\.\d+)?",
    r"\b\d[\d,]*(?:\.\d+)?\s?[kmb]?\+?\s?(?:users|customers|rows|records|transactions|orders|"
    r"requests|tickets|models|features|tables|pipelines|dashboards|reports)\b",
]

# Compiled once at import: analyze() calls find_skills twice per run and the
# lexicon is large, so recompiling a regex per skill on every call is pure
# waste. Behavior is identical to compiling inside the loop.
# Multi-character skills accept one trailing "s" ("LLMs", "REST APIs",
# "dashboards") — plurals are the norm in real resumes and job postings,
# and the exact form used to miss entirely. The reverse matters too:
# lexicon entries that are already plural ("transformers", "notebooks",
# "recommendation systems") make that final "s" optional, because resumes
# write the singular ("transformer models", "a Jupyter notebook") and the
# required-"s" pattern scored those as zero. Dropping the "s" is skipped
# where it would invent a different word: "-as" ("pandas" -> "panda",
# "keras"), "-is" ("data analysis" -> "data analysi"), "-ss", very short
# skills ("aws" -> "aw"), and dotted names ("node.js").
# Single-character skills ("r") stay exact so "Rs 500" never matches, and
# reject a following "&d" so "R&D" (research & development) never counts
# as the R language.
# The space inside a multi-word skill matches any whitespace run: pasted
# resumes wrap phrases across lines ("Machine\nlearning"), double-space
# them, or carry non-breaking spaces from Word/PDF copies, and a literal
# single space scored all of those as zero. Separators are also
# interchangeable the other way: hyphenated adjective forms are the norm
# ("machine-learning engineer", "time-series forecasting") and the space
# form of hyphen/slash entries ("fine tuning", "ci-cd") is just as common,
# so space/hyphen/slash in the lexicon match a whitespace run, a single
# unspaced - or _, or a slash with optional surrounding spaces. Clause
# punctuation never joins a phrase ("Machine. Learning" stays a miss),
# and a spaced hyphen is a dash, not a compound.
def _escaped(skill):
    return re.sub(r"(?:\\ |\\-|/)+", r"(?:\\s+|[-_]|\\s*/\\s*)",
                  re.escape(skill))


def _skill_pattern(skill):
    if skill == "postgresql":
        # "Postgres" is the standard short name and the form most
        # postings and resumes actually use. Match both forms under
        # the one canonical entry, so either spelling gets credit and
        # a text naming both is not double-counted.
        return r"(?<!\w)postgres(?:ql)?(?!\w)"
    if skill == "scikit-learn":
        # "sklearn" is the package's own import name and the form
        # most postings and resumes actually use. Match it under the
        # one canonical entry, like Postgres above, so either form
        # gets credit and a text naming both is not double-counted.
        return r"(?<!\w)(?:scikit(?:\s+|[-_]|\s*/\s*)learn|sklearn)(?!\w)"
    # Common alias spellings that scored zero: "Golang", "k8s", "NodeJS",
    # "PowerBI". Same idea as Postgres above: one canonical entry, so
    # either form gets credit and a text naming both counts once.
    if skill == "go":
        return r"(?<!\w)go(?:lang)?s?(?!\w)"
    if skill == "kubernetes":
        return r"(?<!\w)(?:kubernetes?|k8s)(?!\w)"
    if skill == "node.js":
        return r"(?<!\w)node\.?jss?(?!\w)"
    if skill == "power bi":
        # The separator becomes optional; spaced and hyphen forms still match.
        return r"(?<!\w)power(?:\s+|[-_]|\s*/\s*)?bis?(?!\w)"
    if len(skill) == 1:
        return r"(?<!\w)" + re.escape(skill) + r"(?!\s*&\s*d)(?!\w)"
    if (
        skill.endswith("s")
        and len(skill) > 3
        and "." not in skill
        and not skill.endswith(("as", "is", "ss"))
    ):
        return r"(?<!\w)" + _escaped(skill[:-1]) + r"s?(?!\w)"
    return r"(?<!\w)" + _escaped(skill) + r"s?(?!\w)"


_SKILL_PATTERNS = [
    (skill, re.compile(_skill_pattern(skill), re.IGNORECASE))
    for skill in SKILLS
]
_METRIC_COMPILED = [re.compile(pattern) for pattern in _METRIC_PATTERNS]

# Numbers inside a metric match, for deduplicating overlapping patterns.
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def find_skills(text):
    """Return the sorted list of lexicon skills present in text (case-insensitive)."""
    found = {skill for skill, pattern in _SKILL_PATTERNS if pattern.search(text)}
    return sorted(found)


def detect_sections(text):
    """Return {section_name: True/False} based on short header-like lines."""
    present = {name: False for name, _ in SECTIONS}
    for line in text.splitlines():
        stripped = line.strip().strip("#:*-").strip()
        stripped = _NUMBERED_HEADER.sub("", stripped)
        if not stripped or len(stripped.split()) > _MAX_HEADER_WORDS:
            continue
        for name, pattern in SECTIONS:
            if re.search(pattern, stripped, re.IGNORECASE):
                present[name] = True
    return present


def count_metric_hits(text):
    """Count distinct quantified achievements in the text.

    Several patterns can match the same number ("lifted conversion 4.2%"
    matches both the verb pattern and the % pattern), so matches are
    deduplicated by the span of the number they contain — each number
    counts once, however many patterns hit it.
    """
    lowered = text.lower()
    seen = set()
    for pattern in _METRIC_COMPILED:
        for match in pattern.finditer(lowered):
            # the number a pattern is about is the last one in its
            # match: the verb pattern can swallow a token like "Q3" or
            # "v2" on its way to the real metric, and keying on that
            # embedded digit would count one achievement twice
            numbers = list(_NUMBER.finditer(match.group(0)))
            if not numbers:
                continue
            number = numbers[-1]
            start = match.start() + number.start()
            seen.add((start, start + len(number.group(0))))
    return len(seen)


def length_score(words):
    """Score resume length; the 400-1000 word range scores full marks."""
    if words < 400:
        return words / 400
    if words > 1000:
        return max(0.3, 1.0 - (words - 1000) / 2500)
    return 1.0


def build_tips(analysis):
    """Turn the analysis numbers into a readable, prioritized tip list."""
    tips = []

    if not analysis["required_skills"]:
        tips.append({
            "title": "No skills found in the job posting",
            "body": "The posting matched none of the known skills, so skill "
                    "coverage was left out of the score. Paste the full posting "
                    "text (not just the title) for a more useful match.",
            "priority": "medium",
        })

    coverage = analysis["coverage"]
    if coverage < 1.0 and analysis["missing_skills"]:
        shown = ", ".join(analysis["missing_skills"][:6])
        tail = f" (+{len(analysis['missing_skills']) - 6} more)" if len(analysis["missing_skills"]) > 6 else ""
        tips.append({
            "title": "Close the keyword gap",
            "body": f"The posting names {len(analysis['required_skills'])} skills and "
                    f"{coverage:.0%} of them appear on the resume. If you genuinely have "
                    f"them, add these where they belong: {shown}{tail}.",
            "priority": "high" if coverage < 0.6 else "medium",
        })

    for name, present in analysis["sections"].items():
        if not present:
            tips.append({
                "title": f"Add a {name} section",
                "body": f"No {name.lower()} section was detected. Most data resumes "
                        "benefit from one — it is cheap keyword real estate.",
                "priority": "medium" if name in ("Projects", "Summary") else "low",
            })

    if analysis["metric_hits"] < 3:
        tips.append({
            "title": "Quantify more achievements",
            "body": "Only a few results are tied to numbers. Hiring managers and "
                    "scoring tools both reward bullets like \"cut dashboard load time "
                    "38%\" over \"improved dashboards\".",
            "priority": "high",
        })

    words = analysis["word_count"]
    if words < 400:
        tips.append({
            "title": "Resume looks thin",
            "body": f"About {words} words — one page with a bit more substance "
                    "usually scores better. Expand 2-3 strongest bullets.",
            "priority": "medium",
        })
    elif words > 1000:
        tips.append({
            "title": "Resume may be too long",
            "body": f"About {words} words — beyond one to two pages the signal gets "
                    "diluted. Trim the oldest or least relevant bullets.",
            "priority": "medium",
        })

    if not tips:
        tips.append({
            "title": "Strong match",
            "body": "Coverage, sections and quantification all look solid for this "
                    "posting. Final polish: mirror the posting's exact phrasing "
                    "(e.g. \"A/B testing\" vs \"experimentation\") for the top 3 skills.",
            "priority": "low",
        })

    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(tips, key=lambda t: order[t["priority"]])


def analyze(resume_text, jd_text):
    """Run the full analysis. Returns a plain dict ready for JSON or templates."""
    resume_text = resume_text or ""
    jd_text = jd_text or ""

    required = find_skills(jd_text)
    resume_skills = find_skills(resume_text)
    required_set, resume_set = set(required), set(resume_skills)
    matched = sorted(required_set & resume_set)
    missing = sorted(required_set - resume_set)
    coverage = len(matched) / len(required) if required else 0.0

    sections = detect_sections(resume_text)
    section_score = sum(sections.values()) / len(sections)

    metric_hits = count_metric_hits(resume_text)
    metric_score = min(metric_hits / 8, 1.0)

    words = len(re.findall(r"\w+", resume_text))
    len_score = length_score(words)

    breakdown = [
        {"label": "Skill coverage", "value": round(45 * coverage, 1), "max": 45},
        {"label": "Sections", "value": round(25 * section_score, 1), "max": 25},
        {"label": "Quantified results", "value": round(15 * metric_score, 1), "max": 15},
        {"label": "Length", "value": round(15 * len_score, 1), "max": 15},
    ]
    if required:
        overall = round(sum(item["value"] for item in breakdown))
    else:
        # The posting held no lexicon skills: dropping the coverage row
        # instead of scoring it zero, and stretching the rest back to
        # a 100-point scale. Rounding the scaled maxes may leave the total
        # at 99, so the last row absorbs the difference first; values are
        # then scaled against their own (adjusted) max, so a full-marks
        # value can never round above it (25 -> 45.5/45 before).
        breakdown = [item for item in breakdown if item["label"] != "Skill coverage"]
        orig = [(item["value"], item["max"]) for item in breakdown]
        for item in breakdown:
            item["max"] = round(item["max"] * 100 / 55)
        breakdown[-1]["max"] += 100 - sum(item["max"] for item in breakdown)
        for item, (value, orig_max) in zip(breakdown, orig):
            item["value"] = round(item["max"] * value / orig_max, 1)
        overall = round(sum(item["value"] for item in breakdown))

    analysis = {
        "score": overall,
        "coverage": coverage,
        "required_skills": required,
        "resume_skills": resume_skills,
        "matched_skills": matched,
        "missing_skills": missing,
        "sections": sections,
        "metric_hits": metric_hits,
        "word_count": words,
        "breakdown": breakdown,
    }
    analysis["tips"] = build_tips(analysis)
    return analysis
