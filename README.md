
# Appointment System API

A RESTful API for managing businesses, services, customers, and appointments built with Flask and MySQL.

## Features

- **Business Management** - Create, read, update, and delete businesses
- **Service Management** - Manage services with configurable durations and pricing
- **Customer Management** - Store and manage customer information
- **Appointment Scheduling** - Book, reschedule, and cancel appointments
- **Service Hours** - Set specific operating hours for each service
- **Availability Checking** - Check available time slots for services
- **Phone Number Management** - Associate multiple phone numbers with businesses
- **Timezone Support** - Full timezone awareness for scheduling

## Prerequisites

- Python 3.8+
- MySQL 8.0+
- pip (Python package manager)

## Getting Started

### 1. Clone the Repository

```bash
git clone <repository-url>
cd windsurf-01
```

### 2. Set Up Environment Variables

Create a `.env` file in the project root with the following variables:

```env
# Database Configuration
DB_HOST=localhost
DB_PORT=3308
DB_NAME=appointment_system
DB_USER=root
DB_PASSWORD=

# Flask Configuration
FLASK_APP=appointment_system/app.py
FLASK_ENV=development
```

### 3. Install Dependencies

```bash
pip install -r appointment_system/requirements.txt
```

### 4. Set Up Database

1. Start your MySQL server
2. Run the database schema:

```bash
mysql -u root -p < db/schema.sql
```

### 5. Run the Application

```bash
# Run in development mode
flask run --debug
```

The API will be available at `http://localhost:5000`

## API Documentation

### Base URL
`http://localhost:5000`

### Authentication
Currently, the API does not require authentication. This will be added in a future release.

### Response Format
All responses are in JSON format.

### Error Handling

Standard HTTP status codes are used to indicate success or failure:

- `200 OK` - Request successful
- `201 Created` - Resource created successfully
- `400 Bad Request` - Invalid request data
- `404 Not Found` - Resource not found
- `500 Internal Server Error` - Server error

Error responses include a JSON object with an error message:

```json
{
  "error": "Error message",
  "message": "Detailed error description"
}
```

## API Endpoints

### Base URL
All endpoints are relative to the base URL: `http://localhost:5000`

### Authentication
Currently, the API does not require authentication. This will be added in a future release.

### Response Format
All responses are in JSON format.

### Error Handling

Standard HTTP status codes are used to indicate success or failure:

- `200 OK` - Request successful
- `201 Created` - Resource created successfully
- `400 Bad Request` - Invalid request data
- `404 Not Found` - Resource not found
- `409 Conflict` - Resource conflict (e.g., duplicate entry)
- `500 Internal Server Error` - Server error

Error responses include a JSON object with an error message:

```json
{
  "error": "Error message",
  "message": "Detailed error description"
}
```

### Health Check

#### Check API Status
```http
GET /api/health
```

**Response**
```json
{
  "status": "healthy",
  "timestamp": "2023-01-01T00:00:00.000000",
  "service": "appointment-system-api"
}
```

---

### Businesses

#### Get All Businesses
```http
GET /api/businesses
```

**Response**
```json
[
  {
    "id": 1,
    "name": "Sample Business",
    "description": "A sample business",
    "timezone": "America/New_York",
    "created_at": "2023-01-01T00:00:00",
    "updated_at": "2023-01-01T00:00:00"
  }
]
```

#### Get a Specific Business
```http
GET /api/businesses/{id}
```

**Parameters**
- `id` (required) - The ID of the business

**Response**
```json
{
  "id": 1,
  "name": "Sample Business",
  "description": "A sample business",
  "timezone": "America/New_York",
  "created_at": "2023-01-01T00:00:00",
  "updated_at": "2023-01-01T00:00:00"
}
```

#### Create a Business
```http
POST /api/businesses
Content-Type: application/json

{
  "name": "New Business",
  "description": "A new business",
  "timezone": "America/New_York"
}
```

**Request Body**
- `name` (required) - Name of the business
- `description` (optional) - Business description
- `timezone` (optional, default: "UTC") - Business timezone

**Response**
```json
{
  "id": 2,
  "name": "New Business",
  "description": "A new business",
  "timezone": "America/New_York",
  "created_at": "2023-01-01T00:00:00",
  "updated_at": "2023-01-01T00:00:00"
}
```

#### Update a Business
```http
PUT /api/businesses/{id}
Content-Type: application/json

{
  "name": "Updated Business Name",
  "description": "Updated description"
}
```

**Parameters**
- `id` (required) - The ID of the business to update

**Request Body**
- `name` (optional) - Updated business name
- `description` (optional) - Updated business description
- `timezone` (optional) - Updated timezone

**Response**
```json
{
  "id": 1,
  "name": "Updated Business Name",
  "description": "Updated description",
  "timezone": "America/New_York",
  "created_at": "2023-01-01T00:00:00",
  "updated_at": "2023-01-01T01:00:00"
}
```

#### Delete a Business
```http
DELETE /api/businesses/{id}
```

**Parameters**
- `id` (required) - The ID of the business to delete

**Response**
```json
{
  "message": "Business deleted successfully"
}
```

## Development

### Project Structure

```
appointment_system/
├── __init__.py
├── app.py                 # Flask application factory
├── db_utils.py           # Database utilities
├── requirements.txt       # Production dependencies
├── requirements-dev.txt   # Development dependencies
└── routes/
    ├── __init__.py
    └── businesses.py     # Business-related routes
```

### Running Tests

```bash
# Install test dependencies
pip install -r appointment_system/requirements-dev.txt

# Run tests
pytest
```

### Code Style

This project follows PEP 8 style guidelines. Use the following tools to maintain code quality:

```bash
# Run linter
flake8

# Run formatter
black .
```

---

### Services

#### Get All Services for a Business
```http
GET /api/businesses/{business_id}/services
```

**Parameters**
- `business_id` (required) - The ID of the business

**Response**
```json
[
  {
    "id": 1,
    "business_id": 1,
    "name": "Haircut",
    "description": "Basic haircut service",
    "duration_minutes": 60,
    "price": 30.00,
    "is_active": true,
    "created_at": "2023-01-01T00:00:00",
    "updated_at": "2023-01-01T00:00:00",
    "service_hours": [
      {
        "day_of_week": 1,
        "start_time": "09:00:00",
        "end_time": "17:00:00",
        "is_available": true
      },
      {
        "day_of_week": 2,
        "start_time": "09:00:00",
        "end_time": "17:00:00",
        "is_available": true
      }
    ]
  }
]
```

#### Get a Specific Service
```http
GET /api/businesses/{business_id}/services/{service_id}
```

**Parameters**
- `business_id` (required) - The ID of the business
- `service_id` (required) - The ID of the service

**Response**
```json
{
  "id": 1,
  "business_id": 1,
  "name": "Haircut",
  "description": "Basic haircut service",
  "duration_minutes": 60,
  "price": 30.00,
  "is_active": true,
  "created_at": "2023-01-01T00:00:00",
  "updated_at": "2023-01-01T00:00:00",
  "service_hours": [
    {
      "day_of_week": 1,
      "start_time": "09:00:00",
      "end_time": "17:00:00",
      "is_available": true
    }
  ]
}
```

#### Create a Service
```http
POST /api/businesses/{business_id}/services
Content-Type: application/json

{
  "name": "Beard Trim",
  "description": "Professional beard trimming",
  "duration_minutes": 30,
  "price": 20.00,
  "is_active": true,
  "service_hours": [
    {
      "day_of_week": 1,
      "start_time": "09:00:00",
      "end_time": "17:00:00",
      "is_available": true
    }
  ]
}
```

**Request Body**
- `name` (required) - Name of the service
- `description` (optional) - Service description
- `duration_minutes` (required) - Duration of the service in minutes
- `price` (required) - Price of the service
- `is_active` (optional, default: true) - Whether the service is active
- `service_hours` (optional) - List of service hours

**Response**
```json
{
  "id": 2,
  "business_id": 1,
  "name": "Beard Trim",
  "description": "Professional beard trimming",
  "duration_minutes": 30,
  "price": 20.00,
  "is_active": true,
  "created_at": "2023-01-01T00:00:00",
  "updated_at": "2023-01-01T00:00:00",
  "service_hours": [
    {
      "id": 1,
      "service_id": 2,
      "day_of_week": 1,
      "start_time": "09:00:00",
      "end_time": "17:00:00",
      "is_available": true,
      "created_at": "2023-01-01T00:00:00",
      "updated_at": "2023-01-01T00:00:00"
    }
  ]
}
```

#### Update a Service
```http
PUT /api/businesses/{business_id}/services/{service_id}
Content-Type: application/json

{
  "name": "Updated Service Name",
  "price": 25.00,
  "service_hours": [
    {
      "day_of_week": 1,
      "start_time": "10:00:00",
      "end_time": "18:00:00",
      "is_available": true
    }
  ]
}
```

**Parameters**
- `business_id` (required) - The ID of the business
- `service_id` (required) - The ID of the service to update

**Request Body**
- `name` (optional) - Name of the service
- `description` (optional) - Service description
- `duration_minutes` (optional) - Duration of the service in minutes
- `price` (optional) - Price of the service
- `is_active` (optional) - Whether the service is active
- `service_hours` (optional) - List of service hours (replaces all existing hours)

#### Delete a Service
```http
DELETE /api/businesses/{business_id}/services/{service_id}
```

**Parameters**
- `business_id` (required) - The ID of the business
- `service_id` (required) - The ID of the service to delete

**Response**
```json
{
  "message": "Service deleted successfully"
}
```

---

### Customers

#### Get All Customers
```http
GET /api/customers
```

**Query Parameters**
- `phone_number` (optional) - Filter by phone number
- `email` (optional) - Filter by email

**Response**
```json
[
  {
    "id": 1,
    "phone_number": "+1234567890",
    "first_name": "John",
    "last_name": "Doe",
    "email": "john@example.com",
    "created_at": "2023-01-01T00:00:00",
    "updated_at": "2023-01-01T00:00:00",
    "business_ids": [1, 2]
  }
]
```

#### Get a Specific Customer
```http
GET /api/customers/{id}
```

**Parameters**
- `id` (required) - The ID of the customer

**Response**
```json
{
  "id": 1,
  "phone_number": "+1234567890",
  "first_name": "John",
  "last_name": "Doe",
  "email": "john@example.com",
  "created_at": "2023-01-01T00:00:00",
  "updated_at": "2023-01-01T00:00:00",
  "business_ids": [1, 2]
}
```

#### Create a Customer
```http
POST /api/customers
Content-Type: application/json

{
  "phone_number": "+1234567890",
  "first_name": "John",
  "last_name": "Doe",
  "email": "john@example.com",
  "business_ids": [1, 2]
}
```

**Request Body**
- `phone_number` (required) - Customer's phone number
- `first_name` (optional) - Customer's first name
- `last_name` (optional) - Customer's last name
- `email` (optional) - Customer's email address
- `business_ids` (optional) - List of business IDs the customer is associated with

#### Update a Customer
```http
PUT /api/customers/{id}
Content-Type: application/json

{
  "first_name": "Johnny",
  "business_ids": [1, 3]
}
```

**Parameters**
- `id` (required) - The ID of the customer to update

**Request Body**
- `phone_number` (optional) - Customer's phone number
- `first_name` (optional) - Customer's first name
- `last_name` (optional) - Customer's last name
- `email` (optional) - Customer's email address
- `business_ids` (optional) - List of business IDs the customer is associated with (replaces all existing associations)

#### Delete a Customer
```http
DELETE /api/customers/{id}
```

**Parameters**
- `id` (required) - The ID of the customer to delete

**Response**
```json
{
  "message": "Customer deleted successfully"
}
```

---

### Appointments

#### Get All Appointments for a Business
```http
GET /api/businesses/{business_id}/appointments
```

**Query Parameters**
- `start_date` (optional) - Filter appointments on or after this date (YYYY-MM-DD)
- `end_date` (optional) - Filter appointments on or before this date (YYYY-MM-DD)
- `status` (optional) - Filter by status (scheduled, completed, cancelled)
- `customer_id` (optional) - Filter by customer ID

**Response**
```json
[
  {
    "id": 1,
    "business_id": 1,
    "customer_id": 1,
    "service_id": 1,
    "scheduled_time": "2023-01-01T10:00:00",
    "end_time": "2023-01-01T11:00:00",
    "status": "scheduled",
    "notes": "First-time customer",
    "created_at": "2023-01-01T00:00:00",
    "updated_at": "2023-01-01T00:00:00",
    "first_name": "John",
    "last_name": "Doe",
    "phone_number": "+1234567890",
    "email": "john@example.com",
    "service_name": "Haircut",
    "duration_minutes": 60,
    "price": 30.00
  }
]
```

#### Get a Specific Appointment
```http
GET /api/businesses/{business_id}/appointments/{appointment_id}
```

**Parameters**
- `business_id` (required) - The ID of the business
- `appointment_id` (required) - The ID of the appointment

**Response**
```json
{
  "id": 1,
  "business_id": 1,
  "customer_id": 1,
  "service_id": 1,
  "scheduled_time": "2023-01-01T10:00:00",
  "end_time": "2023-01-01T11:00:00",
  "status": "scheduled",
  "notes": "First-time customer",
  "created_at": "2023-01-01T00:00:00",
  "updated_at": "2023-01-01T00:00:00",
  "first_name": "John",
  "last_name": "Doe",
  "phone_number": "+1234567890",
  "email": "john@example.com",
  "service_name": "Haircut",
  "duration_minutes": 60,
  "price": 30.00
}
```

#### Create an Appointment
```http
POST /api/businesses/{business_id}/appointments
Content-Type: application/json

{
  "customer_id": 1,
  "service_id": 1,
  "scheduled_time": "2023-01-01T10:00:00",
  "notes": "First-time customer"
}
```

**Request Body**
- `customer_id` (required) - The ID of the customer
- `service_id` (required) - The ID of the service
- `scheduled_time` (required) - The scheduled start time (ISO 8601 format)
- `notes` (optional) - Any notes about the appointment

#### Update an Appointment
```http
PUT /api/businesses/{business_id}/appointments/{appointment_id}
Content-Type: application/json

{
  "status": "completed",
  "notes": "Customer was satisfied with the service"
}
```

**Parameters**
- `business_id` (required) - The ID of the business
- `appointment_id` (required) - The ID of the appointment to update

**Request Body**
- `service_id` (optional) - The ID of the service
- `scheduled_time` (optional) - The new scheduled start time (ISO 8601 format)
- `status` (optional) - New status (scheduled, completed, cancelled)
- `notes` (optional) - Updated notes about the appointment

#### Delete an Appointment
```http
DELETE /api/businesses/{business_id}/appointments/{appointment_id}
```

**Parameters**
- `business_id` (required) - The ID of the business
- `appointment_id` (required) - The ID of the appointment to delete

**Response**
```json
{
  "message": "Appointment deleted successfully"
}
```

#### Check Service Availability
```http
GET /api/businesses/{business_id}/appointments/availability?service_id=1&date=2023-01-01
```

**Query Parameters**
- `service_id` (required) - The ID of the service
- `date` (required) - The date to check availability for (YYYY-MM-DD)

**Response**
```json
{
  "date": "2023-01-01",
  "service_id": 1,
  "available_slots": [
    {
      "start": "2023-01-01T09:00:00",
      "end": "2023-01-01T10:00:00"
    },
    {
      "start": "2023-01-01T10:15:00",
      "end": "2023-01-01T11:15:00"
    }
  ]
}
```

## Deployment

For production deployment, consider using:

- Gunicorn or uWSGI as the WSGI server
- Nginx as a reverse proxy
- Environment variables for configuration
- Database connection pooling
- Proper SSL/TLS configuration
- Process manager (systemd, Supervisor, etc.)

## License

[Your License Here]

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request
