#  TicketPilot — Autonomous AI Support Desk

TicketPilot is an end-to-end autonomous customer support system powered by multi-agent AI architecture. It combines local knowledge retrieval (RAG), strict confidence validation, live web search fallback, Google Sheets logging, a Streamlit web interface, and an autonomous email listener.

---

## 🚀 Key Features

* **Agent 1 (RAG Engine):** Answers queries using vectorized company knowledge base documents (`gpt-4o-mini` + `text-embedding-3-small`).
* **Agent 2 (Validator):** Strictly validates Agent 1's answers and assigns a confidence score (0–100).
* **Agent 3 (Web Fallback):** Triggers real-time web search (via Serper API) if confidence falls below 70%.
* **Audit Logging:** Automatically logs all interactions, confidence scores, decisions, and timestamps to **Google Sheets**.
* **Streamlit Web UI:** Interactive browser-based chat desk with diagnostic tracing.
* **Autonomous Email Bot:** Monitors Gmail inbox (IMAP/SMTP), filters spam, generates answers, and auto-replies to customer threads.

---

## 📁 Project Structure

```text
TicketPilot/
├── data/
│   └── embeddings/
│       └── knowledge_embeddings.json   # Vectorized knowledge base
├── app.py                              # CLI pipeline (Agent 1 + 2 + 3 + Sheets)
├── streamlit_app.py                    # Web chatbot application
├── email_bot.py                        # Autonomous Gmail listener & auto-responder
├── sheets.py                           # Google Sheets integration module
├── requirements.txt                    # Python dependencies
├── .env.example                        # Template for environment variables
└── README.md                           # Project documentation