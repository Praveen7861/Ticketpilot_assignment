import os
import requests
from dotenv import load_dotenv


# ==========================================
# 1. Load .env
# ==========================================

load_dotenv()

serper_api_key = os.getenv("SERPER_API_KEY")


# ==========================================
# 2. Check API key
# ==========================================

if not serper_api_key:
    print("ERROR: SERPER_API_KEY not found in .env")
    exit()

print("API Key loaded successfully!")
print("API Key length:", len(serper_api_key))


# ==========================================
# 3. Serper API
# ==========================================

url = "https://google.serper.dev/search"

headers = {
    "X-API-KEY": serper_api_key,
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0"
}


# ==========================================
# 4. Get search query
# ==========================================

query = input("\nEnter search question: ")


payload = {
    "q": query
}


# ==========================================
# 5. Send request
# ==========================================

try:

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=30
    )

except requests.exceptions.RequestException as error:

    print("\n====================================")
    print("       CONNECTION ERROR")
    print("====================================")

    print(error)

    exit()


# ==========================================
# 6. Check HTTP status
# ==========================================

print("\nHTTP Status Code:", response.status_code)


if response.status_code != 200:

    print("\n====================================")
    print("         SERPER API ERROR")
    print("====================================")

    print(response.text)

    exit()


# ==========================================
# 7. Parse JSON
# ==========================================

try:

    data = response.json()

except ValueError:

    print("\nSerper returned non-JSON response:")
    print(response.text)

    exit()


# ==========================================
# 8. Display results
# ==========================================

print("\n====================================")
print("        SERPER SEARCH RESULTS")
print("====================================")


organic_results = data.get(
    "organic",
    []
)


if not organic_results:

    print("No organic search results found.")

else:

    for index, result in enumerate(
        organic_results[:5],
        start=1
    ):

        print(f"\nResult {index}")
        print("----------------------------")

        print(
            "Title:",
            result.get("title", "")
        )

        print(
            "Link:",
            result.get("link", "")
        )

        print(
            "Snippet:",
            result.get("snippet", "")
        )