def get_contacts(conn, user_id: int, limit: int = 50) -> list[dict]:
    """
    People this user has shared a meeting with, most recent first.
    Never includes the user themselves. Cancelled meetings still count as contact.
    """
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT u.id, u.full_name, u.email, "
            "COUNT(DISTINCT m.id) AS meetings, MAX(m.start_at) AS last_met "
            "FROM meeting_participants me "
            "JOIN meetings m ON m.id = me.meeting_id "
            "JOIN meeting_participants other ON other.meeting_id = m.id AND other.user_id <> me.user_id "
            "JOIN users u ON u.id = other.user_id "
            "WHERE me.user_id = %s "
            "GROUP BY u.id, u.full_name, u.email "
            "ORDER BY last_met DESC "
            "LIMIT %s",
            (user_id, limit),
        )
        return cur.fetchall()
    finally:
        cur.close()