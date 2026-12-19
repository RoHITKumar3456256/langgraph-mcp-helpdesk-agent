-- HR & IT Helpdesk schema + seed data -------------------------------------

CREATE TABLE employees (
    employee_id VARCHAR(10)  PRIMARY KEY,
    name        VARCHAR(100) NOT NULL,
    department  VARCHAR(60)  NOT NULL,
    role        VARCHAR(100) NOT NULL,
    email       VARCHAR(150) NOT NULL UNIQUE,
    phone       VARCHAR(30),
    manager_id  VARCHAR(10)  REFERENCES employees (employee_id),
    join_date   DATE         NOT NULL
);

CREATE TABLE leave_balances (
    employee_id            VARCHAR(10) PRIMARY KEY REFERENCES employees (employee_id) ON DELETE CASCADE,
    annual_leave_left      INTEGER     NOT NULL CHECK (annual_leave_left >= 0),
    sick_leave_left        INTEGER     NOT NULL CHECK (sick_leave_left >= 0),
    carry_forward_eligible BOOLEAN     NOT NULL DEFAULT FALSE
);

CREATE TABLE it_assets (
    asset_id      VARCHAR(12)  PRIMARY KEY,
    employee_id   VARCHAR(10)  NOT NULL REFERENCES employees (employee_id) ON DELETE CASCADE,
    device_type   VARCHAR(40)  NOT NULL,
    model         VARCHAR(100) NOT NULL,
    serial_number VARCHAR(60)  NOT NULL UNIQUE,
    issued_date   DATE         NOT NULL
);

CREATE TABLE tickets (
    ticket_id   SERIAL       PRIMARY KEY,
    employee_id VARCHAR(10)  NOT NULL REFERENCES employees (employee_id),
    category    VARCHAR(30)  NOT NULL,
    summary     TEXT         NOT NULL,
    priority    VARCHAR(10)  NOT NULL DEFAULT 'medium'
                CHECK (priority IN ('low', 'medium', 'high', 'urgent')),
    status      VARCHAR(20)  NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'in_progress', 'resolved', 'closed')),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_assets_employee  ON it_assets (employee_id);
CREATE INDEX idx_tickets_employee ON tickets (employee_id);

-- Employees (E101 has no manager, so insert first) -------------------------
INSERT INTO employees (employee_id, name, department, role, email, phone, manager_id, join_date) VALUES
('E101', 'Aarav Sharma', 'Engineering', 'Engineering Manager',       'aarav.sharma@acmecorp.in', '+91-98765-43210', NULL,   '2019-03-04');

INSERT INTO employees (employee_id, name, department, role, email, phone, manager_id, join_date) VALUES
('E102', 'Priya Nair',   'Engineering', 'Senior Software Engineer',  'priya.nair@acmecorp.in',   '+91 98111 22334', 'E101', '2021-07-12'),
('E103', 'Rahul Mehta',  'HR',          'HR Business Partner',       'rahul.mehta@acmecorp.in',  '+91-99887-76655', 'E101', '2020-01-20'),
('E104', 'Sneha Iyer',   'Finance',     'Financial Analyst',         'sneha.iyer@acmecorp.in',   '+91 90123 45678', 'E103', '2022-11-07'),
('E105', 'Vikram Singh', 'IT',          'IT Support Engineer',       'vikram.singh@acmecorp.in', '+91-97000-11223', 'E101', '2023-05-15');

-- Leave balances (E102: 12 annual, 4 sick, eligible for carry-forward) ------
INSERT INTO leave_balances (employee_id, annual_leave_left, sick_leave_left, carry_forward_eligible) VALUES
('E101', 18, 6,  TRUE),
('E102', 12, 4,  TRUE),
('E103',  9, 8,  FALSE),
('E104', 20, 3,  TRUE),
('E105',  5, 10, FALSE);

-- IT assets -------------------------------------------------------------------
INSERT INTO it_assets (asset_id, employee_id, device_type, model, serial_number, issued_date) VALUES
('A-1001', 'E101', 'Laptop',  'MacBook Pro 14-inch (M3)',   'C02ZK3MBQ6L7',    '2023-01-16'),
('A-1002', 'E101', 'Monitor', 'Dell UltraSharp U2723QE',    'CN0XD1R274261',   '2023-01-16'),
('A-2001', 'E102', 'Laptop',  'Dell Latitude 7440',         'DL7440-5GH82K3',  '2022-08-01'),
('A-2002', 'E102', 'Headset', 'Jabra Evolve2 65',           'JBR65-77120934',  '2022-08-01'),
('A-3001', 'E103', 'Laptop',  'Lenovo ThinkPad T14 Gen 4',  'PF3XK9WQ',        '2024-02-12'),
('A-4001', 'E104', 'Laptop',  'HP EliteBook 840 G10',       '5CG3412KLP',      '2023-11-20'),
('A-5001', 'E105', 'Laptop',  'MacBook Air 13-inch (M2)',   'FVFH90QWQ6L4',    '2023-05-15'),
('A-5002', 'E105', 'Phone',   'iPhone 14',                  'DX3PL2QF1R',      '2023-05-15');

-- Existing tickets ------------------------------------------------------------
INSERT INTO tickets (employee_id, category, summary, priority, status, created_at) VALUES
('E104', 'Access',   'Need access to the shared finance drive',          'medium', 'resolved',    NOW() - INTERVAL '12 days'),
('E102', 'Hardware', 'External monitor flickers when connected to dock', 'low',    'in_progress', NOW() - INTERVAL '2 days');
