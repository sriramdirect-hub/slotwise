import pytest

from modules.notifications import meeting_request_message, meeting_response_message


def test_request_email_goes_to_invitee_with_title():
    msg = meeting_request_message("bob@test.com", "Alice", "Project sync", "4 Jan 2027, 10:00 AM")
    assert msg["To"] == "bob@test.com"
    assert "Project sync" in msg["Subject"]


def test_response_subject_names_the_responder():
    msg = meeting_response_message("alice@test.com", "Bob", "Project sync", "accepted")
    assert msg["Subject"] == "Bob accepted 'Project sync'"


def test_unknown_response_is_rejected():
    with pytest.raises(ValueError):
        meeting_response_message("alice@test.com", "Bob", "Project sync", "maybe")


def test_request_has_html_button_and_plain_text_link():
    msg = meeting_request_message(
        "bob@test.com", "Alice", "Project sync", "4 Jan 2027, 10:00 AM", "http://example.com/dashboard"
    )
    html = msg.get_body(preferencelist=("html",)).get_content()
    text = msg.get_body(preferencelist=("plain",)).get_content()
    assert 'href="http://example.com/dashboard"' in html
    assert "Review request" in html
    assert "http://example.com/dashboard" in text


def test_user_text_is_escaped_in_html():
    msg = meeting_request_message("bob@test.com", "Alice", "<script>x</script>", "4 Jan 2027", "http://example.com")
    html = msg.get_body(preferencelist=("html",)).get_content()
    assert "<script>x</script>" not in html
    assert "&lt;script&gt;" in html