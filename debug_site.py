
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

from config import BRANDS, HEADERS, REQUEST_TIMEOUT

for brand, details in BRANDS.items():

    url = details["website"]

    print("\n" + "=" * 60)
    print(f"BRAND: {brand}")
    print("=" * 60)

    try:
        response = requests.get(
            url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        soup = BeautifulSoup(response.text, "lxml")

        print("HTTP Status:", response.status_code)
        print("Final URL:", response.url)
        print("Content-Type:", response.headers.get("Content-Type"))

        print(
            "Title:",
            soup.title.get_text(strip=True)
            if soup.title else "Missing"
        )

        print("H1 count:", len(soup.find_all("h1")))
        print("H2 count:", len(soup.find_all("h2")))
        print("Anchor count:", len(soup.find_all("a", href=True)))

        print(
            "Visible HTML text:",
            len(soup.get_text(" ", strip=True).split()),
            "words"
        )

        print("\nSitemap check:")

        sitemap_url = urljoin(response.url, "/sitemap.xml")

        sitemap_response = requests.get(
            sitemap_url,
            headers=HEADERS,
            timeout=REQUEST_TIMEOUT
        )

        print("Sitemap status:", sitemap_response.status_code)
        print("Sitemap URL:", sitemap_url)

        if sitemap_response.status_code == 200:
            sitemap = BeautifulSoup(
                sitemap_response.text,
                "xml"
            )

            urls = sitemap.find_all("loc")

            print("URLs discovered:", len(urls))

            for item in urls[:10]:
                print("-", item.get_text(strip=True))

    except requests.RequestException as error:
        print("ERROR:", error)
