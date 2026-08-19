import imaplib
import smtplib
import email
from email.mime.text import MIMEText
from email.header import decode_header
import time
import os
import json
import re
import requests
from dotenv import load_dotenv
from openai import OpenAI
from sklearn.metrics.pairwise import cosine_similarity
from sheets import log_ticket

# ------------------------------------------------------------
# 1. LOAD CONFIGURATION
# ------------------------------------------------------------
load_dotenv()
EMAIL_USER = os.getenv("SUPPORT_EMAIL")
EMAIL_PASS = os.getenv("SUPPORT_EMAIL_PASSWORD")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
SERPER_API_KEY = os.getenv("SERPER_API_KEY")

if not EMAIL_USER or not EMAIL_PASS:
    print("❌ ERROR: SUPPORT_EMAIL or SUPPORT_EMAIL_PASSWORD missing in .env")
    exit()

client = OpenAI(api_key=OPENAI_API_KEY)

# Load Knowledge Base Embeddings
with open("data/embeddings/knowledge_embeddings.json", "r", encoding="utf-8") as f:
    embedding_data = json.load(f)

# Blocked Senders & Daemons to prevent infinite loops
IGNORED_SENDERS = [
    "mailer-daemon", "postmaster", "noreply", "no-reply", 
    "notification", "facebookmail.com", "academia-mail.com",
    "hostinger.com", "uber.com", "linkedin.com", "promotions"
]

def is_spam_or_daemon(from_email, subject):
    combined = (from_email + " " + subject).lower()
    if any(ignored in from_email.lower() for ignored in IGNORED_SENDERS):
        return True
    if "delivery status notification" in combined or "undelivered" in combined:
        return True
    return False

def clean_text(raw_text):
    # Remove excessive whitespace and links to keep tokens low
    cleaned = re.sub(r'http\S+', '', raw_text)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned[:1500]  # Hard truncate to safe length

# ------------------------------------------------------------
# 2. AGENT PIPELINE
# ------------------------------------------------------------
def process_ticket_query(question):
    print(f"\n📩 Processing Support Query: {question[:100]}...")

    # Truncate question for embedding safety
    safe_query = question[:1000]

    # --- Agent 1: RAG Search ---
    emb_resp = client.embeddings.create(model="text-embedding-3-small", input=safe_query)
    q_emb = emb_resp.data[0].embedding

    results = []
    for item in embedding_data:
        score = cosine_similarity([q_emb], [item["embedding"]])[0][0]
        results.append({"section_title": item["section_title"], "text": item["text"], "score": float(score)})
    results.sort(key=lambda x: x["score"], reverse=True)

    knowledge_context = "".join([f"\n\n--- {r['section_title']} ---\n{r['text']}" for r in results[:3]])

    agent1_resp = client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=0,
        messages=[
            {"role": "system", "content": "You are Agent 1 of TicketPilot. Answer using ONLY the provided knowledge base."},
            {"role": "user", "content": f"Customer Question:\n{safe_query}\n\nKnowledge Base:\n{knowledge_context}"}
        ]
    )
    agent1_answer = agent1_resp.choices[0].message.content.strip()

    # --- Agent 2: Strict Validator ---
    agent2_prompt = """
You are Agent 2, the strict Validator of TicketPilot.
Rules:
1. If the knowledge base does not contain the info, score must be below 70.
2. If Agent 1 says it doesn't know, score must be below 70.
3. Score >= 70 -> decision: "ANSWER_APPROVED", Score < 70 -> decision: "SEND_TO_AGENT_3".

Return ONLY valid JSON:
{"confidence_score": 0, "decision": "ANSWER_APPROVED", "reason": "short explanation"}
"""
    agent2_resp = client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": agent2_prompt},
            {"role": "user", "content": f"Customer Question:\n{safe_query}\n\nKB:\n{knowledge_context}\n\nAgent 1 Answer:\n{agent1_answer}"}
        ]
    )

    try:
        val = json.loads(agent2_resp.choices[0].message.content.strip())
        confidence = int(val["confidence_score"])
        decision = val["decision"]
    except:
        confidence, decision = 0, "SEND_TO_AGENT_3"

    # --- Agent 3: Web Search ---
    final_ans = agent1_answer
    web_triggered = False

    if decision == "SEND_TO_AGENT_3":
        web_triggered = True
        print("🌐 Agent 3 activated: Searching web...")
        try:
            serper_resp = requests.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": SERPER_API_KEY, "Content-Type": "application/json"},
                json={"q": safe_query[:200]},
                timeout=15
            ).json()
            web_context = "".join([f"\nTitle: {r.get('title','')}\nSnippet: {r.get('snippet','')}\n" for r in serper_resp.get("organic", [])[:3]])
        except Exception:
            web_context = ""

        agent3_resp = client.chat.completions.create(
            model="gpt-4o-mini",
            temperature=0,
            messages=[
                {"role": "system", "content": "You are Agent 3. Synthesize the company knowledge base and web results into a concise customer reply."},
                {"role": "user", "content": f"Question:\n{safe_query}\n\nKB:\n{knowledge_context}\n\nAgent 1:\n{agent1_answer}\n\nWeb Results:\n{web_context}"}
            ]
        )
        final_ans = agent3_resp.choices[0].message.content.strip()

    # Log to Google Sheets
    log_ticket(safe_query[:200], final_ans, confidence, decision, web_triggered, status="Answered")
    return final_ans

# ------------------------------------------------------------
# 3. SMTP AUTO-REPLY SENDER
# ------------------------------------------------------------
def send_email_reply(to_email, subject, reply_body, message_id=None):
    try:
        msg = MIMEText(f"Hello,\n\n{reply_body}\n\nBest regards,\nTicketPilot Autonomous Desk")
        msg["From"] = EMAIL_USER
        msg["To"] = to_email
        msg["Subject"] = "Re: " + subject if not subject.startswith("Re:") else subject

        if message_id:
            msg["In-Reply-To"] = message_id
            msg["References"] = message_id

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(EMAIL_USER, EMAIL_PASS)
            server.sendmail(EMAIL_USER, to_email, msg.as_string())
        print(f"✅ Reply successfully sent to {to_email}")
    except Exception as e:
        print(f"❌ Failed to send email: {e}")

# ------------------------------------------------------------
# 4. INBOX LISTENER LOOP
# ------------------------------------------------------------
def check_inbox():
    try:
        mail = imaplib.IMAP4_SSL("imap.gmail.com")
        mail.login(EMAIL_USER, EMAIL_PASS)
        mail.select("inbox")

        status, messages = mail.search(None, "UNSEEN")
        email_ids = messages[0].split()

        for e_id in email_ids[-3:]:  # Only check latest 3 unread
            res, msg_data = mail.fetch(e_id, "(RFC822)")
            for response_part in msg_data:
                if isinstance(response_part, tuple):
                    msg = email.message_from_bytes(response_part[1])
                    
                    # Safe Header Parsing
                    raw_subj = msg["Subject"] or "Support Inquiry"
                    decoded_subj = decode_header(raw_subj)[0][0]
                    subject = decoded_subj.decode(errors="ignore") if isinstance(decoded_subj, bytes) else str(decoded_subj)
                    from_email = email.utils.parseaddr(msg["From"])[1]
                    message_id = msg.get("Message-ID")

                    # Check Filters
                    if is_spam_or_daemon(from_email, subject):
                        print(f"⏭️ Ignored non-support email from: {from_email}")
                        continue

                    # Extract plain body
                    body = ""
                    if msg.is_multipart():
                        for part in msg.walk():
                            if part.get_content_type() == "text/plain":
                                body = part.get_payload(decode=True).decode(errors="ignore")
                                break
                    else:
                        body = msg.get_payload(decode=True).decode(errors="ignore")

                    query = clean_text(f"{subject} - {body}")
                    if not query.strip():
                        continue

                    answer = process_ticket_query(query)
                    send_email_reply(from_email, subject, answer, message_id)

        mail.logout()
    except Exception as e:
        print(f"⚠️ Inbox polling status: {e}")

if __name__ == "__main__":
    print("🚀 TicketPilot Autonomous Email Desk is active...")
    print("Monitoring inbox every 15 seconds. (Press Ctrl+C to exit)\n")
    while True:
        check_inbox()
        time.sleep(15)