ALTER TABLE task_outcomes
    ADD COLUMN status ENUM('todo','in_progress','done','blocked') NOT NULL DEFAULT 'todo' AFTER actual_hours;

UPDATE task_outcomes SET status = IF(completed, 'done', 'in_progress');
