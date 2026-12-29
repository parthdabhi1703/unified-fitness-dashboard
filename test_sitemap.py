
from collectors.website_crawler import (
    discover_sitemap_urls,
    get_domain
)

import requests

from config import BRANDS, HEADERS

session = requests.Session()
session.headers.update(HEADERS)

for brand, details in BRANDS.items():

    url = details["website"]

    print("\n" + "=" * 50)
    print("BRAND:", brand)

    urls = discover_sitemap_urls(
        url,
        session,
        get_domain(url),
        max_pages=20
    )

    print("Discovered URLs:", len(urls))

    for item in urls:
        print("-", item)

session.close()
