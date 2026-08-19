import streamlit as st
from openai import OpenAI
from dotenv import load_dotenv
import os
import json
import requests
from sklearn.metrics.pairwise import cosine_similarity
from sheets import log_ticket

# ------------------------------------------------------------
# 1. PAGE SETUP & CONFIGURATION
# ------------------------------------------------------------
st.set_page_config(page_title="TicketPilot AI Desk", page_icon="🤖", layout="centered")

load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
SERPER_API_KEY = os.getenv("SERPER_API_KEY")

if not OPENAI_API_KEY or not SERPER_API_KEY:
    st.error("Missing API Keys! Please check your .env file.")
    st.stop()

client = OpenAI(api_key=OPENAI_API_KEY)

# ------------------------------------------------------------
# 2. LOAD KNOWLEDGE BASE EMBEDDINGS
# ------------------------------------------------------------
@st.cache_resource
def load_knowledge_base():
    embedding_file = "data/embeddings/knowledge_embeddings.json"
    with open(embedding_file, "r", encoding="utf-8") as file:
        return json.load(file)

embedding_data = load_knowledge_base()

# UI Headers
st.title("🤖 TicketPilot — AI Support Desk")
st.caption("Autonomous Multimodal Agent System (RAG + Validator + Web Search)")

# Initialize session chat messages
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display previous conversation
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.write(msg["content"])
        if "meta" in msg:
            with st.expander("🔍 Agent Diagnostic Trace"):
                st.json(msg["meta"])

# ------------------------------------------------------------
# 3. INTERACTIVE CHAT ENGINE
# ------------------------------------------------------------
if user_question := st.chat_input("Ask your support question..."):
    # Append & show user query
    st.session_state.messages.append({"role": "user", "content": user_question})
    with st.chat_message("user"):
        st.write(user_question)

    with st.chat_message("assistant"):
        
        # --- AGENT 1: RAG RETRIEVAL & ANSWER ---
        with st.spinner("🤖 Agent 1: Searching local knowledge base..."):
            emb_resp = client.embeddings.create(
                model="text-embedding-3-small",
                input=user_question
            )
            q_emb = emb_resp.data[0].embedding

            results = []
            for item in embedding_data:
                score = cosine_similarity([q_emb], [item["embedding"]])[0][0]
                results.append({
                    "section_title": item["section_title"],
                    "text": item["text"],
                    "score": float(score)
                })
            results.sort(key=lambda x: x["score"], reverse=True)
            top_results = results[:3]

            knowledge_context = ""
            for r in top_results:
                knowledge_context += f"\n\n--- {r['section_title']} ---\n{r['text']}"

            agent1_system_prompt = """
You are Agent 1 of TicketPilot, an AI customer support system.
Answer the customer's question using ONLY the provided knowledge base.
Rules:
1. Use only the provided knowledge base.
2. Do not invent information.
3. If the knowledge base does not contain enough information, clearly say so.
4. Give a clear, concise, and customer-friendly answer.
"""
            agent1_resp = client.chat.completions.create(
                model="gpt-4o-mini",
                temperature=0,
                messages=[
                    {"role": "system", "content": agent1_system_prompt},
                    {"role": "user", "content": f"Customer Question:\n{user_question}\n\nKnowledge Base:\n{knowledge_context}"}
                ]
            )
            agent1_answer = agent1_resp.choices[0].message.content.strip()

        # --- AGENT 2: STRICT VALIDATOR ---
        with st.spinner("🔍 Agent 2: Validating confidence score..."):
            agent2_system_prompt = """
You are Agent 2, the strict Validator of TicketPilot.
Your job is to decide whether Agent 1 can safely answer the customer's question using ONLY the provided knowledge base.

Rules:
1. Determine whether the knowledge base actually contains information that answers the customer's exact question.
2. If the requested information is NOT present in the knowledge base, confidence must be below 70 (score 0-39).
3. If Agent 1 says it does not have enough information, confidence must be below 70.
4. Questions about latest news, external government laws, policies, or general knowledge not explicitly in the docs must receive below 70.
5. Do NOT give a high score simply because Agent 1 honestly says it does not know.
6. If the knowledge base directly supports the answer, confidence can be 70-100.
7. If confidence_score >= 70 -> decision = "ANSWER_APPROVED"
8. If confidence_score < 70 -> decision = "SEND_TO_AGENT_3"

Return ONLY valid JSON format:
{
    "confidence_score": 0,
    "decision": "ANSWER_APPROVED" or "SEND_TO_AGENT_3",
    "reason": "short explanation"
}
"""
            agent2_resp = client.chat.completions.create(
                model="gpt-4o-mini",
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": agent2_system_prompt},
                    {"role": "user", "content": f"Customer Question:\n{user_question}\n\nKnowledge Base:\n{knowledge_context}\n\nAgent 1 Answer:\n{agent1_answer}"}
                ]
            )

            try:
                validation = json.loads(agent2_resp.choices[0].message.content.strip())
                confidence_score = int(validation["confidence_score"])
                decision = validation["decision"]
                reason = validation.get("reason", "")
            except Exception as e:
                confidence_score = 0
                decision = "SEND_TO_AGENT_3"
                reason = f"Parsing error: {e}"

        # --- AGENT 3: WEB SEARCH & SYNTHESIS ---
        final_answer = agent1_answer
        web_triggered = False

        if decision == "SEND_TO_AGENT_3":
            web_triggered = True
            with st.spinner("🌐 Agent 3: Searching web & synthesizing answer..."):
                serper_url = "https://google.serper.dev/search"
                serper_headers = {
                    "X-API-KEY": SERPER_API_KEY,
                    "Content-Type": "application/json",
                    "User-Agent": "Mozilla/5.0"
                }
                serper_payload = {"q": user_question}

                try:
                    serper_response = requests.post(serper_url, headers=serper_headers, json=serper_payload, timeout=30)
                    serper_data = serper_response.json()
                    organic_results = serper_data.get("organic", [])
                except Exception as e:
                    organic_results = []

                web_context = ""
                for index, result in enumerate(organic_results[:5], start=1):
                    web_context += f"\n--- WEB RESULT {index} ---\nTitle: {result.get('title', '')}\nSnippet: {result.get('snippet', '')}\n"

                if not web_context.strip():
                    final_answer = "I could not find reliable information in the local knowledge base or web search."
                else:
                    agent3_system_prompt = """
You are Agent 3 of TicketPilot.
Synthesize the company knowledge base and recent web results into a final customer answer.
Rules:
1. Use web search for missing/external info and knowledge base for internal company info.
2. Give a clear, helpful, customer-friendly final response.
3. Do not mention Agent 1, Agent 2, confidence scores, or internal processes.
"""
                    agent3_resp = client.chat.completions.create(
                        model="gpt-4o-mini",
                        temperature=0,
                        messages=[
                            {"role": "system", "content": agent3_system_prompt},
                            {"role": "user", "content": f"Customer Question:\n{user_question}\n\nCompany KB:\n{knowledge_context}\n\nAgent 1 Answer:\n{agent1_answer}\n\nWeb Results:\n{web_context}"}
                        ]
                    )
                    final_answer = agent3_resp.choices[0].message.content.strip()

        # Display Final Result
        st.write(final_answer)

        # Trace metadata
        meta_info = {
            "Agent 2 Confidence": f"{confidence_score}%",
            "Threshold": "70%",
            "Decision": decision,
            "Web Search Triggered": web_triggered,
            "Validator Reason": reason
        }
        with st.expander("🔍 Agent Diagnostic Trace"):
            st.json(meta_info)

        # Log Ticket to Google Sheets
        log_ticket(
            question=user_question,
            answer=final_answer,
            score=confidence_score,
            decision=decision,
            web_triggered=web_triggered,
            status="Answered"
        )

        # Store in session state
        st.session_state.messages.append({
            "role": "assistant",
            "content": final_answer,
            "meta": meta_info
        })