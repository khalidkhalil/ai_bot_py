# Madar NestJS Platform - Complete Codebase Analysis

## 1. Project Overview

- **Location**: `d:\madar`
- **Framework**: NestJS 9.2.1 (TypeScript 4.9.4)
- **Author**: AbdelRahman Nasr
- **Version**: 2.0.0
- **Domain**: Logistics & shipment management platform

## 2. Technology Stack

| Component | Technology | Version |
|-----------|-----------|---------|
| Framework | NestJS | 9.2.1 |
| Language | TypeScript | 4.9.4 |
| Database | PostgreSQL | 12+ (pg 8.6.0) |
| ORM | TypeORM | 0.3.11 |
| Cache | Redis | ioredis 5.4.1 |
| Message Queue | RabbitMQ | amqplib 0.10.3 |
| Job Queue | BullMQ | 5.35.0 |
| WebSocket | Socket.io | 4.8.1 |
| AI | OpenAI | 4.98.0 |
| Monitoring | OpenTelemetry + Jaeger | - |
| Error Tracking | Sentry | - |
| Auth | JWT + Passport | - |
| API Docs | Swagger/OpenAPI | - |
| Container | Docker + pm2 | - |

## 3. Project Structure

```
d:\madar\
├── src/
│   ├── app.module.ts              # Main module (89+ module imports)
│   ├── main.ts                    # Application bootstrap
│   ├── config/
│   │   └── typeorm.config.ts      # Database configuration (140+ entities)
│   ├── common/
│   │   └── constants.ts           # All constants, API routes, secrets
│   ├── middleware/
│   │   ├── auth.middleware.ts      # JWT auth + SECRET_KEY_AUTH bypass
│   │   ├── audit-logger.middleware.ts
│   │   ├── temp-token.middleware.ts
│   │   └── optional-auth.middleware.ts
│   ├── module/
│   │   ├── auth/                  # Authentication module
│   │   ├── open-ai/               # Current OpenAI chatbot
│   │   ├── shipment/              # Core shipment module (largest)
│   │   ├── customer/              # Customer management
│   │   ├── fleet/                 # Fleet/carrier management
│   │   ├── driver/                # Driver management
│   │   ├── data/                  # Entities + Repositories
│   │   │   ├── entity/            # 140+ TypeORM entities
│   │   │   └── repository/        # 80+ custom repositories
│   │   └── [70+ other modules]
│   ├── migration/                 # TypeORM migrations
│   └── i18n/                      # Translations (en, ar, ur)
├── dist/                          # Compiled output
├── public/                        # Static assets
├── docs/                          # Documentation
├── scripts/                       # Utility scripts
├── docker-compose.yaml
├── Dockerfile
├── package.json
└── .env files (.env, .env.default, .env.b2csplit.*)
```

## 4. All Modules (89 total)

### Core Infrastructure
- `AuthModule` - JWT authentication, OTP, password expiration
- `UserModule` - User management (admin, customer, fleet, driver)
- `DataModule` - All entities and repositories
- `SharedModule` - Shared services and utilities
- `CachingModule` - Redis caching layer
- `RmqModule` - RabbitMQ message queue integration
- `MediaModule` - File upload/download (Azure Blob Storage)
- `EmailModule` - Email via Mailgun/Nodemailer

### Core Business
- `ShipmentModule` - **Largest module** (268KB service) - shipment CRUD, lifecycle, pricing
- `CustomerModule` - Customer companies management
- `FleetModule` - Carrier/transport companies
- `DriverModule` - Driver records and management
- `TruckModule` - Vehicle information
- `OrderModule` - Customer orders
- `InvoiceModule` - Billing and invoicing
- `PaymentModule` - Payment processing
- `ContractModule` - Customer-fleet agreements
- `WalletModule` - Wallet and transactions

### Logistics
- `ShipmentRoutingModule` - Route optimization
- `ShipmentPerformanceConfigModule` - SLA and performance tracking
- `ShipmentRuleModule` - Business rules engine
- `LocationModule` - Geographic data
- `CityModule` - City management
- `GeofencingModule` - Geofencing
- `DistancModule` - Distance calculations
- `HeatmapAreasModule` - Geographic heatmaps
- `BackhaulModule` - Backhaul logistics

### Integrations
- `OpenAIModule` - AI chatbot (current)
- `DaleelModule` - Daleel integration
- `BayanModule` - Bayan integration
- `WccModule` - WCC integration
- `TraccarModule` - Fleet tracking (Traccar)
- `AthrModule` - ATHR Saudi regulatory
- `IntegrationsModule` - Third-party integrations
- `WhatsAppModule` - WhatsApp notifications
- `OnlineBookingModule` - B2C online booking

### Dashboard & Analytics
- `DashboardModule` - Admin dashboard
- `CustomerDashboardModule` - Customer analytics
- `FleetDashboardModule` - Fleet analytics

### Supporting
- `AuditTrailsModule` - Audit logging
- `ExceptionLogsModule` - Error tracking
- `NotificationModule` - Push notifications
- `RatingModule` - Rating system
- `OnboardingModule` - User onboarding
- `AnnounceModule` - Announcements
- `ReleasNoteModule` - Release notes
- `HealthCheckModule` - Health checks
- `ReceiverModule` - Shipment receivers
- `ProductTypeModule` - Cargo classifications
- `MeasurementUnitModule` - Measurement units
- `TruckTypeModule`, `TruckBrandModule` - Truck metadata
- `DriverTruckAssigningLogsModule` - Driver-truck assignments
- `DriverBlockModule` - Driver blocking
- `SellerModule`, `VendorModule` - Sellers and vendors
- `LeadModule` - Sales leads
- `PartialInvoiceModule` - Partial invoicing
- `RentedTrucksContractModule` - Rented truck contracts

## 5. Database Configuration

**File**: `src/config/typeorm.config.ts`

```
- Host: DB_HOST (env)
- Port: DB_PORT (env, default 5432)
- Database: DB_NAME (env)
- Schema: DB_SCHEMA (env, default "madar_schema")
- Connection Pool: max 10, min 1 (configurable)
- Migrations: Auto-run on startup
- Entities: 140+ registered
- Idle Timeout: 30s
```

## 6. Key Entities (140+)

### User & Auth
- User, UserDevice, UsersLocations

### Shipment (Core)
- Shipment, ShipmentHistory, ShipmentLabel, ShipmentTransaction
- ShipmentRule, ShipmentTemplate, ShipmentPrice
- ShipmentPerformanceConfig, ShipmentRouting

### Customer
- Customer, CustomerConfig, CustomerPerformance

### Fleet
- Fleet, FleetConfig, FleetLog, FleetNewShipment

### Driver & Truck
- Driver, DriverTruck, DriverElm, DriverTruckAssigningLogs
- Truck, TruckType, TruckLog, TruckBrand, TruckAreaPreference

### Orders & Items
- Order, LineItem, Item

### Invoicing & Payment
- Invoice, InvoiceHistory, InvoiceTransportationPayment
- Payment, PaymentBatch
- Wallet, WalletTransaction

### Geography
- City, CityArea, Country, Location

### Contracts
- Contract, RentedTrucksContract

### Sales
- Lead, LeadRequest

### Other
- Notification, AuditTrail, ExceptionLog, Announcement
- ProductType, MeasurementUnit, Receiver, Rating

## 7. Authentication System

### JWT Authentication
- Secret: `JWT_SECRET_KEY` env var
- Refresh: `JWT_REFRESH_SECRET_KEY` env var
- Token stored in Redis: `Token#<token>` keys
- Validated in `auth.middleware.ts`

### Service-to-Service Auth (Important for AI Integration)
- **File**: `src/middleware/auth.middleware.ts` (line 36)
- If Bearer token === `SECRET_KEY_AUTH` from constants → **bypass JWT validation**
- This is how the FastAPI service authenticates with Madar

### Auth Middleware Stack
1. `TempTokenMiddleware` - Temporary tokens
2. `AuditLoggerMiddleware` - Request/response logging
3. `AuthMiddleware` - JWT validation (with SECRET_KEY bypass)
4. `OptionalAuthMiddleware` - Optional auth for public endpoints
5. `PasswordExpirationMiddleware` - Password expiration checks
6. `AuthCallbackMiddleware` - Callback authentication
7. `AuthSecretKeyMiddleware` - API secret key validation
8. `AuthGlobalSecretKeyMiddleware` - Global secret validation

## 8. Current OpenAI Integration

**Files**:
- `src/module/open-ai/openai.service.ts`
- `src/module/open-ai/openai.controller.ts`

### Current Implementation
- **Model**: gpt-4o-mini
- **Approach**: Function calling (tools)
- **Auth**: JWT (AuthGuard)
- **Language**: Arabic + English system prompt

### 7 Hardcoded Functions
1. `getShipmentStatus` - Get status by shipment ID
2. `getShipmentPrice` - Get pricing information
3. `getShipmentDetails` - Full shipment details
4. `getShipmentByCustomerCount` - Shipment count for customer
5. `getShipmentByFleetCount` - Shipment count for fleet
6. `getShipmentList` - Query shipments with date range
7. `getShipmentwithoutContract` - Find shipments without contracts

### Limitations
- Only 7 predefined queries (out of 140+ entities)
- No memory/context between messages
- No learning from patterns
- No arbitrary SQL generation
- No RAG for schema understanding

## 9. Architecture Patterns

### Design Patterns Used
- **Strategy Pattern**: Shipment types (Basic, Cement, OrderOriented)
- **Repository Pattern**: Base repository with common CRUD
- **Builder Pattern**: ShipmentBuilder, AssignShipmentBuilder
- **Service Layer**: Business logic separated from controllers
- **Event Subscribers**: TypeORM lifecycle hooks

### Message Queue (RabbitMQ)
- `RABBIT_MQ_SHIPMENT_QUEUE_NAME`
- `RABBIT_MQ_SCHEDULE_SHIPMENT_ASSIGN_QUEUE`
- `RABBIT_MQ_SHIPMENT_LIST_QUEUE_NAME`
- `DOOR_OPEN_QUEUE`
- `MISMATCH_STATUS_QUEUE`
- `FLEET_WEBHOOKS_QUEUE`

### Request Flow
1. Express middleware stack (auth, audit, error handling)
2. Global interceptors (tracing, response formatting)
3. Route-specific middleware
4. Controllers → Services → Repositories → Database

## 10. External Integrations

| Integration | Purpose |
|------------|---------|
| Google Maps | Route calculation, geocoding |
| Firebase | Push notifications |
| Traccar | Fleet GPS tracking |
| Carrieri/JTX | Carrier integration |
| ATHR | Saudi regulatory compliance |
| Daleel | - |
| Bayan | - |
| WCC | - |
| Tawakalna | Saudi traffic authority |
| Mailgun | Email delivery |
| WhatsApp | Notifications |
| Azure Blob | File storage |
| Azure OpenAI | AI (alternative to OpenAI) |

## 11. Configuration & Constants

**File**: `src/common/constants.ts`

Key constants:
- API versioning and routes
- `SECRET_KEY_AUTH` - Service-to-service auth token
- Database names and schemas
- Redis configuration
- RabbitMQ queue names
- Azure storage configuration
- External service URLs
- Email regex, phone validation patterns

## 12. Environment Variables

From `.env.default`:
```
# Database
DB_HOST=20.1.159.80
DB_PORT=5432
DB_USERNAME=postgres
DB_NAME=madar_test_db
DB_SCHEMA=madar_schema

# OpenAI
OPENAI_KEY=sk-proj-...
MODEL=gpt-4o-mini

# Azure OpenAI
AZURE_OPENAI_ENDPOINT=https://madar-openai-test.openai.azure.com
AZURE_OPENAI_API_KEY=...
AZURE_OPENAI_DEPLOYMENT=o4-mini
AZURE_OPENAI_API_VERSION=2025-01-01-preview

# Redis
REDIS_DATABASE_URL=20.84.55.153:6379,password=...

# Traccar
TRACCAR_UTILITY_URL=https://...

# Other
JWT_SECRET_KEY=...
JWT_REFRESH_SECRET_KEY=...
```

## 13. i18n Support
- Languages: English (en), Arabic (ar), Urdu (ur)
- Located in: `src/i18n/`
- Language detection: Query parameter `lang`

## 14. API Documentation
- Two Swagger docs: Madar API + YCC API (white-label)
- Bearer token auth scheme
- Path: `/api/docs`

## 15. Development Scripts

```bash
npm run build          # nest build
npm run start:dev      # nest start --watch
npm run start:debug    # nest start --debug --watch
npm run start:prod     # node dist/main
npm run test           # jest
npm run test:e2e       # jest --config e2e
npm run lint           # eslint --fix
npm run migration:generate  # TypeORM migration
npm run migration:run       # Run migrations
```

## 16. Docker Setup
- `Dockerfile`: Node.js production image with pm2
- `docker-compose.yaml`: Multi-service deployment
- Port: 3000 (default)
