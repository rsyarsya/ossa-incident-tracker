CREATE TABLE IF NOT EXISTS tasks (
    id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    incident_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    request_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    create_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    title VARCHAR(160) NOT NULL,
    assignee VARCHAR(100) NOT NULL,
    status ENUM('open', 'in_progress', 'done', 'cancelled') NOT NULL DEFAULT 'open',
    version INT UNSIGNED NOT NULL DEFAULT 1,
    created_by VARCHAR(100) NOT NULL,
    created_at DATETIME(6) NOT NULL,
    archived_by VARCHAR(100),
    archived_at DATETIME(6),
    PRIMARY KEY (id),
    UNIQUE KEY task_request (incident_id, request_id),
    KEY incident_tasks (incident_id, archived_at, status)
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS task_status_history (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    task_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    old_status ENUM('open', 'in_progress', 'done', 'cancelled') NOT NULL,
    new_status ENUM('open', 'in_progress', 'done', 'cancelled') NOT NULL,
    actor_id VARCHAR(100) NOT NULL,
    actor_name VARCHAR(120) NOT NULL,
    changed_at DATETIME(6) NOT NULL,
    reason VARCHAR(500),
    KEY task_history_order (task_id, changed_at, id),
    CONSTRAINT history_task FOREIGN KEY (task_id) REFERENCES tasks (id)
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4;
