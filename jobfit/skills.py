"""Deterministic skill extraction from free text.

A small, hand-curated taxonomy maps a canonical skill name to the spellings that
appear in resumes and job ads. Matching is regex-based with token boundaries that
understand characters such as ``+``, ``#`` and ``.`` (so ``C++``, ``C#`` and
``Node.js`` work). Nothing here calls a model; the LLM layer may *add* skills, but
only ones that literally occur in the text (see :mod:`jobfit.llm`).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Skill:
    name: str
    category: str
    aliases: tuple[str, ...]
    case_sensitive: bool = False


def _s(name: str, category: str, *aliases: str, cs: bool = False) -> Skill:
    return Skill(name, category, (name, *aliases), cs)


TAXONOMY: tuple[Skill, ...] = (
    # Languages
    _s("Python", "language"),
    _s("JavaScript", "language", "js", "ecmascript"),
    _s("TypeScript", "language", "ts"),
    _s("Java", "language"),
    _s("Kotlin", "language"),
    _s("Swift", "language"),
    _s("Go", "language", "golang", cs=True),
    _s("Rust", "language"),
    _s("C++", "language", "cpp"),
    _s("C#", "language", "csharp"),
    _s("Ruby", "language"),
    _s("PHP", "language"),
    _s("Scala", "language"),
    _s("R", "language", cs=True),
    _s("SQL", "language"),
    _s("Bash", "language", "shell scripting"),
    # Frontend
    _s("React", "frontend", "react.js", "reactjs"),
    _s("Next.js", "frontend", "nextjs"),
    _s("Vue", "frontend", "vue.js", "vuejs"),
    _s("Angular", "frontend"),
    _s("Svelte", "frontend"),
    _s("HTML", "frontend", "html5"),
    _s("CSS", "frontend", "css3"),
    _s("Tailwind CSS", "frontend", "tailwind", "tailwindcss"),
    _s("Redux", "frontend"),
    _s("React Native", "frontend"),
    _s("Flutter", "frontend"),
    # Backend
    _s("Node.js", "backend", "nodejs", "node"),
    _s("Express", "backend", "express.js", "expressjs"),
    _s("Django", "backend"),
    _s("Flask", "backend"),
    _s("FastAPI", "backend"),
    _s("Spring Boot", "backend", "spring"),
    _s("Ruby on Rails", "backend", "rails"),
    _s(".NET", "backend", "dotnet", "asp.net"),
    _s("GraphQL", "backend"),
    _s("REST APIs", "backend", "restful", "rest api", "rest apis"),
    _s("gRPC", "backend"),
    _s("Microservices", "backend", "microservice"),
    _s("Kafka", "backend", "apache kafka"),
    _s("RabbitMQ", "backend"),
    # Data and ML
    _s("Machine Learning", "data", "ml"),
    _s("Deep Learning", "data"),
    _s("NLP", "data", "natural language processing"),
    _s("Computer Vision", "data"),
    _s("LLMs", "data", "llm", "large language models", "large language model"),
    _s("RAG", "data", "retrieval-augmented generation", "retrieval augmented generation", cs=True),
    _s("PyTorch", "data"),
    _s("TensorFlow", "data"),
    _s("scikit-learn", "data", "sklearn"),
    _s("Pandas", "data"),
    _s("NumPy", "data"),
    _s("Spark", "data", "pyspark", "apache spark"),
    _s("Airflow", "data", "apache airflow"),
    _s("dbt", "data"),
    _s("Data Analysis", "data", "data analytics"),
    _s("Data Engineering", "data", "data pipelines", "etl"),
    _s("Statistics", "data", "statistical"),
    _s("Tableau", "data"),
    _s("Power BI", "data", "powerbi"),
    _s("Excel", "data"),
    _s("A/B Testing", "data", "ab testing", "a/b tests", "experimentation"),
    # Cloud and DevOps
    _s("AWS", "devops", "amazon web services"),
    _s("GCP", "devops", "google cloud", "google cloud platform"),
    _s("Azure", "devops"),
    _s("Docker", "devops"),
    _s("Kubernetes", "devops", "k8s"),
    _s("Terraform", "devops"),
    _s("CI/CD", "devops", "ci", "continuous integration"),
    _s("GitHub Actions", "devops"),
    _s("Linux", "devops"),
    _s("Git", "devops"),
    _s("Observability", "devops", "monitoring", "prometheus", "grafana"),
    _s("Security", "devops", "application security", "appsec"),
    # Databases
    _s("PostgreSQL", "database", "postgres"),
    _s("MySQL", "database"),
    _s("MongoDB", "database", "mongo"),
    _s("Redis", "database"),
    _s("Elasticsearch", "database", "opensearch"),
    _s("Snowflake", "database"),
    _s("BigQuery", "database"),
    _s("DynamoDB", "database"),
    # Design
    _s("Figma", "design"),
    _s("UX Research", "design", "user research", "usability testing"),
    _s("UI Design", "design", "ui/ux", "ux/ui", "interface design"),
    _s("Product Design", "design"),
    _s("Design Systems", "design", "design system"),
    _s("Prototyping", "design"),
    _s("Accessibility", "design", "a11y", "wcag"),
    # Product and business
    _s("Product Management", "product", "product manager", "product strategy"),
    _s("Roadmapping", "product", "roadmap", "roadmaps"),
    _s("Agile", "product", "scrum", "kanban"),
    _s("Stakeholder Management", "product", "stakeholders", "stakeholder"),
    _s("Jira", "product"),
    _s("SEO", "marketing", "search engine optimization"),
    _s("Content Marketing", "marketing", "content strategy", "copywriting"),
    _s("Technical Writing", "marketing", "technical writer"),
    _s("Developer Relations", "marketing", "devrel", "developer advocacy"),
    _s("Growth Marketing", "marketing", "growth marketer", "performance marketing"),
    _s("Social Media", "marketing"),
    _s("Sales", "sales", "b2b sales", "account executive"),
    _s("Business Development", "sales", "partnerships"),
    _s("CRM", "sales", "salesforce", "hubspot"),
    _s("Customer Success", "sales", "customer support", "account management"),
    _s("Recruiting", "people", "talent acquisition", "sourcing"),
    _s("HR Operations", "people", "people operations", "hr"),
    # Collaboration
    _s("Leadership", "soft", "team lead", "mentoring", "mentored"),
    _s("Communication", "soft"),
)

# Domain buckets, used to pick a job board category and to describe the profile.
DOMAINS: dict[str, tuple[str, ...]] = {
    "Software Engineering": ("language", "frontend", "backend", "database"),
    "Data & ML": ("data",),
    "DevOps & Infrastructure": ("devops",),
    "Design": ("design",),
    "Product Management": ("product",),
    "Marketing": ("marketing",),
    "Sales": ("sales",),
    "Recruiting & HR": ("people",),
}

_BOUNDARY_LEFT = r"(?<![A-Za-z0-9+#])"
_BOUNDARY_RIGHT = r"(?![A-Za-z0-9+#]|\.[A-Za-z0-9])"


@lru_cache(maxsize=1)
def _compiled() -> tuple[tuple[Skill, re.Pattern[str]], ...]:
    out = []
    for skill in TAXONOMY:
        alts = "|".join(re.escape(a) for a in sorted(skill.aliases, key=len, reverse=True))
        flags = 0 if skill.case_sensitive else re.IGNORECASE
        if skill.case_sensitive:
            # Case-sensitive single letters / short words: avoid "R&D", "Go-to-market".
            pattern = re.compile(rf"{_BOUNDARY_LEFT}(?:{alts})(?![A-Za-z0-9+#&\-]|\.[A-Za-z0-9])", flags)
        else:
            pattern = re.compile(rf"{_BOUNDARY_LEFT}(?:{alts}){_BOUNDARY_RIGHT}", flags)
        out.append((skill, pattern))
    return tuple(out)


def skill_by_name(name: str) -> Skill | None:
    lowered = name.lower()
    for skill in TAXONOMY:
        if skill.name.lower() == lowered:
            return skill
    return None


def extract_skills(text: str) -> dict[str, int]:
    """Return ``{canonical skill: occurrence count}`` for every taxonomy skill in ``text``."""
    if not text:
        return {}
    counts: dict[str, int] = {}
    for skill, pattern in _compiled():
        n = len(pattern.findall(text))
        if n:
            counts[skill.name] = n
    return counts


def classify_domain(skills: dict[str, int] | list[str]) -> tuple[str, dict[str, int]]:
    """Pick the dominant domain from extracted skills. Returns (domain, per-domain counts)."""
    weights = skills if isinstance(skills, dict) else {s: 1 for s in skills}
    by_category: Counter[str] = Counter()
    for name, count in weights.items():
        skill = skill_by_name(name)
        if skill:
            by_category[skill.category] += count
    totals = {domain: sum(by_category[c] for c in cats) for domain, cats in DOMAINS.items()}
    best = max(totals.items(), key=lambda kv: kv[1])
    if best[1] == 0:
        return "Software Engineering", totals
    return best[0], totals
