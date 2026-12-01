"""
PortfolioLens Root Entrypoint.
Allows running 'python app.py' directly from the root workspace directory.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.join(HERE, "portfoliolens_app")
sys.path.insert(0, APP_DIR)

from app import app

if __name__ == "__main__":
    app.run(debug=True, port=5000)
