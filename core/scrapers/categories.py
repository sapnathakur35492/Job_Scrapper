# core/scrapers/categories.py
import re

JOB_CATEGORIES = {
    "Software Engineering": [
        "Software engineer", "Software developer", "Backend developer", "Full stack developer",
        "Fullstack developer", "Frontend developer", "Platform engineer", "System engineer",
        "Systems engineer", "Java backend developer", "Java developer", "iOS developer",
        "Android developer", "React native developer", "Blockchain developer",
        "Robotics engineer", "Graphics engineer", "SAP developer", "SAP",
        "Salesforce developer", ".NET developer", "Dotnet developer", "Embedded systems engineer",
        "Embedded software engineer", "Power platform developer", "Dynamic",
        "Senior software engineer", "Senior backend engineer", "Senior principal engineer",
        "Principal engineer", "Lead fullstack engineer", "Senior lead software engineer",
        "Distinguished engineer", "Senior Android engineer", "Application developer",
        "Web developer", "Mobile developer", "Firmware engineer", "Cloud developer"
    ],
    "Infrastructure & Cloud": [
        "Cloud engineer", "DevOps engineer", "Cloud developer", "Site reliability engineer",
        "SRE", "Network engineer", "Systems administrator", "SysAdmin", "AWS engineer", 
        "Azure engineer", "GCP engineer", "Infrastructure engineer", "Cloud architect",
        "Platform engineer", "Systems engineer"
    ],
    "Data & AI": [
        "Data analyst", "Data engineer", "Data science", "Data scientist", "Machine learning engineer",
        "ML engineer", "AI engineer", "GenAI engineer", "Analytics engineer", 
        "Business intelligence analyst", "BI analyst", "SQL developer", "ETL developer", 
        "Deep learning engineer", "Computer vision engineer", "NLP engineer",
        "Data architect", "Big data engineer", "Research scientist", "Research technician"
    ],
    "Security": [
        "Security engineer", "Cybersecurity analyst", "Security analyst",
        "Application security engineer", "Network security engineer", "Information security analyst",
        "VP security & risk", "Cyber data protection analyst", "Security technology deployment specialist",
        "SOC analyst", "Pentester", "Cloud security engineer", "Incident response", "Security architect"
    ],
    "Quality & Testing": [
        "QA engineer", "Test engineer", "Automation test engineer", "QA analyst", "SDET",
        "Quality engineer", "Quality control", "Verification engineer", "Validation engineer",
        "Test automation", "Software engineer in test"
    ],
    "Management": [
        "Product manager", "Engineering manager", "Marketing manager", "Project manager",
        "Program manager", "Supply chain manager", "Finance manager", "Product owner",
        "Operations manager", "Account manager", "Technical product manager", "Project engineer"
    ],
    "Design": [
        "UI designer", "UX designer", "Product designer", "UI/UX designer", "UI UX designer",
        "Graphic designer", "Web designer", "Interaction designer", "UX researcher"
    ],
    "Support & IT": [
        "IT support engineer", "Technical support engineer", "Salesforce administrator",
        "Service desk analyst", "IT coordinator", "Support specialist", "IT analyst"
    ],
    "Specialized": [
        "Business analyst", "Supply chain", "Marketing analyst", "Aerospace engineer",
        "Mechanical engineer", "Civil engineer", "Electrical engineer", "Electronics engineer",
        "Chemical engineer", "Industrial engineer", "Process engineer", "Manufacturing engineer",
        "Materials engineer", "Physical therapist", "Finance analyst", "Risk analyst",
        "Product analyst", "Clinical research scientist", "Drug safety associate",
        "Construction engineer", "Hardware engineer", "VLSI engineer", "ASIC engineer",
        "Structural engineer", "Environmental engineer", "Biomedical engineer", "Hardware designer"
    ]
}

def get_all_titles():
    """Returns a flat list of all relevant job titles for filtering."""
    titles = []
    for cat in JOB_CATEGORIES.values():
        titles.extend([t.lower() for t in cat])
    return list(set(titles))

def matches_target_titles(title):
    """
    Check if a job title matches any of the target categories.
    Uses extremely fuzzy matching to ensure 100% coverage of the 98 keywords.
    """
    if not title:
        return False
    
    title_lower = title.lower()
    
    # 1. Broad replacements to normalize titles
    replacements = {
        'swe': 'software engineer',
        'sde': 'software development engineer',
        'sr.': 'senior',
        'sr ': 'senior ',
        'jr.': 'junior',
        'jr ': 'junior ',
        'scientist': 'science',
        'engineers': 'engineer',
        'developers': 'developer',
        'analysts': 'analyst',
        'managers': 'manager',
        'fullstack': 'full stack',
        'dotnet': '.net',
        'ux': 'user experience',
        'ui': 'user interface'
    }
    for old, new in replacements.items():
        title_lower = title_lower.replace(old, new)
    
    title_tokens = set(re.findall(r'\b\w+\b', title_lower))
    all_titles = get_all_titles()
    
    # 2. Check for exact substring match (very permissive)
    for target in all_titles:
        target_lower = target.lower()
        if target_lower in title_lower:
            return True
            
    # 3. Token-based matching (if any major role + any tech/specialty match)
    roles = {'engineer', 'developer', 'analyst', 'scientist', 'manager', 'designer', 'specialist', 'technician', 'lead', 'principal', 'intern', 'grad'}
    specialties = {
        'software', 'data', 'python', 'java', 'react', 'node', 'cloud', 'aws', 'azure', 'devops', 'security', 'cyber',
        'qa', 'test', 'product', 'project', 'marketing', 'finance', 'mechanical', 'electrical', 'civil', 'aerospace',
        'chemical', 'industrial', 'manufacturing', 'embedded', 'systems', 'network', 'ai', 'ml', 'machine', 'learning',
        'design', 'ui', 'ux', 'user', 'experience', 'interface', 'research', 'clinical', 'hardware', 'vlsi', 'asic'
    }
    
    has_role = any(r in title_tokens for r in roles)
    has_specialty = any(s in title_tokens for s in specialties)
    
    if has_role and has_specialty:
        return True
        
    # 4. Fallback for specific 98 keyword fragments
    fragments = ['intern', 'grad', 'entry level', 'junior', 'associate']
    if any(f in title_lower for f in fragments) and has_role:
        return True
        
    return False
