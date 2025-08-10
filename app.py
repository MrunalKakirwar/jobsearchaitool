# app.py
import os
import json
import time
from typing import List, Dict, Any
import requests
import pandas as pd
import streamlit as st
import PyPDF2
import re

# Optional: OpenAI SDK or "openai" package
# We'll use the common openai package usage here
import openai

# Optional: Google Sheets
import gspread
# from oauth2client.service_account import ServiceAccountCredentials

# --- Load env keys ---
from dotenv import load_dotenv
load_dotenv()

RAPIDAPI_KEY = os.getenv("RAPIDAPI_KEY")
RAPIDAPI_HOST = os.getenv("RAPIDAPI_HOST", "jsearch.p.rapidapi.com")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
GOOGLE_SERVICE_ACCOUNT_JSON = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")  # JSON string or path
SHEET_ID = os.getenv("SHEET_ID")  # optional

if OPENAI_API_KEY:
    openai.api_key = OPENAI_API_KEY

# --- Utility: Expand companies (simple demo mapping) ---
COMPANY_EXPANSIONS = {
    "Google": ["Google", "Alphabet"],
    "Amazon": ["Amazon", "AWS"],
    "Meta": ["Meta", "Facebook", "Instagram"],
    "Microsoft": ["Microsoft", "LinkedIn", "GitHub"],
    # add more mappings if you want
}

def expand_companies(raw: str) -> List[str]:
    items = [c.strip() for c in raw.split(",") if c.strip()]
    expanded = []
    for c in items:
        expanded += COMPANY_EXPANSIONS.get(c, [c])
    # dedupe while preserving order
    seen = set()
    result = []
    for c in expanded:
        if c.lower() not in seen:
            seen.add(c.lower())
            result.append(c)
    return result

# --- Agent 1: Job Fetcher (JSearch via RapidAPI example) ---
def job_fetcher(companies: List[str], role: str, max_per_company:int = 3) -> List[Dict[str,Any]]:
    """
    Returns a list of job dicts with keys: title, company, location, description, apply_link
    """
    results = []
    if not RAPIDAPI_KEY:
        st.warning("No RAPIDAPI_KEY set — returning mock data for demo.")
        # Return a simple mock for demo
        for c in companies:
            results.append({
                "title": f"{role} (Demo) at {c}",
                "company": c,
                "location": "Remote",
                "description": f"This is a demo description for {role} at {c}. Skills: Python, REST, AWS.",
                "apply_link": "https://example.com/apply"
            })
        return results

    url = "https://jsearch.p.rapidapi.com/search"
    headers = {
        "X-RapidAPI-Key": RAPIDAPI_KEY,
        "X-RapidAPI-Host": RAPIDAPI_HOST
    }

    for comp in companies:
        # build a query that increases relevance
        q = f"{role} at {comp}"
        params = {
            "query": q,
            "page": "1",
            # some flavors expect a 'num_pages' or 'limit' param; we'll try a couple common ones:
            "num_pages": "1",
        }
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=10)
            resp.raise_for_status()
            j = resp.json()
            items = j.get("data") or j.get("jobs") or j.get("results") or []
            count = 0
            for it in items:
                if count >= max_per_company:
                    break
                # tolerant parsing for different API shapes
                title = it.get("job_title") or it.get("title") or it.get("position") or ""
                description = it.get("job_description") or it.get("description") or it.get("snippet") or ""
                apply_link = it.get("job_apply_link") or it.get("apply_link") or it.get("url") or ""
                location = it.get("job_city") or it.get("job_location") or it.get("location") or ""
                company_name = it.get("employer_name") or it.get("company_name") or comp
                results.append({
                    "title": title or f"{role} at {comp}",
                    "company": company_name,
                    "location": location or "Remote/Unspecified",
                    "description": description or "No description provided",
                    "apply_link": apply_link or ""
                })
                count += 1
        except Exception as e:
            st.error(f"Error fetching jobs for {comp}: {e}")
            # fallback mock entry so UI isn't empty
            results.append({
                "title": f"{role} at {comp} (fetch error fallback)",
                "company": comp,
                "location": "Unknown",
                "description": f"Fetch error: {e}",
                "apply_link": ""
            })
        # small sleep to be polite with API / rate limits
        time.sleep(0.2)
    return results

# --- Resume Skills Extractor ---
def extract_resume_skills(pdf_file) -> List[str]:
    """
    Extract text and potential skills from a PDF resume
    """
    try:
        reader = PyPDF2.PdfReader(pdf_file)
        text = ""
        for page in reader.pages:
            text += page.extract_text() + "\n"
        
        # Send to OpenAI for skill extraction
        if OPENAI_API_KEY:
            client = openai.OpenAI(api_key=OPENAI_API_KEY)
            prompt = f"""Extract a list of technical skills, technologies, and key competencies from this resume. Return only a JSON array of strings.
            
            Resume text:
            {text}"""
            
            response = client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "system", "content": "You are a skilled resume parser that extracts technical skills and competencies."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=300,
                temperature=0.0
            )
            skills_text = response.choices[0].message.content.strip()
            try:
                # Try to parse as JSON array
                skills = json.loads(skills_text)
                return skills if isinstance(skills, list) else []
            except:
                # Fallback to simple parsing if JSON parse fails
                return [s.strip() for s in skills_text.split(',')]
        else:
            # Fallback without OpenAI
            common_skills = ["python", "java", "javascript", "react", "node.js", "sql", "aws", "docker", "kubernetes", "git"]
            found_skills = []
            for skill in common_skills:
                if skill.lower() in text.lower():
                    found_skills.append(skill)
            return found_skills
    except Exception as e:
        st.warning(f"Error processing resume: {e}")
        return []

# --- Agent 2: Skills Extractor using OpenAI ---
def extract_skills_and_bullets(job_description: str, max_skills:int = 8) -> Dict[str,Any]:
    
   
    default = []
    if not OPENAI_API_KEY:
        # simple heuristic fallback
        # extract words that look like proper nouns / tech tokens
        tokens = [t.strip(" ,.-()") for t in job_description.split() if len(t) > 2]
        skills = list(dict.fromkeys([t for t in tokens if t[0].isupper() or t.lower() in ("python","javascript","java","aws","docker","sql","nosql")]))[:max_skills]
        return skills

    # Compose a clear prompt that asks for JSON
    prompt = f"""
You are a helpful extractor. Given the following job description, Extract a list of technical skills, technologies, and key competencies from this job description. Return only a JSON array of strings.

Job description:
\"\"\"{job_description}\"\"\"
"""

    try:
        # Using new OpenAI API client
        client = openai.OpenAI(api_key=OPENAI_API_KEY)
        response = client.chat.completions.create(
            model="gpt-4o",  # Use the correct model name
            messages=[
                {"role": "system", "content": "You are a helpful extractor. Given the following job description, Extract a list of technical skills, technologies, and key competencies from this job description. Return only a JSON array of strings."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=400,
            temperature=0.0
        )
        # Access response using object notation
        text = response.choices[0].message.content.strip()
        # print("API response -->", text)
        text = text.replace("```json", "").replace("```","")  # Ensure double quotes for JSON compatibility
        try:
            # Try to parse as JSON array
            skills = json.loads(text)
            return skills if isinstance(skills, list) else []
        except:
            # Fallback to simple parsing if JSON parse fails
            return [s.strip() for s in text.split(',')]        
        
    except Exception as e:
        st.warning(f"Didnot get jd {e} — returning heuristic fallback.")
        return default

# --- Google Sheets export (gspread) ---
# def write_to_google_sheet(rows: List[List[str]], sheet_id: str = None, sheet_name: str = "Sheet1"):
#     """
#     rows: list of rows (each row is list of cell strings)
#     sheet_id: Spreadsheet ID (if None, create one)
#     """
#     if not GOOGLE_SERVICE_ACCOUNT_JSON:
#         st.warning("No Google Service Account provided; skipping sheet export.")
#         return None
#
#     # Accept either JSON string or file path
#     creds_info = None
#     try:
#         # try parse JSON string
#         creds_info = json.loads(GOOGLE_SERVICE_ACCOUNT_JSON)
#         gc = gspread.service_account_from_dict(creds_info)
#     except Exception:
#         try:
#             # fall back to path
#             gc = gspread.service_account(filename=GOOGLE_SERVICE_ACCOUNT_JSON)
#         except Exception as e:
#             st.error(f"Unable to create gspread client: {e}")
#             return None
#
#     if sheet_id:
#         sh = gc.open_by_key(sheet_id)
#     else:
#         sh = gc.create("JobScoutAI Export")
#     try:
#         worksheet = sh.worksheet(sheet_name)
#     except Exception:
#         worksheet = sh.add_worksheet(title=sheet_name, rows=len(rows)+5, cols=len(rows[0]) if rows else 5)
#
#     # append rows
#     for r in rows:
#         worksheet.append_row(r)
#     return sh.url

# --- Write output to a text file and return its content ---
def write_to_text_file(rows: List[List[str]], file_path: str = "output.txt"):
    """
    Writes the rows to a text file and returns the file content as a string.
    """
    with open(file_path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write("\t".join(str(cell) for cell in row) + "\n")
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()

# --- Streamlit UI ---
st.set_page_config(page_title="JobScout AI", layout="wide")
st.title("JobScout AI — targeted job hunter (demo)")

with st.sidebar:
    st.markdown("### Settings")
    max_per_company = st.slider("Max results per company", 1, 10, 3)
    do_export = st.checkbox("Export to Google Sheet when done", value=False)

companies_raw = st.text_input("Dream Companies (comma-separated)", placeholder="Google, Stripe, Netflix")
role = st.text_input("Role keyword (e.g. Software Engineer)", placeholder="Software Engineer")

# Add resume upload
resume_file = st.file_uploader("Upload your resume (PDF only)", type=["pdf"])
resume_skills = []
if resume_file:
    with st.spinner("Extracting skills from your resume..."):
        resume_skills = extract_resume_skills(resume_file)
    if resume_skills:
        st.success("Skills extracted from your resume:")
        st.write(", ".join(resume_skills))

if st.button("Find Jobs"):
    if not companies_raw or not role:
        st.error("Please enter companies and a role.")
    else:
        companies = expand_companies(companies_raw)
        st.info(f"Searching for role '{role}' at: {', '.join(companies)}")
        with st.spinner("Fetching jobs..."):
            job_list = job_fetcher(companies, role, max_per_company=max_per_company)
            # print(job_list)

        # Call Agent 2 to enrich jobs
        enriched = []
        for j in job_list:
            with st.spinner(f"Extracting skills for: {j['title']} — {j['company']}"):
                job_skills = extract_skills_and_bullets(j["description"])
            # Calculate skill match using LLM if resume was uploaded
            skill_match = 0
            matched_skills = []
            if resume_skills and job_skills:
                try:
                    client = openai.OpenAI(api_key=OPENAI_API_KEY)
                    prompt = f"""Compare these two lists of skills and:
                    1. Identify which skills match or are closely related
                    2. Calculate a match percentage based on semantic similarity, not just exact matches
                    
                    Resume skills: {resume_skills}
                    Job required skills: {job_skills}
                    
                    Return response as JSON with this format:
                    {{
                        "matched_skills": ["skill1", "skill2"],
                        "match_percentage": 85.5
                    }}
                    Only include truly matching or related skills. Consider semantic similarity (e.g. 'Python' matches 'Python programming', 'AWS' matches 'Cloud platforms')."""

                    response = client.chat.completions.create(
                        model="gpt-4o",
                        messages=[
                            {"role": "system", "content": "You are a skilled job matcher that understands technology skill relationships."},
                            {"role": "user", "content": prompt}
                        ],
                        temperature=0.0
                    )
                    text = response.choices[0].message.content.strip()
                    text = text.replace("```json", "").replace("```","")  # Ensure double quotes for JSON compatibility
                   
                    result = json.loads(text)
                    # result = result.replace("```json", "").replace("```","")  # Ensure double quotes for JSON compatibility
                    matched_skills = result.get("matched_skills", [])
                    skill_match = result.get("match_percentage", 0)
                except Exception as e:
                    st.warning(f"Skill matching error: {e}. Falling back to basic matching.")
                    # Fallback to basic matching if LLM fails
                    matched_skills = [skill for skill in job_skills if any(rs.lower() in skill.lower() or skill.lower() in rs.lower() for rs in resume_skills)]
                    skill_match = round((len(matched_skills) / len(job_skills) * 100) if job_skills else 0, 1)

            enriched.append({
                "Company": j["company"],
                "Title": j["title"],
                "Location": j["location"],
                "Required Skills": job_skills,
                "Resume Match": f"{skill_match}%" if resume_skills else "No resume uploaded",
                "Matched Skills": "\n".join(f"• {skill}" for skill in matched_skills) if matched_skills else "",
                "Apply Link": j.get("apply_link", "")
            })

        df = pd.DataFrame(enriched)
        st.subheader("Results")
        
        # Configure the dataframe display
        st.dataframe(
            df,
            column_config={
                "Required Skills": st.column_config.TextColumn(
                    "Required Skills",
                    width="medium",
                    help="Skills required for the position"
                ),
                "Matched Skills": st.column_config.TextColumn(
                    "Matched Skills",
                    width="medium",
                    help="Skills that match your resume"
                ),
                "Apply Link": st.column_config.LinkColumn("Apply Link")
            },
            hide_index=True
        )

        # Optionally export to text file and show in UI
        if do_export:
            st.info("Exporting to text file...")
            rows = [list(df.columns)]
            rows += df.fillna("").values.tolist()
            file_content = write_to_text_file(rows, file_path="jobscout_output.txt")
            st.success("Exported to jobscout_output.txt. See below:")
            st.code(file_content, language="text")
