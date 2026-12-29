import re

import pytest

from scorer import (
    analyze,
    build_tips,
    count_metric_hits,
    detect_sections,
    find_skills,
    length_score,
)


def test_find_skills_matches_phrases_case_insensitively():
    found = find_skills("I know Python, SQL and Machine Learning well.")
    assert "python" in found
    assert "sql" in found
    assert "machine learning" in found
    assert "rust" not in found


def test_find_skills_respects_word_boundaries():
    # "go" should not match inside "going", but "c++" should match literally
    found = find_skills("I am going to learn C++ soon.")
    assert "go" not in found
    assert "c++" in found


def test_find_skills_matches_plural_forms():
    # Plurals are the norm in real resumes and job postings ("LLMs",
    # "REST APIs") and used to miss entirely, scoring zero coverage for
    # skills the resume actually has.
    found = find_skills("Built apps with LLMs and REST APIs, tracked KPIs.")
    assert "llm" in found
    assert "rest api" in found
    assert "kpi" in found
    assert find_skills("Built ETLs and dashboards.") == ["dashboard", "etl"]
    # Singulars still match, and the one-letter skill stays exact.
    assert find_skills("Used Python and R daily.") == ["python", "r"]
    assert "r" not in find_skills("Paid Rs 500 for the course.")


def test_find_skills_matches_phrases_across_whitespace():
    # Pasted resumes wrap phrases across lines, double-space them, or
    # carry non-breaking spaces from Word/PDF copies; a literal single
    # space in the pattern scored "Machine\nlearning" as no skill.
    assert "machine learning" in find_skills("Machine\nlearning engineer")
    assert "machine learning" in find_skills("Machine  learning engineer")
    assert "machine learning" in find_skills("Machine\u00a0learning engineer")
    assert "power bi" in find_skills("Power\nBI dashboards")
    # Whitespace runs cannot jump punctuation into a fake phrase.
    assert "machine learning" not in find_skills("Machine. Learning curves.")


def test_find_skills_matches_hyphenated_phrases():
    # Hyphenated adjective forms are the norm ("machine-learning
    # engineer") and used to miss entirely; same for the space form
    # of hyphen/slash lexicon entries ("fine tuning", "ci-cd").
    assert "machine learning" in find_skills("Machine-learning engineer")
    assert "time series" in find_skills("Time-series forecasting")
    assert "natural language processing" in find_skills(
        "Natural-language-processing pipeline")
    assert "machine learning" in find_skills("machine_learning models")
    assert "fine-tuning" in find_skills("Fine tuning LLMs")
    assert "scikit-learn" in find_skills("scikit learn models")
    assert "a/b testing" in find_skills("A-B testing")
    assert "ci/cd" in find_skills("CI-CD pipeline")
    assert "ci/cd" in find_skills("CI / CD pipeline")
    # Separators cannot jump clause punctuation into a fake phrase.
    assert "machine learning" not in find_skills("Machine. Learning curves.")
    assert "machine learning" not in find_skills("Machine, learning curves.")
    assert "machine learning" not in find_skills("Machine - learning was hard.")
    assert "machine learning" not in find_skills("machine_learning_model.py")
    result = analyze("Machine-learning and time-series work in Python.",
                     "Need machine learning, time series, Python.")
    assert result["coverage"] == 1.0


def test_find_skills_matches_singular_forms_of_plural_skills():
    # Plural lexicon entries ("transformers", "notebooks") used to
    # require the trailing "s", so the singular forms resumes actually
    # write ("transformer models", "a Jupyter notebook") scored zero.
    found = find_skills(
        "Built transformer models with websocket streaming, a Jupyter "
        "notebook workflow, embedding search, microservice APIs and a "
        "recommendation system."
    )
    assert {"transformers", "websockets", "notebooks", "embeddings",
            "microservices", "recommendation systems"} <= set(found)
    assert "transformers" in find_skills("A transformer-based model.")
    # Dropping the "s" must not invent skills from other words.
    assert find_skills("The zoo has a panda exhibit.") == []
    assert find_skills("Aw, thanks for the help.") == []
    assert find_skills("Cleaned data with pandas on AWS.") == ["aws", "pandas"]
    # A resume with the skills in singular form gets full coverage
    # against a posting that names them in plural form.
    result = analyze(
        "Built transformer models and a recommendation system in Python.",
        "Need transformers, recommendation systems, Python.",
    )
    assert result["coverage"] == 1.0


def test_find_skills_matches_postgres_short_name():
    # "Postgres" is the standard short name for PostgreSQL and the form
    # most postings and resumes use, but only "postgresql" was in the
    # lexicon, so a Postgres posting scored as naming no skills at all
    # and the coverage row vanished from the report.
    assert find_skills("Wrote queries in Postgres daily.") == ["postgresql"]
    result = analyze("Wrote queries in PostgreSQL daily.",
                     "Need Postgres experience.")
    assert result["required_skills"] == ["postgresql"]
    assert result["coverage"] == 1.0


def test_find_skills_matches_sklearn_alias():
    # "sklearn" is scikit-learn's own import name and the form most
    # postings and resumes use, but only "scikit-learn" was matched,
    # so an sklearn posting scored as naming no such skill.
    assert find_skills("Built models with sklearn daily.") == ["scikit-learn"]
    assert find_skills("Built models with scikit-learn daily.") == [
        "scikit-learn"]
    result = analyze("Built models with sklearn daily.",
                     "Need scikit-learn experience.")
    assert result["required_skills"] == ["scikit-learn"]
    assert result["coverage"] == 1.0


def test_find_skills_r_and_d_is_not_r():
    # "R&D" is research & development, not the R language. It used to
    # count as the R skill, inflating coverage for resumes and JDs
    # that never mention R.
    assert find_skills("Led R&D for the data team.") == []
    assert "r" not in find_skills("Managed the R&D budget and roadmap.")
    assert find_skills("R&D and innovation") == []
    assert find_skills("Led R & D for the data team.") == []
    # Genuine R still matches.
    assert "r" in find_skills("Used Python and R daily.")
    assert "r" in find_skills("Built models in R.")
    assert "r" in find_skills("R&D lead who codes in R.")


def test_analyze_r_and_d_does_not_create_r_coverage():
    result = analyze("Led R&D for the data team.",
                     "We need R&D experience and Python.")
    assert "r" not in result["required_skills"]
    assert result["matched_skills"] == []  # resume has no Python; only R&D
    assert result["coverage"] == 0.0


def test_find_skills_covers_newer_data_stack():
    # Skills that show up constantly in current data/AI postings but used
    # to miss entirely, costing real coverage for resumes that have them.
    found = find_skills(
        "Built an agentic AI assistant with LangGraph, a Streamlit front "
        "end, MLflow tracking, Dask jobs and DuckDB storage."
    )
    assert {"agentic ai", "langgraph", "streamlit", "mlflow", "dask",
            "duckdb"} <= set(found)
    assert find_skills("We run vector databases for retrieval.") == [
        "vector database"]


def test_detect_sections_ignores_short_body_lines_starting_with_section_words():
    # The header patterns are anchored end to end: a short body line that
    # merely starts with a section word is not a header (the old patterns
    # only anchored the start, so these all counted).
    assert detect_sections("Experience in Python and SQL")["Experience"] is False
    assert detect_sections("Education policy and funding")["Education"] is False
    assert detect_sections("Skills include Python and SQL")["Skills"] is False
    assert detect_sections("Certifications are key to this role")["Certifications"] is False
    assert detect_sections("Summary of the project below")["Summary"] is False
    # Real headers still match.
    assert detect_sections("Work Experience")["Experience"] is True
    assert detect_sections("Professional Summary")["Summary"] is True
    assert detect_sections("Core Competencies")["Skills"] is True


def test_detect_sections_finds_headers_not_body_text():
    text = "SUMMARY\nSenior analyst with 5 years.\nEXPERIENCE\nAnalyst at X."
    sections = detect_sections(text)
    assert sections["Summary"] is True
    assert sections["Experience"] is True
    assert sections["Projects"] is False


def test_detect_sections_finds_numbered_headers():
    # "1. Experience" / "2) Education" are common resume styles and used
    # to be missed entirely because the leading number broke the match.
    text = "1. Experience\nWorked at X.\n2) Education\nBS CS."
    sections = detect_sections(text)
    assert sections["Experience"] is True
    assert sections["Education"] is True
    # Numbering alone doesn't turn a body line into a header.
    assert detect_sections("1. Built 5 dashboards with Python.")["Experience"] is False


def test_detect_sections_ignores_long_lines():
    # A bullet that merely mentions "experience" should not count as a header
    text = "Five years of experience building dashboards and reports for clients."
    assert detect_sections(text)["Experience"] is False


def test_count_metric_hits_counts_quantified_achievements():
    text = "Cut load time 38%. Saved $12K. Improved speed 3x."
    assert count_metric_hits(text) == 3


def test_count_metric_hits_counts_each_number_once():
    # "4.2%" used to count twice: once for the verb pattern ("lifted
    # conversion 4.2") and once for the % pattern. One number, one hit.
    assert count_metric_hits("Lifted conversion 4.2%.") == 1
    assert count_metric_hits("Cut load time 38% and saved $12K.") == 2


def test_count_metric_hits_ignores_embedded_digits():
    # "Q3"/"v2"/"FY24" digits used to become a second dedup key: the
    # verb pattern keyed on the embedded digit while the % pattern
    # keyed on the real number, counting one achievement twice.
    assert count_metric_hits("Grew Q3 sales 15%.") == 1
    assert count_metric_hits("Improved API v2 latency by 30%.") == 1
    assert count_metric_hits("Increased FY24 revenue by 20%.") == 1
    assert count_metric_hits("Grew Q3 sales by 200 customers.") == 1
    assert count_metric_hits(
        "Grew Q3 sales 15%. Improved API v2 latency by 30%.") == 2


def test_count_metric_hits_counts_scaled_counts():
    # "10k users" / "1.5M records" / "200K+ rows" are the canonical
    # resume forms, but the noun pattern only allowed a bare integer
    # directly before the noun, so they counted as zero.
    assert count_metric_hits("Served 10k users.") == 1
    assert count_metric_hits("Processed 1.5M records daily.") == 1
    assert count_metric_hits("Cleaned 200K+ rows of transit data.") == 1
    assert count_metric_hits(
        "Served 10k users and processed 1.5M records.") == 2
    assert count_metric_hits("Grew to 10k users.") == 1
    assert count_metric_hits("Served 10000 users.") == 1


def test_count_metric_hits_zero_on_vague_bullets():
    text = "Responsible for dashboards. Worked with stakeholders daily."
    assert count_metric_hits(text) == 0


def test_length_score_sweet_spot():
    assert length_score(600) == 1.0
    assert length_score(400) == 1.0
    assert length_score(1000) == 1.0


def test_length_score_penalties():
    assert length_score(200) == pytest.approx(0.5)
    assert length_score(2000) < 1.0
    assert length_score(10000) == pytest.approx(0.3)


def test_analyze_perfect_match_scores_high():
    jd = "We need Python, SQL and pandas."
    resume = (
        "SUMMARY\nPython analyst with 5 years of experience.\n"
        "EXPERIENCE\nUsed Python, SQL and pandas daily at Acme Corp. "
        "Cut report generation time 40% and saved $30K annually.\n"
        "PROJECTS\nChurn dashboard built with pandas and SQL.\n"
        "SKILLS\nPython, SQL, pandas\n"
        "EDUCATION\nBS Computer Science, State University, 2020\n"
        "CERTIFICATIONS\nAWS Cloud Practitioner."
    )
    result = analyze(resume, jd)
    assert result["coverage"] == 1.0
    assert result["matched_skills"] == ["pandas", "python", "sql"]
    assert result["missing_skills"] == []
    assert result["score"] >= 60


def test_analyze_counts_plural_skills_toward_coverage():
    # A resume that has two of the three required skills must not score
    # zero coverage just because they appear in plural form.
    result = analyze("Built apps with LLMs and REST APIs.",
                     "Need LLMs, REST APIs, Python.")
    assert result["matched_skills"] == ["llm", "rest api"]
    assert result["coverage"] == pytest.approx(2 / 3)


def test_analyze_empty_inputs_does_not_crash():
    result = analyze("", "")
    assert result["score"] == 0
    assert result["tips"]  # still offers advice


def test_analyze_jd_without_skills_drops_coverage_dimension():
    resume = (
        "SUMMARY\nPython analyst with 5 years of experience.\n"
        "EXPERIENCE\nUsed Python and SQL daily at Acme Corp. Cut costs 20%.\n"
        "PROJECTS\nChurn dashboard.\nSKILLS\nPython, SQL\n"
        "EDUCATION\nBS Computer Science\nCERTIFICATIONS\nAWS."
    )
    result = analyze(resume, "Exciting opening at a growing firm. Apply today.")
    assert result["required_skills"] == []
    labels = [item["label"] for item in result["breakdown"]]
    assert "Skill coverage" not in labels
    assert sum(item["max"] for item in result["breakdown"]) == 100
    assert round(sum(item["value"] for item in result["breakdown"])) == result["score"]
    assert result["score"] > 0  # no 45-point penalty for an empty coverage
    assert any(t["title"] == "No skills found in the job posting"
               for t in result["tips"])


def test_analyze_full_marks_without_skills_never_exceeds_max():
    # A perfect resume against a skill-less posting used to report
    # Sections 45.5/45 and Quantified 27.3/27: values and maxes were
    # scaled independently, so full marks rounded above the max and
    # the report bars rendered past 100% width.
    resume = (
        "SUMMARY\nData analyst with 8 years of experience.\n"
        "EXPERIENCE\nCut report time 10% and saved $20K annually. "
        "Grew the user base 30% and reduced churn 40%. "
        "Automated pipelines for 50 dashboards and saved $60K. "
        "Improved accuracy 70% and cut errors 80%.\n"
        "PROJECTS\nChurn dashboard.\nSKILLS\nPython, SQL\n"
        "EDUCATION\nBS Computer Science\nCERTIFICATIONS\nAWS.\n"
        + "Python SQL analysis. " * 150
    )
    result = analyze(resume, "Exciting opening at a growing firm. Apply today.")
    assert result["score"] == 100
    for item in result["breakdown"]:
        assert item["value"] <= item["max"]
    assert round(sum(item["value"] for item in result["breakdown"])) == 100


def test_analyze_breakdown_sums_to_score():
    result = analyze("Python and SQL experience.", "We need Python, SQL, R, Spark.")
    total = sum(item["value"] for item in result["breakdown"])
    assert round(total) == result["score"]


def test_build_tips_surfaces_missing_skills_first():
    analysis = analyze("I like dogs.", "Need Python, SQL, Airflow, dbt.")
    tips = build_tips(analysis)
    assert tips[0]["title"] == "Close the keyword gap"
    assert tips[0]["priority"] == "high"


def test_build_tips_celebrates_strong_match():
    resume = (
        "SUMMARY\nData analyst.\nEXPERIENCE\nBuilt ETL with Python, SQL and Airflow. "
        "Cut costs 20% and saved $50K and onboarded 40 users.\nPROJECTS\nChurn model.\nSKILLS\nPython, SQL\n"
        "EDUCATION\nBS\nCERTIFICATIONS\nAWS.\n" + "Python SQL analysis. " * 150
    )
    tips = build_tips(analyze(resume, "Need Python and SQL."))
    assert any(t["title"] == "Strong match" for t in tips)


def test_sample_pair_produces_reported_score():
    import os

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "samples", "sample_resume.txt")) as f:
        resume = f.read()
    with open(os.path.join(here, "samples", "sample_job_description.txt")) as f:
        jd = f.read()
    result = analyze(resume, jd)
    # Honest regression check against the README example output
    assert result["score"] == 63
    assert round(result["coverage"], 2) == 0.57


def test_alias_spellings_count_under_canonical_skill():
    # Golang, k8s, NodeJS and PowerBI used to score zero.
    assert find_skills("Golang developer") == ["go"]
    assert find_skills("k8s") == ["kubernetes"]
    assert find_skills("NodeJS") == ["node.js"]
    assert "power bi" in find_skills("PowerBI dashboards")
    # The spaced and hyphen forms still match.
    assert find_skills("Power BI and power-bi") == ["power bi"]


def test_alias_and_canonical_together_count_once():
    assert find_skills("go golang") == ["go"]
    assert find_skills("Kubernetes (k8s)") == ["kubernetes"]
    assert find_skills("Node.js / NodeJS") == ["node.js"]
    assert find_skills("Power BI, PowerBI") == ["power bi"]
