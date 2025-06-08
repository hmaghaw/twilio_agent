from flask import Flask, jsonify
from datetime import datetime
import os
from dotenv import load_dotenv
from appointment_system.routes.businesses import bp as businesses_bp

# Load environment variables
load_dotenv()

def create_app():
    """Create and configure the Flask app"""
    app = Flask(__name__)
    
    # Register blueprints
    app.register_blueprint(businesses_bp)
    
    @app.route('/api/health', methods=['GET'])
    def health_check():
        """Health check endpoint"""
        return jsonify({
            "status": "healthy", 
            "timestamp": datetime.utcnow().isoformat(),
            "service": "appointment-system-api"
        }), 200
    
    # Error handlers
    @app.errorhandler(400)
    def bad_request(error):
        return jsonify({"error": "Bad request", "message": str(error)}), 400
    
    @app.errorhandler(404)
    def not_found(error):
        return jsonify({"error": "Not found", "message": str(error)}), 404
    
    @app.errorhandler(500)
    def internal_error(error):
        return jsonify({"error": "Internal server error", "message": str(error)}), 500
    
    return app

if __name__ == '__main__':
    app = create_app()
    port = int(os.getenv('PORT', 5000))
    app.run(debug=os.getenv('FLASK_ENV') == 'development', 
            host='0.0.0.0', 
            port=port)
