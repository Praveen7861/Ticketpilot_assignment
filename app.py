from openai import OpenAI
from dotenv import load_dotenv
import os
import json
import requests
from sklearn.metrics.pairwise import cosine_similarity
from sheets import log_ticket


# ============================================================
# 1. LOAD ENVIRONMENT VARIABLES
# ============================================================

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
SERPER_API_KEY = os.getenv("SERPER_API_KEY")


if not OPENAI_API_KEY:
    print("ERROR: OPENAI_API_KEY not found in .env")
    exit()


if not SERPER_API_KEY:
    print("ERROR: SERPER_API_KEY not found in .env")
    exit()


client = OpenAI(
    api_key=OPENAI_API_KEY
)


# ============================================================
# 2. LOAD KNOWLEDGE BASE EMBEDDINGS
# ============================================================

embedding_file = (
    "data/embeddings/knowledge_embeddings.json"
)


with open(
    embedding_file,
    "r",
    encoding="utf-8"
) as file:
    embedding_data = json.load(file)


# ============================================================
# 3. GET CUSTOMER QUESTION
# ============================================================

question = input(
    "\nAsk your question: "
).strip()


# ============================================================
# 4. CREATE QUESTION EMBEDDING
# ============================================================

response = client.embeddings.create(
    model="text-embedding-3-small",
    input=question
)

question_embedding = response.data[0].embedding


# ============================================================
# 5. SEARCH KNOWLEDGE BASE
# ============================================================

results = []


for item in embedding_data:
    score = cosine_similarity(
        [question_embedding],
        [item["embedding"]]
    )[0][0]

    results.append({
        "section_id": item["section_id"],
        "section_title": item["section_title"],
        "text": item["text"],
        "score": float(score)
    })


# ============================================================
# 6. SORT BY SIMILARITY
# ============================================================

results.sort(
    key=lambda x: x["score"],
    reverse=True
)


# ============================================================
# 7. GET TOP 3 RELEVANT SECTIONS
# ============================================================

top_results = results[:3]


# ============================================================
# 8. BUILD KNOWLEDGE BASE CONTEXT
# ============================================================

knowledge_context = ""


for result in top_results:
    knowledge_context += (
        f"\n\n--- {result['section_title']} ---\n"
    )
    knowledge_context += result["text"]


# ============================================================
# 9. AGENT 1 — RAG ANSWER
# ============================================================

agent1_system_prompt = """
You are Agent 1 of TicketPilot,
an AI customer support system.

Your job is to answer the customer's question
using ONLY the provided knowledge base.

Rules:

1. Use only the provided knowledge base.
2. Do not invent information.
3. Do not use outside knowledge.
4. If the knowledge base does not contain enough
   information, clearly say so.
5. Give a clear and concise customer-friendly answer.
6. Do not mention similarity scores.
7. Do not mention internal system processes.
8. Return only the customer-facing answer.
"""


agent1_user_prompt = f"""
Customer Question:

{question}


Knowledge Base:

{knowledge_context}


Generate the best possible answer for the customer.
"""


agent1_response = client.chat.completions.create(
    model="gpt-4o-mini",
    temperature=0,
    messages=[
        {
            "role": "system",
            "content": agent1_system_prompt
        },
        {
            "role": "user",
            "content": agent1_user_prompt
        }
    ]
)


agent1_answer = (
    agent1_response
    .choices[0]
    .message
    .content
    .strip()
)


# ============================================================
# 10. AGENT 2 — VALIDATOR
# ============================================================

agent2_system_prompt = """
You are Agent 2, the strict Validator of TicketPilot.

Your job is to decide whether Agent 1 can safely answer
the customer's question using ONLY the provided knowledge base.

Be VERY STRICT.

Rules:

1. Determine whether the knowledge base actually contains
   information that answers the customer's exact question.

2. If the requested information is NOT present in the
   knowledge base, confidence must be below 70.

3. If Agent 1 says that it does not have enough information
   and the knowledge base does not contain the requested
   information, confidence must be below 70.

4. Questions about latest information, current events,
   laws, regulations, government rules, news, or external
   countries should receive below 70 if that information
   is not explicitly available in the knowledge base.

5. Do NOT give a high score simply because Agent 1 honestly
   says it does not know the answer.

6. If the knowledge base directly supports the answer,
   confidence can be 70-100.

7. If the knowledge base partially supports the answer,
   confidence should normally be 40-69.

8. If the knowledge base does not support the answer,
   confidence should normally be 0-39.

9. confidence_score must be between 0 and 100.

10. If confidence_score >= 70:
    decision = "ANSWER_APPROVED"

11. If confidence_score < 70:
    decision = "SEND_TO_AGENT_3"

Return ONLY valid JSON.

Exact format:

{
    "confidence_score": 0,
    "decision": "ANSWER_APPROVED",
    "reason": "short explanation"
}

Do not use markdown.
Do not add text outside JSON.
"""


agent2_user_prompt = f"""
Customer Question:

{question}


Knowledge Base:

{knowledge_context}


Agent 1 Answer:

{agent1_answer}


Evaluate Agent 1's answer.
"""


agent2_response = client.chat.completions.create(
    model="gpt-4o-mini",
    temperature=0,
    messages=[
        {
            "role": "system",
            "content": agent2_system_prompt
        },
        {
            "role": "user",
            "content": agent2_user_prompt
        }
    ]
)


validator_text = (
    agent2_response
    .choices[0]
    .message
    .content
    .strip()
)


# ============================================================
# 11. PARSE AGENT 2 RESULT
# ============================================================

try:
    validation = json.loads(
        validator_text
    )
except json.JSONDecodeError:
    print("\nAgent 2 returned invalid JSON.")
    print(validator_text)
    exit()


confidence_score = int(
    validation["confidence_score"]
)

reason = validation["reason"]


# ============================================================
# 12. DECISION
# ============================================================

if confidence_score >= 70:
    decision = "ANSWER_APPROVED"
else:
    decision = "SEND_TO_AGENT_3"


# ============================================================
# 13. AGENT 3 — WEB SEARCH
# ============================================================

final_answer = agent1_answer
web_search_triggered = False


if decision == "SEND_TO_AGENT_3":
    web_search_triggered = True

    print("\nAgent 3 activated...")
    print("Searching the web...")

    serper_url = (
        "https://google.serper.dev/search"
    )

    serper_headers = {
        "X-API-KEY": SERPER_API_KEY,
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0"
    }

    serper_payload = {
        "q": question
    }

    try:
        serper_response = requests.post(
            serper_url,
            headers=serper_headers,
            json=serper_payload,
            timeout=30
        )
    except requests.exceptions.RequestException as error:
        print("\nSerper connection error:")
        print(error)
        exit()

    if serper_response.status_code != 200:
        print(
            "\nSerper API Error:",
            serper_response.status_code
        )
        print(
            serper_response.text
        )
        exit()

    serper_data = serper_response.json()
    organic_results = serper_data.get(
        "organic",
        []
    )

    web_context = ""

    for index, result in enumerate(
        organic_results[:5],
        start=1
    ):
        title = result.get("title", "")
        link = result.get("link", "")
        snippet = result.get("snippet", "")

        web_context += f"""
--- WEB RESULT {index} ---

Title:
{title}

URL:
{link}

Snippet:
{snippet}
"""

    if not web_context.strip():
        final_answer = (
            "I could not find reliable web information "
            "to answer this question."
        )
    else:
        agent3_system_prompt = """
You are Agent 3 of TicketPilot.

You are responsible for producing the final answer
when Agent 1's knowledge-base answer has low confidence.

You have two sources:

1. Company Knowledge Base
2. Current Web Search Results

Your job is to compare both sources and produce
the best possible final answer.

Rules:

1. Use the company knowledge base when relevant.
2. Use web search results for information that is
   missing or outdated in the knowledge base.
3. Prefer reliable and authoritative web sources.
4. Do not blindly trust every search result.
5. Do not invent information.
6. Clearly distinguish company policy from external
   information when necessary.
7. If web information conflicts with company policy,
   explain the difference clearly.
8. For current/latest questions, prefer recent web results.
9. Give a concise customer-friendly final answer.
10. Do not mention Agent 1, Agent 2, Agent 3,
    confidence scores, or internal processes.
11. Do not expose similarity scores.
12. Return only the final customer-facing answer.
"""

        agent3_user_prompt = f"""
Customer Question:

{question}


Company Knowledge Base:

{knowledge_context}


Previous Agent 1 Answer:

{agent1_answer}


Current Web Search Results:

{web_context}


Compare the available information and generate
the best final answer for the customer.
"""

        agent3_response = client.chat.completions.create(
            model="gpt-4o-mini",
            temperature=0,
            messages=[
                {
                    "role": "system",
                    "content": agent3_system_prompt
                },
                {
                    "role": "user",
                    "content": agent3_user_prompt
                }
            ]
        )

        final_answer = (
            agent3_response
            .choices[0]
            .message
            .content
            .strip()
        )


# ============================================================
# 14. FINAL CUSTOMER OUTPUT
# ============================================================

print("\n====================================")
print("        TICKETPILOT FINAL")
print("====================================")

print("\nFinal Answer:")
print(final_answer)


# ============================================================
# 15. INTERNAL WORKFLOW STATUS
# ============================================================

print("\n------------------------------------")
print("Agent 2 Confidence:", confidence_score)
print("Threshold:", 70)
print("Decision:", decision)
print("Web Search Triggered:", web_search_triggered)
print("------------------------------------")


# ============================================================
# 16. LOG TO GOOGLE SHEETS
# ============================================================

log_ticket(
    question=question,
    answer=final_answer,
    score=confidence_score,
    decision=decision,
    web_triggered=web_search_triggered,
    status="Answered"
)