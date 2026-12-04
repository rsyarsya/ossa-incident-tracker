CREATE TABLE IF NOT EXISTS incident_operations (
    incident_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL PRIMARY KEY,
    state ENUM('open', 'closing', 'closed', 'deleting', 'deleted') NOT NULL DEFAULT 'open',
    operation_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin,
    payload JSON
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4;
