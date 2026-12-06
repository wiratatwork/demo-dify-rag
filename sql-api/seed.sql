CREATE TABLE orders (id serial PRIMARY KEY, customer text, product text, amount numeric, ordered_at date);
CREATE TABLE employees (id serial PRIMARY KEY, name text, department text, hired_at date, salary numeric);
INSERT INTO orders (customer, product, amount, ordered_at) VALUES
 ('acme','widget',120.50,'2026-11-01'),('acme','gadget',80,'2026-11-15'),('globex','widget',200,'2026-11-20');
INSERT INTO employees (name, department, hired_at, salary) VALUES
 ('Somchai','IT','2022-03-01',50000),('Malee','HR','2021-07-15',45000);
-- demo only: read-only login; sales/hr queries select only the columns listed in queries.yaml (salary stays hidden)
CREATE ROLE ro LOGIN PASSWORD 'ro_demo_pw';
GRANT SELECT ON orders, employees TO ro;
