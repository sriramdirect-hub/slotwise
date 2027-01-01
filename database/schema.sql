USE slotwise_test;

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    timezone VARCHAR(50) NOT NULL DEFAULT 'Asia/Kolkata',
    time_format ENUM('12', '24') NOT NULL DEFAULT '12',
    buffer_minutes SMALLINT NOT NULL DEFAULT 0,
    public_slug VARCHAR(40) NULL UNIQUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Weekly recurring hours, e.g. Monday 09:00-18:00
CREATE TABLE IF NOT EXISTS availability_rules (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    weekday TINYINT NOT NULL,            -- 0 = Monday ... 6 = Sunday
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    CONSTRAINT fk_rules_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT chk_weekday CHECK (weekday BETWEEN 0 AND 6),
    CONSTRAINT chk_rule_time CHECK (end_time > start_time)
) ENGINE=InnoDB;

-- Date-specific changes, e.g. unavailable on 15 Jan
CREATE TABLE IF NOT EXISTS availability_overrides (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    override_date DATE NOT NULL,
    is_available BOOLEAN NOT NULL DEFAULT FALSE,
    start_time TIME NULL,
    end_time TIME NULL,
    CONSTRAINT fk_override_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Personal plans. Times are stored in UTC. The label is private and never shown to others.
CREATE TABLE IF NOT EXISTS busy_blocks (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    start_at DATETIME NOT NULL,
    end_at DATETIME NOT NULL,
    label VARCHAR(100) NULL,
    CONSTRAINT fk_busy_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT chk_busy_time CHECK (end_at > start_at),
    INDEX idx_busy_user_time (user_id, start_at)
) ENGINE=InnoDB;

-- One-on-one and group meetings. Times are stored in UTC.
CREATE TABLE IF NOT EXISTS meetings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    organizer_id INT NOT NULL,
    title VARCHAR(150) NOT NULL,
    duration_minutes SMALLINT NOT NULL,
    start_at DATETIME NOT NULL,
    end_at DATETIME NOT NULL,
    status ENUM('pending', 'confirmed', 'cancelled') NOT NULL DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_meeting_org FOREIGN KEY (organizer_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT chk_duration CHECK (duration_minutes > 0),
    CONSTRAINT chk_meeting_time CHECK (end_at > start_at),
    INDEX idx_meetings_org (organizer_id, start_at)
) ENGINE=InnoDB;

-- Who is in each meeting, their response, and any counter-proposed time.
-- This also handles invitations and group meetings (3+ people).
CREATE TABLE IF NOT EXISTS meeting_participants (
    meeting_id INT NOT NULL,
    user_id INT NOT NULL,
    response ENUM('invited', 'accepted', 'declined', 'proposed_new_time') NOT NULL DEFAULT 'invited',
    proposed_start_at DATETIME NULL,
    proposed_end_at DATETIME NULL,
    PRIMARY KEY (meeting_id, user_id),
    CONSTRAINT fk_part_meeting FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE,
    CONSTRAINT fk_part_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_part_user (user_id)
) ENGINE=InnoDB;


CREATE TABLE IF NOT EXISTS meeting_series (
    id INT AUTO_INCREMENT PRIMARY KEY,
    organizer_id INT NOT NULL,
    title VARCHAR(150) NOT NULL,
    duration_minutes SMALLINT NOT NULL,
    frequency ENUM('daily', 'weekly') NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_series_org FOREIGN KEY (organizer_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

USE slotwise;

CREATE TABLE IF NOT EXISTS reminder_log (
    meeting_id INT NOT NULL,
    user_id INT NOT NULL,
    kind ENUM('24h', '1h') NOT NULL,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (meeting_id, user_id, kind),
    CONSTRAINT fk_rem_meeting FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE,
    CONSTRAINT fk_rem_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

USE slotwise_test;

CREATE TABLE IF NOT EXISTS reminder_log (
    meeting_id INT NOT NULL,
    user_id INT NOT NULL,
    kind ENUM('24h', '1h') NOT NULL,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (meeting_id, user_id, kind),
    CONSTRAINT fk_rem_meeting FOREIGN KEY (meeting_id) REFERENCES meetings(id) ON DELETE CASCADE,
    CONSTRAINT fk_rem_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;