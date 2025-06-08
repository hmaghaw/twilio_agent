import mysql.connector
from mysql.connector import Error
from functools import wraps
from flask import jsonify
import json

def get_db_connection(config):
    """Create and return a database connection"""
    try:
        connection = mysql.connector.connect(**config)
        return connection
    except Error as e:
        print(f"Error connecting to MySQL: {e}")
        return None

def db_connection_handler(config):
    """Decorator to handle database connection for route handlers"""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            connection = get_db_connection(config)
            if not connection:
                return jsonify({"error": "Database connection failed"}), 500
                
            try:
                cursor = connection.cursor(dictionary=True)
                kwargs['cursor'] = cursor
                kwargs['connection'] = connection
                result = f(*args, **kwargs)
                return result
            except Error as e:
                print(f"Database error: {e}")
                return jsonify({"error": "Database error", "message": str(e)}), 500
            finally:
                cursor.close()
                connection.close()
        return wrapper
    return decorator

def execute_query(cursor, query, params=None, fetch_one=False):
    """Execute a query and return results"""
    try:
        cursor.execute(query, params or ())
        if query.strip().lower().startswith('select'):
            return cursor.fetchone() if fetch_one else cursor.fetchall()
        return cursor.lastrowid
    except Error as e:
        print(f"Query execution error: {e}")
        raise
