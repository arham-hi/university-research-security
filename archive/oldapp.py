import re
import io
from urllib.parse import quote_plus
import requests
from bs4 import BeautifulSoup
import pandas as pd
import streamlit as st

# Set page configuration
st.set_page_config(
    page_title="University Research Security Lookup",
    page_icon="🏛️",
    layout="wide"
)

# ---------------------------------------------------------
# Core Lookup & Parsing Logic
# ---------------------------------------------------------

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
        # Check subdomains (e.g., cs.stanford.edu -> stanford.edu)
        for d in domains:
            if domain.endswith("." + d):
                return entry.get("name")
    return "Unknown Institution"

def fetch_research_security_contact(uni_name: str) -> dict:
    """
    Queries public search results for the university's Research Security
    or Export Control contact number and reference snippet.
    """
    if uni_name in ["Unknown Institution", "Invalid / Missing Domain"]:
        return {"phone": "N/A", "snippet": "Institution not resolved."}

    query = f'"{uni_name}" "research security" OR "export control" phone OR contact'
    search_url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://duckduckgo.com/",
    })

    try:
        res = requests.get(search_url, headers=headers, timeout=8)
        if res.status_code not in (200, 202):
            return {"phone": f"Search failed (HTTP {res.status_code})", "snippet": res.text[:500]}
        # then try parsing regardless — soup.find_all will just return [] if it's actually empty/challenge page
        
        soup = BeautifulSoup(res.text, "html.parser")
        snippets = [elem.get_text() for elem in soup.find_all("a", class_="result__snippet")]
        if not snippets:
            print(f"[DEBUG] No snippets found. Raw HTML length: {len(res.text)}")
            print(res.text[:1000])  # peek at what's actually coming back
            
        combined_text = " ".join(snippets)

        # Regex pattern matching standard US / international phone formats
        phone_pattern = r'(\+?1[-.\s]?)?(\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})'
        matches = re.findall(phone_pattern, combined_text)

        if matches:
            formatted_phone = "".join(matches[0]).strip()
            return {
                "phone": formatted_phone,
                "snippet": snippets[0] if snippets else "Match extracted from search snippet."
            }
        
        return {
            "phone": "Review required (No direct match)",
            "snippet": snippets[0] if snippets else "No snippets retrieved."
        }
    except Exception as e:
        return {"phone": "Lookup error", "snippet": str(e)}


# ---------------------------------------------------------
# Streamlit User Interface
# ---------------------------------------------------------

st.title("🏛️ University Research Security Contact Finder")
st.markdown(
    "Identify academic institutions from email domains and discover direct contact numbers for their "
    "**Research Security**, **Export Control**, and **Compliance** offices."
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
    # Parse emails across lines or commas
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
            contact_data = fetch_research_security_contact(university)

            results.append({
                "Email Address": email,
                "Domain": domain,
                "University / Institution": university,
                "Research Security Phone": contact_data["phone"],
                "Source Context": contact_data["snippet"]
            })

            progress_bar.progress((idx + 1) / len(email_inputs))

        status_text.text("Lookup complete!")
        
        # Display Results
        df_results = pd.DataFrame(results)

        st.subheader("Discovery Results")
        st.dataframe(
            df_results[["Email Address", "University / Institution", "Research Security Phone", "Domain"]],
            use_container_width=True
        )

        # Expandable Detailed View
        with st.expander("View Full Context & Search Snippets"):
            for res in results:
                st.markdown(f"**{res['University / Institution']}** (`{res['Email Address']}`)")
                st.markdown(f"- **Phone Identified:** `{res['Research Security Phone']}`")
                st.markdown(f"- **Snippet Found:** *{res['Source Context']}*")
                st.divider()

        # CSV Download Button
        csv_buffer = io.StringIO()
        df_results.to_csv(csv_buffer, index=False)
        st.download_button(
            label="📥 Download Results as CSV",
            data=csv_buffer.getvalue(),
            file_name="university_research_security_contacts.csv",
            mime="text/csv"
        )
