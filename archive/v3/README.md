<p align="left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="/images/OQRA_Logo_Inline_Transparent.png">
    <source media="(prefers-color-scheme: light)" srcset="/images/OQRA_Logo_Inline_LightMode_Transparent.png">
    <img alt="OQRA Logo" src="/images/oqra-logo-light.png" width="600">
  </picture>
</p>

# OQRA v3 — Online Quality Review Assistant (Live Canvas REST API Workflow)

[![Version](https://img.shields.io/badge/version-3.0.0-blue.svg)](https://github.com/DrKeLearning/online-quality-review-assistant)
[![Rubric Framework](https://img.shields.io/badge/Framework-USF%20Green%20%26%20Gold%20v3.0-emerald.svg)](#knowledgebase--rubric-framework)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Maintenance](https://img.shields.io/badge/Maintained%3F-yes-brightgreen.svg)](https://github.com/your-username/oqra/graphs/commit-activity)

**OQRA (Online Quality Review Assistant)** is an AI-assisted online course quality assurance workflow that pairs a structured 50-standard Green & Gold rubric knowledgebase with a custom Google Gem diagnostic co-pilot.

**OQRA v3** keeps the proven **v2 knowledgebase and 5-step diagnostic prompt architecture** intact while overhauling the course extraction pipeline. Instead of spending ~1 hour manually printing Canvas pages to PDF, merging files, and attaching separate syllabi, OQRA v3 extracts an entire live Canvas course into a single pre-checked Markdown (`.md`) bundle in **under 1 minute**.



https://github.com/user-attachments/assets/5b94d46f-8d0a-4144-98ae-d60cf7059f60



---

## What's New in OQRA v3

* **1-Click Live Canvas REST API Extraction:** Double-click a desktop launcher (`Run_OQRA_Extractor.bat`), paste a Canvas Course ID or URL, and compile live modules, pages, assignments, rubrics, quizzes, discussions, announcements, and navigation settings into one clean `.md` file.
* **Automatic PDF & Word Syllabus Conversion:** Integrates Microsoft's **MarkItDown** (`markitdown[pdf,docx]`) to automatically locate attached `.pdf` and `.docx` syllabi in Canvas and convert them into Markdown—while flagging likely image-only scanned PDFs.
* **Automated Pre-Check Summary & LMS-Level Settings Snapshot:** Computes deterministic counts and percentages at the top of the Markdown bundle (image `alt`-text compliance, descriptive hyperlink rates, heading/table accessibility flags, native Canvas rubric coverage, Gradebook weighting mode, and installed LTI tools).
* **Exact Location Breadcrumbs:** Stamps every extracted artifact with `[Location: Module > Item]` headers to support strict citation and zero-assumption grounding inside the OQRA Google Gem.
* **FERPA-Safe by Design:** Extracts only course design structures and instructional content—no student rosters, grades, submissions, or discussion replies are ever pulled.
* **Transparent Multimodal Tradeoff (v4 Roadmap):** Moving from PDF printouts to a Markdown-first API pipeline prioritizes speed while temporarily trading away automatic visual inspection of instructional graphics; see [Known Tradeoff & Roadmap: Multimodal Graphic Analysis](#known-tradeoff--roadmap-multimodal-graphic-analysis) for the hybrid upload workaround and v4 plans.

---

## Rubric Framework & Diagnostic Architecture

While **OQRA v3** introduces the automated Live Canvas REST API extraction pipeline, its diagnostic engine rests on the structured knowledgebase and prompt architecture established in **OQRA v2**.

### Knowledgebase & Rubric Framework

The OQRA Knowledgebase (`oqra_knowledgebase_v3.0.md`) opens with a **Global Definitions** glossary (covering alignment, measurable verbs, RSI, social/teaching presence, netiquette, and VPATs) and organizes **50 Specific Review Standards** across **8 General Standards**:

1. Course Overview and Introduction (9 standards)
2. Learning Outcomes (5 standards)
3. Assessments (6 standards)
4. Instructional Materials (6 standards)
5. Learning Activities and Learner Interaction (8 standards)
6. Course Technology (4 standards)
7. Learner Support (5 standards)
8. Accessibility and Usability (7 standards)

Standards are categorized into two rubric tiers:
* **Green Rubric (44 standards, `GR-` prefix):** Foundational quality expectations and core design requirements for online and hybrid courses.
* **Gold Rubric (6 standards, `GO-` prefix):** Advanced, exemplary instructional design practices focused on critical reflection (`GO-S4.6`), community building (`GO-S5.5`), real-world application (`GO-S5.6`), instructor social presence (`GO-S5.7`), learner resource sharing (`GO-S5.8`), and ongoing learner feedback (`GO-S7.5`).

### Knowledgebase Schema (Specific Review Standards)

To prevent rubric drift and support deterministic auditing, every Specific Review Standard in the Markdown knowledgebase follows an identical machine-readable schema:

| Schema Field | Purpose in Evaluation |
| :--- | :--- |
| **`ID`** | Unique identifier specifying tier and standard number (e.g., `GR-S1.1`, `GO-S5.5`). |
| **`Category` & `Summary`** | General Standard category and concise rubric requirement statement. |
| **`Rubric Type`, `Points`, & `Priority Weight`** | Tier (`Green` / `Gold`), point value (`1pt`–`3pts`), and triage weight (`High` / `Medium` / `Low`). |
| **`Scope of Implementation`** | Specific course locations where evidence should exist (e.g., Home page, Syllabus, Module Overviews, Assignments). |
| **`Passing Threshold`** | Explicit quantitative or frequency benchmark required to pass (e.g., `85% compliance`, `100% compliance`, or `Minimum 1 instance`). |
| **`Annotation`, `Rationales`, & `Note to Reviewers`** | Operational definitions, pedagogical reasoning, and edge-case reviewer guidance (including critical halt triggers on `GR-S2.1`/`S2.2`). |
| **Modality-Specific Criteria** | Dedicated rules for `Hybrid Courses`, `Competency-Based Courses`, and `Synchronous Courses` (or `N/A`). |
| **`Aligned Elements`** | Positive design indicators and concrete examples demonstrating compliance. |
| **`Violating Examples`** | Concrete non-compliant patterns used as negative guardrails during gap analysis. |

### Standardized Output Schema

OQRA processes every audit request through a **5-step diagnostic pipeline** (*Standard & Rule Extraction → Course Evidence Gathering → Gap & Compliance Analysis → Verdict Determination → Diagnostic Reporting*) governed by strict **Zero Assumption / Pure Grounding** guardrails. Every evaluated standard is returned in the following format:

```markdown
### [Standard ID]: [Standard Title/Summary]
* **Category**: [Category Name]
* **Rubric Type**: [Green / Gold] | **Points**: [Xpts] | **Priority Weight**: [High/Medium/Low]
* **Evaluation Status**: **[MET | NOT MET | INSUFFICIENT DATA]**

#### 1. Evidence & Findings
* [Direct citation or quote referencing exact file name / `[Location: ...]` tag]
* [Explanation of how the evidence satisfies or fails the Passing Threshold]

#### 2. Diagnostic Analysis & Gaps
* [Comparison of course design against Aligned Elements and Violating Examples]

#### 3. Actionable Recommendations (Required if NOT MET or INSUFFICIENT DATA)
* [Specific, step-by-step instructional design guidance to align with the rubric]
```

> **Verdict Logic:** **`MET`** indicates 100% compliance with the standard's passing threshold; **`NOT MET`** flags a missing required component, unmet threshold, or violating example; **`INSUFFICIENT DATA`** enforces pure grounding when required evidence falls outside the uploaded course bundle (e.g., live video caption accuracy or LMS settings not present in the source files).

### Architectural Reference (OQRA v2)

For an in-depth discussion of the knowledgebase engineering, prompt architecture, and benchmarking behind OQRA's core diagnostic system, see:

> Sato, K. (in press). AI-Infused Online Course Quality Assurance: Deploying the Online Quality Review Assistant (OQRA) as an Instructional Design Diagnostic Co-Pilot. *Teaching Repository for AI-Infused Learning (TRAIIL)*.

---

## Prerequisites

1. **Python 3.10+** — Download from [python.org/downloads](https://www.python.org/downloads/).
   * **Windows Users:** Check **Add python.exe to PATH** on the first screen of the installer before clicking **Install Now**.
2. **Canvas LMS Access** — Teacher, Designer, or Admin role in the course(s) you plan to review, with institutional permission to generate a personal Canvas Access Token.
3. **Google Gemini (Custom Gem)** — Configured with `oqra_knowledgebase_v2.0.md` and `oqra_system-prompt_v3.0.md`.

---

## Step-by-Step Setup (First-Time Only)

### 1. Download or Clone This Repository
Clone the repo or click **Code → Download ZIP** and extract it to a simple folder without spaces in the path (e.g., `Documents\OQRA_Extractor`).

### 2. Install Python Dependencies
Open a terminal inside your project folder and run:

```bash
python -m pip install -r requirements.txt
```

*(On macOS/Linux, use `python3 -m pip install -r requirements.txt`. On Windows, if `python` is not recognized, try `py -m pip install -r requirements.txt`.)*

### 3. Generate a Canvas Access Token
1. Log into Canvas and go to **Account → Settings**.
2. Scroll to **Approved Integrations** and click **+ New Access Token**.
3. Enter a **Purpose** (e.g., `OQRA v3 Local Extractor`) and an **Expiration Date**.
4. Copy the generated token immediately (Canvas only shows it once).

### 4. Create Your Local `.env` Credentials File
Copy `.env.example` and rename the copy to `.env` (exact filename—no `.txt` extension). Open `.env` and fill in your institution's base Canvas URL and token:

```text
CANVAS_URL=[https://your-institution.instructure.com](https://your-institution.instructure.com)
CANVAS_TOKEN=paste_your_actual_canvas_access_token_here
```

> **Security Warning:** Never share `.env`, commit it to GitHub, or upload it to Gemini.

### 5. Set Up the OQRA v3 Google Gem
1. Create or edit your **OQRA** Custom Gem in Google Gemini.
2. Paste the contents of `oqra_system-prompt_v3.0.md` into the Gem's **Instructions**.
3. Upload `oqra_knowledgebase_v3.0.md` into the Gem's **Knowledge** files.

---

## Running an Extraction (~1 Minute per Course)

### Windows (Double-Click Launcher)
1. Double-click `Run_OQRA_Extractor.bat` (optional: right-click → **Send to → Desktop (create shortcut)** for 1-click access).
2. Paste either the numeric **Course ID** (e.g., `1849203`) or the full Canvas **Course URL** (e.g., `https://your-institution.instructure.com/courses/1849203/modules`) and press **Enter**.
3. Wait ~15–30 seconds for `course_1849203_OQRA_Bundle.md` to appear in the same folder.
4. Upload that single `.md` file into your OQRA Google Gem and run your review.

### macOS / Linux (or Command Line)
```bash
python3 canvas_api_to_oqra.py 1849203
```

---

## What OQRA Automates vs. What Requires Manual Review

OQRA v3's pre-check header is strictly grounded in live API and HTML metadata. The script explicitly notifies the Gem of boundaries it **cannot** inspect automatically so OQRA flags them as `INSUFFICIENT DATA` instead of guessing:

* **Automated Deterministically:** Image `alt` attributes & decorative tags, raw/generic hyperlinks, non-link underlining, native HTML heading hierarchy & table headers, scanned PDF warnings, native Canvas rubric ratios, Gradebook assignment group weights, installed LTI tools, and module/item publishing states.
* **Manual Reviewer Verification Required:** Video caption accuracy/synchronization (`GR-S8.5`), audio clarity & media player usability (`GR-S8.6`), text color contrast (`GR-S8.2`), live HTTP 404 link checks (`GR-S8.1`), third-party publisher content behind logins, and Course Worksheet exceptions.

---

## Known Tradeoff & Roadmap: Multimodal Graphic Analysis

Switching from manual PDF printouts (**OQRA v2**) to a Markdown-first Canvas API bundle (**OQRA v3**) dramatically reduces course preparation time (~1 hour → ~1 minute), but introduces one important architectural tradeoff regarding visual media.

### What Changed from v2 to v3
* **OQRA v2 (PDF-Based Multimodal Review):** Because v2 processed PDF printouts of Canvas pages directly, Gemini's native multimodal vision could inspect rendered page visuals—evaluating pedagogical graphic design, visual layout, readability, and image content using the dedicated graphics criteria and guardrails built into the OQRA knowledgebase and system prompt.
* **OQRA v3 (Markdown-First Automated Pipeline):** To eliminate manual Print-to-PDF prep, v3 extracts live Canvas HTML into a single text-based `.md` file. While the script audits technical HTML attributes (such as detecting missing `alt` attributes, raw filename `alt` tags, and decorative markers), it passes images to the Gem as structured text placeholders (e.g., `[IMAGE | ALT: "..."]`) rather than visual pixels. As a result, the default automated `.md` workflow **cannot visually evaluate pedagogical graphic design** or verify whether an image's `alt` text accurately reflects what the graphic actually depicts.

### Current Workaround (Hybrid Upload)
The OQRA v3 Google Gem still natively supports PDFs and image uploads. If a course relies heavily on infographics, diagrams, banners, or custom instructional visuals, you can upload selective PDF printouts or screenshots of those specific pages **alongside** your auto-generated `course_XXXXXXX_OQRA_Bundle.md` file to run a targeted visual review without printing the entire course.

### Roadmap (Next Version)
The primary goal for the next release is to **restore automated multimodal pedagogical graphic analysis** inside the one-click workflow—combining the speed of the Live Canvas REST API pipeline with automated image retrieval and visual inspection so reviewers get both structural text auditing and full graphic design evaluation without manual PDF exports.

---

## Troubleshooting

| Issue | Likely Cause | Fix |
| :--- | :--- | :--- |
| `ModuleNotFoundError: No module named 'dotenv'` when double-clicking `.bat` | Windows has multiple Python installations or a VS Code virtual environment | Run `python -c "import sys; print(sys.executable)"` in the terminal where `pip install` succeeded, copy that full `python.exe` path, and replace `python` in `Run_OQRA_Extractor.bat` with `"C:\full\path\to\python.exe"`. |
| `Could not find CANVAS_URL or CANVAS_TOKEN` | File was saved as `.env.txt` or placed in another folder | Confirm `.env` sits in the exact same folder as `canvas_api_to_oqra.py` and has no `.txt` extension. |
| `401 Unauthorized` / `Invalid access token` | Token expired or has trailing spaces | Generate a new token in Canvas under **Approved Integrations** and update `.env`. |
| `403 Forbidden` / `User not authorized` | Account lacks Teacher/Designer access to that Course ID | Verify the Course ID belongs to a course where you hold instructor/designer permissions. |

---

## Privacy & Institutional Compliance

* All course extraction and Markdown conversion runs **100% locally** on your machine.
* Verify your institution's generative AI data-governance guidelines before uploading proprietary faculty course content to any external LLM interface.
* Rotate or revoke your Canvas Access Token anytime under **Account → Settings → Approved Integrations**.

---

## Citation & Credits

If you adapt or cite OQRA v3 in your instructional design practice or scholarship, please cite:

> Sato, K. (2026). *Online Quality Review Assistant (OQRA) v3: Live Canvas REST API Course Extraction and Diagnostic Workflow*. GitHub. `https://github.com/DrKeLearning/online-quality-review-assistant`
