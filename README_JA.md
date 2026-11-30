"""Launch the original Suita Flask interface from the repository root."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent / 'suita_delivery_support'))
from suita_delivery_support.app import app
if __name__ == '__main__':
    import os
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT',5000)), debug=False)
