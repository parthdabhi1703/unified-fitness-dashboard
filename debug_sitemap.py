
# debug_sitemap.py

import requests
from bs4 import BeautifulSoup

url = "https://www.meeraayurveda.com/sitemap.xml"

response = requests.get(
    url,
    timeout=15,
    headers={
        "User-Agent": "Mozilla/5.0 UnifiedFitnessDashboard/1.0"
    }
)

print("Status:", response.status_code)
print("Final URL:", response.url)
print("Content-Type:", response.headers.get("Content-Type"))
print("Encoding:", response.encoding)

soup = BeautifulSoup(response.content, "xml")

print("\nXML Root:", soup.find().name if soup.find() else None)

print("\nFirst 2000 characters:")
print(response.text[:2000])

print("\nURL entries:")
for loc in soup.find_all("loc"):
    print(loc.get_text(strip=True))
