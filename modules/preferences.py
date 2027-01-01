BUFFER_CHOICES = (0, 5, 10, 15, 30)


def get_buffer_minutes(conn, user_id: int) -> int:
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT buffer_minutes FROM users WHERE id = %s", (user_id,))
        row = cur.fetchone()
        return row["buffer_minutes"] if row else 0
    finally:
        cur.close()


def set_buffer_minutes(conn, user_id: int, minutes: int) -> None:
    if minutes not in BUFFER_CHOICES:
        raise ValueError("Choose a buffer of 0, 5, 10, 15 or 30 minutes")
    cur = conn.cursor()
    try:
        cur.execute("UPDATE users SET buffer_minutes = %s WHERE id = %s", (minutes, user_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()