import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from canvasapi import Canvas
from canvasapi.exceptions import CanvasException
from bs4 import BeautifulSoup
import html2text

try:
    from markitdown import MarkItDown
    HAS_MARKITDOWN = True
except ImportError:
    HAS_MARKITDOWN = False


# --- OQRA v3.0 Deterministic Pattern Definitions ---
GENERIC_LINK_TEXT = {
    "click here", "here", "link", "this link", "read more",
    "more", "learn more", "website", "url", "page", "view", "download"
}
NON_MEASURABLE_VERBS = [
    "understand", "know", "learn", "realize", "appreciate", "be aware of"
]
FILENAME_ALT_RE = re.compile(
    r"(\.(png|jpe?g|gif|webp|svg|bmp|tiff?)$|^img[_-]?\d+|^screenshot)", re.IGNORECASE
)
CANVAS_FILE_ID_RE = re.compile(r"/files/(\d+)")
COURSE_ID_IN_URL_RE = re.compile(r"/courses/(\d+)")
SYLLABUS_EXTS = {".pdf", ".docx", ".doc"}


def parse_course_id(raw_input: str) -> int:
    """Accept either a plain Course ID (1849203) or a full Canvas course URL."""
    cleaned = raw_input.strip()
    if cleaned.isdigit():
        return int(cleaned)
    match = COURSE_ID_IN_URL_RE.search(cleaned)
    if match:
        return int(match.group(1))
    raise ValueError(f"Could not find a valid Course ID in: '{raw_input}'")


def new_audit_state(canvas_domain: str) -> dict:
    return {
        "canvas_domain": canvas_domain.lower(),
        "home_default_view": "unknown",
        "weighted_gradebook": None,
        "assignment_groups_summary": [],
        "start_here_anchors": [],
        "total_modules": 0,
        "published_modules": 0,
        "unpublished_items": [],
        "modules_with_overview": 0,
        "modules_missing_overview": [],
        "non_measurable_outcome_flags": [],
        "graded_assignments": 0,
        "graded_with_rubric": 0,
        "graded_missing_rubric": [],
        "submission_types": Counter(),
        "quizzes_count": 0,
        "practice_or_multi_attempt_quizzes": 0,
        "announcements_count": 0,
        "lti_tools": [],
        "late_policy_mentioned": False,
        "netiquette_mentioned": False,
        "privacy_policy_mentioned": False,
        "vpat_accessibility_mentioned": False,
        "rsi_turnaround_mentioned": False,
        "support_cues": {
            "tech_support": False,
            "accessibility_services": False,
            "academic_support": False,
            "student_services": False,
        },
        "total_links": 0,
        "bad_links": [],            # (location, reason, sample)
        "underline_violations": [], # (location, snippet)
        "heading_issues": [],       # (location, issue)
        "table_issues": [],         # (location, issue)
        "scanned_pdf_warnings": [], # (filename, size_kb, chars)
        "total_images": 0,
        "accessible_images": 0,
        "decorative_images": 0,
        "image_violations": [],     # (location, reason)
        "media_embeds": [],         # (location, kind, title, src, domain)
        "external_domains": Counter(),
        "gold_cues": {
            "intro_or_qa_forums": [],
            "feedback_surveys": [],
            "reflection_or_case_items": [],
        },
        "extracted_syllabi": [],    # (filename, char_count, searchable_status)
    }


def scan_text_cues(lower_text: str, state: dict) -> None:
    """Scan plain text (HTML or converted syllabus) for key OQRA v3.0 policy & support cues."""
    if any(k in lower_text for k in ("late work", "late submission", "late policy", "late penalty", "late assignments")):
        state["late_policy_mentioned"] = True
    if any(k in lower_text for k in ("netiquette", "communication guidelines", "community guidelines", "respectful communication")):
        state["netiquette_mentioned"] = True
    if any(k in lower_text for k in ("privacy policy", "data privacy", "ferpa")):
        state["privacy_policy_mentioned"] = True
    if any(k in lower_text for k in ("vpat", "accessibility statement", "vendor accessibility")):
        state["vpat_accessibility_mentioned"] = True
    if re.search(r"\b(24|48|72)\s*hours?\b|\bwithin\s+(one|1|two|2|a)\s+(week|business\s+days?)\b", lower_text):
        state["rsi_turnaround_mentioned"] = True
    if any(k in lower_text for k in ("help desk", "helpdesk", "it support", "technical support")):
        state["support_cues"]["tech_support"] = True
    if any(k in lower_text for k in ("student accessibility services", "disability", "accommodations")):
        state["support_cues"]["accessibility_services"] = True
    if any(k in lower_text for k in ("library", "writing studio", "writing center", "tutoring", "academic success")):
        state["support_cues"]["academic_support"] = True
    if any(k in lower_text for k in ("counseling", "advising", "financial aid", "veteran", "student services")):
        state["support_cues"]["student_services"] = True


def audit_html_fragment(raw_html: str, location: str, state: dict, check_outcomes: bool = False) -> None:
    """Audit raw Canvas HTML against deterministic OQRA v3.0 criteria before Markdown conversion."""
    if not raw_html or not raw_html.strip():
        return

    soup = BeautifulSoup(raw_html, "html.parser")
    plain_text = soup.get_text(" ", strip=True)
    scan_text_cues(plain_text.lower(), state)

    # GR-S8.4: Image Accessibility (85% threshold)
    for img in soup.find_all("img"):
        state["total_images"] += 1
        has_alt = img.has_attr("alt")
        alt_val = (img.get("alt") or "").strip()
        is_decorative = (
            img.get("role") == "presentation"
            or img.get("data-decorative") == "true"
            or (has_alt and alt_val == "")
        )
        if is_decorative:
            state["accessible_images"] += 1
            state["decorative_images"] += 1
        elif not has_alt:
            state["image_violations"].append((location, "Missing alt attribute"))
        elif FILENAME_ALT_RE.search(alt_val):
            state["image_violations"].append((location, f'Filename used as alt: "{alt_val[:40]}"'))
        else:
            state["accessible_images"] += 1

    # GR-S8.1: Descriptive Hyperlinks (85% threshold)
    for a in soup.find_all("a", href=True):
        href = a.get("href", "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        state["total_links"] += 1

        parsed = urlparse(href)
        if parsed.netloc and state["canvas_domain"] not in parsed.netloc.lower():
            state["external_domains"][parsed.netloc.lower()] += 1

        link_text = a.get_text(" ", strip=True)
        nested_img = a.find("img")
        if not link_text and nested_img:
            img_alt = (nested_img.get("alt") or "").strip()
            if not img_alt:
                state["bad_links"].append((location, "Icon/image link missing alt text", href[:50]))
            continue

        lt_lower = link_text.lower()
        if lt_lower in GENERIC_LINK_TEXT:
            state["bad_links"].append((location, f'Generic link text ("{link_text}")', href[:50]))
        elif lt_lower.startswith(("http://", "https://", "www.")):
            state["bad_links"].append((location, "Raw URL displayed as link text", link_text[:50]))

    # GR-S8.1 & GR-S8.2: Non-link underlining
    for u_tag in soup.find_all("u"):
        if not u_tag.find_parent("a") and not u_tag.find("a"):
            snippet = u_tag.get_text(" ", strip=True)[:40]
            if snippet:
                state["underline_violations"].append((location, snippet))
    for styled in soup.find_all(style=True):
        if styled.name != "a" and not styled.find_parent("a") and not styled.find("a"):
            if "underline" in styled.get("style", "").lower():
                snippet = styled.get_text(" ", strip=True)[:40]
                if snippet:
                    state["underline_violations"].append((location, snippet))

    # GR-S8.3: Heading hierarchy & unheaded walls of text
    headings = [int(h.name[1]) for h in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])]
    words = len(plain_text.split())
    if words >= 180 and not headings:
        state["heading_issues"].append((location, f"Long content ({words} words) with zero native H1-H6 headings"))
    else:
        for prev, curr in zip(headings, headings[1:]):
            if curr - prev > 1:
                state["heading_issues"].append((location, f"Skipped heading level (H{prev} -> H{curr})"))
                break

    # GR-S8.3: Accessible data tables
    for idx, tbl in enumerate(soup.find_all("table"), start=1):
        problems = []
        if not tbl.find("th"):
            problems.append("no <th> headers")
        if not tbl.find("caption"):
            problems.append("no <caption>")
        merged = tbl.find(lambda tag: tag.name in ("td", "th") and (
            (tag.get("colspan") and str(tag.get("colspan")) != "1")
            or (tag.get("rowspan") and str(tag.get("rowspan")) != "1")
        ))
        if merged:
            problems.append("uses merged cells")
        if problems:
            state["table_issues"].append((location, f"Table #{idx}: {', '.join(problems)}"))

    # GR-S8.5 / GR-S8.6 / GR-S6.3: Embedded multimedia & iframes
    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "unknown")
        title = (iframe.get("title") or "untitled embed").strip()
        domain = urlparse(src).netloc.lower() or "internal/unknown"
        state["media_embeds"].append((location, "iframe", title, src, domain))
        if domain != "internal/unknown" and state["canvas_domain"] not in domain:
            state["external_domains"][domain] += 1

    for media_tag in soup.find_all(["video", "audio"]):
        src = media_tag.get("src") or (media_tag.find("source").get("src") if media_tag.find("source") else "embedded")
        domain = urlparse(src).netloc.lower() or "canvas-hosted"
        state["media_embeds"].append((location, media_tag.name, media_tag.name.title(), src, domain))

    # GR-S2.1 / GR-S2.2: Non-measurable passive verb scanner on likely outcome lists
    if check_outcomes or any(k in location.lower() for k in ("syllabus", "overview", "objective", "outcome")):
        for li in soup.find_all("li"):
            li_text = li.get_text(" ", strip=True)
            li_lower = li_text.lower()
            for verb in NON_MEASURABLE_VERBS:
                if re.search(rf"\b{re.escape(verb)}\b", li_lower):
                    if li_lower.startswith(verb) or any(
                        cue in li_lower for cue in ("will be able to", "students will", "learners will", "to " + verb)
                    ):
                        state["non_measurable_outcome_flags"].append((location, verb, li_text[:90]))
                        break


def html_to_oqra_md(raw_html: str) -> str:
    """Convert Canvas HTML to clean Markdown while preserving alt text and media embed markers."""
    if not raw_html:
        return "_(Empty)_"

    soup = BeautifulSoup(raw_html, "html.parser")

    for img in soup.find_all("img"):
        has_alt = img.has_attr("alt")
        alt = (img.get("alt") or "").strip()
        if img.get("role") == "presentation" or img.get("data-decorative") == "true" or (has_alt and alt == ""):
            tag = "[IMAGE | DECORATIVE]"
        elif not has_alt:
            tag = "[IMAGE | MISSING ALT TEXT]"
        elif FILENAME_ALT_RE.search(alt):
            tag = f'[IMAGE | FILENAME ALT WARNING: "{alt}"]'
        else:
            tag = f'[IMAGE | ALT: "{alt}"]'
        img.replace_with(f"\n{tag}\n")

    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "unknown source")
        title = iframe.get("title", "untitled embed")
        iframe.replace_with(f'\n[EMBEDDED MEDIA | title="{title}" | src="{src}"]\n')

    converter = html2text.HTML2Text()
    converter.body_width = 0
    converter.ignore_links = False
    converter.ignore_images = True
    return converter.handle(str(soup)).strip()


def discover_and_extract_syllabi(
    course, html_sources: list[str], module_file_ids: list[int], state: dict
) -> str:
    """Locate attached PDF/Word syllabus files in Canvas and convert them to Markdown."""
    linked_ids: set[int] = set()
    for html_doc in html_sources:
        if not html_doc:
            continue
        soup = BeautifulSoup(html_doc, "html.parser")
        for a in soup.find_all("a"):
            for attr in ("href", "data-api-endpoint"):
                val = a.get(attr, "")
                m = CANVAS_FILE_ID_RE.search(val)
                if m:
                    linked_ids.add(int(m.group(1)))

    candidate_ids: set[int] = set(module_file_ids) | linked_ids

    # Also search Canvas Files area for "syllabus"
    try:
        for f in course.get_files(search_term="syllabus"):
            candidate_ids.add(f.id)
    except CanvasException:
        pass

    if not candidate_ids:
        return "_(No attached PDF or Word syllabus files detected.)_"

    if not HAS_MARKITDOWN:
        return (
            "_(Attached syllabus file(s) detected, but `markitdown` is not installed. "
            'Run: `pip install "markitdown[pdf,docx]"` to extract them automatically.)_'
        )

    md_converter = MarkItDown()
    extracted_blocks = []

    with tempfile.TemporaryDirectory() as tmp_dir:
        for file_id in sorted(candidate_ids):
            try:
                cfile = course.get_file(file_id)
            except CanvasException:
                continue

            display_name = getattr(cfile, "display_name", f"file_{file_id}")
            ext = Path(display_name).suffix.lower()
            if ext not in SYLLABUS_EXTS:
                continue

            # Keep files explicitly named 'syllabus' or linked from the Syllabus/Front page
            if (
                file_id not in module_file_ids
                and file_id not in linked_ids
                and "syllabus" not in display_name.lower()
            ):
                continue

            local_path = Path(tmp_dir) / f"{file_id}_{Path(display_name).name}"
            print(f"  -> Downloading & converting attached syllabus: {display_name}")
            try:
                cfile.download(str(local_path))
                result = md_converter.convert(str(local_path))
                text = (result.text_content or "").strip()
            except Exception as exc:
                extracted_blocks.append(
                    f"### [Location: Attached Syllabus File: {display_name}]\n_(Conversion failed: {exc})_"
                )
                continue

            size_kb = round(local_path.stat().st_size / 1024, 1)
            char_count = len(text)
            scan_text_cues(text.lower(), state)

            # GR-S8.3: Flag PDFs with almost no extractable text as likely image scans
            searchable_status = "Searchable Text"
            if ext == ".pdf" and char_count < 150 and size_kb > 25:
                searchable_status = "WARNING: Likely Scanned/Image-Only PDF (GR-S8.3)"
                state["scanned_pdf_warnings"].append((display_name, size_kb, char_count))

            state["extracted_syllabi"].append((display_name, char_count, searchable_status))
            extracted_blocks.append(
                f"### [Location: Attached Syllabus File: {display_name}]\n"
                f"- **File Type:** `{ext}` | **Size:** {size_kb} KB | **Text Status:** {searchable_status}\n\n"
                f"{text if text else '_(No extractable text found -- likely an image-only scan.)_'}"
            )

    if not extracted_blocks:
        return "_(No attached PDF or Word syllabus files found.)_"
    return "\n\n---\n\n".join(extracted_blocks)


def build_oqra_precheck_header(course_name: str, course_id: int, state: dict) -> str:
    """Generate top-of-file OQRA v3.0 deterministic pre-check summary aligned with OQRA's 5-step prompt."""
    def pct(passed: int, total: int) -> str:
        return f"{(passed / total) * 100:.1f}% ({passed}/{total})" if total > 0 else "N/A (0 found)"

    def badge(passed: int, total: int, threshold: float = 85.0) -> str:
        if total == 0:
            return "INFO (0 ITEMS)"
        return "MEETS >=85%" if (passed / total) * 100 >= threshold else "BELOW 85% THRESHOLD"

    good_links = state["total_links"] - len(state["bad_links"])
    support_found = sum(1 for v in state["support_cues"].values() if v)
    weighted_label = (
        "Weighted Assignment Groups" if state["weighted_gradebook"]
        else ("Unweighted / Points-Based" if state["weighted_gradebook"] is False else "Unknown")
    )

    lines = [
        f"# OQRA v3.0 Live Canvas Course Bundle: {course_name} (ID: {course_id})",
        "",
        "> **Grounding Notice for OQRA (System Prompt v3.0 Alignment):**",
        "> 1. **Verified Deterministic Counts:** All percentages, counts, and LMS settings below were extracted directly from live Canvas API metadata, raw HTML, and converted syllabus files mapped to the **OQRA Knowledgebase v3.0 (50-Standard Green & Gold Schema)**. Cite these verified counts and `[Location: ...]` tags during **Step 2 (Evidence Gathering)** and **Step 3 (Gap Analysis)**.",
        "> 2. **Explicit Audit Boundaries (Do NOT Assume):** This automated extraction **cannot** verify video caption accuracy/synchronization (`GR-S8.5`), audio background noise/player scaling (`GR-S8.6`), text color contrast (`GR-S8.2`), live HTTP 404 link status (`GR-S8.1`), external publisher/textbook content (`GR-S4.1`/`4.4`), or **Course Worksheet** overrides (mandated institutional outcomes, continuing-education/self-paced exceptions, or low-bandwidth limits). Mark standards **`INSUFFICIENT DATA`** when required evidence falls outside this file.",
        "",
        "## Automated OQRA v3.0 Pre-Check Summary",
        "",
        "| OQRA Standard ID | Rubric & Threshold | Deterministic Pre-Check Finding | Pre-Check Signal |",
        "| :--- | :--- | :--- | :--- |",
        f"| **GR-S1.1** Getting Started | Green (3pts) · Min 1 | Home View: `{state['home_default_view']}` · Orientation Anchors: {len(state['start_here_anchors'])} · Announcements: {state['announcements_count']} | {'FLAG: Plain Modules Home' if state['home_default_view'] == 'modules' and not state['start_here_anchors'] else 'VERIFY QUALITATIVELY'} |",
        f"| **GR-S1.3** Comm. Guidelines | Green (2pts) · Min 1 | Netiquette / Communication Guideline Keywords Detected: {'Yes' if state['netiquette_mentioned'] else 'No'} | {'CUE FOUND' if state['netiquette_mentioned'] else 'CHECK CAREFULLY'} |",
        f"| **GR-S2.1 / S2.2** Outcomes *(CRITICAL)* | Green (3pts ea) · 85% / 100% | Modules w/ Overview/Objectives Page: {state['modules_with_overview']}/{state['total_modules']} · Passive Verb Flags: {len(state['non_measurable_outcome_flags'])} | {'REVIEW FLAGS' if state['non_measurable_outcome_flags'] or (state['total_modules'] and state['modules_with_overview'] < state['total_modules']) else 'CLEAN SCAN'} |",
        f"| **GR-S3.2** Grading Policy | Green (3pts) · 100% | Gradebook Mode: `{weighted_label}` · Late Policy Cue: {'Yes' if state['late_policy_mentioned'] else 'No'} · Syllabi Extracted: {len(state['extracted_syllabi'])} | {'CROSS-CHECK WEIGHTS' if state['late_policy_mentioned'] else 'VERIFY LATE POLICY'} |",
        f"| **GR-S3.3** Evaluation Criteria | Green (3pts) · 85% | Graded Assignments w/ Native Canvas Rubric: {pct(state['graded_with_rubric'], state['graded_assignments'])} | {badge(state['graded_with_rubric'], state['graded_assignments'])} |",
        f"| **GR-S3.4** Assessment Variety | Green (2pts) · 100% (3 parts) | Distinct Submission Types: {len(state['submission_types'])} (`{', '.join(state['submission_types'].keys()) or 'none'}`) | {'MULTIPLE TYPES' if len(state['submission_types']) >= 2 else 'LOW VARIETY FLAG'} |",
        f"| **GR-S3.5** Progress & Feedback | Green (2pts) · 85% | Classic Quizzes: {state['quizzes_count']} (Practice/Multi-Attempt: {state['practice_or_multi_attempt_quizzes']}) | VERIFY TIMING/FEEDBACK |",
        f"| **GR-S4.5 / S6.3** Variety | Green (2pts / 1pt) | Media Embeds: {len(state['media_embeds'])} · Installed LTI Tools: {len(state['lti_tools'])} · External Domains: {len(state['external_domains'])} | {'MULTI-MODAL' if (len(state['media_embeds']) + len(state['lti_tools'])) >= 2 else 'TEXT-HEAVY RISK'} |",
        f"| **GR-S5.3** Instructor RSI Plan | Green (3pts) · Min 1 | Response/Grading Turnaround Time Cues Detected: {'Yes' if state['rsi_turnaround_mentioned'] else 'No'} · Announcements: {state['announcements_count']} | {'CUE FOUND' if state['rsi_turnaround_mentioned'] else 'CHECK TURNAROUNDS'} |",
        f"| **GR-S6.4 / S8.7** Privacy & VPAT | Green (1pt ea) · 100% Tools | LTI Tools: {len(state['lti_tools'])} · Ext. Domains: {len(state['external_domains'])} · Privacy Cue: {'Yes' if state['privacy_policy_mentioned'] else 'No'} · VPAT/Acc. Cue: {'Yes' if state['vpat_accessibility_mentioned'] else 'No'} | {'CHECK TOOL COVERAGE' if (state['lti_tools'] or state['external_domains']) and (not state['privacy_policy_mentioned'] or not state['vpat_accessibility_mentioned']) else 'VERIFY 100% LIST'} |",
        f"| **GR-S7.1–S7.4** Learner Support | Green (3/3/3/1pts) · Min 1 ea | Support Categories Detected: {support_found}/4 (Tech: {'Y' if state['support_cues']['tech_support'] else 'N'}, Acc: {'Y' if state['support_cues']['accessibility_services'] else 'N'}, Acad: {'Y' if state['support_cues']['academic_support'] else 'N'}, Student: {'Y' if state['support_cues']['student_services'] else 'N'}) | {'ALL 4 CUES FOUND' if support_found == 4 else 'CHECK MISSING SUPPORT'} |",
        f"| **GR-S8.1** Navigation Links | Green (3pts) · 85% | Descriptive Hyperlinks: {pct(good_links, state['total_links'])} | {badge(good_links, state['total_links'])} |",
        f"| **GR-S8.2** Readability | Green (3pts) · 85% | Non-Link Underlined Text Instances: {len(state['underline_violations'])} | {'FLAGGED' if state['underline_violations'] else 'CLEAN SCAN'} |",
        f"| **GR-S8.3** Text Accessibility | Green (3pts) · 85% | Heading Issues: {len(state['heading_issues'])} · Table Issues: {len(state['table_issues'])} · Scanned PDF Warnings: {len(state['scanned_pdf_warnings'])} | {'ISSUES FOUND' if (state['heading_issues'] or state['table_issues'] or state['scanned_pdf_warnings']) else 'CLEAN SCAN'} |",
        f"| **GR-S8.4** Image Accessibility | Green (3pts) · 85% | Accessible Images: {pct(state['accessible_images'], state['total_images'])} (Decorative: {state['decorative_images']}) | {badge(state['accessible_images'], state['total_images'])} |",
        f"| **GR-S8.5 / S8.6** Video/Audio | Green (3pts ea) · 85% | Embedded Video/Audio/Media Items Detected: {len(state['media_embeds'])} | {'INSUFFICIENT DATA (CAPTIONS/CONTROLS)' if state['media_embeds'] else 'NONE DETECTED'} |",
        f"| **Gold Cues** (`GO-S4.6`, `S5.5`–`5.8`, `S7.5`) | Gold (2pts ea) | Intro/Q&A Forums: {len(state['gold_cues']['intro_or_qa_forums'])} · Feedback Surveys: {len(state['gold_cues']['feedback_surveys'])} · Reflection/Case Items: {len(state['gold_cues']['reflection_or_case_items'])} | QUALITATIVE REVIEW |",
        "",
    ]

    # Compact, actionable exception lists with exact Locations for OQRA Step 2 citations
    details = []
    if state["extracted_syllabi"]:
        details.append("**Attached Syllabi Converted:** " + "; ".join(
            f"`{name}` ({chars:,} chars -- {status})" for name, chars, status in state["extracted_syllabi"]
        ))
    if state["modules_missing_overview"]:
        details.append(
            f"**GR-S2.2/S2.3 Modules Without an Obvious Overview/Objectives Item ({len(state['modules_missing_overview'])}):** "
            + ", ".join(state["modules_missing_overview"][:10])
        )
    if state["unpublished_items"]:
        sample = ", ".join(state["unpublished_items"][:10])
        extra = f" (+{len(state['unpublished_items']) - 10} more)" if len(state["unpublished_items"]) > 10 else ""
        details.append(f"**Unpublished Course Items ({len(state['unpublished_items'])}):** {sample}{extra}")
    if state["non_measurable_outcome_flags"]:
        items = "; ".join(f'[{loc}] (`{verb}`: "{txt}")' for loc, verb, txt in state["non_measurable_outcome_flags"][:8])
        details.append(f"**GR-S2.1/S2.2 Passive Verb Flags:** {items}")
    if state["graded_missing_rubric"]:
        sample = ", ".join(state["graded_missing_rubric"][:10])
        extra = f" (+{len(state['graded_missing_rubric']) - 10} more)" if len(state["graded_missing_rubric"]) > 10 else ""
        details.append(
            f"**GR-S3.3 Graded Assignments Without Native Canvas Rubric ({len(state['graded_missing_rubric'])}):** "
            f"{sample}{extra} *(Check assignment prompt text for inline criteria before marking NOT MET.)*"
        )
    if state["lti_tools"]:
        details.append("**GR-S6.1–S6.4 / GR-S8.7 Installed Canvas LTI Tools:** " + ", ".join(state["lti_tools"][:15]))
    if state["external_domains"]:
        top_doms = ", ".join(f"`{d}` ({c})" for d, c in state["external_domains"].most_common(12))
        details.append(f"**GR-S6.4 / GR-S8.7 External Domains Linked/Embedded:** {top_doms}")
    if state["bad_links"]:
        sample = "; ".join(f"[{loc}] {reason}" for loc, reason, _ in state["bad_links"][:10])
        extra = f" (+{len(state['bad_links']) - 10} more)" if len(state["bad_links"]) > 10 else ""
        details.append(f"**GR-S8.1 Hyperlink Flags ({len(state['bad_links'])}):** {sample}{extra}")
    if state["underline_violations"]:
        sample = "; ".join(f'[{loc}] "{txt}"' for loc, txt in state["underline_violations"][:8])
        details.append(f"**GR-S8.2 Non-Link Underline Flags ({len(state['underline_violations'])}):** {sample}")
    if state["heading_issues"] or state["table_issues"] or state["scanned_pdf_warnings"]:
        combined = [f"[{loc}] {iss}" for loc, iss in (state["heading_issues"] + state["table_issues"])[:10]]
        combined += [f"[Attached PDF: {fn}] {kb} KB, {ch} chars -- likely scan" for fn, kb, ch in state["scanned_pdf_warnings"]]
        details.append("**GR-S8.3 Text/Table/PDF Flags:** " + "; ".join(combined))
    if state["image_violations"]:
        sample = "; ".join(f"[{loc}] {reason}" for loc, reason in state["image_violations"][:10])
        extra = f" (+{len(state['image_violations']) - 10} more)" if len(state["image_violations"]) > 10 else ""
        details.append(f"**GR-S8.4 Image Accessibility Flags ({len(state['image_violations'])}):** {sample}{extra}")
    if state["media_embeds"]:
        sample = "; ".join(f"[{loc}] `{dom}` ({title})" for loc, _, title, _, dom in state["media_embeds"][:10])
        extra = f" (+{len(state['media_embeds']) - 10} more)" if len(state["media_embeds"]) > 10 else ""
        details.append(f"**GR-S8.5 / GR-S8.6 Embedded Media Inventory ({len(state['media_embeds'])}):** {sample}{extra}")

    if details:
        lines.append("### Pre-Check Flagged Items & Evidence Inventory")
        lines.extend(f"- {d}" for d in details)

    return "\n".join(lines)


def export_course_via_api(course_id: int) -> None:
    load_dotenv()

    api_url = os.getenv("CANVAS_URL", "").strip().rstrip("/")
    api_key = os.getenv("CANVAS_TOKEN", "").strip()

    if not api_url or not api_key:
        print("ERROR: Could not find CANVAS_URL or CANVAS_TOKEN.")
        print("Check that your .env file sits in the same folder as this script.")
        sys.exit(1)

    canvas_domain = urlparse(api_url).netloc or api_url
    state = new_audit_state(canvas_domain)

    print(f"\nConnecting to {api_url} for Course ID {course_id}...")
    canvas = Canvas(api_url, api_key)

    try:
        course = canvas.get_course(course_id, include=["syllabus_body"])
    except CanvasException as exc:
        print(f"ERROR: Could not access Course {course_id}. Details: {exc}")
        print("Check that your Course ID is correct and your Canvas token has not expired.")
        sys.exit(1)

    state["home_default_view"] = getattr(course, "default_view", "unknown")
    state["weighted_gradebook"] = getattr(course, "apply_assignment_group_weights", None)
    sections = []

    # 1. LMS-Level Settings Snapshot (reduces INSUFFICIENT DATA verdicts in OQRA v3.0)
    print("1/9 Extracting LMS-level settings (navigation, gradebook weights, LTI tools)...")
    lms_lines = [
        "## [Location: LMS-Level Settings Snapshot]",
        f"- **Course Name:** {course.name} (ID: {course_id})",
        f"- **Default Home Page View:** `{state['home_default_view']}`",
        f"- **Gradebook Weighting Mode:** `{'Weighted Assignment Groups' if state['weighted_gradebook'] else 'Points-Based / Unweighted'}`",
    ]
    try:
        tabs = [t.label for t in course.get_tabs() if not getattr(t, "hidden", False)]
        lms_lines.append(f"- **Visible Course Navigation Tabs:** {', '.join(tabs)}")
    except CanvasException:
        lms_lines.append("- **Visible Course Navigation Tabs:** _(Unavailable for this role)_")

    # Gradebook Assignment Groups & Weights (for GR-S3.2 consistency cross-check)
    try:
        groups = list(course.get_assignment_groups(include=["assignments"]))
        if groups:
            lms_lines.append("- **Canvas Gradebook Assignment Groups (GR-S3.2 Cross-Check):**")
            for grp in groups:
                g_weight = getattr(grp, "group_weight", 0)
                g_items = getattr(grp, "assignments", []) or []
                pts_sum = sum(float(i.get("points_possible") or 0) for i in g_items if isinstance(i, dict))
                lms_lines.append(f"  - {grp.name}: Weight = {g_weight}% | Items = {len(g_items)} | Total Points = {pts_sum:g}")
    except CanvasException:
        lms_lines.append("- **Canvas Gradebook Assignment Groups:** _(Unavailable for this role)_")

    # Installed External LTI Tools (for GR-S6.1-6.4 & GR-S8.7)
    try:
        tools = list(course.get_external_tools())
        for t in tools:
            t_name = getattr(t, "name", "Unnamed Tool")
            t_url = getattr(t, "url", "") or getattr(t, "domain", "")
            state["lti_tools"].append(f"{t_name} ({t_url})" if t_url else t_name)
        lms_lines.append(
            "- **Installed Course LTI Tools:** " + (", ".join(state["lti_tools"]) if state["lti_tools"] else "None at course level")
        )
    except CanvasException:
        lms_lines.append("- **Installed Course LTI Tools:** _(Unavailable for this role)_")

    sections.append("\n".join(lms_lines))

    # 2. Course Home / Front Page (GR-S1.1)
    print("2/9 Checking course Home / Front Page...")
    front_body = ""
    try:
        front = course.show_front_page()
        front_body = getattr(front, "body", "") or ""
        loc = f"Home / Front Page: {front.title}"
        audit_html_fragment(front_body, loc, state)
        if any(k in (front.title + " " + front_body).lower() for k in ("start here", "read me first", "get started", "course overview")):
            state["start_here_anchors"].append(loc)
        sections.append(f"## [Location: {loc}]\n\n{html_to_oqra_md(front_body)}")
    except CanvasException:
        sections.append(
            f"## [Location: Course Home Page]\n_(No custom Front Page set; default view is `{state['home_default_view']}`.)_"
        )

    # 3. Module Hierarchy (also builds Module-to-Page/Assignment location breadcrumbs)
    print("3/9 Extracting module hierarchy and building location breadcrumbs...")
    mod_lines = ["## [Location: Course Modules Overview]"]
    module_syllabus_file_ids = []
    page_to_module: dict[str, str] = {}
    assign_to_module: dict[int, str] = {}

    try:
        for mod in course.get_modules():
            state["total_modules"] += 1
            published = getattr(mod, "published", False)
            if published:
                state["published_modules"] += 1
            else:
                state["unpublished_items"].append(f"Module: {mod.name}")
            status = "Published" if published else "Unpublished"
            mod_lines.append(f"### Module: {mod.name} *(Status: {status})*")

            mod_lower = mod.name.lower()
            is_orientation = any(k in mod_lower for k in ("start here", "orientation", "getting started", "read me first", "welcome"))
            if is_orientation:
                state["start_here_anchors"].append(f"Module: {mod.name}")

            has_overview = False
            for item in mod.get_module_items():
                i_pub = getattr(item, "published", False)
                i_status = "Published" if i_pub else "Unpublished"
                if not i_pub:
                    state["unpublished_items"].append(f"{mod.name} > {item.type}: {item.title}")
                mod_lines.append(f"- [{item.type}] {item.title} *({i_status})*")

                if item.type == "Page" and getattr(item, "page_url", None):
                    page_to_module[item.page_url] = mod.name
                elif item.type == "Assignment" and getattr(item, "content_id", None):
                    assign_to_module[int(item.content_id)] = mod.name

                t_lower = item.title.lower()
                if any(k in t_lower for k in ("overview", "objective", "outcome", "introduction", "start here")):
                    has_overview = True
                if any(k in t_lower for k in ("feedback", "mid-course", "midterm survey", "course survey", "evaluation")):
                    state["gold_cues"]["feedback_surveys"].append(f"{mod.name} > {item.title}")
                if any(k in t_lower for k in ("reflect", "case study", "scenario", "problem-based", "simulation")):
                    state["gold_cues"]["reflection_or_case_items"].append(f"{mod.name} > {item.title}")
                if item.type == "File" and "syllabus" in t_lower and getattr(item, "content_id", None):
                    module_syllabus_file_ids.append(int(item.content_id))

            if has_overview or is_orientation:
                state["modules_with_overview"] += 1
            else:
                state["modules_missing_overview"].append(mod.name)
    except CanvasException:
        mod_lines.append("_(Modules unavailable or disabled)_")

    # 4. Syllabus HTML + Attached PDF/Word Syllabi
    print("4/9 Extracting syllabus and attached PDF/Word syllabus files...")
    syllabus_html = getattr(course, "syllabus_body", "") or ""
    audit_html_fragment(syllabus_html, "Syllabus Page", state, check_outcomes=True)
    sections.append("## [Location: Canvas Syllabus Page]\n\n" + html_to_oqra_md(syllabus_html))

    attached_syllabi_md = discover_and_extract_syllabi(
        course, [syllabus_html, front_body], module_syllabus_file_ids, state
    )
    sections.append("## Attached Syllabus Documents (Auto-Extracted via MarkItDown)\n\n" + attached_syllabi_md)
    sections.append("\n".join(mod_lines))

    # 5. Course Announcements (for GR-S1.1, GR-S5.3, GO-S5.7)
    print("5/9 Extracting course announcements...")
    ann_lines = ["## [Location: Course Announcements]"]
    try:
        announcements = list(course.get_discussion_topics(only_announcements=True))
        state["announcements_count"] = len(announcements)
        if announcements:
            for ann in announcements[:15]:
                a_title = getattr(ann, "title", "Untitled Announcement")
                a_msg = getattr(ann, "message", "") or ""
                audit_html_fragment(a_msg, f"Announcement: {a_title}", state)
                ann_lines.append(f"### [Location: Announcement: {a_title}]\n\n{html_to_oqra_md(a_msg)}")
        else:
            ann_lines.append("_(No announcements posted in this course shell.)_")
    except CanvasException:
        ann_lines.append("_(Announcements unavailable for this role.)_")
    sections.append("\n\n".join(ann_lines))

    # 6. Course Pages (with Module Breadcrumbs)
    print("6/9 Extracting and auditing course pages...")
    page_lines = ["## Course Pages"]
    try:
        for page_stub in course.get_pages():
            page = course.get_page(page_stub.url)
            p_pub = getattr(page, "published", False)
            p_status = "Published" if p_pub else "Unpublished"
            mod_name = page_to_module.get(page_stub.url, "Unassigned Module")
            loc = f"{mod_name} > Page: {page.title}"
            if not p_pub:
                state["unpublished_items"].append(loc)
            raw_body = getattr(page, "body", "") or ""
            audit_html_fragment(raw_body, loc, state)
            page_lines.append(f"### [Location: {loc}] *({p_status})*\n\n{html_to_oqra_md(raw_body)}")
    except CanvasException:
        page_lines.append("_(Pages unavailable or disabled)_")
    sections.append("\n\n".join(page_lines))

    # 7. Assignments & Attached Rubrics (with Module Breadcrumbs)
    print("7/9 Extracting and auditing assignments & rubrics...")
    assign_lines = ["## Assignments & Rubrics"]
    try:
        for a in course.get_assignments():
            pts = getattr(a, "points_possible", None)
            sub_types = getattr(a, "submission_types", []) or []
            for st in sub_types:
                state["submission_types"][st] += 1

            mod_name = assign_to_module.get(a.id, "Unassigned Module")
            loc = f"{mod_name} > Assignment: {a.name}"
            is_graded = (pts is not None and float(pts) > 0) and ("not_graded" not in sub_types)
            has_rubric = bool(getattr(a, "rubric", None))
            if is_graded:
                state["graded_assignments"] += 1
                if has_rubric:
                    state["graded_with_rubric"] += 1
                else:
                    state["graded_missing_rubric"].append(loc)

            desc_html = getattr(a, "description", "") or ""
            audit_html_fragment(desc_html, loc, state)

            if any(k in a.name.lower() for k in ("reflect", "case study", "scenario", "portfolio", "debate")):
                state["gold_cues"]["reflection_or_case_items"].append(loc)

            block = [
                f"### [Location: {loc}]",
                f"- **Points:** {pts if pts is not None else 'N/A'} | **Submission Types:** {', '.join(sub_types) or 'none'} | **Published:** {getattr(a, 'published', False)} | **Canvas Rubric Attached:** {'Yes' if has_rubric else 'No'}",
                html_to_oqra_md(desc_html),
            ]
            if has_rubric:
                block.append("**Attached Canvas Rubric Criteria:**")
                for crit in a.rubric:
                    block.append(f"- {crit.get('description', '')} ({crit.get('points', '?')} pts)")
            assign_lines.append("\n".join(block))
    except CanvasException:
        assign_lines.append("_(Assignments unavailable)_")
    sections.append("\n\n".join(assign_lines))

    # 8. Classic Quiz Settings Summary (for GR-S3.4, GR-S3.5, GR-S3.6)
    print("8/9 Extracting quiz settings...")
    quiz_lines = ["## [Location: Classic Quizzes Settings Summary]"]
    try:
        quizzes = list(course.get_quizzes())
        state["quizzes_count"] = len(quizzes)
        if quizzes:
            for q in quizzes:
                q_type = getattr(q, "quiz_type", "unknown")
                attempts = getattr(q, "allowed_attempts", 1)
                if q_type == "practice_quiz" or (attempts is not None and attempts != 1):
                    state["practice_or_multi_attempt_quizzes"] += 1
                q_desc = getattr(q, "description", "") or ""
                loc = f"Quiz: {q.title}"
                audit_html_fragment(q_desc, loc, state)
                quiz_lines.append(
                    f"### [Location: {loc}]\n"
                    f"- **Type:** `{q_type}` | **Points:** {getattr(q, 'points_possible', 'N/A')} | "
                    f"**Allowed Attempts:** `{attempts}` (`-1` = unlimited) | "
                    f"**Show Correct Answers:** `{getattr(q, 'show_correct_answers', 'unknown')}` | "
                    f"**Time Limit (min):** `{getattr(q, 'time_limit', 'None')}`\n\n"
                    f"{html_to_oqra_md(q_desc)}"
                )
        else:
            quiz_lines.append("_(No Classic Quizzes found; New Quizzes appear under Assignments with `external_tool` submission type.)_")
    except CanvasException:
        quiz_lines.append("_(Classic Quizzes unavailable or disabled in this course.)_")
    sections.append("\n\n".join(quiz_lines))

    # 9. Discussion Prompts
    print("9/9 Extracting and auditing discussion prompts...")
    disc_lines = ["## Discussion Prompts"]
    try:
        for d in course.get_discussion_topics():
            d_title = getattr(d, "title", "Untitled Discussion")
            loc = f"Discussion: {d_title}"
            msg_html = getattr(d, "message", "") or ""
            audit_html_fragment(msg_html, loc, state)

            tl = d_title.lower()
            if any(k in tl for k in ("introduce", "introduction", "q&a", "questions", "ask the", "raise your hand", "lounge")):
                state["gold_cues"]["intro_or_qa_forums"].append(d_title)

            disc_lines.append(f"### [Location: {loc}]\n\n{html_to_oqra_md(msg_html)}")
    except CanvasException:
        disc_lines.append("_(Discussions unavailable)_")
    sections.append("\n\n".join(disc_lines))

    # Assemble final bundle with OQRA v3.0 Pre-Check Header on top
    precheck_header = build_oqra_precheck_header(course.name, course_id, state)
    final_content = precheck_header + "\n\n---\n\n" + "\n\n---\n\n".join(sections)

    output_file = Path(__file__).parent / f"course_{course_id}_OQRA_Bundle.md"
    output_file.write_text(final_content, encoding="utf-8")
    print(f"\nSUCCESS! Saved OQRA v3.0 pre-checked bundle to:\n{output_file}")


if __name__ == "__main__":
    if len(sys.argv) >= 2:
        raw = sys.argv[1]
    else:
        print("=" * 64)
        print("  OQRA v3.0 Live Canvas Extractor (Syllabi + Pre-Check + LMS)")
        print("=" * 64)
        raw = input("\nPaste the Canvas Course ID or full Course URL and press Enter:\n> ")

    try:
        cid = parse_course_id(raw)
    except ValueError as err:
        print(f"\nERROR: {err}")
        print("Example inputs: 1849203  OR  https://usflearn.instructure.com/courses/1849203/modules")
        sys.exit(1)

    export_course_via_api(cid)