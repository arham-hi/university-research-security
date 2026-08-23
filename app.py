import re
import io
import requests
import pandas as pd
import streamlit as st
from ddgs import DDGS

# Set page configuration
st.set_page_config(
    page_title="University Research Security Lookup",
    page_icon="🏛️",
    layout="wide"
)

# ---------------------------------------------------------
# Core Lookup & Parsing Logic
# ---------------------------------------------------------

PHONE_PATTERN = re.compile(r'(\+?1[-.\s]?)?\(?([2-9]\d{2})\)?[-.\s]\d{3}[-.\s]\d{4}')

# Common subdomains universities use for research security /
# export control / compliance offices. Tried in order as a fallback
# when web search doesn't turn up a number.
COMMON_SUBDOMAINS = [
    "research", "orc", "compliance", "export",
    "sponsoredprograms", "provost", "researchsecurity"
]


@st.cache_data(show_spinner=False)
def load_university_database():
    """Loads and caches the global university domain database."""
    url = "https://raw.githubusercontent.com/Hipo/university-domains-list/master/world_universities_and_domains.json"
    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            return response.json()
    except Exception:
        pass
    return []


def extract_domain(email: str) -> str:
    """Extracts and sanitizes the base domain from an email."""
    if "@" not in email:
        return ""
    return email.split("@")[-1].strip().lower()


def identify_university(domain: str, uni_db: list) -> str:
    """Matches a domain or subdomain to the institution name."""
    if not domain:
        return "Invalid / Missing Domain"

    for entry in uni_db:
        domains = entry.get("domains", [])
        if domain in domains:
            return entry.get("name")
        for d in domains:
            if domain.endswith("." + d):
                return entry.get("name")
    return "Unknown Institution"


def try_web_search(uni_name: str) -> dict | None:
    """Search the web for the institution's research security / export
    control contact number using the ddgs library (no API key required)."""
    query = f'{uni_name} research security export control office phone number'
    try:
        results = DDGS().text(query, max_results=5)
    except Exception:
        return None

    if not results:
        return None

    combined = " ".join(r.get("body", "") for r in results)
    match = PHONE_PATTERN.search(combined)
    if match:
        return {
            "phone": match.group(0).strip(),
            "source": results[0].get("href", ""),
            "snippet": results[0].get("body", "")[:300],
        }
    return None


def try_direct_site(domain: str) -> dict | None:
    """Guess common compliance-office subdomains and scan the page text
    for a phone number, as a fallback when search doesn't find one."""
    for sub in COMMON_SUBDOMAINS:
        url = f"https://{sub}.{domain}"
        try:
            res = requests.get(url, timeout=6, headers={"User-Agent": "Mozilla/5.0"})
            if res.status_code == 200:
                text = re.sub(r'<[^>]+>', ' ', res.text)
                match = PHONE_PATTERN.search(text)
                if match:
                    return {
                        "phone": match.group(0).strip(),
                        "source": url,
                        "snippet": f"Phone number found directly on {url}",
                    }
        except Exception:
            continue
    return None


def fetch_research_security_contact(uni_name: str, domain: str) -> dict:
    """
    Looks up a phone number for the university's Research Security /
    Export Control office. Tries a web search first, then falls back
    to guessing the institution's own compliance-office subdomain.
    """
    if uni_name in ["Unknown Institution", "Invalid / Missing Domain"]:
        return {"phone": "N/A", "source": "", "snippet": "Institution not resolved."}

    result = try_web_search(uni_name)
    if result:
        return result

    result = try_direct_site(domain)
    if result:
        return result

    return {
        "phone": "Review required (No direct match)",
        "source": "",
        "snippet": "No match via web search or common compliance subdomains. Manual lookup needed.",
    }


# ---------------------------------------------------------
# Streamlit User Interface
# ---------------------------------------------------------

st.title("🏛️ University Research Security Contact Finder")
st.markdown(
    "Identify academic institutions from email domains and discover contact numbers for their "
    "**Research Security**, **Export Control**, and **Compliance** offices."
)
st.info(
    "This tool searches the public web and each institution's own compliance pages. "
    "Numbers marked **'Review required'** could not be found automatically and should be "
    "looked up by hand.",
    icon="ℹ️"
)

# Load domain database
uni_db = load_university_database()

# Sidebar for Input Methods
st.sidebar.header("Input Configuration")
input_method = st.sidebar.radio(
    "Choose input source:",
    ("Paste Text / List", "Upload CSV File")
)

email_inputs = []

if input_method == "Paste Text / List":
    raw_text = st.sidebar.text_area(
        "Enter university email addresses (one per line or comma-separated):",
        value="investigator@mit.edu\ncompliance@unc.edu\nfaculty@gatech.edu\nadmin@cs.stanford.edu",
        height=180
    )
    raw_tokens = re.split(r'[\n,]+', raw_text)
    email_inputs = [token.strip() for token in raw_tokens if token.strip()]

else:
    uploaded_file = st.sidebar.file_uploader("Upload a CSV file with an email column", type=["csv"])
    if uploaded_file is not None:
        try:
            df_upload = pd.read_csv(uploaded_file)
            column_name = st.sidebar.selectbox("Select email column:", df_upload.columns)
            email_inputs = df_upload[column_name].dropna().astype(str).str.strip().tolist()
        except Exception as err:
            st.sidebar.error(f"Failed to read CSV: {err}")

# Process Button
run_lookup = st.sidebar.button("Run Contact Discovery", type="primary")

if run_lookup:
    if not email_inputs:
        st.warning("Please provide at least one email address to proceed.")
    else:
        results = []
        progress_bar = st.progress(0)
        status_text = st.empty()

        for idx, email in enumerate(email_inputs):
            status_text.text(f"Processing ({idx + 1}/{len(email_inputs)}): {email}")

            domain = extract_domain(email)
            university = identify_university(domain, uni_db)
            contact_data = fetch_research_security_contact(university, domain)

            results.append({
                "Email Address": email,
                "Domain": domain,
                "University / Institution": university,
                "Research Security Phone": contact_data["phone"],
                "Source": contact_data.get("source", ""),
                "Source Context": contact_data["snippet"],
            })

            progress_bar.progress((idx + 1) / len(email_inputs))

        status_text.text("Lookup complete!")

        df_results = pd.DataFrame(results)

        st.subheader("Discovery Results")
        st.dataframe(
            df_results[["Email Address", "University / Institution", "Research Security Phone", "Domain"]],
            use_container_width=True
        )

        with st.expander("View Full Context & Sources"):
            for res in results:
                st.markdown(f"**{res['University / Institution']}** (`{res['Email Address']}`)")
                st.markdown(f"- **Phone Identified:** `{res['Research Security Phone']}`")
                if res["Source"]:
                    st.markdown(f"- **Source:** {res['Source']}")
                st.markdown(f"- **Context:** *{res['Source Context']}*")
                st.divider()

        csv_buffer = io.StringIO()
        df_results.to_csv(csv_buffer, index=False)
        st.download_button(
            label="📥 Download Results as CSV",
            data=csv_buffer.getvalue(),
            file_name="university_research_security_contacts.csv",
            mime="text/csv"
        )