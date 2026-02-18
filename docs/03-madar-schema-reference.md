# Madar Database Schema Reference

## Database Configuration

- **Engine**: PostgreSQL 12+
- **Schema**: `madar_schema` (from DB_SCHEMA env var)
- **ORM**: TypeORM 0.3.11
- **Total Entities**: 140+
- **Naming Convention**: snake_case columns (TypeORM default)
- **Soft Delete**: Many entities use `deleted_at` column
- **Timestamps**: Most entities have `created_at`, `updated_at`
- **Primary Keys**: UUID type (most entities)

---

## Core Entities & Relations

### Users
```
users
  - id (uuid, PK)
  - email (varchar)
  - password (varchar)
  - userType (enum: admin, customer, fleet, driver)
  - phone (varchar)
  - name (varchar)
  - is_active (boolean)
  - created_at (timestamp)
  - updated_at (timestamp)
  - deleted_at (timestamp, soft delete)
```
**Relations**: User -> UserDevice (one-to-many), User -> UsersLocations (one-to-many)

### Shipments (Core Business Entity)
```
shipments
  - id (uuid, PK)
  - shipment_number (varchar, unique)
  - status (enum)
  - customer_id (uuid, FK -> customers.id)
  - fleet_id (uuid, FK -> fleets.id)
  - driver_id (uuid, FK -> drivers.id)
  - truck_id (uuid, FK -> trucks.id)
  - pickup_location_id (uuid, FK -> locations.id)
  - dropoff_location_id (uuid, FK -> locations.id)
  - price (decimal)
  - total_distance (decimal, precision & scale)
  - weight (decimal)
  - shipment_type (enum)
  - notes (text)
  - created_at (timestamp)
  - updated_at (timestamp)
  - deleted_at (timestamp, soft delete)
  - [40+ more columns]
```
**Relations**:
- Shipment -> Customer (many-to-one)
- Shipment -> Fleet (many-to-one)
- Shipment -> Driver (many-to-one)
- Shipment -> Truck (many-to-one)
- Shipment -> Location (pickup, many-to-one)
- Shipment -> Location (dropoff, many-to-one)
- Shipment -> ShipmentHistory (one-to-many)
- Shipment -> Invoice (one-to-many)
- Shipment -> Order (many-to-one)

### Customers
```
customers
  - id (uuid, PK)
  - name (varchar)
  - company_name (varchar)
  - email (varchar)
  - phone (varchar)
  - user_id (uuid, FK -> users.id)
  - is_active (boolean)
  - created_at, updated_at, deleted_at
```
**Relations**: Customer -> User (many-to-one), Customer -> Shipment (one-to-many), Customer -> Contract (one-to-many)

### Fleets (Carriers)
```
fleets
  - id (uuid, PK)
  - name (varchar)
  - company_name (varchar)
  - user_id (uuid, FK -> users.id)
  - is_active (boolean)
  - created_at, updated_at, deleted_at
```
**Relations**: Fleet -> User (many-to-one), Fleet -> Driver (one-to-many), Fleet -> Truck (one-to-many), Fleet -> Shipment (one-to-many)

### Drivers
```
drivers
  - id (uuid, PK)
  - name (varchar)
  - phone (varchar)
  - user_id (uuid, FK -> users.id)
  - fleet_id (uuid, FK -> fleets.id)
  - is_active (boolean)
  - created_at, updated_at, deleted_at
```
**Relations**: Driver -> Fleet (many-to-one), Driver -> Truck (many-to-many via DriverTruck), Driver -> Shipment (one-to-many)

### Trucks
```
trucks
  - id (uuid, PK)
  - plate_number (varchar)
  - truck_type_id (uuid, FK -> truck_types.id)
  - truck_brand_id (uuid, FK -> truck_brands.id)
  - fleet_id (uuid, FK -> fleets.id)
  - is_active (boolean)
  - created_at, updated_at, deleted_at
```

### Orders
```
orders
  - id (uuid, PK)
  - order_number (varchar)
  - customer_id (uuid, FK -> customers.id)
  - status (enum)
  - created_at, updated_at, deleted_at
```
**Relations**: Order -> Customer (many-to-one), Order -> LineItem (one-to-many), Order -> Shipment (one-to-many)

### Invoices
```
invoices
  - id (uuid, PK)
  - invoice_number (varchar)
  - shipment_id (uuid, FK -> shipments.id)
  - customer_id (uuid, FK -> customers.id)
  - fleet_id (uuid, FK -> fleets.id)
  - amount (decimal)
  - status (enum)
  - created_at, updated_at, deleted_at
```

### Contracts
```
contracts
  - id (uuid, PK)
  - customer_id (uuid, FK -> customers.id)
  - fleet_id (uuid, FK -> fleets.id)
  - start_date (date)
  - end_date (date)
  - status (enum)
  - created_at, updated_at, deleted_at
```

### Locations
```
locations
  - id (uuid, PK)
  - name (varchar)
  - latitude (decimal)
  - longitude (decimal)
  - address (varchar)
  - city_id (uuid, FK -> cities.id)
  - created_at, updated_at
```

### Cities
```
cities
  - id (uuid, PK)
  - name_en (varchar)
  - name_ar (varchar)
  - country_id (uuid, FK -> countries.id)
```

### Payments
```
payments
  - id (uuid, PK)
  - invoice_id (uuid, FK -> invoices.id)
  - amount (decimal)
  - payment_method (enum)
  - status (enum)
  - created_at, updated_at
```

### Wallet
```
wallets
  - id (uuid, PK)
  - user_id (uuid, FK -> users.id)
  - balance (decimal)
  - created_at, updated_at

wallet_transactions
  - id (uuid, PK)
  - wallet_id (uuid, FK -> wallets.id)
  - amount (decimal)
  - type (enum: credit, debit)
  - created_at
```

---

## Key Business Rules

### Soft Delete
- Most entities use `deleted_at` column
- **Always add**: `WHERE deleted_at IS NULL` in queries
- Entities with soft delete: shipments, customers, fleets, drivers, trucks, orders, invoices, contracts, users

### Shipment Status Flow
- Shipments follow a status state machine
- Common statuses: pending, assigned, picked_up, in_transit, delivered, cancelled
- Status transitions are controlled by business logic

### User Types
- `admin` - Platform administrators
- `customer` - Shipping customers (companies)
- `fleet` - Carrier/transport companies
- `driver` - Truck drivers

### Data Access Patterns
- Customers can only see their own shipments
- Fleets can only see shipments assigned to them
- Drivers see only their assigned shipments
- Admins see everything

### Shipment Types
- Basic shipments
- Cement shipments (special handling)
- Order-oriented shipments
- Different pricing models per type

---

## Entity Relationship Diagram (Key Relations)

```
User (1) -----> (1) Customer
User (1) -----> (1) Fleet
User (1) -----> (1) Driver

Customer (1) -----> (*) Shipment
Fleet (1) -----> (*) Shipment
Driver (1) -----> (*) Shipment

Customer (1) -----> (*) Order
Order (1) -----> (*) LineItem
Order (1) -----> (*) Shipment

Customer (1) -----> (*) Contract
Fleet (1) -----> (*) Contract

Shipment (1) -----> (*) Invoice
Invoice (1) -----> (*) Payment

Fleet (1) -----> (*) Driver
Fleet (1) -----> (*) Truck
Driver (*) <----> (*) Truck (via DriverTruck)

Shipment (*) -----> (1) Location (pickup)
Shipment (*) -----> (1) Location (dropoff)
Location (*) -----> (1) City
City (*) -----> (1) Country

Shipment (1) -----> (*) ShipmentHistory
Shipment (1) -----> (*) ShipmentTransaction
```

---

## Common Query Patterns

### Count shipments by status
```sql
SELECT status, COUNT(*) as count
FROM madar_schema.shipments
WHERE deleted_at IS NULL
GROUP BY status;
```

### Shipments for a customer
```sql
SELECT s.*, c.name as customer_name
FROM madar_schema.shipments s
JOIN madar_schema.customers c ON s.customer_id = c.id
WHERE s.customer_id = :customerId
AND s.deleted_at IS NULL
ORDER BY s.created_at DESC
LIMIT 100;
```

### Revenue by fleet
```sql
SELECT f.name as fleet_name, SUM(i.amount) as total_revenue
FROM madar_schema.invoices i
JOIN madar_schema.fleets f ON i.fleet_id = f.id
WHERE i.deleted_at IS NULL
AND i.status = 'paid'
GROUP BY f.name
ORDER BY total_revenue DESC;
```

### Active drivers with their trucks
```sql
SELECT d.name as driver_name, t.plate_number, tt.name as truck_type
FROM madar_schema.drivers d
JOIN madar_schema.driver_trucks dt ON d.id = dt.driver_id
JOIN madar_schema.trucks t ON dt.truck_id = t.id
JOIN madar_schema.truck_types tt ON t.truck_type_id = tt.id
WHERE d.deleted_at IS NULL AND d.is_active = true
LIMIT 100;
```

### Shipment with full details
```sql
SELECT s.*,
  c.name as customer_name,
  f.name as fleet_name,
  d.name as driver_name,
  pl.name as pickup_location,
  dl.name as dropoff_location
FROM madar_schema.shipments s
LEFT JOIN madar_schema.customers c ON s.customer_id = c.id
LEFT JOIN madar_schema.fleets f ON s.fleet_id = f.id
LEFT JOIN madar_schema.drivers d ON s.driver_id = d.id
LEFT JOIN madar_schema.locations pl ON s.pickup_location_id = pl.id
LEFT JOIN madar_schema.locations dl ON s.dropoff_location_id = dl.id
WHERE s.deleted_at IS NULL
ORDER BY s.created_at DESC
LIMIT 100;
```

---

## TypeORM Configuration Reference

**File**: `d:\madar\src\config\typeorm.config.ts`

```
type: 'postgres'
host: process.env.DB_HOST
port: process.env.DB_PORT (5432)
username: process.env.DB_USERNAME
password: process.env.DB_PASSWORD
database: process.env.DB_NAME
schema: process.env.DB_SCHEMA ('madar_schema')
entities: [140+ entities]
migrations: auto-run
pool: { max: 10, min: 1 }
```

---

## Notes for AI Agent

1. **Always use schema prefix**: `madar_schema.table_name` or set `search_path`
2. **Soft delete filter**: Always add `WHERE deleted_at IS NULL` unless explicitly asking for deleted records
3. **UUID columns**: Most IDs are UUID type, not integer
4. **Timestamps**: Use PostgreSQL timestamp comparison for date queries
5. **Enum columns**: Status fields use string enums, not numeric
6. **Column naming**: snake_case (TypeORM default)
7. **JOINs**: Always use explicit JOIN syntax, never implicit
8. **LIMIT**: Always include LIMIT to prevent large result sets
