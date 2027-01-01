from modules.notifications import meeting_request_message, send_email

msg = meeting_request_message(
    "sriram.direct@gmail.com", "Alice", "Test meeting", "4 Jan 2027, 10:00 IST"
)
send_email(msg)
print("Email sent")