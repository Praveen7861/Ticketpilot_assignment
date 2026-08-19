import gspread
from google.oauth2.service_account import Credentials
from datetime import datetime
import traceback

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive"
]

SPREADSHEET_URL = "https://docs.google.com/spreadsheets/d/1QPZJG79ZD-OffFS-nn9s87-klumF67cR6sXIh5DLOnQ/edit?gid=0#gid=0"

def get_sheet():
    creds = Credentials.from_service_account_file("credentials.json", scopes=SCOPES)
    client = gspread.authorize(creds)
    sheet = client.open_by_url(SPREADSHEET_URL).sheet1
    return sheet

def log_ticket(question, answer, score, decision, web_triggered, status="Answered"):
    try:
        sheet = get_sheet()
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        row_data = [timestamp, question, answer, score, decision, str(web_triggered), status]
        sheet.append_row(row_data)
        print("Logged to Google Sheet successfully!")
    except Exception as e:
        print("--- EXACT ERROR DETAILS ---")
        traceback.print_exc()

if __name__ == "__main__":
    log_ticket(
        question="Test Question",
        answer="Test Answer from TicketPilot",
        score=95,
        decision="ANSWER_APPROVED",
        web_triggered=False,
        status="Answered"
    )