from flask import Blueprint, request, jsonify
from appointment_system.db_utils import db_connection_handler, execute_query
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Database configuration
DB_CONFIG = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'database': os.getenv('DB_NAME', 'appointment_system'),
    'user': os.getenv('DB_USER', 'root'),
    'password': os.getenv('DB_PASSWORD', ''),
    'port': int(os.getenv('DB_PORT', 3308))
}

bp = Blueprint('businesses', __name__, url_prefix='/api/businesses')

@bp.route('', methods=['GET'])
@db_connection_handler(DB_CONFIG)
def get_businesses(cursor, connection):
    """Get all businesses"""
    query = "SELECT * FROM businesses"
    businesses = execute_query(cursor, query)
    return jsonify(businesses), 200

@bp.route('/<int:business_id>', methods=['GET'])
@db_connection_handler(DB_CONFIG)
def get_business(cursor, connection, business_id):
    """Get a single business by ID"""
    query = "SELECT * FROM businesses WHERE id = %s"
    business = execute_query(cursor, query, (business_id,), fetch_one=True)
    
    if not business:
        return jsonify({"error": "Business not found"}), 404
        
    return jsonify(business), 200

@bp.route('', methods=['POST'])
@db_connection_handler(DB_CONFIG)
def create_business(cursor, connection):
    """Create a new business"""
    data = request.get_json()
    
    required_fields = ['name']
    if not all(field in data for field in required_fields):
        return jsonify({"error": "Missing required fields"}), 400
    
    query = """
        INSERT INTO businesses (name, description, timezone)
        VALUES (%(name)s, %(description)s, %(timezone)s)
    """
    
    params = {
        'name': data['name'],
        'description': data.get('description'),
        'timezone': data.get('timezone', 'UTC')
    }
    
    try:
        business_id = execute_query(cursor, query, params)
        connection.commit()
        
        # Get the created business
        cursor.execute("SELECT * FROM businesses WHERE id = %s", (business_id,))
        business = cursor.fetchone()
        
        return jsonify(business), 201
    except Exception as e:
        connection.rollback()
        return jsonify({"error": str(e)}), 500

@bp.route('/<int:business_id>', methods=['PUT'])
@db_connection_handler(DB_CONFIG)
def update_business(cursor, connection, business_id):
    """Update a business"""
    data = request.get_json()
    
    # Check if business exists
    cursor.execute("SELECT id FROM businesses WHERE id = %s", (business_id,))
    if not cursor.fetchone():
        return jsonify({"error": "Business not found"}), 404
    
    query = """
        UPDATE businesses 
        SET name = %(name)s, 
            description = %(description)s,
            timezone = %(timezone)s,
            updated_at = NOW()
        WHERE id = %(id)s
    """
    
    params = {
        'id': business_id,
        'name': data.get('name'),
        'description': data.get('description'),
        'timezone': data.get('timezone')
    }
    
    try:
        execute_query(cursor, query, params)
        connection.commit()
        
        # Get the updated business
        cursor.execute("SELECT * FROM businesses WHERE id = %s", (business_id,))
        business = cursor.fetchone()
        
        return jsonify(business), 200
    except Exception as e:
        connection.rollback()
        return jsonify({"error": str(e)}), 500

@bp.route('/<int:business_id>', methods=['DELETE'])
@db_connection_handler(DB_CONFIG)
def delete_business(cursor, connection, business_id):
    """Delete a business"""
    # Check if business exists
    cursor.execute("SELECT id FROM businesses WHERE id = %s", (business_id,))
    if not cursor.fetchone():
        return jsonify({"error": "Business not found"}), 404
    
    try:
        # Note: This will cascade delete related records due to foreign key constraints
        execute_query(cursor, "DELETE FROM businesses WHERE id = %s", (business_id,))
        connection.commit()
        return jsonify({"message": "Business deleted successfully"}), 200
    except Exception as e:
        connection.rollback()
        return jsonify({"error": str(e)}), 500
