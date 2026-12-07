IF DB_ID('hrdb') IS NULL CREATE DATABASE hrdb;
GO
USE hrdb;
GO
CREATE TABLE leave_quota (
  employee_id   VARCHAR(10)   NOT NULL,
  employee_name NVARCHAR(100) NOT NULL,
  leave_type    NVARCHAR(50)  NOT NULL,
  quota_days    DECIMAL(5,1)  NOT NULL,
  used_days     DECIMAL(5,1)  NOT NULL,
  PRIMARY KEY (employee_id, leave_type)
);
INSERT INTO leave_quota VALUES
 ('E001', N'สมชาย', N'ลาพักร้อน', 10, 4),  ('E001', N'สมชาย', N'ลาป่วย', 30, 2),  ('E001', N'สมชาย', N'ลากิจ', 3, 1),
 ('E002', N'มาลี',  N'ลาพักร้อน', 12, 10), ('E002', N'มาลี',  N'ลาป่วย', 30, 0),  ('E002', N'มาลี',  N'ลากิจ', 3, 3);
GO
-- demo only: read-only login, SELECT on this one table
CREATE LOGIN ro_hr WITH PASSWORD = 'RoHr_demo_pw1', CHECK_POLICY = OFF;
CREATE USER ro_hr FOR LOGIN ro_hr;
GRANT SELECT ON leave_quota TO ro_hr;
GO
