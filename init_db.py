"""
Database initialization script
Run this once to create all database tables
"""

from app import create_app
from models import db

def init_database():
    """Initialize the database"""
    app = create_app()

    with app.app_context():
        print("Creating database tables...")
        db.create_all()
        print("Database tables created successfully!")

        # Show tables
        from sqlalchemy import inspect
        inspector = inspect(db.engine)
        tables = inspector.get_table_names()
        print(f"\nCreated tables: {', '.join(tables)}")

if __name__ == '__main__':
    init_database()
